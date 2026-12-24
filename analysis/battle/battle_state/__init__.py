"""Full battle-state tracker for combat simulation.

Tracks HP, status conditions, stat stages, volatile effects, field state,
weather, screens, entry hazards, and turn counter.  Provides processors
for every relevant combat mechanic (toxic, burn, confusion, flinch, etc.).

Generation-specific constants are read from the GEN singleton.

Public API:
    BattleState    -- main battle state dataclass
    FighterState   -- per-side fighter state
    FieldSide      -- per-side field conditions (screens, hazards)
    Status         -- status condition enum
    Weather        -- weather enum
    load_base_stats -- populate stat estimation cache
"""

# ── Types ────────────────────────────────────────────────────────────────────
from analysis.battle.battle_state.types import (  # noqa: F401
    Status,
    Weather,
    FighterState,
    FieldSide,
    SEMI_INVULN_MOVES,
    RECHARGE_MOVES,
    CHARGING_MOVES,
    RAMPAGE_MOVES,
    MULTI_HIT_EFFECTS,
    HITS_FLYING,
    HITS_UNDERGROUND,
    HITS_UNDERWATER,
    TYPE_BOOST_ITEMS,
    SPECIES_BOOST_ITEMS,
)

# Backward-compat aliases (old names had underscore prefix)
_SEMI_INVULN_MOVES = SEMI_INVULN_MOVES  # noqa: F401
_RECHARGE_MOVES = RECHARGE_MOVES  # noqa: F401
_CHARGING_MOVES = CHARGING_MOVES  # noqa: F401
_RAMPAGE_MOVES = RAMPAGE_MOVES  # noqa: F401
_MULTI_HIT_EFFECTS = MULTI_HIT_EFFECTS  # noqa: F401
_HITS_FLYING = HITS_FLYING  # noqa: F401
_HITS_UNDERGROUND = HITS_UNDERGROUND  # noqa: F401
_HITS_UNDERWATER = HITS_UNDERWATER  # noqa: F401
_TYPE_BOOST_ITEMS = TYPE_BOOST_ITEMS  # noqa: F401
_SPECIES_BOOST_ITEMS = SPECIES_BOOST_ITEMS  # noqa: F401

# ── State ────────────────────────────────────────────────────────────────────
from analysis.battle.battle_state.state import (  # noqa: F401
    BattleState,
)

# ── Effects (re-exported for backward compat) ────────────────────────────────
from analysis.battle.battle_state.effects import (  # noqa: F401
    load_base_stats,
    _estimate_base_stat,
)
