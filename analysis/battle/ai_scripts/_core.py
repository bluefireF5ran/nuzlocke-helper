"""What the enemy trainer AIs of every generation need."""

from __future__ import annotations

from core.gen_mechanics import GEN
from core.mechanics import get_effectiveness

_effectiveness: dict = {}


def type_effectiveness(move_type: str, target_types: list[str]) -> float:
    key = (GEN.generation, move_type, *target_types)
    if key not in _effectiveness:
        _effectiveness[key] = get_effectiveness(move_type, target_types)
    return _effectiveness[key]


def move_category(move_type: str, move: dict | None = None) -> str:
    """Physical or Special: by type up to Gen 3, by move from Gen 4 on."""
    return GEN.get_move_category(move_type, move)


def expected_damage(state, user, target, move: dict) -> int:
    """Highest damage of one hit without a critical hit, as the AIs work it out."""
    effect = move["effect"]
    if effect == "EFFECT_SUPER_FANG":
        return max(1, target.hp // 2)
    if effect == "EFFECT_PSYWAVE":
        return user.level
    base = move.get("damage_max", 0) / move.get("hits", 1)
    if base <= 0:
        # The calculator counts abilities the AI does not see here, like Levitate
        rate = type_effectiveness(move["type"], target.types)
        if not rate or move["power"] <= 1:
            return 0
        base = formula_damage(state, user, target, move, rate)
    return state.modified_damage(user, target, move, base)


def formula_damage(state, user, target, move: dict, rate: float) -> int:
    attack, defense = ("atk", "def") if move.get("category") == "Physical" else ("spa", "spd")
    return GEN.calc_damage(user.level, move["power"], state.stat(user, attack), state.stat(target, defense),
                           stab=move["type"] in user.types, effectiveness=rate)[1]


def is_super_effective(move: dict, target) -> bool:
    """Whether a damaging move is super effective, Levitate and the like included."""
    if not move["power"] or type_effectiveness(move["type"], target.types) <= 1:
        return False
    return not (GEN.has_abilities and target.ability == "Levitate" and move["type"] == "Ground")


def hits_hard(state, mon, target) -> bool:
    """Whether *mon* knows a super effective move against *target*."""
    return any(is_super_effective(m, target) for m in state.moves_of(mon))


def cannot_leave(state, fighter) -> bool:
    if fighter.trapped or fighter.trap_turns or fighter.rooted:
        return True
    if not GEN.has_abilities:
        return False
    grounded = "Flying" not in fighter.types and fighter.ability != "Levitate"
    abilities = {foe.ability for foe in state.foes(fighter)}
    return ("Shadow Tag" in abilities or "Arena Trap" in abilities and grounded
            or "Magnet Pull" in abilities and "Steel" in fighter.types)
