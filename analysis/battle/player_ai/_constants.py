"""Effect classification constants for player AI move selection.

Categorises move effects into status, setup, screen, and healing groups
for the player AI decision engine.
"""

from __future__ import annotations

# ── Status-inflicting effects ────────────────────────────────────────────────

SLEEP_EFFECTS = frozenset([
    "EFFECT_SLEEP", "EFFECT_YAWN",
])
PARALYSIS_EFFECTS = frozenset([
    "EFFECT_PARALYSIS", "EFFECT_THUNDER_WAVE", "EFFECT_PARALYZE",
    "EFFECT_PARALYZE_HIT", "EFFECT_BODY_SLAM",
])
TOXIC_EFFECTS = frozenset([
    "EFFECT_TOXIC", "EFFECT_POISON",
])
BURN_EFFECTS = frozenset([
    "EFFECT_WILL_O_WISP", "EFFECT_BURN_HIT",
])

# Pure status moves (no damage, just inflict)
PURE_STATUS_EFFECTS = frozenset([
    "EFFECT_SLEEP", "EFFECT_YAWN", "EFFECT_PARALYSIS",
    "EFFECT_THUNDER_WAVE", "EFFECT_PARALYZE",
    "EFFECT_TOXIC", "EFFECT_POISON",
    "EFFECT_WILL_O_WISP", "EFFECT_CONFUSE",
    # Debuffs
    "EFFECT_ACCURACY_DOWN", "EFFECT_EVASION_DOWN",
    "EFFECT_ATTACK_DOWN", "EFFECT_ATTACK_DOWN_2",
    "EFFECT_DEFENSE_DOWN", "EFFECT_DEFENSE_DOWN_2",
    "EFFECT_SPEED_DOWN", "EFFECT_SPEED_DOWN_2",
    "EFFECT_SPECIAL_ATTACK_DOWN", "EFFECT_SPECIAL_DEFENSE_DOWN",
    # Other
    "EFFECT_ATTRACT",
    "EFFECT_FOCUS_ENERGY",
])

# ── Setup effects (boost own stats) ─────────────────────────────────────────

PHYSICAL_SETUP = frozenset([
    "EFFECT_ATTACK_UP", "EFFECT_ATTACK_UP_2",
    "EFFECT_SWORDS_DANCE", "EFFECT_BULK_UP",
    "EFFECT_DRAGON_DANCE", "EFFECT_BELLY_DRUM",
])
SPECIAL_SETUP = frozenset([
    "EFFECT_SPECIAL_ATTACK_UP", "EFFECT_SPECIAL_ATTACK_UP_2",
    "EFFECT_CALM_MIND", "EFFECT_NASTY_PLOT",
])
SPEED_SETUP = frozenset([
    "EFFECT_SPEED_UP", "EFFECT_SPEED_UP_2",
    "EFFECT_DRAGON_DANCE", "EFFECT_AGILITY",
])
DEFENSE_SETUP = frozenset([
    "EFFECT_DEFENSE_UP", "EFFECT_DEFENSE_UP_2",
    "EFFECT_SPECIAL_DEFENSE_UP", "EFFECT_SPECIAL_DEFENSE_UP_2",
    "EFFECT_BULK_UP", "EFFECT_CALM_MIND", "EFFECT_COSMIC_POWER",
])
ALL_SETUP = PHYSICAL_SETUP | SPECIAL_SETUP | SPEED_SETUP | DEFENSE_SETUP

# ── Debuff effects (lower opponent stats) ────────────────────────────────────

ACCURACY_DOWN_EFFECTS = frozenset([
    "EFFECT_ACCURACY_DOWN",
])
DEFENSE_DOWN_EFFECTS = frozenset([
    "EFFECT_DEFENSE_DOWN", "EFFECT_DEFENSE_DOWN_2",
])
ATTACK_DOWN_EFFECTS = frozenset([
    "EFFECT_ATTACK_DOWN", "EFFECT_ATTACK_DOWN_2",
])
SPEED_DOWN_EFFECTS = frozenset([
    "EFFECT_SPEED_DOWN", "EFFECT_SPEED_DOWN_2",
])
SPDEF_DOWN_EFFECTS = frozenset([
    "EFFECT_SPECIAL_DEFENSE_DOWN",
])
SPATK_DOWN_EFFECTS = frozenset([
    "EFFECT_SPECIAL_ATTACK_DOWN",
])

# ── Screen effects ───────────────────────────────────────────────────────────

SCREEN_EFFECTS = frozenset([
    "EFFECT_REFLECT", "EFFECT_LIGHT_SCREEN", "EFFECT_SAFEGUARD",
])

# ── Type immunities for status ──────────────────────────────────────────────

_POISON_IMMUNE = frozenset({"Poison", "Steel"})
_BURN_IMMUNE = frozenset({"Fire"})
_SLEEP_IMMUNE = frozenset()  # No type immunity to sleep
