"""Runs the trainer AI scripts of FireRed/LeafGreen and Emerald.

The scripts come from the decompiled games (scripts/build_ai_data.py). Every
move starts with 100 points, each script adds or takes some, and the best move
is used. The instructions that only depend on the move (`if_effect`, `if_move`)
are resolved once per move, so that a decision runs about a tenth of the script.
"""

from __future__ import annotations

import random

from analysis.battle.ai_scripts._core import expected_damage
from analysis.battle.battle_state import FighterState, Status, Weather
from analysis.battle.battle_state.moves import known_moves
from analysis.battle.battle_state.types import item_id
from core.game_registry import registry

START_SCORE = 100
STAT = {"STAT_ATK": "atk", "STAT_DEF": "def", "STAT_SPEED": "spe", "STAT_SPATK": "spa",
        "STAT_SPDEF": "spd", "STAT_ACC": "accuracy", "STAT_EVASION": "evasion"}
STATUS1 = {"STATUS1_SLEEP": Status.SLEEP, "STATUS1_POISON": Status.POISON, "STATUS1_BURN": Status.BURN,
           "STATUS1_FREEZE": Status.FREEZE, "STATUS1_PARALYSIS": Status.PARALYSIS,
           "STATUS1_TOXIC_POISON": Status.TOXIC}
VOLATILE = {
    "STATUS2_CONFUSION": lambda f: f.confusion_turns > 0, "STATUS2_INFATUATION": lambda f: f.infatuated,
    "STATUS2_FOCUS_ENERGY": lambda f: f.focus_energy, "STATUS2_SUBSTITUTE": lambda f: f.substitute_hp > 0,
    "STATUS2_ESCAPE_PREVENTION": lambda f: f.trapped, "STATUS2_WRAPPED": lambda f: f.trap_turns > 0,
    "STATUS2_NIGHTMARE": lambda f: f.nightmare, "STATUS2_CURSED": lambda f: f.cursed,
    "STATUS2_FORESIGHT": lambda f: f.foresight, "STATUS2_TORMENT": lambda f: f.tormented,
    "STATUS3_LEECHSEED": lambda f: f.seeded, "STATUS3_PERISH_SONG": lambda f: f.perish_count >= 0,
    "STATUS3_ROOTED": lambda f: f.rooted, "STATUS3_YAWN": lambda f: f.yawn_turns > 0,
    "STATUS3_MUDSPORT": lambda f: f.mud_sport, "STATUS3_WATERSPORT": lambda f: f.water_sport,
    "STATUS3_IMPRISONED_OTHERS": lambda f: False,
}
SIDE = {
    "SIDE_STATUS_REFLECT": lambda s: s.reflect_turns, "SIDE_STATUS_LIGHTSCREEN": lambda s: s.light_screen_turns,
    "SIDE_STATUS_SAFEGUARD": lambda s: s.safeguard_turns, "SIDE_STATUS_MIST": lambda s: s.mist_turns,
    "SIDE_STATUS_SPIKES": lambda s: s.spikes, "SIDE_STATUS_FUTUREATTACK": lambda s: s.future_sight[0],
}
WEATHER = {Weather.RAIN: "AI_WEATHER_RAIN", Weather.SUN: "AI_WEATHER_SUN",
           Weather.SANDSTORM: "AI_WEATHER_SANDSTORM", Weather.HAIL: "AI_WEATHER_HAIL"}
EFFECTIVENESS = {"AI_EFFECTIVENESS_x0": 0, "AI_EFFECTIVENESS_x0_25": 10, "AI_EFFECTIVENESS_x0_5": 20,
                 "AI_EFFECTIVENESS_x1": 40, "AI_EFFECTIVENESS_x2": 80, "AI_EFFECTIVENESS_x4": 160}
# Left out when the AI ranks its moves by damage
NOT_RANKED = frozenset("EFFECT_" + e for e in (
    "EXPLOSION DREAM_EATER RAZOR_WIND SKY_ATTACK RECHARGE SKULL_BASH SOLAR_BEAM SPIT_UP FOCUS_PUNCH "
    "SUPERPOWER ERUPTION OVERHEAT").split())
TRAPPING_ABILITIES = ("Shadow Tag", "Magnet Pull", "Arena Trap")


NOBODY = FighterState(hp=0)  # the partner in a single battle


class Turn:
    """What the AI knows while it scores its moves."""

    def __init__(self, state, moves, script):
        self.state, self.moves, self.script = state, moves, script
        self.user, self.target = state.ai_user, state.ai_target
        self.rolls = [100 - random.randrange(16) for _ in moves]
        self.damages = [None] * len(moves)
        self.result = 0
        self.move, self.slot, self.score = None, 0, 0

    def who(self, token):
        if token == "AI_USER":
            return self.user
        if token.endswith("PARTNER"):
            return self.state.ally(self.user if token == "AI_USER_PARTNER" else self.target) or NOBODY
        return self.target

    def damage(self, slot):
        if self.damages[slot] is None:
            damage = expected_damage(self.state, self.user, self.target, self.moves[slot])
            self.damages[slot] = max(1, damage * self.rolls[slot] // 100)
        return self.damages[slot]

    def ability(self, fighter):
        """Its own ability, or what it knows or guesses of the target's."""
        if fighter.is_boss == self.user.is_boss or fighter.ability_known or fighter.ability in TRAPPING_ABILITIES:
            return fighter.ability
        return random.choice(possible_abilities(fighter.species) or [fighter.ability])


def possible_abilities(species):
    return registry.species().get(species, {}).get("abilities", [])


# ---------------------------------------------------------------------------
#  Instructions: f(turn, *arguments) -> whether to jump, or None to go on
# ---------------------------------------------------------------------------

def _op_score(t, amount):
    t.score = max(0, t.score + amount)


def _op_power_rank(t):
    move = t.move
    if move["power"] <= 1 or move["effect"] in NOT_RANKED:
        t.result = "MOVE_POWER_OTHER"
        return
    mine = t.damage(t.slot)
    beaten = any(m["power"] > 1 and m["effect"] not in NOT_RANKED and t.damage(i) > mine
                 for i, m in enumerate(t.moves))
    t.result = "MOVE_NOT_MOST_POWERFUL" if beaten else "MOVE_MOST_POWERFUL"


def _op_can_faint(t):
    return t.move["power"] >= 2 and t.target.hp <= t.damage(t.slot)


def _op_weather(t):
    weather = WEATHER.get(t.state.active_weather)
    if weather:  # otherwise the previous result stays
        t.result = weather


def _op_last_move(t, who):
    t.result = t.who(who).last_move or 0


def _op_hold_effect(t, who):
    fighter = t.who(who)
    known = fighter is t.user or fighter.item_known
    t.result = t.script.hold_effects.get(item_id(fighter.item), 0) if known else 0


def _op_status(t, who, wanted):
    status = t.who(who).status
    return status != Status.NONE and (wanted == "STATUS1_ANY" or status in _statuses(wanted))


def _statuses(text, _cache={}):
    if text not in _cache:
        _cache[text] = frozenset(STATUS1[s.strip()] for s in text.split("|"))
    return _cache[text]


def _op_status_in_party(t, who, wanted):
    # Only a mon with every status at once would match "any"
    return False


def _op_has_effect(t, who, effect):
    if who == "AI_USER":
        return any(m["effect"] == effect for m in t.moves)
    if t.script.game == "frlg":
        return True  # FireRed compares the wrong thing and always finds it
    return any(m["effect"] == effect for m in t.target.used_moves.values())


def _op_lacks_effect(t, who, effect):
    if who == "AI_USER":
        return not any(m["effect"] == effect for m in t.moves)
    if t.script.game == "frlg":
        return False  # and this one never jumps
    return not any(m["effect"] == effect for m in t.target.used_moves.values())


def _op_has_move(t, who, name):
    if who == "AI_USER_PARTNER":
        ally = t.who(who)
        return ally.alive and name in known_moves(t.state, ally)
    return any(m["name"] == name for m in (t.moves if who == "AI_USER" else t.target.used_moves.values()))


def _op_hp(compare):
    def op(t, who, value):
        fighter = t.who(who)
        return compare(100 * fighter.hp // fighter.max_hp, value)
    return op


def _op_stage(compare):
    return lambda t, who, stat, value: compare(t.who(who).stages[STAT[stat]] + 6, value)


def _op_level(t, kind):
    mine, other = t.user.level, t.target.level
    return (mine > other, mine < other, mine == other)[kind]


def _op_faster(user_first):
    def op(t):
        mine, other = t.state.speed_of(t.user), t.state.speed_of(t.target)
        if mine == other:
            return random.random() < 0.5
        return (mine > other) == user_first
    return op


def _op_ability_is(t, who, ability):
    return _ability_check(t, who, ability) is True


def _ability_check(t, who, ability):
    """True, False or None when the AI cannot tell. It does not guess here."""
    fighter = t.who(who)
    known = (fighter.is_boss == t.user.is_boss or fighter.ability_known
             or fighter.ability in TRAPPING_ABILITIES)
    options = [fighter.ability] if known else possible_abilities(fighter.species) or [fighter.ability]
    if ability not in options:
        return False
    return True if len(options) == 1 else None


def _op_holds(t, who, item):
    fighter = t.who(who)
    return fighter.item_known and item_id(fighter.item) == item_id(item[5:])


def _value(get):
    def op(t, *args):
        t.result = get(t, *args)
    return op


def _type_of(fighter, slot):
    return fighter.types[min(slot, len(fighter.types) - 1)] if fighter.types else 0


OPS = {
    "score": _op_score,
    "get_how_powerful_move_is": _op_power_rank,
    "if_can_faint": _op_can_faint,
    "if_type_effectiveness": lambda t, value: t.script.type_calc(
        t.move["type"], t.user.types, t.target.types) == EFFECTIVENESS[value],
    "if_random_less_than": lambda t, value: random.randrange(256) < value,
    "if_equal": lambda t, value: t.result == value,
    "if_not_equal": lambda t, value: t.result != value,
    "if_more_than": lambda t, value: t.result > value,
    "if_less_than": lambda t, value: t.result < value,
    "if_in_bytes": lambda t, table: t.result in t.script.tables[table],
    "if_not_in_bytes": lambda t, table: t.result not in t.script.tables[table],
    "if_in_hwords": lambda t, table: _move_name(t.result) in t.script.tables[table],
    "if_not_in_hwords": lambda t, table: _move_name(t.result) not in t.script.tables[table],
    "if_status": _op_status,
    "if_not_status": lambda t, who, wanted: not _op_status(t, who, wanted),
    "if_status_in_party": _op_status_in_party,
    "if_status2": lambda t, who, flag: VOLATILE[flag](t.who(who)),
    "if_not_status2": lambda t, who, flag: not VOLATILE[flag](t.who(who)),
    "if_side_affecting": lambda t, who, flag: SIDE[flag](t.state.side_of(t.who(who))) > 0,
    "if_hp_less_than": _op_hp(lambda hp, value: hp < value),
    "if_hp_more_than": _op_hp(lambda hp, value: hp > value),
    "if_hp_equal": _op_hp(lambda hp, value: hp == value),
    "if_hp_not_equal": _op_hp(lambda hp, value: hp != value),
    "if_stat_level_less_than": _op_stage(lambda stage, value: stage < value),
    "if_stat_level_more_than": _op_stage(lambda stage, value: stage > value),
    "if_stat_level_equal": _op_stage(lambda stage, value: stage == value),
    "if_level_cond": _op_level,
    "if_user_faster": _op_faster(True),
    "if_target_faster": _op_faster(False),
    "if_has_move_with_effect": _op_has_effect,
    "if_doesnt_have_move_with_effect": _op_lacks_effect,
    "if_has_move": _op_has_move,
    "if_user_has_no_attacking_moves": lambda t: not any(m["power"] for m in t.moves),
    "if_any_move_disabled": lambda t, who: bool(t.who(who).disabled_move),
    "if_any_move_encored": lambda t, who: t.who(who).encored_move is not None,
    "if_target_not_taunted": lambda t: not t.target.taunt_turns,
    "if_target_is_ally": lambda t: t.target.is_boss == t.user.is_boss,
    "if_not_double_battle": lambda t: not t.state.doubles,
    "if_flash_fired": lambda t, who: t.who(who).flash_fire,
    "if_ability": _op_ability_is,
    "if_no_ability": lambda t, who, ability: _ability_check(t, who, ability) is False,
    "if_type": lambda t, who, kind: kind in t.who(who).types,
    "if_no_type": lambda t, who, kind: kind not in t.who(who).types,
    "if_holds_item": _op_holds,
    "get_ability": _value(lambda t, who: t.ability(t.who(who))),
    "get_hold_effect": _op_hold_effect,
    "get_weather": _op_weather,
    "get_last_used_move": _op_last_move,
    "get_move_type_from_result": _value(lambda t: t.result["type"] if t.result else "Normal"),
    "get_move_power_from_result": _value(lambda t: t.result["power"] if t.result else 0),
    "get_move_effect_from_result": _value(lambda t: t.result["effect"] if t.result else "EFFECT_HIT"),
    "get_considered_move_effect": _value(lambda t: t.move["effect"]),
    "get_curr_move_type": _value(lambda t: t.move["type"]),
    "get_turn_count": _value(lambda t: max(0, t.state.turn - 1)),
    "is_first_turn_for": _value(lambda t, who: int(t.who(who).first_turn)),
    "get_protect_count": _value(lambda t, who: t.who(who).protect_uses),
    "get_stockpile_count": _value(lambda t, who: t.who(who).stockpile),
    "get_used_held_item": _value(lambda t, who: int(t.who(who).item_used)),
    "get_gender": _value(lambda t, who: {"M": "MON_MALE", "F": "MON_FEMALE"}.get(t.who(who).gender, "")),
    "count_usable_party_mons": _value(lambda t, who: len(t.state.others(t.who(who)))),
    "get_target_type1": _value(lambda t: _type_of(t.target, 0)),
    "get_target_type2": _value(lambda t: _type_of(t.target, 1)),
    "get_user_type1": _value(lambda t: _type_of(t.user, 0)),
    "get_user_type2": _value(lambda t: _type_of(t.user, 1)),
}
OPS["if_status3"], OPS["if_not_status3"] = OPS["if_status2"], OPS["if_not_status2"]


def _move_name(move):
    return move["name"] if move else ""


class Scripts:
    """The AI scripts of one game, ready to run."""

    ops, turn_class = OPS, Turn
    effect_key = "effect"            # what the scripts call the effect of a move
    ends = ("end", "flee")
    doubles_entry = "AI_DoubleBattle"
    # Instructions that only depend on the move
    fixed = {"goto": lambda move: True, "if_effect": lambda move, effect: move["effect"] == effect,
             "if_not_effect": lambda move, effect: move["effect"] != effect,
             "if_move": lambda move, name: move["name"] == name}

    def __init__(self, game, data):
        self.game, self.data = game, data
        self.code, self.labels, self.entries = data["code"], data["labels"], data["entries"]
        self.tables = {k: frozenset(v) for k, v in data["tables"].items()}
        self.hold_effects = data["hold_effects"]
        self._chart = data["type_chart"]
        self._paths, self._calcs = {}, {}

    def type_calc(self, move_type, user_types, target_types):
        """Effectiveness as the AI sees it: 40 is normal, STAB adds a half.

        Integer steps in the order of the game's table, so a mix like 60 or 30
        is none of the values that the scripts ask for.
        """
        key = (move_type, tuple(user_types), tuple(target_types))
        if key not in self._calcs:
            damage = 60 if move_type in user_types else 40
            first, second = target_types[0], target_types[-1]
            for attack, defend, mult in self._chart:
                if attack == move_type:
                    for hit in (defend == first, defend == second != first):
                        if hit:
                            # A hit never drops below 1 unless the target is immune
                            damage = max(1, damage * mult // 10) if mult else 0
            # The game folds the STAB back in, so that every value has a name
            self._calcs[key] = {120: 80, 240: 160, 30: 20, 15: 10}.get(damage, damage)
        return self._calcs[key]

    def _path(self, start, move):
        """The script from *start* as linked steps [function, args, next, jump]."""
        key = (start, move[self.effect_key], move["name"])
        if key not in self._paths:
            steps, built = {}, []
            first = self._resolve(self.labels[start], move)
            pending = [first]
            while pending:
                at = pending.pop()
                if at is None or at in steps:
                    continue
                op, *args = self.code[at]
                jump = self._resolve(self.labels[args.pop()], move) if op.lower().startswith("if") else None
                after = self._resolve(at + 1, move)
                steps[at] = [self.ops[op], args, after, jump]
                built.append(steps[at])
                pending += [after, jump]
            for step in built:
                step[2], step[3] = steps.get(step[2]), steps.get(step[3])
            self._paths[key] = steps.get(first)
        return self._paths[key]

    def _resolve(self, at, move):
        """Skip what only depends on the move. None at the end of the script."""
        while True:
            op, *args = self.code[at]
            if op in self.ends:
                return None
            taken = self.fixed.get(op)
            if taken is None:
                return at
            at = self.labels[args[-1]] if taken(move, *args[:-1]) else at + 1

    def scores(self, flags, moves, state, usable):
        """Points of each move against the current target."""
        turn = self.turn_class(state, moves, self)
        scores = [START_SCORE if ok else 0 for ok in usable]
        for bit, entry in enumerate(self.entries):
            on = state.doubles if entry == self.doubles_entry else flags >> bit & 1
            if not on or entry not in self.labels:
                continue
            for slot, move in enumerate(moves):
                if not usable[slot]:
                    continue
                turn.move, turn.slot, turn.score, turn.result = move, slot, scores[slot], 0
                step = self._path(entry, move)
                while step:
                    jumps = step[0](turn, *step[1])
                    step = step[3] if jumps else step[2]
                scores[slot] = turn.score
        return scores


_scripts: dict = {}


def choose_with_target(flags, state, user):
    """(move, target) of *user* in a double battle.

    The game scores the moves against every other mon, its ally included, and
    keeps the best move for the best target.
    """
    scripts, options = _load(), []
    for target in state.on_field():
        if target is user or not target.alive:
            continue
        state.focus(user, target)
        moves = state.moves_against(user, target)
        scores = scripts.scores(flags, moves, state, [state.can_choose(user, m) for m in moves])
        best = max(scores)
        if target.is_boss == user.is_boss and best < START_SCORE:
            continue
        options.append((best, moves[random.choice([i for i, s in enumerate(scores) if s == best])], target))
    top = max(o[0] for o in options)
    return random.choice([o[1:] for o in options if o[0] == top])


def _load():
    data = registry.battle_ai()
    scripts = _scripts.get(id(data))
    if scripts is None or scripts.data is not data:
        _scripts.clear()
        kind = Scripts
        if "fling" in data:  # Platinum's
            from analysis.battle.ai_scripts.gen4 import Scripts as kind
        scripts = _scripts[id(data)] = kind(registry.game_id, data)
    return scripts


def choose(flags, moves, state, usable) -> list[int]:
    """Slots tied for the best score, one of which the game picks at random."""
    scripts = _load()
    scores = scripts.scores(flags, moves, state, usable)
    if scripts.game != "frlg":
        best = max(scores)
        return [i for i, s in enumerate(scores) if s == best]
    # FireRed counts twice each move that beats the ones before it
    slots, best = [0], scores[0]
    for i, score in enumerate(scores[1:], 1):
        if score > best:
            slots, best = [i], score
        if score == best:
            slots.append(i)
    return slots
