"""
Generic Pokemon data for Generation 3 games.
Backward-compatibility facade — loads all data from JSON via the game registry
and re-exports the same symbols that consumers expect.

Original file backed up to core/_old/pokemon_data.py.
"""
from core.game_registry import registry
from core import mechanics as _m

# Ensure the default game is loaded
if registry.game_id is None:
    from config import ACTIVE_GAME
    registry.load(ACTIVE_GAME)

# ─── Data variables (lazy proxies into the registry) ─────────────────────────

PHYSICAL_TYPES = registry.physical_types()
SPECIAL_TYPES = registry.special_types()
TYPE_CHART = registry.type_chart()
MOVE_DATA = {name: (m["type"], m["power"], m["accuracy"])
             for name, m in registry.moves().items()}
SPECIES_DATA = {name: (sp["types"], (sp["base_stats"]["hp"], sp["base_stats"]["atk"],
                sp["base_stats"]["def"], sp["base_stats"]["spa"],
                sp["base_stats"]["spd"], sp["base_stats"]["spe"]),
                sp["abilities"])
                for name, sp in registry.species().items()}
CATCH_RATES = registry.catch_rates()
MOVE_EFFECTS = registry.move_effects()
MULTI_TURN_MOVES = registry.multi_turn_moves()
NATURE_STAT_MODS = registry.nature_stat_mods()

# Ability-related constants
_ae = registry.ability_effects()
ABILITY_IMMUNITIES = _ae.get("immunities", {})
ABILITY_ATK_MODS = _ae.get("atk_mods", {})
ABILITY_TYPE_BOOSTS = {k: tuple(v) if isinstance(v, list) else v
                       for k, v in _ae.get("type_boosts", {}).items()}
THICK_FAT_RESIST = set(_ae.get("thick_fat_resist", ["Fire", "Ice"]))
THICK_CLUB_SPECIES = set(_ae.get("thick_club_species", ["Cubone", "Marowak"]))
INTIMIDATE_MOD = _ae.get("intimidate_mod", 2 / 3)
GUTS_ATK_MOD = _ae.get("guts_atk_mod", 1.5)

# Evolution data — convert from JSON {name: {evolves_to, level}} to legacy (name, level) tuples
# Only include level-based evolutions; skip stone/trade/friendship evolutions
def _build_level_evolutions():
    result = {}
    for name, evo in registry.evolutions().items():
        # Multi-evo entries are lists (e.g. Eevee), single evos are dicts
        entries = evo if isinstance(evo, list) else [evo]
        for e in entries:
            if isinstance(e, dict) and "level" in e and "evolves_to" in e:
                result[name] = (e["evolves_to"], e["level"])
                break
    return result

LEVEL_EVOLUTIONS = _build_level_evolutions()


def refresh():
    """Reload per-game tables in place after the registry switches games.

    Other modules hold references to these dicts, so they must be mutated
    rather than replaced.
    """
    def _refill(target, source):
        copy = dict(source)  # source may alias target
        target.clear()
        target.update(copy)

    _refill(MOVE_DATA, {name: (m["type"], m["power"], m["accuracy"])
                        for name, m in registry.moves().items()})
    _refill(SPECIES_DATA, {name: registry.species_tuple(name)
                           for name in registry.species()})
    _refill(CATCH_RATES, registry.catch_rates())
    _refill(LEVEL_EVOLUTIONS, _build_level_evolutions())

# ─── Functions (delegate to core.mechanics) ──────────────────────────────────

def get_effectiveness(atk_type, def_types):
    return _m.get_effectiveness(atk_type, def_types)


def get_move_info(move_name):
    return _m.get_move_info(move_name)


def get_move_category(move_name_or_type, move_name=None):
    return _m.get_move_category(move_name_or_type, move_name)


def stat_stage_mult(stage):
    return _m.stat_stage_mult(stage)


def calc_stat(base, iv, ev, level, is_hp=False, nature_mod=1.0):
    return _m.calc_stat(base, iv, ev, level, is_hp=is_hp, nature_mod=nature_mod)


def calc_damage(level, power, atk, def_stat, stab=False, effectiveness=1.0):
    return _m.calc_damage(level, power, atk, def_stat, stab=stab, effectiveness=effectiveness)


def get_nature_mod(nature, stat_name):
    return _m.get_nature_mod(nature, stat_name)


def project_evolution(species, target_level):
    return _m.project_evolution(species, target_level)


def project_mon_to_cap(mon, level_cap):
    return _m.project_mon_to_cap(mon, level_cap)


def get_ability_immunity(ability, move_type):
    return _m.get_ability_immunity(ability, move_type)


def level_from_exp(species, exp):
    return _m.level_from_exp(species, exp)


def exp_for_level(species, level):
    return _m.exp_for_level(species, level)
