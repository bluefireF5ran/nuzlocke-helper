"""Switches and items of Platinum and HeartGold/SoulSilver trainers (trainer_ai.c, battle_lib.c)."""

from __future__ import annotations

import random

from analysis.battle.ai_scripts._core import formula_damage, hits_hard, is_super_effective, type_effectiveness
from analysis.battle.ai_scripts.trainer_gen3 import ABSORBED_BY, FIRST_TURN, HEALS, _one_in, _that_takes
from analysis.battle.battle_state.types import Status, item_id

CURES = {"antidote": (Status.POISON, Status.TOXIC), "burnheal": (Status.BURN,), "iceheal": (Status.FREEZE,),
         "awakening": (Status.SLEEP,), "paralyzeheal": (Status.PARALYSIS,), "parlyzheal": (Status.PARALYSIS,)}


def _cannot_leave(state, user) -> bool:
    """Arena Trap holds even the mons that fly: a mistake of the game."""
    if user.trapped or user.trap_turns or user.rooted:
        return True
    abilities = {foe.ability for foe in state.foes(user) if foe.alive}
    around = {f.ability for f in state.on_field() if f is not user and f.alive}
    return bool(abilities & {"Shadow Tag", "Arena Trap"}) or "Magnet Pull" in around and "Steel" in user.types


def wants_to_switch(state):
    user, target = state.ai_user, state.ai_target
    others = state.others(user)
    if not others or _cannot_leave(state, user):
        return None
    foes = [f for f in state.foes(user) if f.alive] or [target]
    if user.perish_count == 1:
        return next_mon(state, others)
    strong = any(hits_hard(state, user, foe) for foe in foes)

    if target.ability == "Wonder Guard" and not strong and not state.doubles:
        for mon in others:
            for move in state.moves_of(mon):
                if is_super_effective(move, target) and not _one_in(3):
                    return mon

    attacks = [m for m in state.moves_of(user) if m["power"]]
    if len(attacks) > 1 and not any(type_effectiveness(m["type"], foe.types) for m in attacks for foe in foes):
        mon = _that_can_hurt(state, others, foes)
        if mon:
            return mon

    landed = user.last_landed
    if landed and landed["power"] and not (strong and not _one_in(3)):
        absorber = ABSORBED_BY.get(landed["type"])
        if absorber and user.ability != absorber:
            for mon in others:
                if mon.ability == absorber and _one_in(2):
                    return mon

    if user.status == Status.SLEEP and user.ability == "Natural Cure" and user.hp >= user.max_hp // 2:
        # With no hit at all, the game flips the coin twice
        if not (landed and landed["power"]) and (_one_in(2) or not landed and _one_in(2)):
            return next_mon(state, others)
        mon = _immune_or_resistant(state, others, landed, 1, 1)
        if mon or _one_in(2):
            return mon or next_mon(state, others)

    for foe in foes:
        for move in state.moves_of(user):
            if is_super_effective(move, foe) and not _one_in(10):
                return None
    if sum(n for n in user.stages.values() if n > 0) > 3:
        return None
    return _immune_or_resistant(state, others, landed, 2, 3)


def _immune_or_resistant(state, others, landed, odds_immune, odds_resistant):
    if not landed or not landed["power"]:
        return None
    return _that_takes(state, others, landed, 0, odds_immune) or _that_takes(state, others, landed, 0.5,
                                                                              odds_resistant)


def _that_can_hurt(state, others, foes):
    """For a mon whose moves do nothing: one with a super effective move, or else with a normal one."""
    for wanted, passes in ((lambda m, f: is_super_effective(m, f), lambda: not _one_in(3)),
                           (lambda m, f: type_effectiveness(m["type"], f.types) == 1, lambda: _one_in(2))):
        for mon in others:
            for move in state.moves_of(mon):
                if move["power"] and any(wanted(move, foe) for foe in foes) and passes():
                    return mon
    return None


def next_mon(state, others):
    """The mon whose types hit the opponent hardest, if it has a super effective move.

    The two halves of the score share one byte, so a mon that scores the
    highest in both ends up near the bottom: another mistake of the game.
    """
    foes = [f for f in state.foes(state.ai_user) if f.alive] or [state.ai_target]
    target, left = random.choice(foes), list(others)
    while left:
        scores = [sum(int(40 * type_effectiveness(own, target.types)) for own in (m.types[0], m.types[-1])) % 256
                  for m in left]
        if not max(scores):
            break
        mon = left[scores.index(max(scores))]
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
                damage = formula_damage(state, state.ai_user, target, move, rate) % 256 if rate else 0
                if damage > best_damage:
                    best, best_damage = mon, damage
    return best


def pick_item(state, items):
    """The last of the items that suit the moment. The game throws the others away with it."""
    user = state.ai_user
    if user.embargo_turns:
        return None
    alive = 1 + len(state.others(user))
    missing, low = user.max_hp - user.hp, user.hp < user.max_hp // 4
    fit = []
    for i, name in enumerate(items):
        if not name or (i and alive > len(items) - i + 1):
            continue
        item = item_id(name)
        if item == "fullrestore":
            use = low
        elif item in HEALS:
            use = low or missing > HEALS[item]
        elif item == "fullheal":
            use = user.status == Status.SLEEP
        elif item in CURES:
            use = user.status in CURES[item]
        else:
            use = item in FIRST_TURN and item != "direhit" and user.first_turn
            if item == "guardspec":
                use = use and not state.side_of(user).mist_turns
        if use:
            fit.append(i)
    for i in fit[:-1]:
        items[i] = None
    return fit[-1] if fit else None
