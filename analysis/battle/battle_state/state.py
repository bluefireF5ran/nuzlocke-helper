"""Main BattleState class: turn processing, damage calculation, speed order.

Delegates to effects.py for status/move-effect processing and field.py
for weather/hazard/screen management.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from core.gen_mechanics import GEN

from analysis.battle.battle_state.types import (
    HITS_FLYING,
    HITS_UNDERGROUND,
    HITS_UNDERWATER,
    MULTI_HIT_EFFECTS,
    SEMI_INVULN_MOVES,
    FieldSide,
    FighterState,
    Status,
    Weather,
)
from analysis.battle.battle_state.effects import (
    _estimate_base_stat,
    apply_end_of_turn_status,
    apply_move_effects,
    check_can_move,
    load_base_stats,
    try_inflict_status,
)
from analysis.battle.battle_state.field import (
    apply_hazards_on_switch,
    apply_leech_seed,
    apply_weather_damage,
    decay_screens,
    decay_weather,
)


# ---------------------------------------------------------------------------
#  Main battle state
# ---------------------------------------------------------------------------

@dataclass
class BattleState:
    player: FighterState = field(default_factory=FighterState)
    boss: FighterState = field(default_factory=FighterState)
    player_side: FieldSide = field(default_factory=FieldSide)
    boss_side: FieldSide = field(default_factory=FieldSide)
    weather: Weather = Weather.NONE
    weather_turns: int = 0         # 0 = permanent, else countdown
    turn: int = 0
    ended: bool = False
    doubles: bool = False          # True for double battles

    # -----------------------------------------------------------------------
    #  Stat stage helpers
    # -----------------------------------------------------------------------

    @staticmethod
    def stat_multiplier(stage: int) -> float:
        """Stat stage multiplier (atk/def/spa/spd/spe)."""
        return GEN.stat_stage_mult(stage)

    @staticmethod
    def acc_eva_multiplier(stage: int) -> float:
        """Accuracy/evasion stage multiplier."""
        return GEN.acc_eva_mult(stage)

    def apply_stat_change(self, fighter: FighterState, stat: str,
                          amount: int) -> int:
        """Apply stat stage change, clamped to +-6.  Returns actual change."""
        old = fighter.stages.get(stat, 0)
        new = max(-6, min(6, old + amount))
        fighter.stages[stat] = new
        actual = new - old

        # White Herb: consumes after any stat is lowered, resets ALL drops
        if actual < 0 and fighter.item == "White Herb":
            for s in fighter.stages:
                if fighter.stages[s] < 0:
                    fighter.stages[s] = 0
            fighter.item = ""

        return actual

    def effective_stat(self, fighter: FighterState, stat: str,
                       base_value: int) -> int:
        """Base value modified by stat stage."""
        stage = fighter.stages.get(stat, 0)
        return max(1, int(base_value * self.stat_multiplier(stage)))

    # -----------------------------------------------------------------------
    #  Accuracy check
    # -----------------------------------------------------------------------

    def check_hit(self, attacker: FighterState, defender: FighterState,
                  move_accuracy: int, move_name: str = "") -> bool:
        """Roll accuracy check.  Returns True if the move hits."""
        if move_accuracy == 0:
            return True

        # Semi-invulnerable evasion
        if defender.semi_invulnerable:
            charging = (defender.charging_move or {}).get("name", "")
            can_hit = False
            if charging in ("Fly", "Bounce") and move_name in HITS_FLYING:
                can_hit = True
            elif charging == "Dig" and move_name in HITS_UNDERGROUND:
                can_hit = True
            elif charging == "Dive" and move_name in HITS_UNDERWATER:
                can_hit = True
            if not can_hit:
                return False

        acc_stage = attacker.stages.get("accuracy", 0)
        eva_stage = defender.stages.get("evasion", 0)
        net_stage = max(-6, min(6, acc_stage - eva_stage))
        multiplier = self.acc_eva_multiplier(net_stage)

        # Ability modifiers
        if GEN.has_abilities:
            if attacker.ability == "Compound Eyes":
                multiplier *= 1.3
            if attacker.ability == "Hustle" and move_accuracy > 0:
                multiplier *= 0.8
            if defender.ability == "Sand Veil" and self.weather == Weather.SANDSTORM:
                multiplier *= 0.8
            if defender.ability == "Snow Cloak" and self.weather == Weather.HAIL:
                multiplier *= 0.8
        if attacker.item == "Wide Lens":
            multiplier *= 1.1
        if defender.item == "Bright Powder":
            multiplier *= 0.9

        # Weather accuracy modifiers
        if move_name == "Thunder":
            if self.weather == Weather.RAIN:
                return True
            elif self.weather == Weather.SUN:
                multiplier *= 0.5
        elif move_name == "Hurricane":
            if self.weather == Weather.RAIN:
                return True
            elif self.weather == Weather.SUN:
                multiplier *= 0.5
        elif move_name == "Blizzard":
            if self.weather == Weather.HAIL:
                return True

        final_accuracy = int(move_accuracy * multiplier)
        return random.randint(1, 100) <= final_accuracy

    # -----------------------------------------------------------------------
    #  Delegated methods (thin wrappers over effects/field modules)
    # -----------------------------------------------------------------------

    def try_inflict_status(self, target: FighterState, status: Status,
                           source_ability: str = "") -> bool:
        return try_inflict_status(self, target, status, source_ability)

    def apply_end_of_turn_status(self, fighter: FighterState) -> int:
        return apply_end_of_turn_status(self, fighter)

    def check_can_move(self, fighter: FighterState) -> bool:
        return check_can_move(self, fighter)

    def apply_weather_damage(self, fighter: FighterState) -> int:
        return apply_weather_damage(self, fighter)

    def apply_leech_seed(self, target: FighterState,
                         source: FighterState) -> int:
        return apply_leech_seed(target, source)

    def apply_spikes_on_switch(self, fighter: FighterState,
                               defender_side: FieldSide) -> int:
        from analysis.battle.battle_state.field import apply_spikes_on_switch as _impl
        return _impl(fighter, defender_side)

    def apply_hazards_on_switch(self, fighter: FighterState,
                                defender_side: FieldSide) -> int:
        return apply_hazards_on_switch(self, fighter, defender_side)

    def decay_screens(self, side: FieldSide):
        decay_screens(side)

    def decay_weather(self):
        decay_weather(self)

    def apply_move_effects(self, attacker: FighterState,
                           defender: FighterState, move: dict,
                           damage_dealt: int):
        apply_move_effects(self, attacker, defender, move, damage_dealt)

    # -----------------------------------------------------------------------
    #  Damage calculation
    # -----------------------------------------------------------------------

    def calc_damage(self, attacker: FighterState, defender: FighterState,
                    move: dict, is_crit: bool = False) -> int:
        """Calculate damage for a single move hit."""
        effect = move.get("effect", "")

        # OHKO moves: instant KO if slower
        if effect == "EFFECT_OHKO":
            a_speed = self._effective_speed(attacker)
            d_speed = self._effective_speed(defender)
            if d_speed >= a_speed:
                return 0  # Target is same speed or faster — OHKO fails
            return defender.hp  # Instant KO

        # Counter: reflects 2x last physical damage taken
        if effect == "EFFECT_COUNTER":
            return min(defender.hp, getattr(attacker, "last_physical_damage_taken", 0) * 2)

        # Mirror Coat: reflects 2x last special damage taken
        if effect == "EFFECT_MIRROR_COAT":
            return min(defender.hp, getattr(attacker, "last_special_damage_taken", 0) * 2)

        base_min = move.get("damage_min", 0)
        base_max = move.get("damage_max", 0)
        if base_max <= 0:
            return 0

        base_dmg = random.randint(base_min, base_max)

        # ---- Stat stage adjustments ----
        cat = move.get("category", "Physical")
        if cat == "Physical":
            atk_stage = attacker.stages.get("atk", 0)
            def_stage = defender.stages.get("def", 0)
        else:
            atk_stage = attacker.stages.get("spa", 0)
            def_stage = defender.stages.get("spd", 0)

        if is_crit:
            atk_stage = max(0, atk_stage)
            def_stage = min(0, def_stage)

        atk_mult = self.stat_multiplier(atk_stage)
        def_mult = self.stat_multiplier(def_stage)
        stage_factor = atk_mult / def_mult
        dmg = int(base_dmg * stage_factor)

        # ---- Crit multiplier ----
        if is_crit:
            dmg = int(dmg * GEN.crit_damage_mult)

        # ---- Burn halves physical damage ----
        if attacker.status == Status.BURN and cat == "Physical":
            if GEN.burn_halves_physical:
                if not GEN.has_abilities or attacker.ability != "Guts":
                    dmg //= 2

        move_type = move.get("type", "")

        # ---- Status-dependent ability modifiers ----
        if GEN.has_abilities:
            if attacker.ability == "Guts" and attacker.status != Status.NONE:
                if cat == "Physical":
                    dmg = int(dmg * 1.5)
            elif attacker.ability == "Toxic Boost" and attacker.status in (Status.POISON, Status.TOXIC):
                if cat == "Physical":
                    dmg = int(dmg * 1.5)
            elif attacker.ability == "Flare Boost" and attacker.status == Status.BURN:
                if cat == "Special":
                    dmg = int(dmg * 1.5)
            if attacker.ability == "Solar Power" and self.weather == Weather.SUN:
                if cat == "Special":
                    dmg = int(dmg * 1.5)
            if attacker.ability == "Flower Gift" and self.weather == Weather.SUN:
                if cat == "Physical":
                    dmg = int(dmg * 1.5)

            if defender.ability == "Marvel Scale" and defender.status != Status.NONE:
                if cat == "Physical":
                    dmg = max(1, dmg * 2 // 3)

            if defender.ability == "Heatproof" and move_type == "Fire":
                dmg //= 2

            if defender.ability == "Dry Skin" and move_type == "Fire":
                dmg = int(dmg * 1.25)

            if defender.ability == "Multiscale" and defender.hp == defender.max_hp:
                dmg //= 2

            if defender.ability == "Flower Gift" and self.weather == Weather.SUN:
                if cat == "Special":
                    dmg = max(1, dmg * 2 // 3)

        # ---- Screen reduction ----
        defender_side = (self.player_side if defender is self.player
                         else self.boss_side)
        if cat == "Physical" and defender_side.has_reflect:
            if self.doubles:
                dmg = int(dmg * 2 / 3)
            else:
                dmg //= 2
        elif cat == "Special" and defender_side.has_light_screen:
            if self.doubles:
                dmg = int(dmg * 2 / 3)
            else:
                dmg //= 2

        # ---- Weather boost ----
        if self.weather == Weather.RAIN:
            if move_type == "Water":
                dmg = int(dmg * 1.5)
            elif move_type == "Fire":
                dmg //= 2
        elif self.weather == Weather.SUN:
            if move_type == "Fire":
                dmg = int(dmg * 1.5)
            elif move_type == "Water":
                dmg //= 2

        # ---- Low-HP STAB boost abilities (1.5× when HP ≤ 33%) ----
        if GEN.has_abilities and attacker.hp_fraction <= 1 / 3:
            _STAB_BOOST_ABILITIES = {
                "Overgrow": "Grass", "Blaze": "Fire",
                "Torrent": "Water", "Swarm": "Bug",
            }
            boost_type = _STAB_BOOST_ABILITIES.get(attacker.ability)
            if boost_type and move_type == boost_type:
                dmg = int(dmg * 1.5)

        # ---- Mid-battle level-up damage multiplier ----
        if attacker.damage_mult != 1.0:
            dmg = int(dmg * attacker.damage_mult)

        return max(1, dmg) if base_max > 0 else 0

    def apply_damage(self, defender: FighterState, dmg: int,
                     move_type: str = "", attacker: FighterState = None) -> int:
        """Apply damage to defender, handling abilities/items that grant immunity."""
        pre_hp = defender.hp

        # ---- Ability-based immunities (Gen 3+) ----
        if GEN.has_abilities and move_type and dmg > 0:
            if defender.ability == "Levitate" and move_type == "Ground":
                return 0
            if defender.ability == "Flash Fire" and move_type == "Fire":
                if attacker:
                    attacker.stages["spa"] = min(6, attacker.stages.get("spa", 0) + 1)
                return 0
            if defender.ability in ("Water Absorb", "Dry Skin") and move_type == "Water":
                defender.hp = min(defender.max_hp, defender.hp + defender.max_hp // 4)
                return 0
            if defender.ability in ("Volt Absorb", "Motor Drive") and move_type == "Electric":
                if defender.ability == "Volt Absorb":
                    defender.hp = min(defender.max_hp, defender.hp + defender.max_hp // 4)
                else:
                    self.apply_stat_change(defender, "spe", 1)
                return 0
            if defender.ability == "Sap Sipper" and move_type == "Grass" and GEN.generation >= 5:
                self.apply_stat_change(defender, "atk", 1)
                return 0
            if defender.ability == "Lightning Rod" and move_type == "Electric":
                self.apply_stat_change(defender, "spa", 1)
                return 0
            if defender.ability == "Storm Drain" and move_type == "Water" and GEN.generation >= 5:
                self.apply_stat_change(defender, "spa", 1)
                return 0

        # Air Balloon: immune to Ground-type moves (Gen 5+)
        if (move_type == "Ground" and defender.item == "Air Balloon"
                and GEN.generation >= 5):
            return 0

        was_full = (defender.hp == defender.max_hp)
        defender.hp = max(0, defender.hp - dmg)

        # Focus Sash: survive at 1 HP when hit from full (Gen 4+)
        if defender.hp == 0 and was_full:
            if defender.item == "Focus Sash":
                defender.hp = 1
                defender.item = ""
            elif (GEN.has_abilities and GEN.generation >= 5
                  and defender.ability == "Sturdy"):
                defender.hp = 1

        return pre_hp - defender.hp

    def roll_multi_hit(self, move: dict) -> int:
        """Determine how many hits a multi-hit move lands."""
        effect = move.get("effect", "")
        info = MULTI_HIT_EFFECTS.get(effect)
        if not info:
            return 1
        fixed, lo, hi = info
        if fixed is not None:
            return fixed
        if GEN.generation >= 5:
            r = random.random()
            if r < 0.35:
                return 2
            elif r < 0.70:
                return 3
            elif r < 0.85:
                return 4
            else:
                return 5
        else:
            return random.randint(lo, hi)

    def check_crit(self, attacker: FighterState, move: dict) -> bool:
        """Roll for critical hit."""
        effect = move.get("effect", "")
        high_crit = effect in (
            "EFFECT_HIGH_CRITICAL", "EFFECT_POISON_TAIL",
            "EFFECT_BLAZE_KICK",
        )
        if GEN.has_abilities and attacker.ability == "Super Luck":
            high_crit = True
        if attacker.item == "Scope Lens":
            high_crit = True
        if attacker.focus_energy:
            high_crit = True

        base_speed = 0
        if GEN.generation <= 2:
            base_speed = _estimate_base_stat(attacker, "spe")

        rate = GEN.crit_rate(base_speed=base_speed, high_crit=high_crit)
        return random.random() < rate

    # -----------------------------------------------------------------------
    #  End-of-turn processing
    # -----------------------------------------------------------------------

    def process_end_of_turn(self):
        """Run all end-of-turn effects in correct order."""
        for fighter in (self.player, self.boss):
            if not fighter.alive:
                continue

            # Weather damage
            self.apply_weather_damage(fighter)

            # Status damage (burn, poison, toxic)
            self.apply_end_of_turn_status(fighter)

            # Leech Seed
            if fighter is self.player:
                self.apply_leech_seed(self.player, self.boss)
            else:
                self.apply_leech_seed(self.boss, self.player)

            # Held item recovery (Leftovers)
            if fighter.alive and fighter.item == "Leftovers":
                heal = max(1, fighter.max_hp // 16)
                fighter.hp = min(fighter.max_hp, fighter.hp + heal)

            # Berry consumption
            if fighter.alive and fighter.hp <= fighter.max_hp // 2:
                if fighter.item == "Sitrus Berry":
                    fighter.hp = min(fighter.max_hp, fighter.hp + 30)
                    fighter.item = ""
                elif fighter.item == "Oran Berry":
                    fighter.hp = min(fighter.max_hp, fighter.hp + 10)
                    fighter.item = ""

            # Curse damage (Ghost Curse)
            if fighter.cursed and fighter.alive:
                dmg = max(1, fighter.max_hp // 4)
                fighter.hp = max(0, fighter.hp - dmg)

            # Trapping damage (Wrap/Bind/Fire Spin etc.)
            if fighter.trap_turns > 0 and fighter.alive:
                trap_dmg = max(1, fighter.max_hp // 16)
                fighter.hp = max(0, fighter.hp - trap_dmg)
                fighter.trap_turns -= 1
                if fighter.trap_turns <= 0:
                    fighter.trapped = False

            # ---- End-of-turn ability effects ----
            if GEN.has_abilities and fighter.alive:
                if fighter.ability == "Solar Power" and self.weather == Weather.SUN:
                    drain = max(1, fighter.max_hp // 8)
                    fighter.hp = max(0, fighter.hp - drain)
                elif fighter.ability == "Dry Skin":
                    if self.weather == Weather.SUN:
                        drain = max(1, fighter.max_hp // 8)
                        fighter.hp = max(0, fighter.hp - drain)
                    elif self.weather == Weather.RAIN:
                        heal = max(1, fighter.max_hp // 8)
                        fighter.hp = min(fighter.max_hp, fighter.hp + heal)
                elif fighter.ability == "Rain Dish" and self.weather == Weather.RAIN:
                    heal = max(1, fighter.max_hp // 16)
                    fighter.hp = min(fighter.max_hp, fighter.hp + heal)
                elif fighter.ability == "Ice Body" and self.weather == Weather.HAIL:
                    heal = max(1, fighter.max_hp // 16)
                    fighter.hp = min(fighter.max_hp, fighter.hp + heal)

            # Yawn → sleep next turn
            if fighter.yawned:
                fighter.yawned = False
                self.try_inflict_status(fighter, Status.SLEEP)

        # Decay screens
        self.decay_screens(self.player_side)
        self.decay_screens(self.boss_side)

        # Decay weather
        self.decay_weather()

        # Clear protect
        self.player.protect = False
        self.boss.protect = False

        # Decay encore / taunt
        for fighter in (self.player, self.boss):
            if fighter.encore_turns > 0:
                fighter.encore_turns -= 1
            if fighter.taunt_turns > 0:
                fighter.taunt_turns -= 1

    # -----------------------------------------------------------------------
    #  Speed priority
    # -----------------------------------------------------------------------

    def get_move_order(self, player_move: dict, boss_move: dict,
                       ) -> list[str]:
        """Determine who moves first. Returns ['player','boss'] or vice versa."""
        p_pri = player_move.get("priority", 0)
        b_pri = boss_move.get("priority", 0)
        if p_pri != b_pri:
            return ["player", "boss"] if p_pri > b_pri else ["boss", "player"]

        p_speed = self._effective_speed(self.player)
        b_speed = self._effective_speed(self.boss)

        if p_speed != b_speed:
            return ["player", "boss"] if p_speed > b_speed else ["boss", "player"]

        if random.random() < 0.5:
            return ["player", "boss"]
        return ["boss", "player"]

    def _effective_speed(self, fighter: FighterState) -> int:
        """Compute effective speed including stages, paralysis, items, etc."""
        base = _estimate_base_stat(fighter, "spe")
        spd = self.effective_stat(fighter, "spe", base)
        if fighter.status == Status.PARALYSIS:
            spd //= GEN.paralysis_speed_divisor
        if fighter.item == "Choice Scarf":
            spd = int(spd * 1.5)
        if GEN.has_abilities:
            if fighter.ability == "Swift Swim" and self.weather == Weather.RAIN:
                spd *= 2
            elif fighter.ability == "Chlorophyll" and self.weather == Weather.SUN:
                spd *= 2
            elif fighter.ability == "Sand Rush" and self.weather == Weather.SANDSTORM:
                spd *= 2
            elif fighter.ability == "Quick Feet" and fighter.status != Status.NONE:
                spd = int(spd * 1.5)
            elif fighter.ability == "Unburden" and not fighter.item:
                spd *= 2
        return spd

    # -----------------------------------------------------------------------
    #  Trainer item usage
    # -----------------------------------------------------------------------

    def use_trainer_item(self, fighter: FighterState,
                         items: list[str]) -> Optional[str]:
        """Check if the trainer AI would use a healing item.
        Returns the item name used (removing it from the list) or None.
        """
        if not items or not fighter.alive:
            return None

        hp_pct = fighter.hp_fraction

        for i, item in enumerate(items):
            should_use = False
            heal_amount = 0

            if item == "Full Restore":
                if hp_pct <= 0.25 or fighter.status != Status.NONE:
                    should_use = True
                    heal_amount = fighter.max_hp
                    fighter.status = Status.NONE
                    fighter.toxic_counter = 0
                    fighter.confusion_turns = 0
                    fighter.sleep_turns = 0
            elif item == "Hyper Potion":
                if hp_pct <= 0.25:
                    should_use = True
                    heal_amount = 200
            elif item == "Super Potion":
                if hp_pct <= 0.25:
                    should_use = True
                    heal_amount = 50
            elif item == "Potion":
                if hp_pct <= 0.25:
                    should_use = True
                    heal_amount = 20

            if should_use:
                fighter.hp = min(fighter.max_hp, fighter.hp + heal_amount)
                items.pop(i)
                return item

        return None

    # -----------------------------------------------------------------------
    #  Snapshot for timeline tracking
    # -----------------------------------------------------------------------

    def snapshot(self) -> dict:
        """Capture current state as a simple dict for timeline recording."""
        return {
            "turn": self.turn,
            "player_hp": self.player.hp,
            "player_max_hp": self.player.max_hp,
            "player_species": self.player.species,
            "player_status": self.player.status.name,
            "boss_hp": self.boss.hp,
            "boss_max_hp": self.boss.max_hp,
            "boss_species": self.boss.species,
            "boss_status": self.boss.status.name,
            "weather": self.weather.name,
        }
