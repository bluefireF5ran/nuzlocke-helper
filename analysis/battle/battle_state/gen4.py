"""What Gen 4 adds to battles: new moves, abilities, items and field conditions.

The handlers of the moves join effects.EFFECTS; state.py and field.py call the
rest. Everything here does nothing in the games before Gen 4, which have none
of these abilities or items.
"""

from __future__ import annotations

import random

from analysis.battle.battle_state import effects
from analysis.battle.battle_state.effects import (
    EFFECTS, _confuse, _heal, _recoil, _set, _stats, cure_status, cure_with_item, try_inflict_status, use_up_item,
)
from analysis.battle.battle_state.moves import RESIST_BERRIES, known_moves
from analysis.battle.battle_state.types import CURING_ITEMS, STAT_NAMES, FighterState, Status, Weather, held, item_id
from core.gen_mechanics import GEN
from core.mechanics import get_effectiveness

# Abilities that Mold Breaker does not see
MOLD_BROKEN = frozenset({
    "Battle Armor", "Clear Body", "Damp", "Dry Skin", "Filter", "Flash Fire", "Flower Gift", "Heatproof",
    "Hyper Cutter", "Immunity", "Inner Focus", "Insomnia", "Keen Eye", "Leaf Guard", "Levitate", "Lightning Rod",
    "Limber", "Magma Armor", "Marvel Scale", "Motor Drive", "Oblivious", "Own Tempo", "Sand Veil", "Shell Armor",
    "Shield Dust", "Simple", "Snow Cloak", "Solid Rock", "Soundproof", "Sticky Hold", "Storm Drain", "Sturdy",
    "Suction Cups", "Tangled Feet", "Thick Fat", "Unaware", "Vital Spirit", "Volt Absorb", "Water Absorb",
    "Water Veil", "White Smoke", "Wonder Guard"})
PINCH_BERRIES = {"liechiberry": "atk", "ganlonberry": "def", "salacberry": "spe", "petayaberry": "spa",
                 "apicotberry": "spd"}
HEALING_MOVES = frozenset("EFFECT_" + e for e in (
    "RESTORE_HP SOFTBOILED MOONLIGHT MORNING_SUN SYNTHESIS REST WISH SWALLOW HEAL_HALF_REMOVE_FLYING_TYPE").split())
GROUNDED_MOVES = frozenset({"Fly", "Bounce", "Jump Kick", "High Jump Kick", "Splash", "Magnet Rise"})


def grounded(state, fighter: FighterState) -> bool:
    if state.gravity_turns or fighter.rooted or fighter.rooted_down or held(fighter) == "ironball":
        return True
    return held(fighter) != "airballoon" and "Flying" not in fighter.types and fighter.ability != "Levitate" and not fighter.magnet_rise_turns


def is_barred(state, fighter: FighterState, move: dict) -> bool:
    """Heal Block and Gravity."""
    return bool(fighter.heal_block_turns and move["effect"] in HEALING_MOVES
                or state.gravity_turns and move["name"] in GROUNDED_MOVES)


# ---------------------------------------------------------------------------
#  Conditions checked before a move is carried out
# ---------------------------------------------------------------------------

def fails(state, user: FighterState, target: FighterState, move: dict) -> bool:
    effect = move["effect"][7:]
    if effect == "HIT_FIRST_IF_TARGET_ATTACKING":
        coming = state.pending.get(id(target))
        return not (coming and coming.get("power"))
    if effect == "FAIL_IF_NOT_USED_ALL_OTHER_MOVES":
        others = set(known_moves(state, user)) - {move["name"]}
        return not others or not others <= user.moves_used
    if effect == "REMOVE_PROTECT":
        return not target.protect
    if effect == "METAL_BURST":
        return not user.physical_taken + user.special_taken
    if effect in ("FLING", "NATURAL_GIFT"):
        usable = item_data("fling" if effect == "FLING" else "natural_gift")
        return held(user) not in usable
    return False


def item_data(name: str) -> dict:
    from core.game_registry import registry
    return registry.battle_ai().get(name, {})


def power_factor(state, user: FighterState, target: FighterState, move: dict) -> float:
    """Real power over the one the calculator took, for the moves of Gen 4."""
    effect = move["effect"][7:]
    if effect == "DOUBLE_POWER_WHEN_BELOW_HALF":
        return 2.0 if target.hp <= target.max_hp // 2 else 1.0
    if effect == "DOUBLE_POWER_HEAL_SLEEP":
        return 2.0 if target.status == Status.SLEEP else 1.0
    if effect == "DOUBLE_POWER_IF_TARGET_HIT":
        return 2.0 if target.physical_taken + target.special_taken else 1.0
    if effect == "DOUBLE_POWER_IF_MOVING_SECOND":
        # The calculator doubles it for the slower of the two
        counted = 2 if move.get("calculated") and state.stat(user, "spe") <= state.stat(target, "spe") else 1
        waiting = id(target) in state.pending
        return (1 if waiting else 2) / counted
    if effect == "INCREASE_POWER_WITH_MORE_HP":
        return max(1 / 121, (1 + 120 * target.hp // target.max_hp) / 121)
    if effect == "HIGHER_POWER_WHEN_LOW_PP":
        return {0: 200, 1: 80, 2: 60, 3: 50}.get(user.pp_left(move), 40) / 80
    if effect == "INCREASE_POWER_WITH_MORE_STAT_UP":
        return min(200, 60 + 20 * sum(n for n in target.stages.values() if n > 0)) / 60
    if effect == "POWER_BASED_ON_LOW_SPEED":
        def power(theirs, mine):
            return min(150, 1 + 25 * theirs // max(1, mine))
        return power(state.speed_of(target), state.speed_of(user)) / power(state.stat(target, "spe"),
                                                                          state.stat(user, "spe"))
    return 1.0


def damage_factor(state, attacker: FighterState, defender: FighterState, move: dict, physical: bool) -> float:
    """Abilities, items and weather that the calculator could not know about."""
    factor, sun = 1.0, state.active_weather == Weather.SUN
    if attacker.ability == "Solar Power" and sun and not physical:
        factor *= 1.5
    if physical and attacker.ability == "Slow Start" and attacker.turns_out <= 5:
        factor *= 0.5
    if sun and physical and "Flower Gift" in _side_abilities(state, attacker):
        factor *= 1.5
    if not physical and sun and "Flower Gift" in _side_abilities(state, defender):
        factor /= 1.5
    if not physical and "Rock" in defender.types and state.active_weather == Weather.SANDSTORM:
        factor /= 1.5
    if defender.item != defender.first_item and RESIST_BERRIES.get(item_id(defender.first_item)) == move["type"] \
            and move.get("calculated") and get_effectiveness(move["type"], defender.types) > 1:
        factor *= 2  # the calculator still counts the berry it ate
    return factor


def _side_abilities(state, fighter):
    ally = state.ally(fighter)
    return (fighter.ability, ally.ability if ally and ally.alive else "")


def accuracy_factor(state, attacker: FighterState, defender: FighterState) -> float:
    factor, item = 1.0, held(attacker)
    if item == "widelens":
        factor *= 1.1
    elif item == "zoomlens" and id(defender) not in state.pending:
        factor *= 1.2
    if defender.ability == "Snow Cloak" and state.active_weather == Weather.HAIL:
        factor *= 0.8
    if defender.ability == "Tangled Feet" and defender.confusion_turns:
        factor *= 0.5
    if state.gravity_turns:
        factor *= 5 / 3
    return factor


def speed_factor(state, fighter: FighterState) -> float:
    factor, item = 1.0, held(fighter)
    if item == "choicescarf":
        factor *= 1.5
    elif item in ("ironball", "powerweight", "powerbracer", "powerbelt", "powerlens", "powerband", "poweranklet"):
        factor *= 0.5
    if fighter.ability == "Quick Feet" and fighter.status != Status.NONE:
        factor *= 1.5 * (4 if fighter.status == Status.PARALYSIS else 1)
    elif fighter.ability == "Slow Start" and fighter.turns_out <= 5:
        factor *= 0.5
    elif fighter.ability == "Unburden" and fighter.first_item and not fighter.item:
        factor *= 2
    if state.side_of(fighter).tailwind_turns:
        factor *= 2
    return factor


# ---------------------------------------------------------------------------
#  After a hit
# ---------------------------------------------------------------------------

def after_hit(state, attacker: FighterState, defender: FighterState, move: dict, crit: bool):
    """Abilities and berries of the mon that takes a hit."""
    if RESIST_BERRIES.get(held(defender)) == move["type"] and get_effectiveness(move["type"], defender.types) > 1:
        use_up_item(defender)
    if crit and defender.ability == "Anger Point" and defender.alive:
        defender.stages["atk"], defender.ability_known = 6, True
    if defender.ability == "Aftermath" and not defender.alive and move.get("contact") \
            and attacker.ability not in ("Damp", "Magic Guard"):
        attacker.hp = max(0, attacker.hp - max(1, attacker.max_hp // 4))


def after_move(attacker: FighterState, dealt: int, move: dict):
    if not dealt or not attacker.alive:
        return
    item = held(attacker)
    free = attacker.ability == "Magic Guard" or GEN.generation >= 5 and gen5.uses_sheer_force(attacker, move)
    if item == "lifeorb" and not free:
        attacker.item_known = True
        attacker.hp = max(0, attacker.hp - max(1, attacker.max_hp // 10))
    elif item == "shellbell":
        attacker.hp = min(attacker.max_hp, attacker.hp + max(1, dealt // 8))


def eat_when_hurt(state, fighter: FighterState):
    """Berries that wait for its HP to fall. Gen 4 does not wait for the end of the turn."""
    if not fighter.alive or not fighter.item or GEN.generation >= 5 and not gen5.can_eat(state, fighter):
        return
    item = held(fighter)
    amount = {"sitrusberry": fighter.max_hp // 4, "oranberry": 10, "berryjuice": 20}.get(item)
    if amount:
        if fighter.hp <= fighter.max_hp // 2:
            fighter.hp = min(fighter.max_hp, fighter.hp + max(1, amount))
            use_up_item(fighter)
    elif item in PINCH_BERRIES and fighter.hp <= fighter.max_hp // (2 if fighter.ability == "Gluttony" else 4):
        state.apply_stat_change(fighter, PINCH_BERRIES[item], 1, source=fighter)
        use_up_item(fighter)


# ---------------------------------------------------------------------------
#  Coming in and between turns
# ---------------------------------------------------------------------------

def hazards(state, fighter: FighterState, hurt):
    side = state.side_of(fighter)
    if side.toxic_spikes and grounded(state, fighter):
        if "Poison" in fighter.types:
            side.toxic_spikes = 0
        else:
            try_inflict_status(state, fighter, Status.TOXIC if side.toxic_spikes > 1 else Status.POISON)
    if side.stealth_rock:
        hurt(fighter, max(1, round(8 / get_effectiveness("Rock", fighter.types))))
    if side.healing_wish and fighter.alive:
        side.healing_wish = False
        fighter.hp = fighter.max_hp
        cure_status(fighter)
    eat_when_hurt(state, fighter)


def end_of_turn(state, fighter: FighterState, hurt, heal):
    """What the abilities and items of one mon do between turns."""
    weather, ability, item = state.active_weather, fighter.ability, held(fighter)
    if fighter.aqua_ring:
        heal(fighter, 16)
    if ability in ("Dry Skin", "Solar Power") and weather == Weather.SUN:
        hurt(fighter, 8)
    elif ability == "Dry Skin" and weather == Weather.RAIN:
        heal(fighter, 8)
    elif ability == "Ice Body" and weather == Weather.HAIL:
        heal(fighter, 16)
    elif ability == "Hydration" and weather == Weather.RAIN:
        cure_status(fighter)
    elif ability == "Bad Dreams":
        for foe in state.foes(fighter):
            if foe.alive and foe.status == Status.SLEEP:
                hurt(foe, 8)
    if item == "blacksludge":
        (heal if "Poison" in fighter.types else hurt)(fighter, 16 if "Poison" in fighter.types else 8)
    elif item == "stickybarb":
        hurt(fighter, 8)


def orbs(state, fighter: FighterState):
    """They burn or poison once the residual damage of the turn is over."""
    status = {"flameorb": Status.BURN, "toxicorb": Status.TOXIC}.get(held(fighter))
    if status and fighter.alive:
        try_inflict_status(state, fighter, status, by_self=True)


FIGHTER_TIMERS = ("embargo_turns", "heal_block_turns", "magnet_rise_turns")


def timers(state):
    for side in (state.player_side, state.boss_side):
        side.tailwind_turns = max(0, side.tailwind_turns - 1)
        side.lucky_chant_turns = max(0, side.lucky_chant_turns - 1)
    state.trick_room_turns = max(0, state.trick_room_turns - 1)
    state.gravity_turns = max(0, state.gravity_turns - 1)


# ---------------------------------------------------------------------------
#  Moves
# ---------------------------------------------------------------------------

def _roost(state, user, target, dealt):
    if user.hp < user.max_hp:
        _heal(lambda s, u: u.max_hp // 2)(state, user, target, dealt)
        if "Flying" in user.types:
            user.roosting = list(user.types)
            user.types = [t for t in user.types if t != "Flying"] or ["Normal"]


def _gravity(state, user, target, dealt):
    if not state.gravity_turns:
        state.gravity_turns = 5
        for fighter in state.on_field():
            fighter.magnet_rise_turns = 0
            if state.charging_name(fighter) in ("Fly", "Bounce"):
                fighter.interrupt()


def _trick_room(state, user, target, dealt):
    state.trick_room_turns = 0 if state.trick_room_turns else 5


def _healing_wish(state, user, target, dealt):
    if state.others(user):
        user.hp = 0
        state.side_of(user).healing_wish = True


def _wake_up(state, user, target, dealt):
    if target.status == Status.SLEEP:
        cure_status(target)


def _side(name, value):
    def apply(state, user, target, dealt):
        side = state.side_of(user)
        if not getattr(side, name):
            setattr(side, name, value)
    return apply


def _stealth_rock(state, user, target, dealt):
    state.side_of(target).stealth_rock = 1


def _toxic_spikes(state, user, target, dealt):
    side = state.side_of(target)
    side.toxic_spikes = min(2, side.toxic_spikes + 1)


def _acupressure(state, user, target, dealt):
    options = [s for s in STAT_NAMES if user.stages[s] < 6]
    if options:
        state.apply_stat_change(user, random.choice(options), 2, source=user)


def _switch_hit(state, user, target, dealt):
    if user.alive and state.others(user):
        state.retreating = user  # the simulator chooses who comes in


def _eat_berry(state, user, target, dealt):
    berry = item_id(target.item)
    if not berry.endswith("berry") or target.ability == "Sticky Hold":
        return
    own, user.item = user.item, target.item
    target.item = ""
    if berry in CURING_ITEMS:
        cure_with_item(user)
    elif berry in ("sitrusberry", "oranberry"):
        user.hp = min(user.max_hp, user.hp + (user.max_hp // 4 if berry == "sitrusberry" else 10))
    elif berry in PINCH_BERRIES:
        state.apply_stat_change(user, PINCH_BERRIES[berry], 1, source=user)
    user.item = own


def _fling(state, user, target, dealt):
    item = held(user)
    use_up_item(user)
    status = {"flameorb": Status.BURN, "toxicorb": Status.TOXIC, "poisonbarb": Status.POISON,
              "lightball": Status.PARALYSIS}.get(item)
    if status:
        try_inflict_status(state, target, status)
    elif item in ("kingsrock", "razorfang"):
        effects._flinch(state, user, target, dealt)


def _natural_gift(state, user, target, dealt):
    use_up_item(user)


def _psycho_shift(state, user, target, dealt):
    if user.status != Status.NONE and try_inflict_status(state, target, user.status):
        cure_status(user)


def _power_trick(state, user, target, dealt):
    state.stat(user, "atk")  # works the stats out if they are missing
    user.own = user.own or (user.stats, user.pp)
    user.stats = {**user.stats, "atk": user.stats["def"], "def": user.stats["atk"]}
    user.power_trick, user.altered = not user.power_trick, True


def _new_ability(ability, **values):
    def apply(state, user, target, dealt):
        if target.ability not in ("Multitype", "Truant" if ability else "Multitype"):
            target.ability, target.altered = ability, True
            target.__dict__.update(values)
            if ability == "Insomnia" and target.status == Status.SLEEP:
                cure_status(target)
    return apply


def _swap_stages(*stats):
    def apply(state, user, target, dealt):
        for stat in stats:
            user.stages[stat], target.stages[stat] = target.stages[stat], user.stages[stat]
    return apply


def _defog(state, user, target, dealt):
    state.apply_stat_change(target, "evasion", -1, source=user)
    side = state.side_of(target)
    for name in ("reflect_turns", "light_screen_turns", "mist_turns", "safeguard_turns", "spikes", "toxic_spikes",
                 "stealth_rock"):
        setattr(side, name, 0)


def _captivate(state, user, target, dealt):
    if {user.gender, target.gender} == {"M", "F"} and target.ability != "Oblivious":
        state.apply_stat_change(target, "spa", -2, source=user)


def _recoil_and(divisor, status):
    def apply(state, user, target, dealt):
        if target.alive and not target.substitute_hp and random.random() < 0.1 * (
                2 if user.ability == "Serene Grace" else 1) and target.ability != "Shield Dust":
            try_inflict_status(state, target, status)
        _recoil(divisor)(state, user, target, dealt)
    return apply


def _fang(status):
    def apply(state, user, target, dealt):
        if not target.alive or target.substitute_hp or target.ability == "Shield Dust":
            return
        chance = 0.2 if user.ability == "Serene Grace" else 0.1
        if random.random() < chance:
            try_inflict_status(state, target, status)
        if random.random() < chance:
            effects._flinch(state, user, target, dealt)
    return apply


def _struggle(state, user, target, dealt):
    user.hp = max(0, user.hp - max(1, user.max_hp // 4))


def _remove_protect(state, user, target, dealt):
    target.protect = False


NEW = {
    "HEAL_HALF_REMOVE_FLYING_TYPE": _roost, "GRAVITY": _gravity, "TRICK_ROOM": _trick_room,
    "IGNORE_EVATION_REMOVE_DARK_IMMUNE": _set("target", miracle_eye=True),
    "DOUBLE_POWER_HEAL_SLEEP": _wake_up, "USER_SPEED_DOWN_HIT": _stats("user", ("spe", -1)),
    "HEALING_WISH": _healing_wish, "LUNAR_DANCE": _healing_wish,
    "NATURAL_GIFT": _natural_gift, "EAT_BERRY": _eat_berry, "FLING": _fling,
    "DOUBLE_SPEED_3_TURNS": _side("tailwind_turns", 3), "PREVENT_CRITS": _side("lucky_chant_turns", 5),
    "RANDOM_STAT_UP_2": _acupressure, "SWITCH_HIT": _switch_hit,
    "DEF_SP_DEF_DOWN_HIT": _stats("user", ("def", -1), ("spd", -1)),
    "PREVENT_ITEM_USE": _set("target", embargo_turns=5), "PREVENT_HEALING": _set("target", heal_block_turns=5),
    "TRANSFER_STATUS": _psycho_shift, "SWAP_ATK_DEF": _power_trick,
    "SUPPRESS_ABILITY": _new_ability("", ability_suppressed=True),
    "SET_ABILITY_TO_INSOMNIA": _new_ability("Insomnia", ability_known=True),
    "SWAP_ATK_SP_ATK_STAT_CHANGES": _swap_stages("atk", "spa"),
    "SWAP_DEF_SP_DEF_STAT_CHANGES": _swap_stages("def", "spd"), "SWAP_STAT_CHANGES": _swap_stages(*STAT_NAMES),
    "TOXIC_SPIKES": _toxic_spikes, "STEALTH_ROCK": _stealth_rock, "RESTORE_HP_EVERY_TURN": _set("user", aqua_ring=True),
    "GIVE_GROUND_IMMUNITY": _set("user", magnet_rise_turns=5), "REMOVE_PROTECT": _remove_protect,
    "RECOIL_BURN_HIT": _recoil_and(3, Status.BURN), "RECOIL_PARALYZE_HIT": _recoil_and(3, Status.PARALYSIS),
    "RECOIL_HALF": _recoil(2), "STRUGGLE": _struggle, "REMOVE_HAZARDS_SCREENS_EVA_DOWN": _defog,
    "SP_ATK_DOWN_2_OPPOSITE_GENDER": _captivate, "CHATTER": _confuse,
    "LOWER_SP_DEF_2_HIT": _stats("target", ("spd", -2)), "RAISE_SP_ATK_HIT": _stats("user", ("spa", 1)),
    "FLINCH_BURN_HIT": _fang(Status.BURN), "FLINCH_FREEZE_HIT": _fang(Status.FREEZE),
    "FLINCH_PARALYZE_HIT": _fang(Status.PARALYSIS),
}
EFFECTS.update({f"EFFECT_{k}": v for k, v in NEW.items()})
# On the user or the field: no accuracy roll, Protect does not stop them
SELF = frozenset("EFFECT_" + e for e in (
    "HEAL_HALF_REMOVE_FLYING_TYPE GRAVITY TRICK_ROOM HEALING_WISH LUNAR_DANCE DOUBLE_SPEED_3_TURNS PREVENT_CRITS "
    "RANDOM_STAT_UP_2 SWAP_ATK_DEF TOXIC_SPIKES STEALTH_ROCK RESTORE_HP_EVERY_TURN GIVE_GROUND_IMMUNITY").split())
# Their data has a chance, but it is not of the whole effect
OWN_CHANCE = frozenset("EFFECT_" + e for e in (
    "RECOIL_BURN_HIT RECOIL_PARALYZE_HIT FLINCH_BURN_HIT FLINCH_FREEZE_HIT FLINCH_PARALYZE_HIT").split())
ON_USER = frozenset("EFFECT_" + e for e in (
    "USER_SPEED_DOWN_HIT NATURAL_GIFT SWITCH_HIT DEF_SP_DEF_DOWN_HIT RECOIL_BURN_HIT RECOIL_PARALYZE_HIT RECOIL_HALF "
    "STRUGGLE RAISE_SP_ATK_HIT").split())

from analysis.battle.battle_state import gen5  # noqa: E402  (it builds on this module)
