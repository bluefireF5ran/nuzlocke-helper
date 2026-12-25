"""Moves worked out during the battle, without the calculator.

The calculator only knows the damage of each mon's own moves against the other
side. Metronome, Assist, Mimic, Transform or a hit on an ally need others.
"""

from __future__ import annotations

import random
from functools import lru_cache

from analysis.battle.battle_state.types import FighterState, Weather, held
from core.game_registry import registry
from core.gen_mechanics import GEN
from core.mechanics import get_effectiveness

FIXED = {"EFFECT_SONICBOOM": 20, "EFFECT_DRAGON_RAGE": 40}
# Average power of the moves whose table entry says 1
USUAL_POWER = {"EFFECT_RETURN": 102, "EFFECT_FRUSTRATION": 1, "EFFECT_LOW_KICK": 60, "EFFECT_HIDDEN_POWER": 40,
               "EFFECT_FLAIL": 80, "EFFECT_ERUPTION": 150, "EFFECT_MAGNITUDE": 71, "EFFECT_PRESENT": 52,
               "EFFECT_POWER_BASED_ON_LOW_SPEED": 26, "EFFECT_NATURAL_GIFT": 60, "EFFECT_FLING": 50,
               "EFFECT_INCREASE_POWER_WITH_MORE_HP": 121, "EFFECT_INCREASE_POWER_WITH_MORE_STAT_UP": 60,
               "EFFECT_HIGHER_POWER_WHEN_LOW_PP": 80, "EFFECT_HEAVY_SLAM": 60, "EFFECT_ELECTRO_BALL": 60}
RESIST_BERRIES = {
    "occaberry": "Fire", "passhoberry": "Water", "wacanberry": "Electric", "rindoberry": "Grass", "yacheberry": "Ice",
    "chopleberry": "Fighting", "kebiaberry": "Poison", "shucaberry": "Ground", "cobaberry": "Flying",
    "payapaberry": "Psychic", "tangaberry": "Bug", "chartiberry": "Rock", "kasibberry": "Ghost",
    "habanberry": "Dragon", "colburberry": "Dark", "babiriberry": "Steel"}
WEATHER_BALL = {Weather.RAIN: "Water", Weather.SUN: "Fire", Weather.SANDSTORM: "Rock", Weather.HAIL: "Ice"}

_UNCOPYABLE = frozenset({"Metronome", "Struggle", "Sketch", "Mimic"})
_NOT_CALLED = _UNCOPYABLE | {"Counter", "Mirror Coat", "Protect", "Detect", "Endure", "Destiny Bond",
                             "Sleep Talk", "Thief"}
_NOT_CALLED_GEN3 = _NOT_CALLED | {"Follow Me", "Snatch", "Helping Hand", "Covet", "Trick", "Focus Punch"}
# In Gen 4 nothing calls these either
_NOT_CALLED_GEN4 = frozenset({"Me First", "Copycat", "Switcheroo", "Feint", "Chatter"})
_CALLERS = frozenset({"Sleep Talk", "Assist", "Mirror Move", "Metronome"})
TWO_TURNS = frozenset({"EFFECT_SKULL_BASH", "EFFECT_RAZOR_WIND", "EFFECT_SKY_ATTACK", "EFFECT_SOLAR_BEAM",
                       "EFFECT_SEMI_INVULNERABLE", "EFFECT_BIDE"})


def base_move(name: str) -> dict:
    """A move with everything but its damage."""
    data = registry.battle_moves().get(name, {})
    move_type, effect = data.get("type", "Normal"), data.get("effect", "EFFECT_HIT")
    return {
        "name": name, "effect": effect, "ai_effect": data.get("ai_effect", effect),
        "power": data.get("power", 0), "type": move_type,
        "category": GEN.get_move_category(move_type, registry.moves().get(name)),
        "damage_min": 0, "damage_max": 0, "hits": 1,
        "priority": data.get("priority", 0), "pp": data.get("pp", 10), "accuracy": data.get("accuracy", 100),
        "secondary_chance": data.get("secondary_chance", 0), "contact": data.get("contact", False),
        "target": data.get("target", "SELECTED"), "flags": data.get("flags", ()), "immune": False,
    }


@lru_cache(maxsize=4096)
def _rate(generation, move_type, *types):
    return get_effectiveness(move_type, list(types))


def with_damage(state, move: dict, user: FighterState, target: FighterState) -> dict:
    """The move with its damage from *user* to *target*, by the game's formula."""
    rate = 1 if move["type"] in ("", "Mystery") else _rate(GEN.generation, move["type"], *target.types)
    move = {**move, "immune": rate == 0}
    power, effect = move["power"], move["effect"]
    if not power or not rate:
        return move
    if effect == "EFFECT_LEVEL_DAMAGE" or effect in FIXED:
        low = high = FIXED.get(effect, user.level)
    else:
        power = USUAL_POWER.get(effect, power) if power <= 1 or effect in USUAL_POWER else power
        physical = move["category"] == "Physical"
        attack = state.stat(user, "atk" if physical else "spa")
        defense = state.stat(target, "def" if physical or effect == "EFFECT_PSYSHOCK" else "spd")
        if effect == "EFFECT_FOUL_PLAY":
            attack = state.stat(target, "atk")
        if GEN.has_abilities:
            if physical and user.ability in ("Huge Power", "Pure Power"):
                attack *= 2
            if physical and user.ability == "Hustle":
                attack = attack * 3 // 2
            if move["type"] in ("Fire", "Ice") and target.ability == "Thick Fat":
                power /= 2
            if target.ability == "Wonder Guard" and rate <= 1:
                return {**move, "immune": True}
        if physical and held(user) == "choiceband":
            attack = attack * 3 // 2
        if GEN.generation >= 4:
            power = int(power * _gen4_factor(user, target, move, power, physical, rate))
        if GEN.generation >= 5:
            from analysis.battle.battle_state import gen5
            power = int(power * gen5.own_factor(user, move))
        if effect == "EFFECT_EXPLOSION" and GEN.generation <= 4:
            defense = max(1, defense // 2)
        low, high = GEN.calc_damage(user.level, power, attack, defense, stab=move["type"] in user.types,
                                    effectiveness=rate)
    return {**move, "damage_min": low, "damage_max": high}


def _gen4_factor(user, target, move, power, physical, rate) -> float:
    """Items and abilities of Gen 4 that change the power of a move."""
    item, factor = held(user), 1.0
    if item == "lifeorb":
        factor = 1.3
    elif item == "choicespecs" and not physical:
        factor = 1.5
    elif item == "expertbelt" and rate > 1:
        factor = 1.2
    if user.ability == "Technician" and power <= 60:
        factor *= 1.5
    elif user.ability == "Adaptability" and move["type"] in user.types:
        factor *= 4 / 3
    elif user.ability == "Tinted Lens" and rate < 1:
        factor *= 2
    if target.ability in ("Filter", "Solid Rock") and rate > 1:
        factor *= 0.75
    elif move["type"] == "Fire" and target.ability in ("Heatproof", "Dry Skin"):
        factor *= 0.5 if target.ability == "Heatproof" else 1.25
    return factor


def make_move(state, name: str, user: FighterState, target: FighterState) -> dict:
    return with_damage(state, base_move(name), user, target)


def known_moves(state, fighter: FighterState) -> list[str]:
    return fighter.moveset or [m["name"] for m in state.find_moves(fighter, state.foes(fighter)[0])]


# ---------------------------------------------------------------------------
#  Moves that turn into another one
# ---------------------------------------------------------------------------

def _metronome(state, user, target):
    banned = _NOT_CALLED_GEN3 if GEN.has_abilities else _NOT_CALLED | set(known_moves(state, user))
    if GEN.generation >= 4:
        banned = banned | _NOT_CALLED_GEN4
    return random.choice([m for m in registry.battle_moves() if m not in banned])


def _mirror_move(state, user, target):
    if GEN.has_abilities:
        landed = user.last_landed
        return landed["name"] if landed else None
    last = target.last_move
    return last["name"] if last and last["name"] not in known_moves(state, user) else None


def _assist(state, user, target):
    banned = _NOT_CALLED_GEN3 | _CALLERS | _NOT_CALLED_GEN4
    # Fainted mons lend their moves too
    options = [name for mon in state.party_of(user) if mon is not user
               for name in known_moves(state, mon) if name not in banned]
    return random.choice(options) if options else None


def _sleep_talk(state, user, target):
    if user.status.name != "SLEEP":
        return None
    options = []
    for name in known_moves(state, user):
        effect = registry.battle_moves().get(name, {}).get("effect")
        if effect in TWO_TURNS or name == "Sleep Talk" or name == user.disabled_move:
            continue
        if GEN.has_abilities and name in _CALLERS | {"Focus Punch", "Uproar"}:
            continue
        options.append(name)
    return random.choice(options) if options else None


def _nature_power(state, user, target):
    # Every boss is fought indoors or on plain ground
    return "Swift" if GEN.generation <= 3 else "Tri Attack"


def _copycat(state, user, target):
    name = state.last_used
    return name if name and name not in _NOT_CALLED_GEN3 | _NOT_CALLED_GEN4 | _CALLERS else None


def _me_first(state, user, target):
    """The attack the target is about to use, if it has not moved yet."""
    coming = state.pending.get(id(target))
    if not coming or not coming.get("power") or coming["name"] in _NOT_CALLED_GEN3 | _NOT_CALLED_GEN4:
        return None
    return coming["name"]


CALLS = {"EFFECT_USE_LAST_USED_MOVE": _copycat, "EFFECT_USE_MOVE_FIRST": _me_first,
         "EFFECT_METRONOME": _metronome, "EFFECT_MIRROR_MOVE": _mirror_move, "EFFECT_ASSIST": _assist,
         "EFFECT_SLEEP_TALK": _sleep_talk, "EFFECT_NATURE_POWER": _nature_power}


def called_move(state, move: dict, user: FighterState, target: FighterState) -> dict | None:
    """What *move* becomes when used: itself, the move it calls or None if it fails."""
    for _ in range(4):  # Metronome can give Assist, which cannot give Metronome
        effect = move["effect"]
        if effect in CALLS:
            name = CALLS[effect](state, user, target)
            if not name:
                return None
            move = make_move(state, name, user, target)
            if effect == "EFFECT_USE_MOVE_FIRST":
                return {**move, "damage_min": move["damage_min"] * 3 // 2, "damage_max": move["damage_max"] * 3 // 2}
        elif effect == "EFFECT_WEATHER_BALL" and state.active_weather in WEATHER_BALL:
            kind = WEATHER_BALL[state.active_weather]
            turned = {**move, "type": kind, "power": 100,
                      "category": GEN.get_move_category(kind, registry.moves().get(move["name"]))}
            return with_damage(state, turned, user, target)
        else:
            return move
    return None


def can_be_copied(move: dict | None) -> bool:
    return bool(move) and move["name"] not in _UNCOPYABLE
