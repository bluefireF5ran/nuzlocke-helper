"""Enums, dataclasses, and constants for battle state tracking.

Defines the core data types used across all battle state modules:
Status/Weather enums, FighterState/FieldSide dataclasses, move
category constants, and item effect lookup tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto


# ---------------------------------------------------------------------------
#  Two-turn move categories
# ---------------------------------------------------------------------------

# Semi-invulnerable: charge turn makes user untargetable by most moves
SEMI_INVULN_MOVES = frozenset({"Dig", "Fly", "Dive", "Bounce"})

# Recharge: attack fires turn 1, user can't act turn 2
RECHARGE_MOVES = frozenset({"Hyper Beam", "Blast Burn", "Frenzy Plant", "Hydro Cannon"})

# Charging: charge turn 1, attack fires turn 2
CHARGING_MOVES = frozenset({"Solar Beam", "Sky Attack", "Skull Bash", "Razor Wind"})

# Rampage: locks user for 2-3 turns, then confuses them
RAMPAGE_MOVES = frozenset({"Thrash", "Outrage", "Petal Dance"})

# Multi-hit effect constants and their hit counts
# Keyed by effect name → (fixed_hits or None for random, min, max)
MULTI_HIT_EFFECTS: dict[str, tuple[int | None, int, int]] = {
    "EFFECT_MULTI_HIT": (None, 2, 5),   # 2-5 hits (equal probability in Gen 3)
    "EFFECT_DOUBLE_HIT": (2, 2, 2),     # Always 2 hits
    "EFFECT_TRIPLE_KICK": (3, 3, 3),    # 3 hits, each escalating in base power
    "EFFECT_TWINEEDLE": (2, 2, 2),      # 2 hits (Bug-type, Gen 2)
}

# Moves that hit through semi-invulnerable states
HITS_FLYING = frozenset({"Thunder", "Twister", "Gust", "Sky Uppercut"})
HITS_UNDERGROUND = frozenset({"Earthquake", "Magnitude"})
HITS_UNDERWATER = frozenset({"Surf", "Whirlpool"})


# ---------------------------------------------------------------------------
#  Enums
# ---------------------------------------------------------------------------

class Status(Enum):
    NONE = auto()
    SLEEP = auto()
    POISON = auto()
    TOXIC = auto()
    BURN = auto()
    PARALYSIS = auto()
    FREEZE = auto()


class Weather(Enum):
    NONE = auto()
    RAIN = auto()
    SUN = auto()
    SANDSTORM = auto()
    HAIL = auto()


# ---------------------------------------------------------------------------
#  Per-side fighter state
# ---------------------------------------------------------------------------

@dataclass
class FighterState:
    species: str = ""
    types: list[str] = field(default_factory=list)
    max_hp: int = 1
    hp: int = 1
    level: int = 50
    ability: str = ""
    item: str = ""
    status: Status = Status.NONE
    sleep_turns: int = 0          # turns remaining (Gen 3: 1-3 random)
    toxic_counter: int = 0        # escalating N in N/16
    confusion_turns: int = 0      # turns remaining (Gen 3: 2-5 random)
    focus_energy: bool = False       # +2 crit stages
    infatuated: bool = False         # 50% chance to skip turn
    # Stat stages: atk, def, spa, spd, spe, accuracy, evasion
    stages: dict[str, int] = field(default_factory=lambda: {
        "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0,
        "accuracy": 0, "evasion": 0,
    })
    # Volatile flags
    flinch: bool = False
    seeded: bool = False
    cursed: bool = False
    trapped: bool = False         # Mean Look / Wrap / Bind
    trap_turns: int = 0           # Wrap/Bind/Fire Spin duration (2-5 turns)
    protect: bool = False         # Protect/Detect active this turn
    perish_count: int = -1        # -1 = not active
    yawned: bool = False
    encore_turns: int = 0
    taunt_turns: int = 0

    # Move tracking
    last_move: str = ""
    moves: list[dict] = field(default_factory=list)
    pp: dict[str, int] = field(default_factory=dict)

    # Two-turn move tracking
    charging_move: dict | None = None          # Move dict being charged
    semi_invulnerable: bool = False             # Dig/Fly/Dive dodge phase

    # Rampage move tracking (Thrash/Outrage/Petal Dance)
    rampage_turns: int = 0                      # turns remaining in rampage lock
    rampage_move: dict | None = None            # the locked move dict

    # Counter/Mirror Coat tracking
    last_physical_damage_taken: int = 0
    last_special_damage_taken: int = 0

    # Mid-battle level-up tracking
    damage_mult: float = 1.0       # Multiplier applied to outgoing damage (level-up)

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def hp_fraction(self) -> float:
        return self.hp / self.max_hp if self.max_hp > 0 else 0.0

    def reset_volatile(self):
        """Clear volatile effects on switch-out."""
        self.confusion_turns = 0
        self.focus_energy = False
        self.infatuated = False
        self.flinch = False
        self.seeded = False
        self.cursed = False
        self.trapped = False
        self.trap_turns = 0
        self.protect = False
        self.perish_count = -1
        self.yawned = False
        self.encore_turns = 0
        self.taunt_turns = 0
        self.charging_move = None
        self.semi_invulnerable = False
        self.rampage_turns = 0
        self.rampage_move = None
        self.stages = {k: 0 for k in self.stages}

    def reset_on_switch_in(self):
        """Reset volatile effects when switching in."""
        self.reset_volatile()
        self.flinch = False


# ---------------------------------------------------------------------------
#  Screen / field state
# ---------------------------------------------------------------------------

@dataclass
class FieldSide:
    """Per-side field conditions (screens, hazards)."""
    reflect_turns: int = 0
    light_screen_turns: int = 0
    spikes: int = 0               # Gen 3: 1-3 layers
    stealth_rock: bool = False    # Gen 4+: type-based switch-in damage
    toxic_spikes: int = 0         # Gen 4+: 1-2 layers
    safeguard_turns: int = 0

    @property
    def has_reflect(self) -> bool:
        return self.reflect_turns > 0

    @property
    def has_light_screen(self) -> bool:
        return self.light_screen_turns > 0


# ---------------------------------------------------------------------------
#  Item effect lookup tables
# ---------------------------------------------------------------------------

# Type booster items: item_name → (boost_type, multiplier)
TYPE_BOOST_ITEMS: dict[str, tuple[str, float]] = {
    "Charcoal": ("Fire", 1.1), "Mystic Water": ("Water", 1.1),
    "Miracle Seed": ("Grass", 1.1), "Magnet": ("Electric", 1.1),
    "Twisted Spoon": ("Psychic", 1.1), "Never-Melt Ice": ("Ice", 1.1),
    "Black Belt": ("Fighting", 1.1), "Poison Barb": ("Poison", 1.1),
    "Soft Sand": ("Ground", 1.1), "Sharp Beak": ("Flying", 1.1),
    "Hard Stone": ("Rock", 1.1), "Spell Tag": ("Ghost", 1.1),
    "Dragon Fang": ("Dragon", 1.1), "Black Glasses": ("Dark", 1.1),
    "Metal Coat": ("Steel", 1.1), "Silver Powder": ("Bug", 1.1),
    "Silk Scarf": ("Normal", 1.1), "Pink Bow": ("Normal", 1.1),
    "Polkadot Bow": ("Normal", 1.1),
}

# Species-specific stat boosters: item → (species_list, category_match, multiplier)
SPECIES_BOOST_ITEMS: dict[str, tuple[list[str], str, float]] = {
    "Thick Club": (["Cubone", "Marowak"], "Physical", 2.0),
    "Light Ball": (["Pikachu"], "Special", 2.0),
}
