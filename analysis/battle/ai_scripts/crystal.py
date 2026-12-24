"""Move choice of Crystal's trainers (engine/battle/ai/scoring.asm).

Every move starts at 20 points and each layer of the trainer adds or takes
some: the lowest score wins. `_SMART` holds the handler of each move effect.
"""

from __future__ import annotations

import random

from analysis.battle.ai_scripts._core import expected_damage, type_effectiveness
from analysis.battle.ai_scripts.trainer_crystal import BASE_SCORE, matchup_score
from analysis.battle.battle_state import Status, Weather
from core.game_registry import registry
from core.gen_mechanics import GEN

LAYERS = ("BASIC", "SETUP", "TYPES", "OFFENSIVE", "SMART", "OPPORTUNIST", "AGGRESSIVE", "CAUTIOUS",
          "STATUS", "RISKY")
DEFAULT_LAYERS = ("BASIC", "SETUP", "SMART", "AGGRESSIVE", "CAUTIOUS", "STATUS", "RISKY")
AVOID = 10


def chance(percent: int, extra: int = 0) -> bool:
    """The game's `Random / cp N percent + extra / jr c`."""
    return random.randrange(256) < percent * 255 // 100 + extra


def often() -> bool:
    """Four times out of five."""
    return not chance(20, -1)


def half() -> bool:
    return not chance(50, 1)


def choose(layers, moves, state, usable) -> list[int]:
    if not isinstance(layers, (list, tuple, set, frozenset)):
        layers = DEFAULT_LAYERS
    think = _Thinking(state, moves)
    think.scores = [20 if ok else 80 for ok in usable]
    for name in LAYERS:
        if name in layers:
            getattr(think, name.lower())()
    best = min(think.scores)
    return [i for i, s in enumerate(think.scores) if s == best]


class _Thinking:
    def __init__(self, state, moves):
        self.state, self.moves = state, moves
        self.user, self.target = state.boss, state.player
        self.lists = registry.battle_ai()
        self.scores = []
        self.slot, self.move = 0, None

    # -- Questions ----------------------------------------------------------

    def rate(self, move) -> float:
        return type_effectiveness(move["type"], self.target.types)

    @property
    def faster(self) -> bool:
        return self.state.speed_of(self.user) > self.state.speed_of(self.target)

    @property
    def last(self) -> dict | None:
        return self.target.last_move

    def has_effect(self, *effects) -> bool:
        return any(m["ai_effect"] in effects for m in self.moves)

    def last_is_useful(self) -> bool:
        return self.last["name"] in self.lists["UsefulMoves"] if self.last else False

    @property
    def last_mon(self) -> bool:
        return not self.state.others(self.user)

    @property
    def player_last_mon(self) -> bool:
        return not self.state.others(self.target)

    @property
    def target_hidden(self) -> bool:
        return self.target.semi_invulnerable

    @staticmethod
    def rolling(fighter) -> bool:
        return bool(fighter.locked_move) and fighter.locked_move["effect"] == "EFFECT_ROLLOUT"

    @staticmethod
    def cutting(fighter) -> int:
        """Fury Cutter hits in a row."""
        move = fighter.last_move
        return fighter.chain if move and move["effect"] == "EFFECT_FURY_CUTTER" else 0

    def stuck(self, fighter) -> bool:
        return fighter.infatuated or self.rolling(fighter) or fighter.foresight or fighter.nightmare

    # -- Layers -------------------------------------------------------------

    def _each(self):
        for self.slot, self.move in enumerate(self.moves):
            yield self.move

    def add(self, points: int):
        self.scores[self.slot] += points

    def basic(self):
        statused = self.target.status != Status.NONE or self.state.player_side.safeguard_turns
        for move in self._each():
            if self._redundant(move["ai_effect"]) or (
                    statused and move["ai_effect"] in self.lists["StatusOnlyEffects"]):
                self.add(AVOID)

    def _redundant(self, effect: str) -> bool:
        user, target, side = self.user, self.target, self.state.boss_side
        check = {
            "DREAM_EATER": lambda: target.status != Status.SLEEP,
            "LIGHT_SCREEN": lambda: side.light_screen_turns, "REFLECT": lambda: side.reflect_turns,
            "MIST": lambda: side.mist_turns, "SAFEGUARD": lambda: side.safeguard_turns,
            "FOCUS_ENERGY": lambda: user.focus_energy, "SUBSTITUTE": lambda: user.substitute_hp,
            "CONFUSE": lambda: target.confusion_turns or self.state.player_side.safeguard_turns,
            "SWAGGER": lambda: target.confusion_turns, "LEECH_SEED": lambda: target.seeded,
            "DISABLE": lambda: target.disable_turns, "ENCORE": lambda: target.encored_move,
            "SNORE": lambda: user.status != Status.SLEEP, "SLEEP_TALK": lambda: user.status != Status.SLEEP,
            # It looks at itself instead of at the player
            "MEAN_LOOK": lambda: user.trapped,
            "NIGHTMARE": lambda: target.status == Status.NONE or target.nightmare,
            "SPIKES": lambda: self.state.player_side.spikes, "FORESIGHT": lambda: target.foresight,
            "PERISH_SONG": lambda: target.perish_count >= 0,
            "ATTRACT": lambda: target.infatuated or (user.gender and user.gender == target.gender)
            or "N" in (user.gender, target.gender),
            "SANDSTORM": lambda: self.state.weather == Weather.SANDSTORM,
            "RAIN_DANCE": lambda: self.state.weather == Weather.RAIN,
            "SUNNY_DAY": lambda: self.state.weather == Weather.SUN, "TELEPORT": lambda: True,
        }.get(effect[7:])
        if effect in ("EFFECT_HEAL", "EFFECT_MORNING_SUN", "EFFECT_SYNTHESIS", "EFFECT_MOONLIGHT"):
            return user.hp == user.max_hp
        return bool(check and check())

    def setup(self):
        for move in self._each():
            if move["ai_effect"] in self.lists["StatUp"]:
                first = not self.user.turns_out
            elif move["ai_effect"] in self.lists["StatDown"]:
                first = not self.target.turns_out
            else:
                continue
            if first and half():
                self.add(-2)
            elif not first and not chance(12):
                self.add(2)

    def types(self):
        for move in self._each():
            rate = self.rate(move)
            if not rate:
                self.add(AVOID)
            elif rate > 1 and move["power"]:
                self.add(-1)
            elif rate < 1 and any(m["power"] and m["type"] != move["type"] for m in self.moves):
                self.add(1)

    def offensive(self):
        for move in self._each():
            if not move["power"]:
                self.add(2)

    def smart(self):
        for move in self._each():
            handler = _SMART.get(move["ai_effect"][7:])
            if handler:
                self.add(handler(self) or 0)

    def opportunist(self):
        if self.user.hp * 2 > self.user.max_hp or (self.user.hp * 4 > self.user.max_hp and not half()):
            return
        for move in self._each():
            if move["name"] in self.lists["StallMoves"]:
                self.add(1)

    def aggressive(self):
        damages = [expected_damage(self.state, self.user, self.target, m) if m["power"] else -1
                   for m in self.moves]
        if max(damages) < 0:
            return
        strongest = max(range(len(damages)), key=lambda i: (damages[i], i))
        for move in self._each():
            if self.slot != strongest and move["power"] > 1 and move["ai_effect"] not in self.lists["RecklessMoves"]:
                self.add(1)

    def cautious(self):
        if not self.user.turns_out:
            return
        for move in self._each():
            if move["name"] in self.lists["ResidualMoves"]:
                if not chance(90, 1):
                    return
                self.add(1)

    def status(self):
        for move in self._each():
            effect = move["ai_effect"]
            if effect in ("EFFECT_TOXIC", "EFFECT_POISON") and "Poison" in self.target.types:
                self.add(AVOID)
            elif (move["power"] or effect in ("EFFECT_TOXIC", "EFFECT_POISON", "EFFECT_SLEEP", "EFFECT_PARALYZE")) \
                    and not self.rate(move):
                self.add(AVOID)

    def risky(self):
        for move in self._each():
            if not move["power"]:
                continue
            if move["ai_effect"] in self.lists["RiskyEffects"] and (
                    self.user.hp == self.user.max_hp or chance(79, -1)):
                continue
            if expected_damage(self.state, self.user, self.target, move) > self.target.hp:
                self.add(-5)


# ---------------------------------------------------------------------------
#  "Smart" layer: points for the move of each effect
# ---------------------------------------------------------------------------

def _is_special(move_type: str) -> bool:
    return GEN.get_move_category(move_type) == "Special"


def _above(fighter, share: int) -> bool:
    """More than 1/share of its HP."""
    return fighter.hp * share > fighter.max_hp


def _full(fighter) -> bool:
    return fighter.hp == fighter.max_hp


def _sleep(t):
    return -2 if t.has_effect("EFFECT_DREAM_EATER", "EFFECT_NIGHTMARE") and half() else 0


def _leech_hit(t):
    rate = t.rate(t.move)
    if rate < 1:
        return 0 if chance(39, 1) else 1
    return -1 if rate > 1 and not _full(t.user) and often() else 0


def _lock_on(t):
    weak = [i for i, m in enumerate(t.moves) if 0 < m["accuracy"] <= 70]
    if t.target.lock_on:
        for i in weak:
            t.scores[i] -= 2
        return AVOID
    user, target = t.user, t.target
    if not _above(user, 4) or (not _above(user, 2) and not t.faster):
        return 1
    evasion, accuracy = target.stages["evasion"], user.stages["accuracy"]
    if evasion >= 3 or (evasion < 1 and accuracy < -2):
        return -2 if half() else 0
    if evasion >= 1 or accuracy < 0 or any(t.rate(t.moves[i]) >= 1 for i in weak):
        return 0
    return 1


def _selfdestruct(t):
    if t.last_mon and not t.player_last_mon or _above(t.user, 2):
        return 3
    return 0 if not _above(t.user, 4) or chance(8) else 3


def _dodge(good_start, share_of):
    """Evasion up and accuracy down share everything but whose HP they look at."""
    def handler(t):
        target, whose, points = t.target, getattr(t, share_of), 0
        toxic = target.status == Status.TOXIC
        if share_of == "user" and t.user.stages["evasion"] >= 6:
            return AVOID
        if good_start(t):
            if toxic or chance(70):
                return -2
        elif not _above(whose, 4):
            points = 2
        elif chance(4):
            return -2
        elif _above(whose, 2):
            if chance(20, -1):
                return -2
        elif half():
            points = 2
        if toxic:
            return points if chance(31, 1) else points - 2
        if target.seeded:
            return points - half()
        if target.stages["accuracy"] >= t.user.stages["evasion"] and (t.cutting(target) or t.rolling(target)):
            return points - 2
        return points + 1
    return handler


def _always_hit(t):
    return -2 if (t.user.stages["accuracy"] < -2 or t.target.stages["evasion"] >= 3) and often() else 0


def _mirror_move(t):
    if not t.last:
        return AVOID if t.faster else 0
    if not t.last_is_useful() or not half():
        return 0
    return -2 if t.faster and not chance(10) else -1


def _reset_stats(t):
    if any(n < -2 for n in t.user.stages.values()) or any(n > 2 for n in t.target.stages.values()):
        return 0 if chance(16) else -1
    return 1


def _losing(t):
    return 0 if matchup_score(t.state) < BASE_SCORE else 1


def _heal(t):
    if not _above(t.user, 4):
        return 0 if chance(10) else -2
    return 1 if _above(t.user, 2) else 0


def _if_player_healthy(t):
    return 0 if _above(t.target, 2) else 1


def _ohko(t):
    return AVOID if t.target.level > t.user.level else _if_player_healthy(t)


def _trap_target(t):
    target = t.target
    if not target.trap_turns and (target.status == Status.TOXIC or t.stuck(target) or not target.turns_out):
        return -2 if _above(t.user, 4) and half() else 0
    return int(half())


def _razor_wind(t):
    if 0 <= t.user.perish_count < 3:
        return 1
    if any(m["effect"] == "EFFECT_PROTECT" for m in t.target.used_moves.values()):
        return 6
    if not t.user.confusion_turns and _above(t.user, 2):
        return 0
    return 0 if chance(79, -1) else 1


def _confuse(t):
    if _above(t.target, 2):
        return 0
    return int(not chance(10)) + (not _above(t.target, 4))


def _sp_def_up_2(t):
    stage = t.user.stages["spd"]
    if not _above(t.user, 2) or stage >= 4:
        return 1
    return -2 if stage < 2 and any(map(_is_special, t.target.types)) and often() else 0


def _fly(t):
    return -3 if t.target_hidden and t.faster else 0


def _paralyze(t):
    if not _above(t.target, 4):
        return int(half())
    return -2 if not t.faster and _above(t.user, 4) and often() else 0


def _speed_down_hit(t):
    good = t.move["name"] == "Icy Wind" and _above(t.user, 4) and not t.target.turns_out and not t.faster
    return -2 if good and not chance(12) else 0


def _hyper_beam(t):
    if _above(t.user, 2):
        return 0 if chance(16) else 1 + half()
    return 0 if _above(t.user, 4) else -half()


def _rage(t):
    if t.user.rage:
        built = t.user.rage - 1
        return -half() - (built >= 2) - (built >= 3)
    if not _above(t.user, 2):
        return 1
    return -1 if chance(20, -1) else 0


def _mimic(t):
    if not t.last:
        return AVOID if t.faster else 1
    rate = t.rate(t.last)
    if not _above(t.user, 2) or rate < 1:
        return 1
    return -(rate > 1 and half()) - (t.last_is_useful() and half())


def _counter(special: bool):
    def handler(t):
        def fits(move):
            return bool(move) and move["power"] and _is_special(move["type"]) == special
        seen = sum(bool(fits(m)) for m in t.target.used_moves.values())
        if not seen:
            return 1
        return -1 if (seen >= 3 or fits(t.last)) and not chance(39, 1) else 0
    return handler


def _encore(t):
    if not t.faster:
        return 3
    if not t.last:
        return AVOID
    rate = type_effectiveness(t.last["type"], t.user.types)
    if t.last["power"] and 0 < rate < 1:
        return 0
    if (not t.last["power"] or rate >= 1) and t.last["name"] not in t.lists["EncoreMoves"]:
        return 3
    return 0 if chance(28, -1) else -2


def _pain_split(t):
    return 0 if t.target.hp >= t.user.hp * 2 else 1


def _sleeping_move(t):
    return 3 if t.user.status == Status.SLEEP and t.user.sleep_turns == 1 else -3


def _spite(t):
    if not t.last:
        return AVOID if t.faster else int(half())
    left = t.target.pp_left(t.last)
    if left < 6:
        return 0 if chance(39, 1) else -2
    return 1 if left >= 15 or chance(39, 1) else 0


def _unless_low(t):
    return 1 if _above(t.user, 4) else 0


def _heal_bell(t):
    own = t.user.status
    if all(m.status == Status.NONE for m in t.state.party_of(t.user) if m.alive):
        return AVOID
    points = -1 if own != Status.NONE else 0
    return points - 2 if own in (Status.FREEZE, Status.SLEEP) and half() else points


def _priority_hit(t):
    if t.faster:
        return 0
    if t.target_hidden:
        return AVOID
    return -3 if expected_damage(t.state, t.user, t.target, t.move) > t.target.hp else 0


def _disable(t):
    if t.faster and t.last_is_useful():
        return 0 if chance(39, 1) else -1
    return 0 if chance(8) else 1


def _mean_look(t):
    if not _above(t.user, 2):
        return 1
    if t.player_last_mon:
        return AVOID
    if t.user.status == Status.TOXIC or t.stuck(t.target):  # its own poison: a mistake of the game
        return -3 if often() else 0
    return 0 if matchup_score(t.state) >= BASE_SCORE + 1 else 1


def _curse(t):
    user, target = t.user, t.target
    if "Ghost" not in user.types:
        attack = user.stages["atk"]
        if not _above(user, 2) or attack >= 4:
            return 1
        if attack >= 2:
            return 0
        if target.types[0] == "Ghost":
            return 2
        return -2 if not any(map(_is_special, target.types)) and often() else 0
    if target.cursed:
        return AVOID
    if t.last_mon and not t.player_last_mon:
        return 4
    if t.last_mon or not t.player_last_mon:
        if not _above(user, 4):
            return 4
        if not _above(user, 2):
            return 2
        if not _full(user) or target.turns_out:
            return 0
    return -2 if half() else 0


def _protect(t):
    target, points = t.target, 0
    if t.user.protect_uses:
        points = 1
    elif not target.lock_on and (
            t.cutting(target) >= 3 or target.charging_move or target.status == Status.TOXIC or target.seeded
            or target.cursed or (t.rolling(target) and target.chain >= 3)):
        return -1 if often() else 0
    return points if chance(8) else points + 2


def _foresight(t):
    if t.user.stages["accuracy"] < -2 or t.target.stages["evasion"] >= 3 or "Ghost" in t.target.types:
        return 0 if chance(39, 1) else -2
    return 0 if chance(8) else 1


def _perish_song(t):
    if t.last_mon:
        return 5
    if t.target.trapped:
        return -half()
    return 0 if matchup_score(t.state) < BASE_SCORE else int(half())


def _sandstorm(t):
    if {"Rock", "Ground", "Steel"} & set(t.target.types):
        return 2
    return -half() if _above(t.target, 2) else 1


def _endure(t):
    if t.user.protect_uses or _full(t.user):
        return 2
    if _above(t.user, 4):
        return 1
    if t.has_effect("EFFECT_REVERSAL"):
        return -3 if often() else 0
    return -2 if t.user.lock_on and half() else 0


def _fury_cutter(t):
    hits = t.cutting(t.user)
    return -(hits >= 1) - 2 * (hits >= 2) - 3 * (hits >= 3) + _rollout(t)


def _rollout(t):
    user = t.user
    if user.infatuated or user.confusion_turns or user.status == Status.PARALYSIS or not _above(user, 4) \
            or user.stages["accuracy"] < 0 or t.target.stages["evasion"] > 0:
        return int(often())
    return -2 if chance(79, -1) else 0


def _attract(t):
    if t.target.turns_out:
        return int(often())
    return -1 if chance(79, -1) else 0


def _safeguard(t):
    return 0 if _above(t.target, 2) else int(often())


def _hits_hidden(name):
    """Double damage to a mon that is digging or flying."""
    def handler(t):
        if not t.last or t.last["name"] != name:
            return 0
        if t.target_hidden:
            return -2 if t.faster else 0
        return -half() if not t.faster else 0
    return handler


def _pursuit(t):
    if not _above(t.target, 4):
        return -2 if half() else 0
    return int(often())


def _rapid_spin(t):
    bound = t.user.trap_turns or t.user.seeded or t.state.boss_side.spikes
    return -2 if bound and often() else 0


def _hidden_power(t):
    rate, power = t.rate(t.move), t.move["power"] if t.move["power"] > 1 else 60
    if rate < 1 or power < 50:
        return 1
    return -1 if rate > 1 or power >= 70 else 0


def _weather(bad, good, moves):
    def handler(t):
        for own in t.target.types:
            if own == bad:
                return 3
            if own == good:
                fresh = not t.target.turns_out or not t.user.turns_out
                return -2 if _above(t.target, 2) and fresh else 0
        if not any(m["name"] in t.lists[moves] for m in t.moves) or not _above(t.target, 2):
            return 3
        return -half()
    return handler


def _belly_drum(t):
    if t.user.stages["atk"] >= 3:
        return 5
    if _full(t.user):
        return 0
    return 1 if _above(t.user, 2) else 6


def _psych_up(t):
    if sum(t.user.stages.values()) >= sum(t.target.stages.values()):
        return 2
    if t.target.stages["accuracy"] < -1 or t.user.stages["evasion"] >= 1:
        return 0
    return -1 if often() else 0


def _solar_beam(t):
    if t.state.weather == Weather.SUN:
        return -2 if often() else 0
    return 2 if t.state.weather == Weather.RAIN and not chance(10) else 0


_SMART = {
    "SLEEP": _sleep, "LEECH_HIT": _leech_hit, "SELFDESTRUCT": _selfdestruct,
    "DREAM_EATER": lambda t: 0 if chance(10) else -3, "MIRROR_MOVE": _mirror_move,
    "EVASION_UP": _dodge(lambda t: _full(t.user), "user"),
    "ACCURACY_DOWN": _dodge(lambda t: _full(t.target) and _above(t.user, 2), "target"),
    "ALWAYS_HIT": _always_hit, "RESET_STATS": _reset_stats,
    "BIDE": lambda t: 0 if _full(t.user) or chance(10) else 1,
    "FORCE_SWITCH": _losing, "BATON_PASS": _losing,
    "HEAL": _heal, "MORNING_SUN": _heal, "SYNTHESIS": _heal, "MOONLIGHT": _heal,
    "TOXIC": _if_player_healthy, "LEECH_SEED": _if_player_healthy,
    "LIGHT_SCREEN": lambda t: 0 if _full(t.user) or chance(8) else 1,
    "REFLECT": lambda t: 0 if _full(t.user) or chance(8) else 1,
    "OHKO": _ohko, "RAZOR_WIND": _razor_wind, "SUPER_FANG": lambda t: 0 if _above(t.target, 4) else 1,
    "TRAP_TARGET": _trap_target, "CONFUSE": _confuse, "SP_DEF_UP_2": _sp_def_up_2, "FLY": _fly,
    "PARALYZE": _paralyze, "SPEED_DOWN_HIT": _speed_down_hit,
    "SUBSTITUTE": lambda t: 0 if _above(t.user, 2) else AVOID, "HYPER_BEAM": _hyper_beam,
    "RAGE": _rage, "MIMIC": _mimic, "DISABLE": _disable, "COUNTER": _counter(False),
    "MIRROR_COAT": _counter(True), "ENCORE": _encore, "PAIN_SPLIT": _pain_split,
    "SNORE": _sleeping_move, "SLEEP_TALK": _sleeping_move, "CONVERSION2": lambda t: 0 if chance(10) else 1,
    "LOCK_ON": _lock_on, "DESTINY_BOND": _unless_low, "REVERSAL": _unless_low, "SKULL_BASH": _unless_low,
    "SPITE": _spite, "HEAL_BELL": _heal_bell, "PRIORITY_HIT": _priority_hit, "THIEF": lambda t: 30,
    "MEAN_LOOK": _mean_look, "NIGHTMARE": lambda t: -half(),
    "FLAME_WHEEL": lambda t: -5 if t.user.status == Status.FREEZE else 0, "CURSE": _curse,
    "PROTECT": _protect, "FORESIGHT": _foresight, "PERISH_SONG": _perish_song, "SANDSTORM": _sandstorm,
    "ENDURE": _endure, "ROLLOUT": _rollout, "FURY_CUTTER": _fury_cutter, "SWAGGER": _attract,
    "ATTRACT": _attract, "SAFEGUARD": _safeguard, "MAGNITUDE": _hits_hidden("Dig"),
    "EARTHQUAKE": _hits_hidden("Dig"), "TWISTER": _hits_hidden("Fly"), "GUST": _hits_hidden("Fly"),
    "PURSUIT": _pursuit, "RAPID_SPIN": _rapid_spin, "HIDDEN_POWER": _hidden_power,
    "RAIN_DANCE": _weather("Water", "Fire", "RainDanceMoves"),
    "SUNNY_DAY": _weather("Fire", "Water", "SunnyDayMoves"), "BELLY_DRUM": _belly_drum,
    "PSYCH_UP": _psych_up, "FUTURE_SIGHT": lambda t: -2 if t.target_hidden and t.faster else 0,
    "STOMP": lambda t: -1 if t.target.minimized and often() else 0, "SOLARBEAM": _solar_beam,
    "THUNDER": lambda t: 1 if t.state.weather == Weather.SUN and not chance(10) else 0,
}
