"""What the player does in a double battle.

Every move is rated against every target: how much of its HP it takes, how
dangerous that target is, and what it does to the ally.
"""

from __future__ import annotations

from analysis.battle.ai_scripts._core import cannot_leave
from analysis.battle.battle_state import Status
from analysis.battle.player_ai._core import BORROWING, _current_damage, _status_blocked

STATUS_VALUE = {"EFFECT_SLEEP": 0.8, "EFFECT_PARALYZE": 0.45, "EFFECT_WILL_O_WISP": 0.4, "EFFECT_TOXIC": 0.35,
                "EFFECT_POISON": 0.2, "EFFECT_YAWN": 0.5}


def _expected(state, user, target, move) -> tuple[float, float, float]:
    """(lowest, average, highest) damage of a move, misses not counted."""
    if move["power"] <= 0 or move["immune"]:
        return 0, 0, 0
    low, high = _current_damage(state, move, user, target)
    return low, (low + high) / 2, high


def _danger(state, foe, team) -> float:
    """Share of our mons' HP that the foe can take in one move."""
    worst = 0.0
    for mon in team:
        for move in state.moves_against(foe, mon):
            worst = max(worst, min(1.0, _expected(state, foe, mon, move)[2] / max(1, mon.hp)))
    return worst


def choose_action(state, user, planned: dict):
    """(value, move, target). *planned* is the damage the ally will already do to each foe."""
    ally, options = state.ally(user), []
    team = [m for m in (user, ally) if m and m.alive]
    foes = [f for f in state.foes(user) if f.alive]
    weight = {f: 1 + _danger(state, f, team) for f in foes}
    left = {f: max(1, f.hp - planned.get(f, 0)) for f in foes}

    def attack(target, name):
        move = next(m for m in state.moves_against(user, target) if m["name"] == name)
        low, usual, high = _expected(state, user, target, move)
        chance = state.hit_chance(user, target, move)
        if target is ally:
            return -chance * (min(1, usual / target.hp) * 1.5 + 3 * (high >= target.hp)), {}
        value = min(1, usual / left[target]) * weight[target]
        if low >= left[target]:
            first = move["priority"] > 0 or state.speed_rank(user) > state.speed_rank(target)
            value += weight[target] * (1.3 if first else 1)
        elif move["effect"] == "EFFECT_FAKE_OUT" and high:
            value += 0.6
        return chance * value, {target: usual * chance}

    for foe in foes:
        state.focus(user, foe)
        for move in state.moves_against(user, foe):
            if not state.can_choose(user, move):
                continue
            name, effect, kind = move["name"], move["effect"], move.get("target")
            if effect in STATUS_VALUE:
                if foe.status == Status.NONE and not _status_blocked(effect, foe) and not foe.substitute_hp:
                    options.append((STATUS_VALUE[effect] * weight[foe] * state.hit_chance(user, foe, move)
                                    * foe.hp_fraction, move, foe, {}))
                continue
            if not move["power"]:
                options.append((0.1 if effect in BORROWING else 0.01, move, foe, {}))
                continue
            hit = foes if kind in ("BOTH", "FOES_AND_ALLY") else [foe]
            if kind == "FOES_AND_ALLY" and ally and ally.alive:
                hit = [*foes, ally]
            rated = [attack(target, name) for target in hit]
            value = sum(v for v, _ in rated)
            if effect == "EFFECT_EXPLOSION":
                value -= 4
            options.append((value, move, foe, {k: d for _, damage in rated for k, d in damage.items()}))
    if not options:
        return 0.0, state.struggle(user), foes[0], {}
    return max(options, key=lambda o: o[0])


def choose_switch(state, user, best_value: float):
    """A healthier mon to bring in when *user* is about to fall and cannot answer."""
    foes = [f for f in state.foes(user) if f.alive]
    if best_value >= 1.5 or not user.turns_out or cannot_leave(state, user):
        return None

    def taken(mon):
        return sum(max((_expected(state, foe, mon, m)[2] for m in state.moves_against(foe, mon)), default=0)
                   for foe in foes) / mon.hp

    if user.perish_count != 1 and taken(user) < 1:
        return None
    rated = [(taken(mon), i, mon) for i, mon in enumerate(state.others(user))]
    if not rated:
        return None
    worst, _, mon = min(rated)
    return mon if worst < 0.5 or user.perish_count == 1 else None
