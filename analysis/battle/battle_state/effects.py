"""What moves do besides damage, and what can stop a mon from using them.

Follows the move scripts of pokefirered/pokeemerald and pokecrystal. The moves
that call others (Metronome, Assist...) are in moves.py.
"""

from __future__ import annotations

import random

from analysis.battle.battle_state.types import (
    CURING_ITEMS, STAT_NAMES, FighterState, Status, Weather, held,
)
from analysis.battle.battle_state.moves import can_be_copied, known_moves
from core.gen_mechanics import GEN
from core.mechanics import get_effectiveness

TYPES = ("Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel", "Fire",
         "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon", "Dark")
LONG_NAMES = {"ATTACK": "atk", "DEFENSE": "def", "SPEED": "spe", "SPECIAL_ATTACK": "spa",
              "SPECIAL_DEFENSE": "spd", "ACCURACY": "accuracy", "EVASION": "evasion"}


# ---------------------------------------------------------------------------
#  Status
# ---------------------------------------------------------------------------

def try_inflict_status(state, target: FighterState, status: Status, by_self: bool = False) -> bool:
    """Give *target* a primary status. True if it is left with it."""
    if target.status != Status.NONE or not target.alive:
        return False
    if not by_self and (target.substitute_hp or state.safeguarded(target)):
        return False
    ability = target.ability if GEN.has_abilities else ""
    if GEN.immune_to_status(status.name.lower(), target.types, ability):
        target.ability_known |= ability in ("Immunity", "Water Veil", "Limber", "Magma Armor",
                                            "Insomnia", "Vital Spirit")
        return False
    if status == Status.SLEEP and target.ability != "Soundproof" and any(
            f.uproar_turns for f in state.on_field()):
        return False
    if state.active_weather == Weather.SUN and (status == Status.FREEZE or ability == "Leaf Guard"):
        return False

    target.status = status
    if status == Status.SLEEP:
        target.sleep_turns = 1 + (GEN.rest_sleep_turns if by_self else random.randint(*GEN.sleep_turns))
        target.sleep_total = target.sleep_turns
        target.interrupt()
    target.toxic_counter = 0
    cure_with_item(target)
    if target.status == Status.NONE:
        return False
    if ability == "Synchronize" and not by_self and status not in (Status.SLEEP, Status.FREEZE):
        # The bad poison is passed on as normal poison
        try_inflict_status(state, state.opponent(target),
                           Status.POISON if status == Status.TOXIC else status, by_self=True)
    return True


def confuse(state, target: FighterState, by_self: bool = False) -> bool:
    if target.confusion_turns or not target.alive:
        return False
    if not by_self and (target.substitute_hp or state.safeguarded(target)):
        return False
    if GEN.has_abilities and target.ability == "Own Tempo":
        target.ability_known = True
        return False
    target.confusion_turns = random.randint(*GEN.confusion_turns)
    cure_with_item(target)
    return target.confusion_turns > 0


def cure_status(fighter: FighterState):
    fighter.status = Status.NONE
    fighter.sleep_turns = fighter.toxic_counter = 0
    fighter.nightmare = False


def cure_with_item(fighter: FighterState):
    cures = CURING_ITEMS.get(held(fighter), ())
    if fighter.status.name in cures or (fighter.confusion_turns and "CONFUSION" in cures):
        if fighter.status.name in cures:
            cure_status(fighter)
        if "CONFUSION" in cures:
            fighter.confusion_turns = 0
        use_up_item(fighter)


def use_up_item(fighter: FighterState):
    fighter.used_item = fighter.item
    fighter.item = ""
    fighter.item_used = True


# ---------------------------------------------------------------------------
#  Before moving
# ---------------------------------------------------------------------------

def check_can_move(state, fighter: FighterState, move: dict | None = None) -> bool:
    """Whether the fighter gets to use its move this turn."""
    if _is_stopped(state, fighter, move or {}):
        fighter.interrupt()
        fighter.rage = 0
        return False
    return True


def _is_stopped(state, fighter: FighterState, move: dict) -> bool:
    gen2 = GEN.generation <= 2
    effect, name = move.get("effect", ""), move.get("name", "")
    if gen2 and fighter.recharging:
        fighter.recharging = False
        return True

    if fighter.status == Status.SLEEP:
        fighter.sleep_turns -= 2 if fighter.ability == "Early Bird" and GEN.has_abilities else 1
        if fighter.sleep_turns <= 0:
            cure_status(fighter)
        elif effect not in ("EFFECT_SNORE", "EFFECT_SLEEP_TALK"):
            return True

    if fighter.status == Status.FREEZE and effect != "EFFECT_THAW_HIT":
        if gen2 or random.random() >= GEN.freeze_thaw_chance:  # Gen 2 thaws at the end of the turn
            return True
        cure_status(fighter)

    if fighter.loafing:
        fighter.ability_known = True
        return True

    if fighter.recharging:
        fighter.recharging = False
        return True
    if fighter.flinch:
        if fighter.ability == "Steadfast":
            state.apply_stat_change(fighter, "spe", 1, source=fighter)
        return True
    if not gen2 and _is_barred(fighter, move):
        return True

    if fighter.confusion_turns:
        fighter.confusion_turns -= 1
        if fighter.confusion_turns and random.random() < 0.5:
            fighter.hp = max(0, fighter.hp - state.confusion_damage(fighter))
            return True

    paralysed = fighter.status == Status.PARALYSIS and random.random() < GEN.paralysis_skip_chance
    smitten = fighter.infatuated and random.random() < 0.5
    return paralysed or smitten or (gen2 and bool(name) and name == fighter.disabled_move)


def _is_barred(fighter: FighterState, move: dict) -> bool:
    return bool(move) and (move.get("name") == fighter.disabled_move
                           or (fighter.taunt_turns > 0 and not move.get("power")))


# ---------------------------------------------------------------------------
#  Effects of moves
# ---------------------------------------------------------------------------

def _status(status):
    return lambda state, user, target, dealt: try_inflict_status(state, target, status)


def _stats(who, *changes):
    def apply(state, user, target, dealt):
        fighter = user if who == "user" else target
        for stat, amount in changes:
            state.apply_stat_change(fighter, stat, amount, source=user)
    return apply


def _heal(amount):
    def apply(state, user, target, dealt):
        user.hp = min(user.max_hp, user.hp + max(1, int(amount(state, user))))
    return apply


def _set(who, **values):
    def apply(state, user, target, dealt):
        (user if who == "user" else target).__dict__.update(values)
    return apply


def _screen(name, turns=5):
    def apply(state, user, target, dealt):
        side = state.side_of(user)
        if not getattr(side, name):
            long = name in ("reflect_turns", "light_screen_turns") and held(user) == "lightclay"
            setattr(side, name, 8 if long else turns)
    return apply


def _weather(weather):
    def apply(state, user, target, dealt):
        if state.weather != weather:
            long = WEATHER_ROCKS.get(held(user)) == weather
            state.weather, state.weather_turns = weather, 8 if long else GEN.weather_move_duration
    return apply


WEATHER_ROCKS = {"heatrock": Weather.SUN, "damprock": Weather.RAIN, "smoothrock": Weather.SANDSTORM,
                 "icyrock": Weather.HAIL}


def _sun_heal(state, user):
    weather = state.active_weather
    if weather == Weather.NONE:
        return user.max_hp // 2
    if GEN.generation <= 2:
        return user.max_hp if weather == Weather.SUN else user.max_hp // 4
    return user.max_hp * 2 // 3 if weather == Weather.SUN else user.max_hp // 4


def _recoil(divisor):
    def apply(state, user, target, dealt):
        if dealt and not (GEN.has_abilities and user.ability in ("Rock Head", "Magic Guard")):
            user.hp = max(0, user.hp - max(1, dealt // divisor))
    return apply


def _absorb(state, user, target, dealt):
    amount = max(1, dealt // 2)
    if GEN.has_abilities and target.ability == "Liquid Ooze":
        target.ability_known = True
        user.hp = max(0, user.hp - amount)
    else:
        user.hp = min(user.max_hp, user.hp + amount)


def _flinch(state, user, target, dealt):
    if not target.substitute_hp and not (GEN.has_abilities and target.ability == "Inner Focus"):
        target.flinch = True


def _confuse(state, user, target, dealt):
    confuse(state, target)


def _tri_attack(state, user, target, dealt):
    try_inflict_status(state, target, random.choice((Status.BURN, Status.FREEZE, Status.PARALYSIS)))


def _thaw(state, user, target, dealt):
    try_inflict_status(state, target, Status.BURN)


def _swagger(state, user, target, dealt):
    if not target.substitute_hp:
        state.apply_stat_change(target, "atk", 2)
        confuse(state, target)


def _flatter(state, user, target, dealt):
    if not target.substitute_hp:
        state.apply_stat_change(target, "spa", 1)
        confuse(state, target)


def _curse(state, user, target, dealt):
    if "Ghost" in user.types:
        if not target.cursed and not target.substitute_hp:
            user.hp = max(0, user.hp - max(1, user.max_hp // 2))
            target.cursed = True
    else:
        for stat, amount in (("spe", -1), ("atk", 1), ("def", 1)):
            state.apply_stat_change(user, stat, amount, source=user)


def _belly_drum(state, user, target, dealt):
    if user.hp > user.max_hp // 2 and user.stages["atk"] < 6:
        user.hp -= max(1, user.max_hp // 2)
        user.stages["atk"] = 6


def _rest(state, user, target, dealt):
    awake = not (GEN.has_abilities and user.ability in ("Insomnia", "Vital Spirit"))
    if user.hp < user.max_hp and awake:
        cure_status(user)
        user.hp = user.max_hp
        try_inflict_status(state, user, Status.SLEEP, by_self=True)


def _substitute(state, user, target, dealt):
    cost = max(1, user.max_hp // 4)
    if user.hp > cost and not user.substitute_hp:
        user.hp -= cost
        user.substitute_hp = cost
        user.trap_turns = 0


def _leech_seed(state, user, target, dealt):
    if "Grass" not in target.types and not target.substitute_hp:
        target.seeded = True


def _spikes(state, user, target, dealt):
    side = state.side_of(target)
    side.spikes = min(GEN.spikes_max_layers, side.spikes + 1)


def _rapid_spin(state, user, target, dealt):
    side = state.side_of(user)
    side.spikes = side.toxic_spikes = side.stealth_rock = 0
    user.seeded = False
    user.trap_turns = 0


def _trap(state, user, target, dealt):
    if not target.trap_turns and not target.substitute_hp:
        target.held_by = user
        long, turns = (6, (3, 6)) if GEN.generation <= 4 else (8, (5, 6))
        target.trap_turns = long if held(user) == "gripclaw" else random.randint(*turns)


def _attract(state, user, target, dealt):
    known = user.gender and target.gender
    if known and (user.gender == target.gender or "N" in (user.gender, target.gender)):
        return
    if not (GEN.has_abilities and target.ability == "Oblivious"):
        target.infatuated, target.held_by = True, user


def _mean_look(state, user, target, dealt):
    target.trapped, target.held_by = True, user


def _haze(state, user, target, dealt):
    for fighter in state.on_field():
        fighter.stages = dict.fromkeys(STAT_NAMES, 0)


def _psych_up(state, user, target, dealt):
    user.stages = dict(target.stages)


def _three_turns(state, user) -> int:
    """Since Gen 5 Encore and Taunt cover three turns of the target, whether it has already moved or not."""
    return 3 + state.is_last(user)


def _encore(state, user, target, dealt):
    move = target.last_move
    if move and not target.encored_move and target.pp_left(move) > 0 and move["effect"] not in (
            "EFFECT_ENCORE", "EFFECT_MIRROR_MOVE", "EFFECT_MIMIC", "EFFECT_SKETCH", "EFFECT_TRANSFORM"):
        target.encored_move = move
        target.encore_turns = _three_turns(state, user) if GEN.generation >= 5 else \
            random.randint(3, 7 if GEN.generation >= 4 else 6)


def _disable(state, user, target, dealt):
    move = target.last_move
    if move and not target.disabled_move and target.pp_left(move) > 0:
        turns = (2, 8) if GEN.generation <= 2 else (2, 5) if GEN.generation == 3 else (3, 6)
        target.disabled_move = move["name"]
        target.disable_turns = 1 + _three_turns(state, user) if GEN.generation >= 5 else random.randint(*turns)


def _spite(state, user, target, dealt):
    move = target.last_move
    if move:
        target.pp[move["name"]] = max(0, target.pp_left(move) - random.randint(2, 5))


def _perish_song(state, user, target, dealt):
    for fighter in state.on_field():
        if fighter.perish_count < 0 and not (GEN.has_abilities and fighter.ability == "Soundproof"):
            fighter.perish_count = 4  # goes down at the end of this turn too


def _protect(kind):
    def apply(state, user, target, dealt):
        # Fails for whoever moves last; each success halves the next chance
        last = user.last_move or {}
        if last.get("effect") not in ("EFFECT_PROTECT", "EFFECT_ENDURE"):
            user.protect_uses = 0
        if not state.is_last(user) and random.random() < 0.5 ** min(user.protect_uses, 3 if 3 <= GEN.generation <= 4 else 8):
            setattr(user, kind, True)
            user.protect_uses += 1
        else:
            user.protect_uses = 0
    return apply


def _yawn(state, user, target, dealt):
    if target.status == Status.NONE and not target.yawn_turns and not target.substitute_hp \
            and not state.safeguarded(target) \
            and target.ability not in ("Insomnia", "Vital Spirit"):
        target.yawn_turns = 2


def _wish(state, user, target, dealt):
    side = state.slot_of(user)
    if not side.wish[0]:
        side.wish = (2, max(1, user.max_hp // 2))


def _memento(state, user, target, dealt):
    user.hp = 0
    if not target.substitute_hp:
        for stat in ("atk", "spa"):
            state.apply_stat_change(target, stat, -2, source=user)


def _pain_split(state, user, target, dealt):
    if not target.substitute_hp:
        half = (user.hp + target.hp) // 2
        user.hp, target.hp = max(1, min(half, user.max_hp)), max(1, min(half, target.max_hp))


def _heal_bell(state, user, target, dealt):
    for mon in state.party_of(user):
        cure_status(mon)


def _refresh(state, user, target, dealt):
    if user.status in (Status.POISON, Status.TOXIC, Status.BURN, Status.PARALYSIS):
        cure_status(user)


def _nightmare(state, user, target, dealt):
    if target.status == Status.SLEEP and not target.substitute_hp:
        target.nightmare = True


def _knock_off(state, user, target, dealt):
    if target.ability != "Sticky Hold":
        target.item = ""


def _thief(state, user, target, dealt):
    if target.item and not user.item and target.ability != "Sticky Hold":
        user.item, target.item = target.item, ""


def _trick(state, user, target, dealt):
    if (user.item or target.item) and target.ability != "Sticky Hold" and not target.substitute_hp:
        user.item, target.item = target.item, user.item


def _stockpile(state, user, target, dealt):
    if user.stockpile < 3:
        user.stockpile += 1
        _stockpile_defenses(state, user, 1)


def _stockpile_defenses(state, user, amount):
    """Since Gen 4, Stockpile also hardens the user until it lets go of it."""
    if GEN.generation >= 4:
        for stat in ("def", "spd"):
            state.apply_stat_change(user, stat, amount, source=user)


def _swallow(state, user, target, dealt):
    if user.stockpile:
        user.hp = min(user.max_hp, user.hp + user.max_hp // 2 ** (3 - user.stockpile))
        release_stockpile(state, user)


def release_stockpile(state, user):
    _stockpile_defenses(state, user, -user.stockpile)
    user.stockpile = 0


def _charge(state, user, target, dealt):
    user.charged = 2
    if GEN.generation >= 4:
        state.apply_stat_change(user, "spd", 1, source=user)


def _taunt(state, user, target, dealt):
    if GEN.generation >= 5:
        target.taunt_turns = _three_turns(state, user)
    else:
        target.taunt_turns = 2 if GEN.generation <= 3 else random.randint(3, 5)


def _roar(state, user, target, dealt):
    """Drags out another mon. The simulator does the change, as it knows the matchups."""
    if GEN.has_abilities and target.ability == "Suction Cups" or target.rooted:
        return
    state.dragged = target


def _rage(state, user, target, dealt):
    user.rage = user.rage or 1


def _baton_pass(state, user, target, dealt):
    if state.others(user):
        state.passing = user  # the simulator chooses who comes in


def _smelling_salt(state, user, target, dealt):
    if target.status == Status.PARALYSIS:
        cure_status(target)


def _brick_break(state, user, target, dealt):
    side = state.side_of(target)
    side.reflect_turns = side.light_screen_turns = 0


# ---------------------------------------------------------------------------
#  Copying moves, types and abilities
# ---------------------------------------------------------------------------

def _learn(state, user, name, pp):
    """Put a move in the place of Mimic or Sketch."""
    known = known_moves(state, user)
    slot = next((i for i, m in enumerate(known) if m in ("Mimic", "Sketch")), None)
    if slot is not None and name not in known:
        user.moveset = [*known[:slot], name, *known[slot + 1:]]
        user.pp[name] = pp


def _mimic(state, user, target, dealt):
    move = target.last_move
    if can_be_copied(move) and not user.transformed and not (GEN.has_abilities and target.substitute_hp):
        _learn(state, user, move["name"], min(5, move["pp"]) if GEN.has_abilities else 5)


def _sketch(state, user, target, dealt):
    move = target.last_move
    if move and move["name"] not in ("Struggle", "Sketch") and not user.transformed:
        _learn(state, user, move["name"], move["pp"])


def _transform(state, user, target, dealt):
    if target.transformed or target.semi_invulnerable or not target.alive:
        return
    names = list(known_moves(state, target))
    for stat in ("atk", "def"):
        state.stat(target, stat), state.stat(user, stat)  # work them out if they are missing
    user.own = user.own or (user.stats, user.pp)
    user.stats, user.types, user.ability = dict(target.stats), list(target.types), target.ability
    user.stages, user.moveset = dict(target.stages), names
    user.pp = {name: 5 for name in names}
    user.transformed = user.altered = True
    user.disabled_move, user.disable_turns = "", 0


def _change_type(fighter, kind):
    fighter.types, fighter.altered = [kind], True


def _conversion(state, user, target, dealt):
    from core.game_registry import registry
    moves = registry.battle_moves()
    kinds = ["Normal" if moves[n]["type"] == "Mystery" else moves[n]["type"]
             for n in known_moves(state, user) if n in moves]
    kinds = [k for k in kinds if k not in user.types]
    if kinds:
        _change_type(user, random.choice(kinds))


def _conversion_2(state, user, target, dealt):
    hit = user.last_landed if GEN.has_abilities else target.last_move
    if not hit or hit["type"] in ("", "Mystery"):
        return
    kinds = [k for k in TYPES if get_effectiveness(hit["type"], [k]) < 1 and not (GEN.has_abilities and k in user.types)]
    if kinds:
        _change_type(user, random.choice(kinds))


def _camouflage(state, user, target, dealt):
    if "Normal" not in user.types:
        _change_type(user, "Normal")  # indoors and on plain ground


def _role_play(state, user, target, dealt):
    if target.ability and target.ability != "Wonder Guard":
        user.ability, user.altered = target.ability, True
        target.ability_known = user.ability_known = True


def _skill_swap(state, user, target, dealt):
    if "Wonder Guard" not in (user.ability, target.ability):
        user.ability, target.ability = target.ability, user.ability
        user.altered = target.altered = user.ability_known = target.ability_known = True


def _recycle(state, user, target, dealt):
    if user.used_item and not user.item:
        user.item, user.used_item = user.used_item, ""


def _imprison(state, user, target, dealt):
    mine = set(known_moves(state, user))
    if any(mine & set(known_moves(state, foe)) for foe in state.foes(user) if foe.alive):
        user.imprisoning = True


def _before_others(flag):
    """Snatch and Magic Coat: nothing to wait for if the opponent already moved."""
    def apply(state, user, target, dealt):
        if not state.is_last(user):
            setattr(user, flag, True)
    return apply


def _helping_hand(state, user, target, dealt):
    ally = state.ally(user)
    if ally and ally.alive and not user.helped:
        ally.helped = True


EFFECTS = {
    "EFFECT_MIMIC": _mimic, "EFFECT_SKETCH": _sketch, "EFFECT_TRANSFORM": _transform,
    "EFFECT_CONVERSION": _conversion, "EFFECT_CONVERSION_2": _conversion_2, "EFFECT_CAMOUFLAGE": _camouflage,
    "EFFECT_ROLE_PLAY": _role_play, "EFFECT_SKILL_SWAP": _skill_swap, "EFFECT_RECYCLE": _recycle,
    "EFFECT_GRUDGE": _set("user", grudge=True), "EFFECT_IMPRISON": _imprison,
    "EFFECT_SNATCH": _before_others("snatching"), "EFFECT_MAGIC_COAT": _before_others("bouncing"),
    "EFFECT_FOLLOW_ME": _set("user", follow_me=True), "EFFECT_HELPING_HAND": _helping_hand,
    "EFFECT_SECRET_POWER": _status(Status.PARALYSIS),  # indoors and on plain ground
    "EFFECT_PARALYZE_HIT": _status(Status.PARALYSIS), "EFFECT_THUNDER": _status(Status.PARALYSIS),
    "EFFECT_POISON_HIT": _status(Status.POISON), "EFFECT_POISON_TAIL": _status(Status.POISON),
    "EFFECT_TWINEEDLE": _status(Status.POISON), "EFFECT_POISON_FANG": _status(Status.TOXIC),
    "EFFECT_BURN_HIT": _status(Status.BURN), "EFFECT_BLAZE_KICK": _status(Status.BURN),
    "EFFECT_FREEZE_HIT": _status(Status.FREEZE), "EFFECT_THAW_HIT": _thaw,
    "EFFECT_TRI_ATTACK": _tri_attack, "EFFECT_CONFUSE_HIT": _confuse,
    "EFFECT_SLEEP": _status(Status.SLEEP), "EFFECT_POISON": _status(Status.POISON),
    "EFFECT_TOXIC": _status(Status.TOXIC), "EFFECT_PARALYZE": _status(Status.PARALYSIS),
    "EFFECT_WILL_O_WISP": _status(Status.BURN), "EFFECT_YAWN": _yawn,
    "EFFECT_CONFUSE": _confuse, "EFFECT_TEETER_DANCE": _confuse,
    "EFFECT_SWAGGER": _swagger, "EFFECT_FLATTER": _flatter, "EFFECT_ATTRACT": _attract,
    "EFFECT_NIGHTMARE": _nightmare, "EFFECT_LEECH_SEED": _leech_seed,
    "EFFECT_FLINCH_HIT": _flinch, "EFFECT_TWISTER": _flinch, "EFFECT_SNORE": _flinch,
    "EFFECT_FAKE_OUT": _flinch, "EFFECT_FLINCH_MINIMIZE_HIT": _flinch, "EFFECT_SKY_ATTACK": _flinch,
    "EFFECT_ABSORB": _absorb, "EFFECT_DREAM_EATER": _absorb,
    "EFFECT_RECOIL": _recoil(4), "EFFECT_DOUBLE_EDGE": _recoil(3),
    "EFFECT_ATTACK_UP_HIT": _stats("user", ("atk", 1)), "EFFECT_DEFENSE_UP_HIT": _stats("user", ("def", 1)),
    "EFFECT_ALL_STATS_UP_HIT": _stats("user", *((s, 1) for s in ("atk", "def", "spe", "spa", "spd"))),
    "EFFECT_OVERHEAT": _stats("user", ("spa", -2)),
    "EFFECT_SUPERPOWER": _stats("user", ("atk", -1), ("def", -1)),
    "EFFECT_CALM_MIND": _stats("user", ("spa", 1), ("spd", 1)),
    "EFFECT_DRAGON_DANCE": _stats("user", ("atk", 1), ("spe", 1)),
    "EFFECT_BULK_UP": _stats("user", ("atk", 1), ("def", 1)),
    "EFFECT_COSMIC_POWER": _stats("user", ("def", 1), ("spd", 1)),
    "EFFECT_TICKLE": _stats("target", ("atk", -1), ("def", -1)),
    "EFFECT_CURSE": _curse, "EFFECT_BELLY_DRUM": _belly_drum, "EFFECT_HAZE": _haze,
    "EFFECT_PSYCH_UP": _psych_up, "EFFECT_FOCUS_ENERGY": _set("user", focus_energy=True),
    "EFFECT_FORESIGHT": _set("target", foresight=True), "EFFECT_LOCK_ON": _set("target", lock_on=2),
    "EFFECT_INGRAIN": _set("user", rooted=True), "EFFECT_CHARGE": _charge,
    "EFFECT_MUD_SPORT": _set("user", mud_sport=True), "EFFECT_WATER_SPORT": _set("user", water_sport=True),
    "EFFECT_DESTINY_BOND": _set("user", destiny_bond=True), "EFFECT_TORMENT": _set("target", tormented=True),
    "EFFECT_TAUNT": _taunt, "EFFECT_MEAN_LOOK": _mean_look,
    "EFFECT_RAGE": _rage, "EFFECT_BATON_PASS": _baton_pass,
    "EFFECT_TRAP": _trap,
    "EFFECT_ENCORE": _encore, "EFFECT_DISABLE": _disable, "EFFECT_SPITE": _spite,
    "EFFECT_PERISH_SONG": _perish_song, "EFFECT_SPIKES": _spikes, "EFFECT_RAPID_SPIN": _rapid_spin,
    "EFFECT_REFLECT": _screen("reflect_turns"), "EFFECT_LIGHT_SCREEN": _screen("light_screen_turns"),
    "EFFECT_SAFEGUARD": _screen("safeguard_turns"), "EFFECT_MIST": _screen("mist_turns"),
    "EFFECT_RAIN_DANCE": _weather(Weather.RAIN), "EFFECT_SUNNY_DAY": _weather(Weather.SUN),
    "EFFECT_SANDSTORM": _weather(Weather.SANDSTORM), "EFFECT_HAIL": _weather(Weather.HAIL),
    "EFFECT_PROTECT": _protect("protect"), "EFFECT_ENDURE": _protect("endure"),
    "EFFECT_RESTORE_HP": _heal(lambda state, user: user.max_hp // 2),
    "EFFECT_SOFTBOILED": _heal(lambda state, user: user.max_hp // 2),
    "EFFECT_MOONLIGHT": _heal(_sun_heal), "EFFECT_MORNING_SUN": _heal(_sun_heal),
    "EFFECT_SYNTHESIS": _heal(_sun_heal), "EFFECT_REST": _rest, "EFFECT_WISH": _wish,
    "EFFECT_SUBSTITUTE": _substitute, "EFFECT_ROAR": _roar, "EFFECT_MEMENTO": _memento,
    "EFFECT_PAIN_SPLIT": _pain_split, "EFFECT_HEAL_BELL": _heal_bell, "EFFECT_REFRESH": _refresh,
    "EFFECT_KNOCK_OFF": _knock_off, "EFFECT_THIEF": _thief, "EFFECT_TRICK": _trick,
    "EFFECT_STOCKPILE": _stockpile, "EFFECT_SWALLOW": _swallow,
    "EFFECT_SMELLINGSALT": _smelling_salt, "EFFECT_BRICK_BREAK": _brick_break,
}
for _long, _short in LONG_NAMES.items():
    for _suffix, _n in (("", 1), ("_2", 2)):
        EFFECTS[f"EFFECT_{_long}_UP{_suffix}"] = _stats("user", (_short, _n))
        EFFECTS[f"EFFECT_{_long}_DOWN{_suffix}"] = _stats("target", (_short, -_n))
    EFFECTS[f"EFFECT_{_long}_DOWN_HIT"] = _stats("target", (_short, -1))


def _defense_curl(state, user, target, dealt):
    state.apply_stat_change(user, "def", 1, source=user)
    user.defense_curl = True


def _minimize(state, user, target, dealt):
    state.apply_stat_change(user, "evasion", 1, source=user)
    user.minimized = True


EFFECTS["EFFECT_DEFENSE_CURL"] = _defense_curl
EFFECTS["EFFECT_MINIMIZE"] = _minimize

from analysis.battle.battle_state import gen4, gen5  # noqa: E402  (they add their moves to EFFECTS)

# Effects on the user or the field: no accuracy roll, Protect does not stop them
SELF_EFFECTS = frozenset(
    [f"EFFECT_{s}_UP{n}" for s in LONG_NAMES for n in ("", "_2")]
    + ["EFFECT_" + e for e in (
        "CALM_MIND DRAGON_DANCE BULK_UP COSMIC_POWER BELLY_DRUM HAZE PSYCH_UP FOCUS_ENERGY INGRAIN CHARGE "
        "MUD_SPORT WATER_SPORT DESTINY_BOND PERISH_SONG SPIKES REFLECT LIGHT_SCREEN SAFEGUARD MIST RAIN_DANCE "
        "SUNNY_DAY SANDSTORM HAIL PROTECT ENDURE RESTORE_HP SOFTBOILED MOONLIGHT MORNING_SUN SYNTHESIS REST "
        "WISH SUBSTITUTE HEAL_BELL REFRESH STOCKPILE SWALLOW DEFENSE_CURL MINIMIZE SPLASH TELEPORT BATON_PASS "
        "CONVERSION CONVERSION_2 CAMOUFLAGE RECYCLE GRUDGE SNATCH IMPRISON MAGIC_COAT FOLLOW_ME HELPING_HAND").split()]) | gen4.SELF | gen5.SELF

# Secondary effects that change the user: Shield Dust does not stop them
ON_USER = frozenset("EFFECT_" + e for e in (
    "ATTACK_UP_HIT DEFENSE_UP_HIT ALL_STATS_UP_HIT OVERHEAT SUPERPOWER ABSORB DREAM_EATER RECOIL "
    "DOUBLE_EDGE RAPID_SPIN RAGE THIEF").split()) | gen4.ON_USER | gen5.ON_USER


def apply_move_effects(state, attacker: FighterState, defender: FighterState, move: dict,
                       damage_dealt: int):
    """Everything a move does after its damage. Fainted mons are left alone."""
    effect = move.get("effect", "")
    handler = EFFECTS.get(effect)
    if handler is None:
        return
    chance = 0 if effect in gen4.OWN_CHANCE else move.get("secondary_chance", 0)
    on_user = effect in ON_USER or effect in SELF_EFFECTS
    if move.get("power") and not on_user:
        if not defender.alive or defender.substitute_hp:
            return
        if chance and GEN.has_abilities and defender.ability == "Shield Dust":
            return
    if chance:
        if GEN.generation >= 5 and gen5.uses_sheer_force(attacker, move):
            return  # it gave up the effect for more damage
        if GEN.has_abilities and attacker.ability == "Serene Grace":
            chance *= 2
        if random.random() * 100 >= chance:
            return
    handler(state, attacker, defender, damage_dealt)


# ---------------------------------------------------------------------------
#  Stats from the species, for mons that come without their real ones
# ---------------------------------------------------------------------------

_STAT_INDEX = {"hp": 0, "atk": 1, "def": 2, "spa": 3, "spd": 4, "spe": 5}


def base_stats(species: str) -> list[int]:
    from core.pokemon_data import SPECIES_DATA
    return SPECIES_DATA[species][1] if species in SPECIES_DATA else [80] * 6


def stats_from_species(species: str, level: int) -> dict[str, int]:
    base = base_stats(species)
    return {s: GEN.calc_stat(base[i], 15, 0, level) for s, i in _STAT_INDEX.items() if s != "hp"}
