"""Status effect processors and move effect application.

Handles status infliction, end-of-turn status damage, pre-move checks
(paralysis, sleep, confusion, freeze, flinch), and secondary move effects.
"""

from __future__ import annotations

import random

from analysis.battle.battle_state.types import (
    HITS_FLYING,
    HITS_UNDERGROUND,
    HITS_UNDERWATER,
    FieldSide,
    FighterState,
    Status,
    Weather,
)


# ---------------------------------------------------------------------------
#  Status infliction
# ---------------------------------------------------------------------------

# Berry cures: status → berry name
_STATUS_CURE_BERRIES = {
    Status.SLEEP: "Chesto Berry",
    Status.PARALYSIS: "Cheri Berry",
    Status.BURN: "Rawst Berry",
    Status.POISON: "Pecha Berry",
    Status.TOXIC: "Pecha Berry",
    Status.FREEZE: "Aspear Berry",
}


def try_inflict_status(state, target: FighterState, status: Status,
                       source_ability: str = "") -> bool:
    """Attempt to inflict a primary status.  Returns True if successful."""
    from core.gen_mechanics import GEN

    if target.status != Status.NONE:
        return False

    # Type immunities
    if status == Status.POISON or status == Status.TOXIC:
        if "Poison" in target.types or "Steel" in target.types:
            return False
        if GEN.has_abilities and target.ability == "Immunity":
            return False
    if status == Status.BURN:
        if "Fire" in target.types:
            return False
        if GEN.has_abilities and target.ability == "Water Veil":
            return False
    if status == Status.PARALYSIS:
        if GEN.has_abilities and target.ability == "Limber":
            return False
    if status == Status.FREEZE:
        if "Ice" in target.types:
            return False
        if GEN.has_abilities and target.ability == "Magma Armor":
            return False
    if status == Status.SLEEP:
        if GEN.has_abilities and (target.ability == "Insomnia" or target.ability == "Vital Spirit"):
            return False

    # Safeguard blocks
    target_side = state.boss_side if target is state.boss else state.player_side
    if target_side.safeguard_turns > 0:
        return False

    target.status = status
    if status == Status.SLEEP:
        target.sleep_turns = random.randint(*GEN.sleep_turns)
    if status == Status.TOXIC:
        target.toxic_counter = 1

    # Berry cures: Lum cures any status, type-specific berries cure one
    if target.item == "Lum Berry":
        target.status = Status.NONE
        target.sleep_turns = 0
        target.toxic_counter = 0
        target.item = ""
        return False
    cure_berry = _STATUS_CURE_BERRIES.get(status)
    if cure_berry and target.item == cure_berry:
        target.status = Status.NONE
        target.sleep_turns = 0
        target.toxic_counter = 0
        target.item = ""
        return False

    return True


# ---------------------------------------------------------------------------
#  Per-turn status damage
# ---------------------------------------------------------------------------

def apply_end_of_turn_status(state, fighter: FighterState) -> int:
    """Apply end-of-turn status damage. Returns damage dealt."""
    from core.gen_mechanics import GEN

    if not fighter.alive:
        return 0
    dmg = 0
    if fighter.status == Status.BURN:
        dmg = max(1, fighter.max_hp // GEN.burn_hp_divisor)
        if GEN.has_abilities and fighter.ability == "Heatproof":
            dmg = max(1, dmg // 2)
        fighter.hp = max(0, fighter.hp - dmg)
    elif fighter.status == Status.POISON:
        if GEN.has_abilities and fighter.ability == "Poison Heal":
            heal = max(1, fighter.max_hp // 8)
            fighter.hp = min(fighter.max_hp, fighter.hp + heal)
            return 0
        dmg = max(1, fighter.max_hp // GEN.poison_hp_divisor)
        fighter.hp = max(0, fighter.hp - dmg)
    elif fighter.status == Status.TOXIC:
        if GEN.has_abilities and fighter.ability == "Poison Heal":
            heal = max(1, fighter.max_hp // 8)
            fighter.hp = min(fighter.max_hp, fighter.hp + heal)
            return 0
        dmg = max(1, (fighter.max_hp * fighter.toxic_counter) // GEN.toxic_divisor)
        fighter.hp = max(0, fighter.hp - dmg)
        fighter.toxic_counter = min(GEN.toxic_max_counter, fighter.toxic_counter + 1)
    return dmg


# ---------------------------------------------------------------------------
#  Pre-move checks  (paralysis, sleep, confusion, freeze, flinch)
# ---------------------------------------------------------------------------

def check_can_move(state, fighter: FighterState) -> bool:
    """Check if the fighter can act this turn.  Returns True if can move."""
    from core.gen_mechanics import GEN

    # Flinch
    if fighter.flinch:
        fighter.flinch = False
        if not GEN.has_abilities or fighter.ability != "Inner Focus":
            return False

    # Freeze
    if fighter.status == Status.FREEZE:
        if random.random() < GEN.freeze_thaw_chance:
            fighter.status = Status.NONE
        else:
            return False

    # Sleep
    if fighter.status == Status.SLEEP:
        fighter.sleep_turns -= 1
        if fighter.sleep_turns <= 0:
            fighter.status = Status.NONE
            return True
        return False

    # Paralysis
    if fighter.status == Status.PARALYSIS:
        if random.random() < GEN.paralysis_skip_chance:
            return False

    # Infatuation
    if fighter.infatuated:
        if random.random() < 0.5:
            return False

    # Confusion
    if fighter.confusion_turns > 0:
        fighter.confusion_turns -= 1
        if random.random() < 0.5:
            self_dmg = _confusion_damage(state, fighter)
            fighter.hp = max(0, fighter.hp - self_dmg)
            return False

    return True


def _confusion_damage(state, fighter: FighterState) -> int:
    """Calculate confusion self-hit damage (40 BP physical, no type)."""
    level = fighter.level
    atk = state.effective_stat(fighter, "atk", _estimate_base_stat(fighter, "atk"))
    defense = state.effective_stat(fighter, "def", _estimate_base_stat(fighter, "def"))
    dmg = ((2 * level / 5 + 2) * 40 * atk / defense) / 50 + 2
    dmg = int(dmg * random.uniform(0.85, 1.0))
    return max(1, dmg)


# ---------------------------------------------------------------------------
#  Confusion berry cure
# ---------------------------------------------------------------------------

_CONFUSE_CURE_ITEMS = {"Persim Berry", "Lum Berry"}


def _try_cure_confusion_berry(fighter: FighterState):
    """Check if the fighter's held item cures confusion, and consume it if so."""
    if fighter.item in _CONFUSE_CURE_ITEMS and fighter.confusion_turns > 0:
        fighter.confusion_turns = 0
        fighter.item = ""


# ---------------------------------------------------------------------------
#  Move effect application
# ---------------------------------------------------------------------------

def apply_move_effects(state, attacker: FighterState,
                       defender: FighterState, move: dict,
                       damage_dealt: int):
    """Apply secondary effects of a move after damage."""
    from core.gen_mechanics import GEN

    effect = move.get("effect", "")
    chance = move.get("secondary_chance", 0)

    # Determine if secondary effect procs
    if chance > 0 and chance < 100:
        if random.randint(1, 100) > chance:
            return
        if GEN.has_abilities and defender.ability == "Shield Dust":
            return

    # ---- Status-inflicting attacks ----
    status_effects = {
        "EFFECT_PARALYZE_HIT": Status.PARALYSIS,
        "EFFECT_POISON_HIT": Status.POISON,
        "EFFECT_BURN_HIT": Status.BURN,
        "EFFECT_FREEZE_HIT": Status.FREEZE,
        "EFFECT_TRI_ATTACK": None,
        "EFFECT_BLAZE_KICK": Status.BURN,
        "EFFECT_POISON_TAIL": Status.POISON,
    }
    if effect in status_effects:
        if effect == "EFFECT_TRI_ATTACK":
            choice = random.choice([Status.BURN, Status.FREEZE, Status.PARALYSIS])
            state.try_inflict_status(defender, choice)
        else:
            state.try_inflict_status(defender, status_effects[effect])

    # ---- Pure status moves ----
    if effect == "EFFECT_SLEEP":
        state.try_inflict_status(defender, Status.SLEEP)
    elif effect == "EFFECT_POISON":
        state.try_inflict_status(defender, Status.POISON)
    elif effect == "EFFECT_TOXIC":
        state.try_inflict_status(defender, Status.TOXIC)
    elif effect == "EFFECT_PARALYZE":
        state.try_inflict_status(defender, Status.PARALYSIS)
    elif effect == "EFFECT_WILL_O_WISP":
        state.try_inflict_status(defender, Status.BURN)
    elif effect == "EFFECT_YAWN":
        defender.yawned = True

    # ---- Stat lowering hits ----
    if effect == "EFFECT_SPEED_DOWN_HIT":
        state.apply_stat_change(defender, "spe", -1)
    elif effect == "EFFECT_ATTACK_DOWN_HIT":
        state.apply_stat_change(defender, "atk", -1)
    elif effect == "EFFECT_DEFENSE_DOWN_HIT":
        state.apply_stat_change(defender, "def", -1)
    elif effect == "EFFECT_SPECIAL_ATTACK_DOWN_HIT":
        state.apply_stat_change(defender, "spa", -1)
    elif effect == "EFFECT_SPECIAL_DEFENSE_DOWN_HIT":
        state.apply_stat_change(defender, "spd", -1)
    elif effect == "EFFECT_SPECIAL_DEFENSE_DOWN_HIT_2":
        state.apply_stat_change(defender, "spd", -2)
    elif effect == "EFFECT_ACCURACY_DOWN_HIT":
        state.apply_stat_change(defender, "accuracy", -1)
    elif effect == "EFFECT_EVASION_DOWN_HIT":
        state.apply_stat_change(defender, "evasion", -1)

    # ---- Self-boosting attacks ----
    if effect in ("EFFECT_ATTACK_UP_HIT",):
        state.apply_stat_change(attacker, "atk", 1)
    elif effect == "EFFECT_DEFENSE_UP_HIT":
        state.apply_stat_change(attacker, "def", 1)
    elif effect == "EFFECT_ALL_STATS_UP_HIT":
        for s in ("atk", "def", "spa", "spd", "spe"):
            state.apply_stat_change(attacker, s, 1)

    # ---- Flinch ----
    flinch_effects = {
        "EFFECT_FLINCH_HIT", "EFFECT_TWISTER",
        "EFFECT_SNORE", "EFFECT_FAKE_OUT",
        "EFFECT_FLINCH_MINIMIZE_HIT",
    }
    if effect in flinch_effects:
        defender.flinch = True

    # ---- Poison Fang: toxic (bad poison) ----
    if effect == "EFFECT_POISON_FANG":
        state.try_inflict_status(defender, Status.TOXIC)

    # ---- Absorb / drain ----
    if effect in ("EFFECT_ABSORB",):
        heal = max(1, damage_dealt // 2)
        attacker.hp = min(attacker.max_hp, attacker.hp + heal)

    # ---- Recoil ----
    if effect in ("EFFECT_RECOIL",):
        recoil = max(1, damage_dealt // 4)
        attacker.hp = max(0, attacker.hp - recoil)
    elif effect in ("EFFECT_DOUBLE_EDGE",):
        recoil = max(1, damage_dealt // 3)
        attacker.hp = max(0, attacker.hp - recoil)

    # ---- Rampage end: apply confusion ----
    if attacker.rampage_turns > 0:
        attacker.rampage_turns -= 1
        if attacker.rampage_turns <= 0:
            attacker.confusion_turns = random.randint(*GEN.confusion_turns)
            attacker.rampage_move = None

    # ---- Reflect / Light Screen / Safeguard ----
    attacker_side = (state.player_side if attacker is state.player
                     else state.boss_side)
    if effect == "EFFECT_REFLECT":
        attacker_side.reflect_turns = GEN.screen_duration
    elif effect == "EFFECT_LIGHT_SCREEN":
        attacker_side.light_screen_turns = GEN.screen_duration
    elif effect == "EFFECT_SAFEGUARD":
        attacker_side.safeguard_turns = GEN.screen_duration

    # ---- Stat boosting moves ----
    boost_map = {
        "EFFECT_ATTACK_UP": ("atk", 1),
        "EFFECT_DEFENSE_UP": ("def", 1),
        "EFFECT_SPEED_UP": ("spe", 1),
        "EFFECT_SPECIAL_ATTACK_UP": ("spa", 1),
        "EFFECT_SPECIAL_DEFENSE_UP": ("spd", 1),
        "EFFECT_ACCURACY_UP": ("accuracy", 1),
        "EFFECT_EVASION_UP": ("evasion", 1),
        "EFFECT_ATTACK_UP_2": ("atk", 2),
        "EFFECT_DEFENSE_UP_2": ("def", 2),
        "EFFECT_SPEED_UP_2": ("spe", 2),
        "EFFECT_SPECIAL_ATTACK_UP_2": ("spa", 2),
        "EFFECT_SPECIAL_DEFENSE_UP_2": ("spd", 2),
        "EFFECT_EVASION_UP_2": ("evasion", 2),
        "EFFECT_MINIMIZE": ("evasion", 1),
    }
    if effect in boost_map:
        stat, amount = boost_map[effect]
        state.apply_stat_change(attacker, stat, amount)

    # ---- Stat-lowering pure moves ----
    lower_map = {
        "EFFECT_ATTACK_DOWN": ("atk", -1),
        "EFFECT_DEFENSE_DOWN": ("def", -1),
        "EFFECT_SPEED_DOWN": ("spe", -1),
        "EFFECT_SPECIAL_ATTACK_DOWN": ("spa", -1),
        "EFFECT_SPECIAL_DEFENSE_DOWN": ("spd", -1),
        "EFFECT_ACCURACY_DOWN": ("accuracy", -1),
        "EFFECT_EVASION_DOWN": ("evasion", -1),
        "EFFECT_ATTACK_DOWN_2": ("atk", -2),
        "EFFECT_DEFENSE_DOWN_2": ("def", -2),
        "EFFECT_SPEED_DOWN_2": ("spe", -2),
        "EFFECT_SPECIAL_ATTACK_DOWN_2": ("spa", -2),
        "EFFECT_SPECIAL_DEFENSE_DOWN_2": ("spd", -2),
    }
    if effect in lower_map:
        stat, amount = lower_map[effect]
        state.apply_stat_change(defender, stat, amount)

    # ---- Multi-stat moves ----
    if effect == "EFFECT_CALM_MIND":
        state.apply_stat_change(attacker, "spa", 1)
        state.apply_stat_change(attacker, "spd", 1)
    elif effect == "EFFECT_DRAGON_DANCE":
        state.apply_stat_change(attacker, "atk", 1)
        state.apply_stat_change(attacker, "spe", 1)
    elif effect == "EFFECT_BULK_UP":
        state.apply_stat_change(attacker, "atk", 1)
        state.apply_stat_change(attacker, "def", 1)
    elif effect == "EFFECT_COSMIC_POWER":
        state.apply_stat_change(attacker, "def", 1)
        state.apply_stat_change(attacker, "spd", 1)
    elif effect == "EFFECT_CURSE":
        if "Ghost" in attacker.types:
            attacker.hp = max(0, attacker.hp - attacker.max_hp // 2)
            defender.cursed = True
        else:
            state.apply_stat_change(attacker, "atk", 1)
            state.apply_stat_change(attacker, "def", 1)
            state.apply_stat_change(attacker, "spe", -1)

    # ---- Leech Seed ----
    if effect == "EFFECT_LEECH_SEED":
        if "Grass" not in defender.types:
            defender.seeded = True

    # ---- Confuse ----
    if effect == "EFFECT_CONFUSE":
        if defender.confusion_turns <= 0:
            if not GEN.has_abilities or defender.ability != "Own Tempo":
                defender.confusion_turns = random.randint(*GEN.confusion_turns)
                _try_cure_confusion_berry(defender)
    if effect == "EFFECT_SWAGGER":
        state.apply_stat_change(defender, "atk", 2)
        if defender.confusion_turns <= 0:
            if not GEN.has_abilities or defender.ability != "Own Tempo":
                defender.confusion_turns = random.randint(*GEN.confusion_turns)
                _try_cure_confusion_berry(defender)
    if effect == "EFFECT_FLATTER":
        state.apply_stat_change(defender, "spa", 1)
        if defender.confusion_turns <= 0:
            if not GEN.has_abilities or defender.ability != "Own Tempo":
                defender.confusion_turns = random.randint(*GEN.confusion_turns)
                _try_cure_confusion_berry(defender)

    # ---- Spikes ----
    if effect == "EFFECT_SPIKES":
        defender_side = (state.player_side if defender is state.player
                         else state.boss_side)
        defender_side.spikes = min(GEN.spikes_max_layers, defender_side.spikes + 1)

    # ---- Stealth Rock (Gen 4+) ----
    if effect == "EFFECT_STEALTH_ROCK" and GEN.generation >= 4:
        defender_side = (state.player_side if defender is state.player
                         else state.boss_side)
        defender_side.stealth_rock = True

    # ---- Toxic Spikes (Gen 4+) ----
    if effect == "EFFECT_TOXIC_SPIKES" and GEN.generation >= 4:
        defender_side = (state.player_side if defender is state.player
                         else state.boss_side)
        defender_side.toxic_spikes = min(2, defender_side.toxic_spikes + 1)

    # ---- Rapid Spin ----
    if effect == "EFFECT_RAPID_SPIN":
        attacker_side = (state.player_side if attacker is state.player
                         else state.boss_side)
        attacker_side.spikes = 0
        attacker_side.stealth_rock = False
        attacker_side.toxic_spikes = 0
        attacker.seeded = False
        attacker.trapped = False
        attacker.trap_turns = 0

    # ---- Weather ----
    if effect == "EFFECT_RAIN_DANCE":
        state.weather = Weather.RAIN
        state.weather_turns = GEN.weather_move_duration
    elif effect == "EFFECT_SUNNY_DAY":
        state.weather = Weather.SUN
        state.weather_turns = GEN.weather_move_duration
    elif effect == "EFFECT_SANDSTORM":
        state.weather = Weather.SANDSTORM
        state.weather_turns = GEN.weather_move_duration
    elif effect == "EFFECT_HAIL":
        state.weather = Weather.HAIL
        state.weather_turns = GEN.weather_move_duration

    # ---- Protect ----
    if effect == "EFFECT_PROTECT":
        attacker.protect = True

    # ---- Focus Energy ----
    if effect == "EFFECT_FOCUS_ENERGY":
        attacker.focus_energy = True

    # ---- Attract / Infatuation ----
    if effect == "EFFECT_ATTRACT":
        if not defender.infatuated:
            if not GEN.has_abilities or defender.ability != "Oblivious":
                defender.infatuated = True

    # ---- Phazing (Roar / Whirlwind) ----
    if effect == "EFFECT_ROAR":
        defender.reset_volatile()
        chip = max(1, defender.max_hp // 8)
        defender.hp = max(0, defender.hp - chip)

    # ---- Mean Look / Spider Web / Trap ----
    if effect == "EFFECT_MEAN_LOOK":
        defender.trapped = True
    elif effect == "EFFECT_TRAP":
        defender.trapped = True
        defender.trap_turns = random.randint(2, 5)

    # ---- Taunt ----
    if effect == "EFFECT_TAUNT":
        defender.taunt_turns = 2

    # ---- Encore ----
    if effect == "EFFECT_ENCORE":
        defender.encore_turns = random.randint(2, 6)

    # ---- Healing (self-targeting) ----
    heal_moves = {
        "EFFECT_SOFTBOILED", "EFFECT_RECOVER", "EFFECT_REST",
        "EFFECT_MOONLIGHT", "EFFECT_MORNING_SUN", "EFFECT_SYNTHESIS",
    }
    if effect in heal_moves:
        if effect == "EFFECT_REST":
            attacker.hp = attacker.max_hp
            attacker.status = Status.SLEEP
            attacker.sleep_turns = GEN.rest_sleep_turns
        else:
            heal = attacker.max_hp // 2
            if effect in ("EFFECT_MOONLIGHT", "EFFECT_MORNING_SUN",
                          "EFFECT_SYNTHESIS"):
                if state.weather == Weather.SUN:
                    heal = (attacker.max_hp * 2) // 3
                elif state.weather != Weather.NONE:
                    heal = attacker.max_hp // 4
            attacker.hp = min(attacker.max_hp, attacker.hp + heal)


# ---------------------------------------------------------------------------
#  Helper: estimate base stat (shared with state.py)
# ---------------------------------------------------------------------------

# Stat estimation cache: species -> {stat_name: base_value}
_BASE_STATS_CACHE: dict[str, dict[str, int]] = {}

# Stat name → index in SPECIES_DATA tuple
_STAT_INDEX = {"hp": 0, "atk": 1, "def": 2, "spa": 3, "spd": 4, "spe": 5}


def _estimate_base_stat(fighter: FighterState, stat: str) -> int:
    """Look up a base stat for *fighter.species*."""
    # 1. Explicit cache
    cache = _BASE_STATS_CACHE.get(fighter.species)
    if cache and stat in cache:
        return cache[stat]

    # 2. Auto-lookup from SPECIES_DATA
    idx = _STAT_INDEX.get(stat)
    if idx is not None:
        try:
            from core.pokemon_data import SPECIES_DATA
            sp = SPECIES_DATA.get(fighter.species)
            if sp and len(sp) > 1 and len(sp[1]) > idx:
                return sp[1][idx]
        except ImportError:
            pass

    # 3. Fallback
    import warnings
    warnings.warn(
        f"[battle_state] No base stat for {fighter.species}.{stat} — "
        f"using rough estimate. Call load_base_stats() at startup.",
        stacklevel=2,
    )
    return int(fighter.level * 2.2) + 10


def load_base_stats(species_data: dict[str, dict]):
    """Load base stats cache from species data for better stat estimates."""
    _BASE_STATS_CACHE.clear()
    _BASE_STATS_CACHE.update(species_data)
