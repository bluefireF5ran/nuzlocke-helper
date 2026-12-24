"""Switches and items of Crystal's trainers (engine/battle/ai/switch.asm and items.asm)."""

from __future__ import annotations

import random

from analysis.battle.ai_scripts._core import type_effectiveness
from analysis.battle.ai_scripts.trainer_gen3 import FIRST_TURN, HEALS
from analysis.battle.battle_state.types import Status, item_id

BASE_SCORE = 10
CHECK_ORDER = ("fullrestore", "maxpotion", "hyperpotion", "superpotion", "potion", "xaccuracy", "fullheal",
               "guardspec", "direhit", "xattack", "xdefend", "xspeed", "xspecial")
SWITCH_ODDS = {1: 0.20, 2: 0.50, 3: 0.80}


def matchup_score(state) -> int:
    """How the enemy sees the fight: above 10 it is winning, below 10 losing."""
    user, target = state.boss, state.player
    score = BASE_SCORE
    if not target.used_moves:
        score -= sum(type_effectiveness(t, user.types) > 1 for t in dict.fromkeys(target.types))
    else:
        rates = [type_effectiveness(m["type"], user.types) for m in target.used_moves.values() if m["power"]]
        if any(r > 1 for r in rates):
            score -= 1
        elif 1 not in rates:
            score += 1 if any(rates) else 2
    rates = [r for r in (type_effectiveness(m["type"], target.types)
                         for m in state.moves_of(user) if m["power"]) if r]
    if not rates:
        return score - 2
    if any(r > 1 for r in rates):
        return score + 1
    return score if 1 in rates else score - 1


def _best_hitter(state, mons):
    """First mon with a super effective move (2), or else with a neutral one (1)."""
    neutral = None
    for mon in mons:
        for move in state.moves_of(mon):
            if move["power"]:
                rate = type_effectiveness(move["type"], state.player.types)
                if rate > 1:
                    return mon, 2
                if rate == 1 and neutral is None:
                    neutral = mon
    return neutral, int(neutral is not None)


def _resisting(state, others):
    """Mons with a quarter of their HP that are not weak to the player."""
    last = state.player.last_move
    attacks = [last["type"]] if last and last["power"] else state.player.types
    return [m for m in others if m.hp >= m.max_hp // 4
            and all(type_effectiveness(t, m.types) <= 1 for t in attacks)]


def _able_to_switch(state, others):
    """(mon, tier): the higher the tier, the likelier the switch."""
    user, last = state.boss, state.player.last_move
    if user.perish_count == 1:
        mon, strength = _best_hitter(state, _resisting(state, others))
        return (mon if strength == 2 else others[0]), 3
    score = matchup_score(state)
    if score >= 11:
        return None, 0
    if last and last["power"]:
        immune = [m for m in others if not type_effectiveness(last["type"], m.types)]
        if immune:
            mon, strength = _best_hitter(state, immune)
            if strength == 2:
                return mon, 2 if score < BASE_SCORE else 1
            return (mon, 1) if mon and score < BASE_SCORE else (None, 0)
    if score < BASE_SCORE:
        mon, strength = _best_hitter(state, _resisting(state, others))
        if strength == 2:
            return mon, 1
    return None, 0


def wants_to_switch(state):
    user = state.boss
    others = state.others(user)
    if not others or user.trapped or user.trap_turns:
        return None
    mon, tier = _able_to_switch(state, others)
    return mon if mon and random.random() < SWITCH_ODDS[tier] else None


def next_mon(state, others):
    """First mon with a super effective move that the player's types do not
    threaten; then the first one they do not threaten; then any."""
    target, safe = state.player, []
    for mon in others:
        hits = any(type_effectiveness(m["type"], target.types) > 1 for m in state.moves_of(mon))
        threatened = any(type_effectiveness(t, mon.types) > 1 for t in target.types)
        if hits and not threatened:
            return mon
        # A threatened mon that hits hard counts as neither good nor bad
        if hits or not threatened:
            safe.append(mon)
    return safe[0] if safe else random.choice(others)


def pick_item(state, items):
    user = state.boss
    if user.level < max(m.level for m in state.party_of(user)):
        return None
    ids = [item_id(i) for i in items]
    for item in CHECK_ORDER:
        if item in ids and _should_use(user, item):
            return ids.index(item)
    return None


def _should_use(user, item: str) -> bool:
    if item == "fullheal":
        return _needs_cure(user)
    if item in HEALS or item == "fullrestore":
        if user.hp <= user.max_hp // 4:
            return True
        return user.hp <= user.max_hp // 2 and random.random() < 0.2 \
            or item == "fullrestore" and _needs_cure(user)
    return item in FIRST_TURN and user.first_turn and random.random() < 0.5


def _needs_cure(user) -> bool:
    if user.status == Status.TOXIC and user.toxic_counter >= 4 and random.random() < 0.5:
        return True
    return user.status in (Status.FREEZE, Status.SLEEP)
