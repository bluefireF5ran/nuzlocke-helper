"""Switches and items of Gen 3 trainers (battle_ai_switch_items.c)."""

from __future__ import annotations

import random

from analysis.battle.ai_scripts._core import (
    cannot_leave, formula_damage, hits_hard, is_super_effective, type_effectiveness,
)
from analysis.battle.battle_state.types import Status, item_id

ABSORBED_BY = {"Fire": "Flash Fire", "Water": "Water Absorb", "Electric": "Volt Absorb"}
# item id -> HP it gives back
HEALS = {"potion": 20, "superpotion": 50, "hyperpotion": 200, "maxpotion": 255, "freshwater": 50,
         "sodapop": 60, "lemonade": 80, "moomoomilk": 100}
FIRST_TURN = {"xattack": "atk", "xdefend": "def", "xdefense": "def", "xspeed": "spe", "xspecial": "spa",
              "xaccuracy": "accuracy", "direhit": "", "guardspec": ""}


def _one_in(n: int) -> bool:
    return random.randrange(n) == 0


def wants_to_switch(state):
    user, target = state.boss, state.player
    others = state.others(user)
    if not others or cannot_leave(state, user):
        return None
    strong = hits_hard(state, user, target)

    if user.perish_count == 1:
        return next_mon(state, others)

    if target.ability == "Wonder Guard" and not strong:
        for mon in others:
            for move in state.moves_of(mon):
                if is_super_effective(move, target) and not _one_in(3):
                    return mon

    landed = user.last_landed if user.last_landed and user.last_landed["power"] else None
    if landed and not (strong and not _one_in(3)):
        absorber = ABSORBED_BY.get(landed["type"])
        if absorber and user.ability != absorber:
            for mon in others:
                if mon.ability == absorber and _one_in(2):
                    return mon

    if user.status == Status.SLEEP and user.ability == "Natural Cure" and user.hp >= user.max_hp // 2:
        if not landed and _one_in(2):
            return next_mon(state, others)
        mon = _that_takes(state, others, landed, 0, 1) or _that_takes(state, others, landed, 0.5, 1)
        if mon:
            return mon
        if _one_in(2):
            return next_mon(state, others)

    for move in state.moves_of(user):
        if is_super_effective(move, target) and not _one_in(10):
            return None
    if sum(n for n in user.stages.values() if n > 0) > 3:
        return None
    return _that_takes(state, others, landed, 0, 2) or _that_takes(state, others, landed, 0.5, 3)


def _that_takes(state, others, landed, most: float, odds: int):
    """A mon immune (or resistant) to the last move that landed, able to hit back hard."""
    if not landed:
        return None
    for mon in others:
        rate = type_effectiveness(landed["type"], mon.types)
        if landed["type"] == "Ground" and mon.ability == "Levitate":
            rate = 0
        if (rate == 0) if most == 0 else (0 < rate < 1):
            for move in state.moves_of(mon):
                if is_super_effective(move, state.player) and _one_in(odds):
                    return mon
    return None


def next_mon(state, others):
    """The most suitable mon as the game sees it.

    It looks for the mon that takes the *most* damage from the opponent's
    types, a mistake of the game, as long as it knows a super effective move.
    """
    target, left = state.player, list(others)
    while left:
        taken = []
        for mon in left:
            value = 10
            for attack in (target.types[0], target.types[-1]):
                for own in dict.fromkeys(mon.types):
                    value = int(value * type_effectiveness(attack, [own]))
            taken.append(value)
        if not max(taken):
            break
        mon = left[taken.index(max(taken))]
        if hits_hard(state, mon, target):
            return mon
        left.remove(mon)

    # Otherwise the strongest move, worked out with the stats of the mon that
    # leaves and kept in one byte
    best, best_damage = others[0], 0
    for mon in others:
        for move in state.moves_of(mon):
            if move["power"] > 1:
                rate = type_effectiveness(move["type"], target.types)
                damage = formula_damage(state, state.boss, target, move, rate) % 256 if rate else 0
                if damage > best_damage:
                    best, best_damage = mon, damage
    return best


def pick_item(state, items):
    user = state.boss
    alive = 1 + len(state.others(user))
    missing, low = user.max_hp - user.hp, user.hp < user.max_hp // 4
    for i, name in enumerate(items):
        if not name or (i and alive > len(items) - i + 1):
            continue
        item = item_id(name)
        if item == "fullrestore":
            use = low
        elif item in HEALS:
            use = low or missing > HEALS[item]
        elif item == "fullheal":
            use = user.status != Status.NONE or user.confusion_turns > 0
        else:
            use = item in FIRST_TURN and user.first_turn
            if item == "guardspec":
                use = use and not state.boss_side.mist_turns
        if use:
            return i
    return None
