"""
Game mechanics: type effectiveness, damage calculation, stat calculation,
experience curves, evolution projection, nature modifiers.

These are pure functions that operate on data from the registry.
They do NOT import game-specific data directly.
"""
from core.game_registry import registry
from core.gen_mechanics import GEN


# ─── Type Effectiveness ──────────────────────────────────────────────────────

def get_effectiveness(atk_type, def_types):
    """Get type effectiveness multiplier for attack type vs defending types."""
    mult = 1.0
    chart = registry.type_chart().get(atk_type, {})
    for dt in def_types:
        mult *= chart.get(dt, 1.0)
    return mult


# ─── Move Helpers ────────────────────────────────────────────────────────────

def get_move_info(move_name):
    """Get (type, power, accuracy) for a move. Returns None if unknown."""
    return registry.move_tuple(move_name)


def get_move_category(move_name_or_type, move_name=None):
    """Get the category (Physical/Special/Status) of a move.

    Gen 4+: reads per-move 'category' from moves.json.
    Gen 3:  determined by move type (type-based physical/special split).

    Accepts:
      get_move_category("Fire")           — type-based (Gen 3 callers)
      get_move_category("Fire", "Ember")  — explicit type + move name (preferred)
      get_move_category("Ember")          — auto-resolves (any gen)
    """
    if GEN.generation >= 4:
        # Gen 4+: use per-move category from moves.json
        name = move_name or move_name_or_type
        moves = registry.moves()
        m = moves.get(name) or moves.get(name.split(" (")[0].strip())
        if m and "category" in m:
            return m["category"]
    # Gen 3 or fallback: type-based split
    move_type = move_name_or_type
    if move_type not in registry.physical_types() and move_type not in registry.special_types():
        # First arg might be a move name, not a type — resolve it
        m = registry.moves().get(move_type) or registry.moves().get(move_type.split(" (")[0].strip())
        if m:
            if "category" in m:
                return m["category"]
            move_type = m.get("type", move_type)
    return GEN.get_move_category(move_type)


# ─── Stat Stage Multipliers ──────────────────────────────────────────────────

def stat_stage_mult(stage):
    """Stat stage multiplier. +1 = 1.5x, +2 = 2.0x, etc."""
    return GEN.stat_stage_mult(stage)


# ─── Stat Calculator ────────────────────────────────────────────────────────

def calc_stat(base, iv, ev, level, is_hp=False, nature_mod=1.0):
    """Calculate a stat using the formula for the current generation."""
    return GEN.calc_stat(base, iv, ev, level, is_hp, nature_mod)


# ─── Damage Calculator ──────────────────────────────────────────────────────

def calc_damage(level, power, atk, def_stat, stab=False, effectiveness=1.0):
    """Damage formula. Returns (min, max) damage as ints."""
    return GEN.calc_damage(level, power, atk, def_stat, stab, effectiveness)


# ─── Nature Modifiers ───────────────────────────────────────────────────────

def get_nature_mod(nature, stat_name):
    """Return nature multiplier (0.9, 1.0, or 1.1) for a given stat."""
    return registry.nature_stat_mods().get(stat_name, {}).get(nature, 1.0)


# ─── Evolution Projection ───────────────────────────────────────────────────

def project_evolution(species, target_level):
    """Return the species name after all level-based evolutions up to target_level."""
    evolutions = registry.evolutions()
    current = species
    while current in evolutions:
        evo = evolutions[current]
        # Multi-evo entries are lists; pick first level-based one
        entries = evo if isinstance(evo, list) else [evo]
        evolved = False
        for entry in entries:
            if "level" not in entry:
                continue
            if entry["level"] <= target_level:
                current = entry["evolves_to"]
                evolved = True
                break
        if not evolved:
            break
    return current


def project_mon_to_cap(mon, level_cap):
    """Project a party Pokemon to the level cap.

    Returns dict with: projected_species, projected_types, projected_level,
    and calculated stats (HP, Atk, Def, SpA, SpD, Spe) at the cap level
    using the mon's actual IVs/EVs/nature and the evolved form's base stats.
    """
    current_sp = mon["species"]
    projected_sp = project_evolution(current_sp, level_cap)
    evolved = projected_sp != current_sp

    sp_data = registry.species_tuple(projected_sp)
    if not sp_data:
        return None

    types, base, abilities = sp_data
    ivs = mon["ivs"]
    evs = mon["evs"]
    nature = mon["nature"]
    lvl = level_cap

    stats = {
        "HP":  calc_stat(base[0], ivs["HP"],  evs["HP"],  lvl, is_hp=True),
        "Atk": calc_stat(base[1], ivs["Atk"], evs["Atk"], lvl, nature_mod=get_nature_mod(nature, "Atk")),
        "Def": calc_stat(base[2], ivs["Def"], evs["Def"], lvl, nature_mod=get_nature_mod(nature, "Def")),
        "SpA": calc_stat(base[3], ivs["SpA"], evs["SpA"], lvl, nature_mod=get_nature_mod(nature, "SpA")),
        "SpD": calc_stat(base[4], ivs["SpD"], evs["SpD"], lvl, nature_mod=get_nature_mod(nature, "SpD")),
        "Spe": calc_stat(base[5], ivs["Spd"], evs["Spd"], lvl, nature_mod=get_nature_mod(nature, "Spe")),
    }

    return {
        "species": projected_sp,
        "original": current_sp,
        "evolved": evolved,
        "types": types,
        "level": lvl,
        "stats": stats,
        "moves": mon["moves"],
        "nature": nature,
    }


# ─── Ability Effects ─────────────────────────────────────────────────────────

def get_ability_immunity(ability, move_type):
    """Check if an ability grants immunity to a move type. Returns True if immune."""
    immunities = registry.ability_effects().get("immunities", {})
    imm = immunities.get(ability)
    if imm is None:
        return False
    if imm == "*":
        return True  # Wonder Guard handled separately
    return imm == move_type


def get_intimidate_mod():
    return registry.ability_effects().get("intimidate_mod", 2 / 3)


def get_thick_fat_resist():
    return set(registry.ability_effects().get("thick_fat_resist", ["Fire", "Ice"]))


def get_guts_atk_mod():
    return registry.ability_effects().get("guts_atk_mod", 1.5)


def get_thick_club_species():
    return set(registry.ability_effects().get("thick_club_species", ["Cubone", "Marowak"]))


def get_ability_atk_mods():
    return registry.ability_effects().get("atk_mods", {})


def get_ability_type_boosts():
    """Returns dict: {ability: {type, multiplier}}."""
    return registry.ability_effects().get("type_boosts", {})


# ─── EXP Growth Rate Functions ───────────────────────────────────────────────

def _exp_erratic(n):
    """Erratic growth rate: piecewise formula."""
    if n <= 50:
        return n ** 3 * (100 - n) // 50
    elif n <= 68:
        return n ** 3 * (150 - n) // 100
    elif n <= 98:
        return n ** 3 * ((1911 - 10 * n) // 3) // 500
    else:
        return n ** 3 * (160 - n) // 100

def _exp_fast(n):
    """Fast growth rate."""
    return 4 * n ** 3 // 5

def _exp_medium_fast(n):
    return n ** 3

def _exp_medium_slow(n):
    return (6 * n ** 3 // 5) - 15 * n * n + 100 * n - 140

def _exp_slow(n):
    return 5 * n ** 3 // 4

def _exp_fluctuating(n):
    """Fluctuating growth rate: piecewise formula."""
    if n % 3 == 0:
        return n ** 3 * (24 + (n + 1) // 3) // 50
    elif n % 3 == 1:
        return n ** 3 * (14 + n) // 50
    else:
        return n ** 3 * (24 + (n + 2) // 3) // 50


def _get_growth_fn(species):
    """Get the experience growth function for a species."""
    growth = registry.growth_rates()
    if species in growth.get("slow", []):
        return _exp_slow
    elif species in growth.get("medium_slow", []):
        return _exp_medium_slow
    elif species in growth.get("fast", []):
        return _exp_fast
    elif species in growth.get("erratic", []):
        return _exp_erratic
    elif species in growth.get("fluctuating", []):
        return _exp_fluctuating
    return _exp_medium_fast


def level_from_exp(species, exp):
    """Compute Pokemon level from EXP total, using species growth rate."""
    exp_fn = _get_growth_fn(species)
    for lv in range(100, 0, -1):
        if exp >= exp_fn(lv):
            return lv
    return 1


def exp_for_level(species, level):
    """Return total EXP needed to reach a given level."""
    exp_fn = _get_growth_fn(species)
    return max(0, exp_fn(level))
