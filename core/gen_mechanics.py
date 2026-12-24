"""Generation-specific battle mechanics constants and formulas.

Provides a singleton `GEN` that encapsulates all mechanics that vary
between Pokemon generations.  Updated automatically when game_logic
reloads, keyed off registry.generation.

Usage:
    from core.gen_mechanics import GEN
    turns = random.randint(*GEN.sleep_turns)
    rate  = GEN.crit_rate(high_crit=True)
"""

from __future__ import annotations

import math


class GenMechanics:
    """All generation-varying battle constants and formulas."""

    def __init__(self, generation: int = 3):
        self.generation = generation

    # ------------------------------------------------------------------
    #  Feature flags
    # ------------------------------------------------------------------

    @property
    def has_abilities(self) -> bool:
        return self.generation >= 3

    @property
    def has_natures(self) -> bool:
        return self.generation >= 3

    @property
    def physical_special_split(self) -> str:
        """'type' for Gen 1-3 (type-based), 'move' for Gen 4+ (per-move)."""
        return "move" if self.generation >= 4 else "type"

    # ------------------------------------------------------------------
    #  Status durations
    # ------------------------------------------------------------------

    @property
    def sleep_turns(self) -> tuple[int, int]:
        """(min, max) inclusive random sleep turns."""
        if self.generation <= 2:
            return (1, 7)
        return (1, 3)

    @property
    def rest_sleep_turns(self) -> int:
        """Fixed sleep turns from Rest (wake on turn N+1)."""
        return 2  # Same in Gen 2 and Gen 3

    @property
    def sleep_resets_on_switch(self) -> bool:
        """Gen 2: sleep counter resets when the mon switches out."""
        return self.generation <= 2

    @property
    def confusion_turns(self) -> tuple[int, int]:
        if self.generation >= 7:
            return (2, 4)
        return (2, 5)

    @property
    def rampage_turns(self) -> tuple[int, int]:
        """(min, max) inclusive random rampage lock turns (Gen 3: 2-3)."""
        return (2, 3)

    # ------------------------------------------------------------------
    #  Status effect rates
    # ------------------------------------------------------------------

    @property
    def freeze_thaw_chance(self) -> float:
        return 0.20

    @property
    def paralysis_skip_chance(self) -> float:
        return 0.25

    @property
    def paralysis_speed_divisor(self) -> int:
        """Speed is divided by this when paralyzed."""
        if self.generation >= 7:
            return 2
        return 4

    @property
    def burn_hp_divisor(self) -> int:
        """End-of-turn burn damage = max_hp // this."""
        if self.generation >= 7:
            return 16
        return 8

    @property
    def burn_halves_physical(self) -> bool:
        """Burn halves physical damage in Gen 3-6."""
        return self.generation <= 6

    @property
    def poison_hp_divisor(self) -> int:
        return 8

    @property
    def toxic_max_counter(self) -> int:
        return 15

    @property
    def toxic_divisor(self) -> int:
        """Toxic damage = max_hp * counter // this."""
        return 16

    # ------------------------------------------------------------------
    #  Critical hits
    # ------------------------------------------------------------------

    @property
    def crit_damage_mult(self) -> float:
        if self.generation >= 6:
            return 1.5
        return 2.0

    def crit_rate(self, base_speed: int = 0, high_crit: bool = False) -> float:
        """Return probability of a critical hit."""
        if self.generation <= 2:
            # Gen 2: base_speed / 512, quadrupled by high crit ratio
            rate = base_speed / 512.0
            if high_crit:
                rate = base_speed / 64.0
            return min(rate, 255.0 / 256.0)
        # Gen 3-5: flat rates
        return 1.0 / 8.0 if high_crit else 1.0 / 16.0

    @property
    def crit_ignores_negative_atk(self) -> bool:
        """Crits ignore negative atk stages and positive def stages."""
        return True  # All gens

    # ------------------------------------------------------------------
    #  Field mechanics
    # ------------------------------------------------------------------

    @property
    def spikes_max_layers(self) -> int:
        if self.generation <= 2:
            return 1
        return 3

    @property
    def spikes_divisors(self) -> dict[int, int]:
        """Spikes damage: max_hp // divisor for each layer count."""
        if self.generation <= 2:
            return {1: 8}
        return {1: 8, 2: 6, 3: 4}

    @property
    def screen_duration(self) -> int:
        return 5

    @property
    def weather_move_duration(self) -> int:
        return 5

    # ------------------------------------------------------------------
    #  Stat calculation
    # ------------------------------------------------------------------

    def calc_stat(self, base: int, iv: int, ev: int, level: int,
                  is_hp: bool = False, nature_mod: float = 1.0) -> int:
        """Calculate a stat value using the correct formula for this gen.

        For Gen 2: `iv` is a DV on the IV scale (DV * 2, 0-31), `ev` is stat
        experience (0-65535).
        For Gen 3+: `iv` is 0-31, `ev` is 0-255.
        """
        if base == 1:  # Shedinja
            return 1

        if self.generation <= 2:
            # Gen 2 stat formula (DVs + stat experience)
            iv //= 2
            stat_exp_bonus = min(255, math.ceil(math.sqrt(max(0, ev)))) // 4
            if is_hp:
                return ((base + iv) * 2 + stat_exp_bonus) * level // 100 + level + 10
            return int((((base + iv) * 2 + stat_exp_bonus) * level // 100 + 5))
            # Gen 2 has no natures

        # Gen 3-5 stat formula
        if is_hp:
            return ((2 * base + iv + ev // 4) * level // 100) + level + 10
        return int((((2 * base + iv + ev // 4) * level // 100) + 5) * nature_mod)

    def stat_stage_mult(self, stage: int) -> float:
        """Stat stage multiplier (atk/def/spa/spd/spe). Same all gens."""
        stage = max(-6, min(6, stage))
        if stage >= 0:
            return (2 + stage) / 2.0
        return 2.0 / (2 - stage)

    def acc_eva_mult(self, stage: int) -> float:
        """Accuracy/evasion stage multiplier. Same all gens."""
        stage = max(-6, min(6, stage))
        if stage >= 0:
            return (3 + stage) / 3.0
        return 3.0 / (3 - stage)

    # ------------------------------------------------------------------
    #  Damage calculation
    # ------------------------------------------------------------------

    def calc_damage(self, level: int, power: int, atk: int, def_stat: int,
                    stab: bool = False, effectiveness: float = 1.0
                    ) -> tuple[int, int]:
        """Return (min_damage, max_damage) using gen-appropriate formula."""
        base_dmg = ((2 * level // 5 + 2) * power * atk
                    // max(def_stat, 1)) // 50 + 2
        mod = effectiveness * (1.5 if stab else 1.0)
        return max(1, int(base_dmg * mod * 0.85)), max(1, int(base_dmg * mod))

    # ------------------------------------------------------------------
    #  Move category
    # ------------------------------------------------------------------

    def get_move_category(self, move_type: str, move_data: dict | None = None
                          ) -> str:
        """Determine Physical/Special/Status for a move.

        Gen 4+: uses per-move 'category' from move_data.
        Gen 1-3: type-based physical/special split.
        """
        if self.generation >= 4 and move_data and "category" in move_data:
            return move_data["category"]
        # Type-based split (Gen 1-3)
        if move_type in _PHYSICAL_TYPES:
            return "Physical"
        if move_type in _SPECIAL_TYPES:
            return "Special"
        return "Status"

    # ------------------------------------------------------------------
    #  AI flags (Gen 3 style — other gens may differ)
    # ------------------------------------------------------------------

    @property
    def ai_score_base(self) -> int:
        return 100

    # ------------------------------------------------------------------
    #  Type immunities for status moves
    # ------------------------------------------------------------------

    def immune_to_status(self, status_name: str, target_types: list[str],
                         target_ability: str = "") -> bool:
        """Check if target is immune to a status condition.

        Checks type immunities and ability immunities for the generation.
        """
        if status_name in ("poison", "toxic"):
            if "Poison" in target_types or "Steel" in target_types:
                return True
            if self.has_abilities and target_ability == "Immunity":
                return True
        elif status_name == "burn":
            if "Fire" in target_types:
                return True
            if self.has_abilities and target_ability == "Water Veil":
                return True
        elif status_name == "paralysis":
            if self.generation >= 6 and "Electric" in target_types:
                return True
            if self.has_abilities and target_ability == "Limber":
                return True
        elif status_name == "freeze":
            if "Ice" in target_types:
                return True
            if self.has_abilities and target_ability == "Magma Armor":
                return True
        elif status_name == "sleep":
            if self.has_abilities and target_ability in ("Insomnia", "Vital Spirit"):
                return True
        return False


# Gen 3 type-based physical/special split (used for Gen 1-3)
_PHYSICAL_TYPES = frozenset([
    "Normal", "Fighting", "Poison", "Ground", "Flying",
    "Rock", "Bug", "Ghost", "Steel",
])
_SPECIAL_TYPES = frozenset([
    "Fire", "Water", "Grass", "Electric", "Psychic",
    "Ice", "Dragon", "Dark",
])


# ------------------------------------------------------------------
#  Module-level singleton — updated by game_logic.reload_game()
# ------------------------------------------------------------------
GEN = GenMechanics(3)
