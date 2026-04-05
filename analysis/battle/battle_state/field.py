"""Field effect processors: weather damage, entry hazards, screens.

Standalone functions that operate on battle state components.
Imported and used by the BattleState class in state.py.
"""

from __future__ import annotations

from analysis.battle.battle_state.types import (
    FieldSide,
    FighterState,
    Status,
    Weather,
)


def apply_weather_damage(state, fighter: FighterState) -> int:
    """Apply end-of-turn weather damage.  Returns damage dealt."""
    from core.gen_mechanics import GEN

    if not fighter.alive:
        return 0
    dmg = 0
    if state.weather == Weather.SANDSTORM:
        if not any(t in ("Rock", "Ground", "Steel") for t in fighter.types):
            if not GEN.has_abilities or fighter.ability not in ("Sand Veil", "Sand Stream"):
                dmg = max(1, fighter.max_hp // 16)
    elif state.weather == Weather.HAIL:
        if "Ice" not in fighter.types:
            if not GEN.has_abilities or fighter.ability not in ("Snow Cloak", "Ice Body"):
                dmg = max(1, fighter.max_hp // 16)
    if dmg > 0:
        fighter.hp = max(0, fighter.hp - dmg)
    return dmg


def apply_leech_seed(target: FighterState, source: FighterState) -> int:
    """Apply Leech Seed drain.  Returns HP drained."""
    if not target.seeded or not target.alive:
        return 0
    if "Grass" in target.types:
        return 0
    dmg = max(1, target.max_hp // 8)
    target.hp = max(0, target.hp - dmg)
    heal = dmg
    source.hp = min(source.max_hp, source.hp + heal)
    return dmg


def apply_spikes_on_switch(fighter: FighterState,
                            defender_side: FieldSide) -> int:
    """Apply Spikes damage when switching in.  Returns damage dealt."""
    from core.gen_mechanics import GEN

    if defender_side.spikes <= 0:
        return 0
    if "Flying" in fighter.types:
        return 0
    if GEN.has_abilities and fighter.ability == "Levitate":
        return 0
    divisor = GEN.spikes_divisors.get(defender_side.spikes, 8)
    dmg = max(1, fighter.max_hp // divisor)
    fighter.hp = max(0, fighter.hp - dmg)
    return dmg


def apply_hazards_on_switch(state, fighter: FighterState,
                             defender_side: FieldSide) -> int:
    """Apply all entry hazards on switch-in.  Returns total damage."""
    from core.gen_mechanics import GEN

    total = apply_spikes_on_switch(fighter, defender_side)

    # Stealth Rock (Gen 4+): type-based damage
    if defender_side.stealth_rock and GEN.generation >= 4:
        from core.pokemon_data import get_effectiveness
        eff = get_effectiveness("Rock", fighter.types)
        sr_dmg = max(1, int(fighter.max_hp * eff / 8))
        fighter.hp = max(0, fighter.hp - sr_dmg)
        total += sr_dmg

    # Toxic Spikes (Gen 4+): grounding mons get poisoned on switch-in
    if defender_side.toxic_spikes > 0 and GEN.generation >= 4:
        is_grounded = ("Flying" not in fighter.types and
                       not (GEN.has_abilities and fighter.ability == "Levitate"))
        if is_grounded:
            if "Poison" in fighter.types:
                defender_side.toxic_spikes = 0
            elif fighter.status == Status.NONE:
                if defender_side.toxic_spikes >= 2:
                    state.try_inflict_status(fighter, Status.TOXIC)
                else:
                    state.try_inflict_status(fighter, Status.POISON)

    # ---- Entry abilities ----
    if GEN.has_abilities:
        if fighter.ability == "Intimidate":
            opponent = (state.boss if fighter is state.player else state.player)
            if opponent and opponent.alive:
                state.apply_stat_change(opponent, "atk", -1)

        weather_abilities = {
            "Drizzle": Weather.RAIN,
            "Drought": Weather.SUN,
            "Sand Stream": Weather.SANDSTORM,
            "Snow Warning": Weather.HAIL,
        }
        if fighter.ability in weather_abilities:
            state.weather = weather_abilities[fighter.ability]
            state.weather_turns = 0

        if fighter.ability == "Trace":
            opponent = (state.boss if fighter is state.player else state.player)
            if opponent and opponent.ability:
                fighter.ability = opponent.ability

    return total


def decay_screens(side: FieldSide):
    """Tick down screen durations."""
    if side.reflect_turns > 0:
        side.reflect_turns -= 1
    if side.light_screen_turns > 0:
        side.light_screen_turns -= 1
    if side.safeguard_turns > 0:
        side.safeguard_turns -= 1


def decay_weather(state):
    """Tick down weather (if not permanent)."""
    if state.weather_turns > 0:
        state.weather_turns -= 1
        if state.weather_turns == 0:
            state.weather = Weather.NONE
