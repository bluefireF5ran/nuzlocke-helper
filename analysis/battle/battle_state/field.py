"""End of turn: weather, residual damage, held items and timers.

Emerald runs the field first and then every effect of one mon after another,
fastest mon first. Crystal deals poison, burn, Leech Seed, Nightmare and Curse
right after each mon's own move, and the rest between turns.
"""

from __future__ import annotations

import random

from analysis.battle.battle_state import gen4, gen5
from analysis.battle.battle_state.effects import (
    confuse, cure_status, cure_with_item, try_inflict_status, use_up_item,
)
from analysis.battle.battle_state.types import HEALING_ITEMS, FighterState, Status, Weather, held
from core.gen_mechanics import GEN


def _hurt(fighter: FighterState, divisor: int, times: int = 1):
    if fighter.ability == "Magic Guard":
        return
    fighter.hp = max(0, fighter.hp - max(1, fighter.max_hp // divisor) * times)


def _heal(fighter: FighterState, divisor: int):
    fighter.hp = min(fighter.max_hp, fighter.hp + max(1, fighter.max_hp // divisor))


def _weather_damage(state, fighter: FighterState):
    weather = state.active_weather
    if GEN.generation >= 5 and (fighter.ability == "Overcoat" or weather == Weather.SANDSTORM
                                and fighter.ability in gen5.SAND_PROOF):
        return
    if fighter.semi_invulnerable and state.charging_name(fighter) in ("Dig", "Dive"):
        return
    if weather == Weather.SANDSTORM:
        if not {"Rock", "Ground", "Steel"} & set(fighter.types) and not (
                GEN.has_abilities and fighter.ability == "Sand Veil"):
            _hurt(fighter, 8 if GEN.generation <= 2 else 16)
    elif weather == Weather.HAIL and "Ice" not in fighter.types and fighter.ability not in ("Snow Cloak", "Ice Body"):
        _hurt(fighter, 16)


def residual_damage(state, fighter: FighterState):
    """Leech Seed, poison, burn, Nightmare and Curse."""
    foe = state.opponent(fighter)
    gen2 = GEN.generation <= 2

    def leech_seed():
        if fighter.seeded and fighter.alive and foe.alive:
            before = fighter.hp
            _hurt(fighter, 8)
            drained = before - fighter.hp
            if GEN.has_abilities and fighter.ability == "Liquid Ooze":
                foe.hp = max(0, foe.hp - drained)
            else:
                foe.hp = min(foe.max_hp, foe.hp + drained)

    if not gen2:
        leech_seed()
    if fighter.alive and fighter.ability == "Poison Heal" and fighter.status in (Status.POISON, Status.TOXIC):
        fighter.toxic_counter = min(15, fighter.toxic_counter + 1)
        _heal(fighter, 8)
    elif fighter.alive:
        if fighter.status == Status.TOXIC:
            fighter.toxic_counter = min(15, fighter.toxic_counter + 1)
            _hurt(fighter, 16, fighter.toxic_counter)
        elif fighter.status in (Status.POISON, Status.BURN):
            _hurt(fighter, 16 if fighter.status == Status.BURN and fighter.ability == "Heatproof" else 8)
    if gen2:
        leech_seed()
    if fighter.nightmare and fighter.alive:
        if fighter.status == Status.SLEEP:
            _hurt(fighter, 4)
        else:
            fighter.nightmare = False
    if fighter.cursed and fighter.alive:
        _hurt(fighter, 4)


def _held_items(fighter: FighterState):
    if not fighter.alive:
        return
    item = held(fighter)
    if item == "leftovers":
        _heal(fighter, 16)
    elif item in HEALING_ITEMS and GEN.generation <= 3 and fighter.hp <= fighter.max_hp // 2:
        fighter.hp = min(fighter.max_hp, fighter.hp + HEALING_ITEMS[item])
        use_up_item(fighter)
    cure_with_item(fighter)


def _trapping(fighter: FighterState):
    if fighter.trap_turns and fighter.alive:
        fighter.trap_turns -= 1
        if fighter.trap_turns:
            _hurt(fighter, 8 if held(fighter.held_by or fighter) == "bindingband" else 16)


def _timers(state, fighter: FighterState):
    """Rampages, Disable, Encore, Taunt, Yawn... run out."""
    if fighter.rampage_turns:
        fighter.rampage_turns -= 1
        if not fighter.rampage_turns:
            fighter.locked_move = None
            confuse(state, fighter, by_self=True)
    if fighter.uproar_turns:
        fighter.uproar_turns -= 1
        if not fighter.uproar_turns:
            fighter.locked_move = None
    if fighter.disable_turns:
        fighter.disable_turns -= 1
        if not fighter.disable_turns:
            fighter.disabled_move = ""
    if fighter.encore_turns:
        fighter.encore_turns -= 1
        if not fighter.encore_turns or fighter.pp_left(fighter.encored_move) <= 0:
            fighter.encored_move, fighter.encore_turns = None, 0
    for timer in ("lock_on", "charged", "taunt_turns", *gen4.FIGHTER_TIMERS):
        if getattr(fighter, timer):
            setattr(fighter, timer, getattr(fighter, timer) - 1)
    if fighter.yawn_turns:
        fighter.yawn_turns -= 1
        if not fighter.yawn_turns:
            try_inflict_status(state, fighter, Status.SLEEP)


def _future_sight(state, fighter: FighterState):
    side = state.slot_of(fighter)
    turns, damage = side.future_sight
    if turns:
        side.future_sight = (turns - 1, damage)
        if turns == 1 and fighter.alive:
            state.hit(fighter, damage)


def _perish_song(fighter: FighterState):
    if fighter.perish_count > 0:
        fighter.perish_count -= 1
        if not fighter.perish_count:
            fighter.hp = 0


def _side_timers(state):
    for side in (state.player_side, state.boss_side):
        for timer in ("reflect_turns", "light_screen_turns", "mist_turns", "safeguard_turns"):
            if getattr(side, timer):
                setattr(side, timer, getattr(side, timer) - 1)


def _weather_turn(state, order):
    if state.weather_turns:
        state.weather_turns -= 1
        if not state.weather_turns:
            state.weather = Weather.NONE
    for fighter in order:
        if fighter.alive:
            _weather_damage(state, fighter)


def end_of_turn(state):
    order = sorted(state.on_field(), key=state.speed_rank, reverse=True)
    if GEN.generation <= 2:
        _end_of_turn_gen2(state, order)
    else:
        _end_of_turn_gen3(state, order)
    for fighter in order:
        fighter.protect = fighter.endure = fighter.flinch = False
        fighter.snatching = fighter.bouncing = fighter.follow_me = fighter.helped = False
        fighter.physical_taken = fighter.special_taken = 0
        if fighter.roosting:
            fighter.types, fighter.roosting = fighter.roosting, None


def _end_of_turn_gen2(state, order):
    steps = (lambda: [_future_sight(state, f) for f in order], lambda: _weather_turn(state, order),
             lambda: [_trapping(f) for f in order], lambda: [_perish_song(f) for f in order])
    for step in steps:
        step()
        if not all(f.alive for f in order):
            return  # the game stops here to send out the next mon
    for fighter in order:
        _held_items(fighter)
        if fighter.status == Status.FREEZE and random.random() < GEN.freeze_thaw_chance:
            cure_status(fighter)
        _timers(state, fighter)
    _side_timers(state)


def _end_of_turn_gen3(state, order):
    _side_timers(state)
    for fighter in order:
        side = state.slot_of(fighter)
        turns, amount = side.wish
        if turns:
            side.wish = (turns - 1, amount)
            if turns == 1 and fighter.alive:
                fighter.hp = min(fighter.max_hp, fighter.hp + amount)
    _weather_turn(state, order)
    for fighter in order:
        if not fighter.alive:
            continue
        if fighter.rooted:
            _heal(fighter, 16)
        if GEN.generation >= 4:
            gen4.end_of_turn(state, fighter, _hurt, _heal)
        if fighter.ability == "Rain Dish" and state.active_weather == Weather.RAIN:
            _heal(fighter, 16)
        elif fighter.ability == "Shed Skin" and fighter.status != Status.NONE and random.random() < 1 / 3:
            cure_status(fighter)
        elif fighter.ability == "Speed Boost" and not fighter.just_arrived:
            state.apply_stat_change(fighter, "spe", 1, source=fighter)
        elif fighter.ability == "Truant" and not fighter.just_arrived:
            fighter.loafing = not fighter.loafing
        _held_items(fighter)
        residual_damage(state, fighter)
        _trapping(fighter)
        if fighter.alive:
            _timers(state, fighter)
            cure_with_item(fighter)
        if GEN.generation >= 4:
            gen4.orbs(state, fighter)
            gen4.eat_when_hurt(state, fighter)
    for fighter in order:
        _future_sight(state, fighter)
    for fighter in order:
        _perish_song(fighter)
    if GEN.generation >= 4:
        gen4.timers(state)


# ---------------------------------------------------------------------------
#  Coming in
# ---------------------------------------------------------------------------

ENTRY_WEATHER = {"Drizzle": Weather.RAIN, "Drought": Weather.SUN, "Sand Stream": Weather.SANDSTORM,
                 "Snow Warning": Weather.HAIL}


def apply_spikes(state, fighter: FighterState):
    layers = state.side_of(fighter).spikes
    if layers and gen4.grounded(state, fighter):
        _hurt(fighter, GEN.spikes_divisors.get(layers, 8))


def entry_ability(state, fighter: FighterState):
    if not GEN.has_abilities or not fighter.alive:
        return
    foes = [f for f in state.foes(fighter) if f.alive]
    if fighter.ability == "Trace" and foes and any(f.ability for f in foes):
        foe = random.choice([f for f in foes if f.ability])
        fighter.ability = foe.ability
        foe.ability_known = fighter.ability_known = True
    if fighter.ability in ENTRY_WEATHER:
        state.weather, state.weather_turns = ENTRY_WEATHER[fighter.ability], 0
        fighter.ability_known = True
    elif fighter.ability == "Intimidate" and foes:
        fighter.ability_known = True
        for foe in foes:
            if not foe.substitute_hp:
                state.apply_stat_change(foe, "atk", -1, source=fighter)
