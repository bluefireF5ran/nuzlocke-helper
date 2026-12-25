"""What Gen 5 adds to battles: new moves, abilities and items, and the older rules it changes.

The handlers of the moves join effects.EFFECTS; state.py, field.py and effects.py call the
rest, only from Gen 5 on. Left out: Illusion, Healer, Telepathy and the moves that only
matter with an ally (Quash, Ally Switch, Wide Guard...).
"""

from __future__ import annotations

import random

from analysis.battle.battle_state import effects, gen4
from analysis.battle.battle_state.effects import EFFECTS, _set, _stats, _status, try_inflict_status, use_up_item
from analysis.battle.battle_state.types import STAT_NAMES, FighterState, Status, Weather, held, item_id

MOLD_BREAKERS = frozenset({"Mold Breaker", "Teravolt", "Turboblaze"})
MOLD_BROKEN = gen4.MOLD_BROKEN | {"Big Pecks", "Lightningrod", "Sap Sipper", "Telepathy", "Wonder Skin"}
# ability: (type it takes, stat it raises)
DRAWS_IN = {"Sap Sipper": ("Grass", "atk"), "Lightningrod": ("Electric", "spa"), "Lightning Rod": ("Electric", "spa"),
            "Storm Drain": ("Water", "spa")}
SAND_PROOF = frozenset({"Sand Rush", "Sand Force", "Overcoat"})
FIXED_ABILITIES = frozenset({"Multitype", "Zen Mode", "Mummy"})
COSTS = frozenset("OVERHEAT SUPERPOWER USER_SPEED_DOWN_HIT DEF_SP_DEF_DOWN_HIT V_CREATE TRAP".split())
STATUSES = frozenset({Status.POISON, Status.TOXIC})


def gem_of(item: str) -> str:
    """Type of a gem, or nothing."""
    return item[:-3].capitalize() if item.endswith("gem") else ""


# ---------------------------------------------------------------------------
#  Before and during a hit
# ---------------------------------------------------------------------------

def priority(fighter: FighterState, move: dict) -> int:
    return move.get("priority", 0) + (fighter.ability == "Prankster" and not move.get("power"))


def fails(state, user: FighterState, target: FighterState, move: dict) -> bool:
    effect = move["effect"][7:]
    if effect == "SYNCHRONOISE":
        return not set(user.types) & set(target.types)
    if "SOUND" in move.get("flags", ()) and target.ability == "Soundproof":
        return move["effect"] not in effects.SELF_EFFECTS
    return False


def draws_in(state, defender: FighterState, move: dict) -> bool:
    """Abilities that take a whole type and get stronger."""
    kind, stat = DRAWS_IN.get(defender.ability, ("", ""))
    if not kind or kind != move.get("type"):
        return False
    state.apply_stat_change(defender, stat, 1, source=defender)
    return True


def power_factor(state, user: FighterState, target: FighterState, move: dict) -> float:
    """Real power over the one the calculator took, for the moves of Gen 5."""
    effect, side = move["effect"][7:], state.side_of(user)
    if effect == "VENOSHOCK":
        return 2.0 if target.status in STATUSES else 1.0
    if effect == "HEX":
        return 2.0 if target.status != Status.NONE else 1.0
    if effect == "STORED_POWER":
        return 1.0 + sum(n for n in user.stages.values() if n > 0)
    if effect == "ECHOED_VOICE":
        return min(5, 1 + user.chain)
    if effect == "RETALIATE":
        return 2.0 if side.fell_on and side.fell_on == state.turn - 1 else 1.0
    if effect == "ACROBATICS":  # the calculator counts the item it came in with
        return 2.0 if user.first_item and not user.item and move.get("calculated") else 1.0
    if effect in ("FUSION_FLARE", "FUSION_BOLT"):
        return 2.0 if state.last_used == ("Fusion Bolt" if effect == "FUSION_FLARE" else "Fusion Flare") else 1.0
    return 1.0


def stages(attacker: FighterState, defender: FighterState, move: dict, up: int, down: int) -> tuple[int, int]:
    """The stages that count for a move that does not use the usual ones."""
    effect = move["effect"][7:]
    if effect == "IGNORE_STAGES":
        down = 0
    elif effect == "PSYSHOCK":
        down = defender.stages["def"]
    elif effect == "FOUL_PLAY":
        up = defender.stages["atk"]
    return up, down


def damage_factor(state, attacker: FighterState, defender: FighterState, move: dict) -> float:
    factor = 1.0
    if attacker.ability == "Defeatist" and attacker.hp <= attacker.max_hp // 2:
        factor *= 0.5
    if attacker.ability == "Sand Force" and state.active_weather == Weather.SANDSTORM \
            and move["type"] in ("Rock", "Ground", "Steel"):
        factor *= 1.3
    if attacker.item != attacker.first_item and move.get("calculated") \
            and gem_of(item_id(attacker.first_item)) == move["type"]:
        factor /= 1.5  # the calculator still counts the gem it spent
    return factor


def uses_sheer_force(user: FighterState, move: dict) -> bool:
    """It gives up the added effect of a move, but not what the move costs."""
    return user.ability == "Sheer Force" and bool(move.get("secondary_chance")) and move["effect"][7:] not in COSTS


def own_factor(user: FighterState, move: dict) -> float:
    """Items and abilities in the damage worked out without the calculator."""
    factor = 1.5 if gem_of(held(user)) == move["type"] else 1.0
    if uses_sheer_force(user, move):
        factor *= 1.3
    return factor


def accuracy_factor(state, attacker: FighterState, defender: FighterState, move: dict) -> float:
    factor = 1.1 if "Victory Star" in gen4._side_abilities(state, attacker) else 1.0
    if defender.ability == "Wonder Skin" and not move.get("power") and move.get("accuracy", 0) > 50:
        factor *= 50 / move["accuracy"]
    return factor


def goes_through(attacker: FighterState) -> bool:
    """Whether the screens, Safeguard and Mist do nothing against it."""
    return attacker.ability == "Infiltrator"


def spends_gem(attacker: FighterState, move: dict):
    if gem_of(held(attacker)) == move["type"]:
        use_up_item(attacker)
        attacker.item_known = True


# ---------------------------------------------------------------------------
#  After a hit
# ---------------------------------------------------------------------------

def after_hit(state, attacker: FighterState, defender: FighterState, move: dict):
    """Abilities and items of the mon that takes a hit, and of the one that gives it."""
    item, kind, ability = held(defender), move["type"], defender.ability
    contact = move.get("contact")
    if item == "airballoon":
        use_up_item(defender)
        defender.altered = True  # its matchups were worked out with the balloon
    if contact and item == "rockyhelmet" and attacker.ability != "Magic Guard":
        defender.item_known = True
        attacker.hp = max(0, attacker.hp - max(1, attacker.max_hp // 6))
    if not defender.alive:
        state.side_of(defender).fell_on = state.turn
        if attacker.ability == "Moxie" and attacker.alive:
            state.apply_stat_change(attacker, "atk", 1, source=attacker)
        return
    if ability == "Justified" and kind == "Dark":
        state.apply_stat_change(defender, "atk", 1, source=defender)
    elif ability == "Weak Armor" and move.get("category") == "Physical":
        state.apply_stat_change(defender, "def", -1, source=defender)
        state.apply_stat_change(defender, "spe", 1, source=defender)
    elif ability == "Cursed Body" and not attacker.disabled_move and random.random() < 0.3:
        attacker.disabled_move, attacker.disable_turns = move["name"], 4
    if item == {"Water": "absorbbulb", "Electric": "cellbattery"}.get(kind):
        state.apply_stat_change(defender, "spa" if kind == "Water" else "atk", 1, source=defender)
        use_up_item(defender)
    if contact:
        if attacker.ability == "Poison Touch" and ability != "Shield Dust" and random.random() < 0.3:
            try_inflict_status(state, defender, Status.POISON)
        if ability == "Mummy" and attacker.ability not in FIXED_ABILITIES:
            attacker.ability, attacker.altered, defender.ability_known = "Mummy", True, True


def after_move(state, attacker: FighterState, defender: FighterState, dealt: int):
    """Red Card and Eject Button: the simulator does the change."""
    if not dealt or not defender.alive or defender.substitute_hp:
        return
    item = held(defender)
    if item == "redcard" and attacker.alive and state.others(attacker):
        use_up_item(defender)
        effects.EFFECTS["EFFECT_ROAR"](state, defender, attacker, 0)
    elif item == "ejectbutton" and state.others(defender) and not state.retreating:
        use_up_item(defender)
        state.retreating = defender


def lowered(state, fighter: FighterState, source: FighterState | None):
    """An opponent lowered one of its stats."""
    if fighter.ability == "Defiant" and source is not fighter:
        fighter.ability_known = True
        state.apply_stat_change(fighter, "atk", 2, source=fighter)


def can_eat(state, fighter: FighterState) -> bool:
    return not any(foe.alive and foe.ability == "Unnerve" for foe in state.foes(fighter))


def leaves(fighter: FighterState):
    """A mon that goes back to its ball: Regenerator, and it starts to sleep again."""
    if fighter.ability == "Regenerator" and fighter.alive:
        fighter.hp = min(fighter.max_hp, fighter.hp + fighter.max_hp // 3)
    if fighter.status == Status.SLEEP:
        fighter.sleep_turns = fighter.sleep_total


def survives(defender: FighterState) -> bool:
    """Sturdy."""
    if defender.ability == "Sturdy" and defender.hp == defender.max_hp:
        defender.ability_known = True
        return True
    return False


def roll_hits() -> int:
    return random.choices((2, 3, 4, 5), (35, 35, 15, 15))[0]


# ---------------------------------------------------------------------------
#  Moves
# ---------------------------------------------------------------------------

def _drag(state, user, target, dealt):
    if state.others(target):
        effects._roar(state, user, target, dealt)


def _incinerate(state, user, target, dealt):
    if item_id(target.item).endswith("berry"):
        target.item = ""


def _clear_smog(state, user, target, dealt):
    target.stages = dict.fromkeys(STAT_NAMES, 0)


def _growth(state, user, target, dealt):
    amount = 2 if state.active_weather == Weather.SUN else 1
    for stat in ("atk", "spa"):
        state.apply_stat_change(user, stat, amount, source=user)


def _split(*names):
    """Guard Split and Power Split: each keeps the average."""
    def apply(state, user, target, dealt):
        for fighter in (user, target):
            state.stat(fighter, "atk")  # works the stats out if they are missing
            fighter.own = fighter.own or (fighter.stats, fighter.pp)
        shared = {s: (user.stats[s] + target.stats[s]) // 2 for s in names}
        for fighter in (user, target):
            fighter.stats, fighter.altered = {**fighter.stats, **shared}, True
    return apply


def _soak(state, user, target, dealt):
    if target.ability != "Multitype":
        effects._change_type(target, "Water")


def _reflect_type(state, user, target, dealt):
    if user.ability != "Multitype":
        user.types, user.altered = list(target.types), True


def _entrainment(state, user, target, dealt):
    if target.ability not in FIXED_ABILITIES | {"Truant"} and user.ability:
        target.ability, target.altered = user.ability, True


def _final_gambit(state, user, target, dealt):
    user.hp = 0


def _echo(state, user, target, dealt):
    user.chain += 1


def _smack_down(state, user, target, dealt):
    target.magnet_rise_turns, target.rooted_down = 0, True


def _heal_pulse(state, user, target, dealt):
    target.hp = min(target.max_hp, target.hp + target.max_hp // 2)


def _bestow(state, user, target, dealt):
    if user.item and not target.item:
        user.item, target.item = "", user.item


NEW = {
    "HONE_CLAWS": _stats("user", ("atk", 1), ("accuracy", 1)), "WORK_UP": _stats("user", ("atk", 1), ("spa", 1)),
    "QUIVER_DANCE": _stats("user", ("spa", 1), ("spd", 1), ("spe", 1)), "GROWTH": _growth,
    "COIL": _stats("user", ("atk", 1), ("def", 1), ("accuracy", 1)), "AUTOTOMIZE": _stats("user", ("spe", 2)),
    "SHIFT_GEAR": _stats("user", ("spe", 2), ("atk", 1)), "DEFENSE_UP_3": _stats("user", ("def", 3)),
    "SHELL_SMASH": _stats("user", ("def", -1), ("spd", -1), ("atk", 2), ("spa", 2), ("spe", 2)),
    "SPECIAL_ATTACK_UP_3": _stats("user", ("spa", 3)), "SPEED_UP_HIT": _stats("user", ("spe", 1)),
    "V_CREATE": _stats("user", ("def", -1), ("spd", -1), ("spe", -1)), "GUARD_SPLIT": _split("def", "spd"),
    "POWER_SPLIT": _split("atk", "spa"), "SOAK": _soak, "REFLECT_TYPE": _reflect_type, "ENTRAINMENT": _entrainment,
    "SIMPLE_BEAM": gen4._new_ability("Simple"), "CLEAR_SMOG": _clear_smog, "HIT_AND_DRAG": _drag,
    "INCINERATE": _incinerate, "FINAL_GAMBIT": _final_gambit, "ECHOED_VOICE": _echo, "SMACK_DOWN": _smack_down,
    "HEAL_PULSE": _heal_pulse, "BESTOW": _bestow, "SLEEP_HIT": _status(Status.SLEEP), "HURRICANE": effects._confuse,
    "CHARGE_PARALYZE": _status(Status.PARALYSIS), "CHARGE_BURN": _status(Status.BURN),
    "TELEKINESIS": _set("target", lock_on=3, magnet_rise_turns=3),
}
EFFECTS.update({f"EFFECT_{k}": v for k, v in NEW.items()})
SELF = frozenset("EFFECT_" + e for e in (
    "HONE_CLAWS WORK_UP QUIVER_DANCE GROWTH COIL AUTOTOMIZE SHIFT_GEAR DEFENSE_UP_3 SHELL_SMASH SPECIAL_ATTACK_UP_3 "
    "WONDER_ROOM MAGIC_ROOM WIDE_GUARD QUICK_GUARD ALLY_SWITCH AFTER_YOU QUASH").split())
ON_USER = frozenset("EFFECT_" + e for e in "SPEED_UP_HIT V_CREATE FINAL_GAMBIT ECHOED_VOICE".split())
CHARGE = frozenset({"EFFECT_CHARGE_PARALYZE", "EFFECT_CHARGE_BURN"})
