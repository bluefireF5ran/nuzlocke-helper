"""Enemy trainer decisions, as the games take them.

FireRed/LeafGreen and Emerald run AI scripts (gen3.py), as Platinum and
HeartGold/SoulSilver do (gen4.py), and Crystal scores moves in layers (crystal.py). When to switch, whom to send out and when to use an item
is in the trainer_* modules. Gen 5 uses Platinum's rules.
"""

from __future__ import annotations

import random

from core.gen_mechanics import GEN
from analysis.battle.ai_scripts import crystal, gen3, trainer_crystal, trainer_gen3, trainer_gen4
from analysis.battle.ai_scripts.gen3 import choose_with_target
from analysis.battle.ai_scripts._core import move_category, type_effectiveness

__all__ = ["predict_move", "wants_to_switch", "next_mon", "pick_item",
           "sample", "choose_with_target", "move_category", "type_effectiveness"]


def _trainer():
    if GEN.generation <= 2:
        return trainer_crystal
    return trainer_gen3 if GEN.generation == 3 else trainer_gen4


def predict_move(ai, moves: list[dict], state) -> list[tuple[dict, float]]:
    """The moves the AI would use now, with their odds.

    *ai* is the trainer's flag bitmap in Gen 3 and its layers in Crystal. The
    AI rolls dice of its own, so two calls in the same turn can differ.
    """
    usable = [state.can_choose(state.boss, m) for m in moves]
    if GEN.generation <= 2:
        slots = crystal.choose(ai, moves, state, usable)
    else:
        slots = gen3.choose(ai, moves, state, usable)
    odds = [slots.count(i) / len(slots) for i in range(len(moves))]
    return [(m, p) for m, p in zip(moves, odds) if p]


def wants_to_switch(state):
    """The mon the enemy trainer brings in instead of moving, or None."""
    return _trainer().wants_to_switch(state)


def next_mon(state):
    """The mon the enemy trainer sends out after losing one, or None."""
    others = state.others(state.ai_user)
    return _trainer().next_mon(state, others) if others else None


def pick_item(state, items: list) -> int | None:
    """Position in *items* of the one the trainer uses this turn, if any.

    *items* keeps an empty slot for each item already used.
    """
    return _trainer().pick_item(state, items) if any(items) else None


def sample(options: list[tuple[dict, float]]) -> dict:
    return random.choices([m for m, _ in options], [p for _, p in options])[0]
