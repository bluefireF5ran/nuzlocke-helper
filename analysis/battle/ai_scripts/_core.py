"""Battle AI script translation — score-based move selection (moved from ai_scripts.py).

Direct translation from pokefirered's battle_ai_scripts.s and
battle_ai_script_commands.c into Python.  Each function corresponds
to one of the 10 AI script entry points.  Trainers run scripts
selected by their ai_flags bitmap.

Score system:
  - Each move starts at score 100
  - Scripts add/subtract from score
  - Move(s) with max score are chosen; ties broken randomly
  - Moves with 0 PP get score 0 (excluded)

Ability and type-split checks are generation-aware via GEN.
"""

from __future__ import annotations

import random
from analysis.battle.battle_state import BattleState, FighterState, Status, Weather
from core.gen_mechanics import GEN

# -------------------------------------------------------------------------
#  Constants
# -------------------------------------------------------------------------

AI_FLAG_CHECK_BAD_MOVE       = 1 << 0
AI_FLAG_CHECK_VIABILITY      = 1 << 1
AI_FLAG_TRY_TO_FAINT         = 1 << 2
AI_FLAG_SETUP_FIRST_TURN     = 1 << 3
AI_FLAG_RISKY                = 1 << 4
AI_FLAG_PREFER_STRONGEST     = 1 << 5
AI_FLAG_PREFER_BATON_PASS    = 1 << 6
AI_FLAG_DOUBLE_BATTLE        = 1 << 7
AI_FLAG_HP_AWARE             = 1 << 8

# Gen 3 type → physical/special split
PHYSICAL_TYPES = frozenset([
    "Normal", "Fighting", "Poison", "Ground", "Flying",
    "Rock", "Bug", "Ghost", "Steel",
])
SPECIAL_TYPES = frozenset([
    "Fire", "Water", "Grass", "Electric", "Psychic",
    "Ice", "Dragon", "Dark",
])

# Move effects that are "discouraged" for power comparison
DISCOURAGED_EFFECTS = frozenset([
    "EFFECT_EXPLOSION", "EFFECT_DREAM_EATER", "EFFECT_RAZOR_WIND",
    "EFFECT_SKY_ATTACK", "EFFECT_RECHARGE", "EFFECT_SKULL_BASH",
    "EFFECT_SOLAR_BEAM", "EFFECT_SPIT_UP", "EFFECT_FOCUS_PUNCH",
    "EFFECT_SUPERPOWER", "EFFECT_ERUPTION", "EFFECT_OVERHEAT",
])

# Setup/status effects for SETUP_FIRST_TURN script
SETUP_EFFECTS = frozenset([
    "EFFECT_ATTACK_UP", "EFFECT_DEFENSE_UP", "EFFECT_SPEED_UP",
    "EFFECT_SPECIAL_ATTACK_UP", "EFFECT_SPECIAL_DEFENSE_UP",
    "EFFECT_ACCURACY_UP", "EFFECT_EVASION_UP",
    "EFFECT_ATTACK_UP_2", "EFFECT_DEFENSE_UP_2", "EFFECT_SPEED_UP_2",
    "EFFECT_SPECIAL_ATTACK_UP_2", "EFFECT_SPECIAL_DEFENSE_UP_2",
    "EFFECT_EVASION_UP_2",
    "EFFECT_SWORDS_DANCE", "EFFECT_DRAGON_DANCE", "EFFECT_CALM_MIND",
    "EFFECT_BULK_UP", "EFFECT_COSMIC_POWER",
    "EFFECT_LIGHT_SCREEN", "EFFECT_REFLECT", "EFFECT_SAFEGUARD",
    "EFFECT_SLEEP", "EFFECT_POISON", "EFFECT_TOXIC", "EFFECT_PARALYZE",
    "EFFECT_WILL_O_WISP", "EFFECT_CONFUSE", "EFFECT_SWAGGER",
    "EFFECT_FLATTER", "EFFECT_LEECH_SEED", "EFFECT_SPIKES",
    "EFFECT_RAIN_DANCE", "EFFECT_SUNNY_DAY", "EFFECT_SANDSTORM",
    "EFFECT_HAIL", "EFFECT_SUBSTITUTE", "EFFECT_FOCUS_ENERGY",
    "EFFECT_MINIMIZE",
])

# Risky effects for the RISKY script
RISKY_EFFECTS = frozenset([
    "EFFECT_SLEEP", "EFFECT_EXPLOSION", "EFFECT_MIRROR_MOVE",
    "EFFECT_OHKO", "EFFECT_HIGH_CRITICAL", "EFFECT_CONFUSE",
    "EFFECT_METRONOME", "EFFECT_COUNTER", "EFFECT_DESTINY_BOND",
    "EFFECT_SWAGGER", "EFFECT_ATTRACT", "EFFECT_PRESENT",
    "EFFECT_BELLY_DRUM", "EFFECT_MIRROR_COAT", "EFFECT_FOCUS_PUNCH",
    "EFFECT_REVENGE", "EFFECT_TEETER_DANCE",
])

# Sound-based moves blocked by Soundproof
SOUND_MOVES = frozenset([
    "Growl", "Roar", "Sing", "Supersonic", "Screech",
    "Snore", "Uproar", "Metal Sound", "Grass Whistle",
])

# Type effectiveness table (Gen 3)
_TYPE_CHART: dict[tuple[str, str], float] = {}


def _init_type_chart():
    """Initialize the Gen 3 type effectiveness chart."""
    if _TYPE_CHART:
        return
    # Super effective
    se = {
        ("Water", "Fire"): 2, ("Water", "Ground"): 2, ("Water", "Rock"): 2,
        ("Fire", "Grass"): 2, ("Fire", "Ice"): 2, ("Fire", "Bug"): 2, ("Fire", "Steel"): 2,
        ("Grass", "Water"): 2, ("Grass", "Ground"): 2, ("Grass", "Rock"): 2,
        ("Electric", "Water"): 2, ("Electric", "Flying"): 2,
        ("Ice", "Grass"): 2, ("Ice", "Ground"): 2, ("Ice", "Flying"): 2, ("Ice", "Dragon"): 2,
        ("Fighting", "Normal"): 2, ("Fighting", "Ice"): 2, ("Fighting", "Rock"): 2,
        ("Fighting", "Dark"): 2, ("Fighting", "Steel"): 2,
        ("Poison", "Grass"): 2,
        ("Ground", "Fire"): 2, ("Ground", "Electric"): 2, ("Ground", "Poison"): 2,
        ("Ground", "Rock"): 2, ("Ground", "Steel"): 2,
        ("Flying", "Grass"): 2, ("Flying", "Fighting"): 2, ("Flying", "Bug"): 2,
        ("Psychic", "Fighting"): 2, ("Psychic", "Poison"): 2,
        ("Bug", "Grass"): 2, ("Bug", "Psychic"): 2, ("Bug", "Dark"): 2,
        ("Rock", "Fire"): 2, ("Rock", "Ice"): 2, ("Rock", "Flying"): 2, ("Rock", "Bug"): 2,
        ("Ghost", "Ghost"): 2, ("Ghost", "Psychic"): 2,
        ("Dragon", "Dragon"): 2,
        ("Dark", "Psychic"): 2, ("Dark", "Ghost"): 2,
        ("Steel", "Ice"): 2, ("Steel", "Rock"): 2,
    }
    # Not very effective
    nve = {
        ("Water", "Water"): 0.5, ("Water", "Grass"): 0.5, ("Water", "Dragon"): 0.5,
        ("Fire", "Fire"): 0.5, ("Fire", "Water"): 0.5, ("Fire", "Rock"): 0.5, ("Fire", "Dragon"): 0.5,
        ("Grass", "Fire"): 0.5, ("Grass", "Grass"): 0.5, ("Grass", "Poison"): 0.5,
        ("Grass", "Flying"): 0.5, ("Grass", "Bug"): 0.5, ("Grass", "Dragon"): 0.5,
        ("Grass", "Steel"): 0.5,
        ("Electric", "Electric"): 0.5, ("Electric", "Grass"): 0.5, ("Electric", "Dragon"): 0.5,
        ("Ice", "Fire"): 0.5, ("Ice", "Water"): 0.5, ("Ice", "Ice"): 0.5, ("Ice", "Steel"): 0.5,
        ("Fighting", "Poison"): 0.5, ("Fighting", "Flying"): 0.5,
        ("Fighting", "Psychic"): 0.5, ("Fighting", "Bug"): 0.5,
        ("Poison", "Poison"): 0.5, ("Poison", "Ground"): 0.5,
        ("Poison", "Rock"): 0.5, ("Poison", "Ghost"): 0.5,
        ("Ground", "Grass"): 0.5, ("Ground", "Bug"): 0.5,
        ("Flying", "Electric"): 0.5, ("Flying", "Rock"): 0.5, ("Flying", "Steel"): 0.5,
        ("Psychic", "Psychic"): 0.5, ("Psychic", "Steel"): 0.5,
        ("Bug", "Fire"): 0.5, ("Bug", "Fighting"): 0.5, ("Bug", "Poison"): 0.5,
        ("Bug", "Flying"): 0.5, ("Bug", "Ghost"): 0.5, ("Bug", "Steel"): 0.5,
        ("Rock", "Fighting"): 0.5, ("Rock", "Ground"): 0.5, ("Rock", "Steel"): 0.5,
        ("Ghost", "Dark"): 0.5, ("Ghost", "Steel"): 0.5,
        ("Dragon", "Steel"): 0.5,
        ("Dark", "Fighting"): 0.5, ("Dark", "Dark"): 0.5, ("Dark", "Steel"): 0.5,
        ("Steel", "Fire"): 0.5, ("Steel", "Water"): 0.5, ("Steel", "Electric"): 0.5,
        ("Steel", "Steel"): 0.5,
    }
    # Immune
    immune = {
        ("Normal", "Ghost"): 0, ("Fighting", "Ghost"): 0,
        ("Electric", "Ground"): 0, ("Ground", "Flying"): 0,
        ("Poison", "Steel"): 0, ("Psychic", "Dark"): 0,
        ("Ghost", "Normal"): 0,
    }
    _TYPE_CHART.update(se)
    _TYPE_CHART.update(nve)
    _TYPE_CHART.update(immune)


def type_effectiveness(atk_type: str, def_types: list[str]) -> float:
    """Calculate type effectiveness multiplier."""
    _init_type_chart()
    mult = 1.0
    for dt in def_types:
        mult *= _TYPE_CHART.get((atk_type, dt), 1.0)
    return mult


def move_category(move_type: str) -> str:
    """Physical/special split — type-based for Gen 1-3, per-move for Gen 4+."""
    return GEN.get_move_category(move_type)


# -------------------------------------------------------------------------
#  Helper: estimate if move can KO
# -------------------------------------------------------------------------

def _can_faint(move: dict, defender: FighterState) -> bool:
    """Check if this move can KO the defender (using max damage estimate)."""
    dmg_max = move.get("damage_max", 0)
    if dmg_max <= 0 or move.get("power", 0) < 2:
        return False
    return dmg_max >= defender.hp


def _get_power_rank(move: dict, all_moves: list[dict]) -> str:
    """Classify move as MOST_POWERFUL, NOT_MOST_POWERFUL, or DISCOURAGED."""
    effect = move.get("effect", "")
    if effect in DISCOURAGED_EFFECTS or move.get("power", 0) <= 1:
        return "DISCOURAGED"

    my_dmg = move.get("damage_max", 0)
    for m in all_moves:
        if m is move:
            continue
        if m.get("effect", "") in DISCOURAGED_EFFECTS:
            continue
        if m.get("power", 0) <= 1:
            continue
        if m.get("damage_max", 0) > my_dmg:
            return "NOT_MOST_POWERFUL"
    return "MOST_POWERFUL"


def _hp_pct(fighter: FighterState) -> int:
    """HP percentage as integer 0-100."""
    if fighter.max_hp <= 0:
        return 0
    return (100 * fighter.hp) // fighter.max_hp


# -------------------------------------------------------------------------
#  AI Script 0: CHECK_BAD_MOVE
# -------------------------------------------------------------------------

def ai_check_bad_move(move: dict, state: BattleState,
                      all_moves: list[dict]) -> int:
    """Score adjustment for bad move filtering.  Returns delta."""
    score = 0
    effect = move.get("effect", "")
    move_type = move.get("type", "Normal")
    move_name = move.get("name", "")
    target = state.player  # AI is the boss, target is the player
    user = state.boss

    eff = type_effectiveness(move_type, target.types)

    power_rank = _get_power_rank(move, all_moves)

    # --- Type immunity / ability checks (only for non-DISCOURAGED) ---
    if power_rank != "DISCOURAGED":
        if eff == 0:
            score -= 10
        if GEN.has_abilities:
            if target.ability == "Volt Absorb" and move_type == "Electric":
                score -= 12
            if target.ability == "Water Absorb" and move_type == "Water":
                score -= 12
            if target.ability == "Flash Fire" and move_type == "Fire":
                score -= 12
            if target.ability == "Wonder Guard" and eff <= 1.0:
                score -= 10
            if target.ability == "Levitate" and move_type == "Ground":
                score -= 10

    # --- Soundproof ---
    if GEN.has_abilities and target.ability == "Soundproof" and move_name in SOUND_MOVES:
        score -= 10

    # --- Status moves ---
    if effect == "EFFECT_SLEEP":
        if GEN.has_abilities and target.ability in ("Insomnia", "Vital Spirit"):
            score -= 10
        if target.status != Status.NONE:
            score -= 10

    if effect in ("EFFECT_POISON", "EFFECT_TOXIC"):
        if "Steel" in target.types or "Poison" in target.types:
            score -= 10
        if GEN.has_abilities and target.ability == "Immunity":
            score -= 10
        if target.status != Status.NONE:
            score -= 10

    if effect == "EFFECT_PARALYZE":
        if eff == 0:
            score -= 10
        if GEN.has_abilities and target.ability == "Limber":
            score -= 10
        if target.status != Status.NONE:
            score -= 10

    if effect == "EFFECT_WILL_O_WISP":
        if GEN.has_abilities and target.ability == "Water Veil":
            score -= 10
        if target.status != Status.NONE:
            score -= 10
        if eff <= 0.5:
            score -= 10

    if effect in ("EFFECT_CONFUSE", "EFFECT_SWAGGER", "EFFECT_FLATTER"):
        if target.confusion_turns > 0:
            score -= 5
        if GEN.has_abilities and target.ability == "Own Tempo":
            score -= 10

    # --- Stat boost max checks ---
    _boost_max = {
        "EFFECT_ATTACK_UP": ("atk", 6), "EFFECT_ATTACK_UP_2": ("atk", 6),
        "EFFECT_DEFENSE_UP": ("def", 6), "EFFECT_DEFENSE_UP_2": ("def", 6),
        "EFFECT_DEFENSE_CURL": ("def", 6),
        "EFFECT_SPEED_UP": ("spe", 6), "EFFECT_SPEED_UP_2": ("spe", 6),
        "EFFECT_SPECIAL_ATTACK_UP": ("spa", 6), "EFFECT_SPECIAL_ATTACK_UP_2": ("spa", 6),
        "EFFECT_SPECIAL_DEFENSE_UP": ("spd", 6), "EFFECT_SPECIAL_DEFENSE_UP_2": ("spd", 6),
        "EFFECT_ACCURACY_UP": ("accuracy", 6), "EFFECT_ACCURACY_UP_2": ("accuracy", 6),
        "EFFECT_EVASION_UP": ("evasion", 6), "EFFECT_EVASION_UP_2": ("evasion", 6),
        "EFFECT_MINIMIZE": ("evasion", 6),
    }
    if effect in _boost_max:
        stat, mx = _boost_max[effect]
        if user.stages.get(stat, 0) >= mx:
            score -= 10

    # --- Stat drop min checks ---
    _drop_min = {
        "EFFECT_ATTACK_DOWN": "atk", "EFFECT_ATTACK_DOWN_2": "atk",
        "EFFECT_DEFENSE_DOWN": "def", "EFFECT_DEFENSE_DOWN_2": "def",
        "EFFECT_SPEED_DOWN": "spe", "EFFECT_SPEED_DOWN_2": "spe",
        "EFFECT_SPECIAL_ATTACK_DOWN": "spa", "EFFECT_SPECIAL_ATTACK_DOWN_2": "spa",
        "EFFECT_SPECIAL_DEFENSE_DOWN": "spd", "EFFECT_SPECIAL_DEFENSE_DOWN_2": "spd",
        "EFFECT_ACCURACY_DOWN": "accuracy", "EFFECT_ACCURACY_DOWN_2": "accuracy",
        "EFFECT_EVASION_DOWN": "evasion", "EFFECT_EVASION_DOWN_2": "evasion",
    }
    if effect in _drop_min:
        stat = _drop_min[effect]
        if target.stages.get(stat, 0) <= -6:
            score -= 10
        # Ability blocks
        if GEN.has_abilities:
            if effect.startswith("EFFECT_ATTACK_DOWN"):
                if target.ability == "Hyper Cutter":
                    score -= 10
            if effect.startswith("EFFECT_ACCURACY_DOWN"):
                if target.ability == "Keen Eye":
                    score -= 10
            if target.ability in ("Clear Body", "White Smoke"):
                score -= 10

    # --- Screen/field checks ---
    boss_side = state.boss_side
    player_side = state.player_side

    if effect == "EFFECT_LIGHT_SCREEN" and boss_side.has_light_screen:
        score -= 8
    if effect == "EFFECT_REFLECT" and boss_side.has_reflect:
        score -= 8
    if effect == "EFFECT_SAFEGUARD" and boss_side.safeguard_turns > 0:
        score -= 8
    if effect == "EFFECT_SPIKES" and player_side.spikes >= GEN.spikes_max_layers:
        score -= 10

    # --- Weather redundancy ---
    if effect == "EFFECT_SANDSTORM" and state.weather == Weather.SANDSTORM:
        score -= 8
    if effect == "EFFECT_RAIN_DANCE" and state.weather == Weather.RAIN:
        score -= 8
    if effect == "EFFECT_SUNNY_DAY" and state.weather == Weather.SUN:
        score -= 8
    if effect == "EFFECT_HAIL" and state.weather == Weather.HAIL:
        score -= 8

    # --- Miscellaneous ---
    if effect == "EFFECT_EXPLOSION":
        if eff == 0:
            score -= 10
    if effect in ("EFFECT_DREAM_EATER", "EFFECT_NIGHTMARE"):
        if target.status != Status.SLEEP:
            score -= 8
    if effect in ("EFFECT_SNORE", "EFFECT_SLEEP_TALK"):
        if user.status != Status.SLEEP:
            score -= 8
    if effect == "EFFECT_LEECH_SEED":
        if target.seeded:
            score -= 10
        if "Grass" in target.types:
            score -= 10
    if effect == "EFFECT_FAKE_OUT":
        if state.turn > 1:
            score -= 10
    if effect == "EFFECT_ENCORE":
        if target.encore_turns > 0:
            score -= 8
    if effect == "EFFECT_SUBSTITUTE":
        if _hp_pct(user) < 26:
            score -= 10
    if effect == "EFFECT_BELLY_DRUM":
        if _hp_pct(user) < 51:
            score -= 10
    if effect == "EFFECT_MEAN_LOOK":
        if target.trapped:
            score -= 10
    if effect == "EFFECT_TRAP":
        if target.trap_turns > 0:
            score -= 10
    if effect == "EFFECT_PROTECT":
        pass  # Handled in viability
    if effect == "EFFECT_TELEPORT":
        score -= 10

    # --- Combo stat moves ---
    if effect == "EFFECT_CALM_MIND":
        if user.stages.get("spa", 0) >= 6:
            score -= 10
        elif user.stages.get("spd", 0) >= 6:
            score -= 8
    if effect == "EFFECT_DRAGON_DANCE":
        if user.stages.get("atk", 0) >= 6:
            score -= 10
        elif user.stages.get("spe", 0) >= 6:
            score -= 8
    if effect == "EFFECT_BULK_UP":
        if user.stages.get("atk", 0) >= 6:
            score -= 10
        elif user.stages.get("def", 0) >= 6:
            score -= 8
    if effect == "EFFECT_COSMIC_POWER":
        if user.stages.get("def", 0) >= 6:
            score -= 10
        elif user.stages.get("spd", 0) >= 6:
            score -= 8
    if effect == "EFFECT_CURSE":
        if "Ghost" not in user.types:
            if user.stages.get("atk", 0) >= 6:
                score -= 10
            elif user.stages.get("def", 0) >= 6:
                score -= 8

    # --- High-risk damage move type check ---
    high_risk_damage = {
        "EFFECT_BIDE", "EFFECT_RAZOR_WIND", "EFFECT_SUPER_FANG",
        "EFFECT_RECHARGE", "EFFECT_LEVEL_DAMAGE", "EFFECT_PSYWAVE",
        "EFFECT_COUNTER", "EFFECT_FLAIL", "EFFECT_RETURN",
        "EFFECT_PRESENT", "EFFECT_FRUSTRATION", "EFFECT_MAGNITUDE",
        "EFFECT_SONICBOOM", "EFFECT_MIRROR_COAT", "EFFECT_SKULL_BASH",
        "EFFECT_FOCUS_PUNCH", "EFFECT_SUPERPOWER", "EFFECT_ENDEAVOR",
        "EFFECT_LOW_KICK",
    }
    if effect in high_risk_damage:
        if eff == 0:
            score -= 10
        if GEN.has_abilities and target.ability == "Wonder Guard" and eff <= 1.0:
            score -= 10

    return score


# -------------------------------------------------------------------------
#  AI Script 1: CHECK_VIABILITY
# -------------------------------------------------------------------------

def ai_check_viability(move: dict, state: BattleState,
                       all_moves: list[dict]) -> int:
    """Score adjustment for tactical viability.  Returns delta."""
    score = 0
    effect = move.get("effect", "")
    move_type = move.get("type", "Normal")
    user = state.boss
    target = state.player
    user_hp = _hp_pct(user)
    target_hp = _hp_pct(target)
    eff = type_effectiveness(move_type, target.types)

    # --- Stat-raising moves ---
    # Attack Up
    if effect in ("EFFECT_ATTACK_UP", "EFFECT_ATTACK_UP_2",
                   "EFFECT_SWORDS_DANCE"):
        if user.stages.get("atk", 0) >= 3:
            if random.randint(0, 255) < 100:
                score -= 1
        elif user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2
        elif user_hp < 70:
            if random.randint(0, 255) >= 40:
                score -= 2

    # Special Attack Up
    if effect in ("EFFECT_SPECIAL_ATTACK_UP", "EFFECT_SPECIAL_ATTACK_UP_2"):
        if user.stages.get("spa", 0) >= 3:
            if random.randint(0, 255) < 100:
                score -= 1
        elif user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2
        elif user_hp < 70:
            if random.randint(0, 255) >= 40:
                score -= 2

    # Defense Up
    if effect in ("EFFECT_DEFENSE_UP", "EFFECT_DEFENSE_UP_2",
                   "EFFECT_DEFENSE_CURL"):
        if user.stages.get("def", 0) >= 3:
            if random.randint(0, 255) < 100:
                score -= 1
        elif user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2
        elif user_hp < 70:
            if random.randint(0, 255) >= 40:
                score -= 2

    # Special Defense Up
    if effect in ("EFFECT_SPECIAL_DEFENSE_UP", "EFFECT_SPECIAL_DEFENSE_UP_2"):
        if user.stages.get("spd", 0) >= 3:
            if random.randint(0, 255) < 100:
                score -= 1
        elif user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2
        elif user_hp < 70:
            if random.randint(0, 255) >= 40:
                score -= 2

    # Speed Up
    if effect in ("EFFECT_SPEED_UP", "EFFECT_SPEED_UP_2", "EFFECT_AGILITY"):
        user_faster = _is_faster(user, target, state)
        if user_faster:
            score -= 3
        elif random.randint(0, 255) < 180:  # ~70%
            score += 3

    # Evasion Up
    if effect in ("EFFECT_EVASION_UP", "EFFECT_EVASION_UP_2", "EFFECT_MINIMIZE"):
        if user_hp < 40:
            score -= 2
        elif target.status == Status.TOXIC or target.seeded or target.cursed:
            if random.randint(0, 255) < 180:
                score += 2

    # --- Stat-lowering moves (on target) ---
    # Attack Down
    if effect in ("EFFECT_ATTACK_DOWN", "EFFECT_ATTACK_DOWN_2"):
        if target.stages.get("atk", 0) == 0 and user_hp > 90:
            score -= 1
        if target.stages.get("atk", 0) > 3:
            if random.randint(0, 255) < 50:
                score -= 2
        if target_hp <= 70:
            score -= 2
        # Physical type check
        cat = move_category(target.last_move_type if hasattr(target, 'last_move_type') else "Normal")
        if cat != "Physical" and random.random() < 0.5:
            score -= 2

    # Defense Down
    if effect in ("EFFECT_DEFENSE_DOWN", "EFFECT_DEFENSE_DOWN_2"):
        if target_hp <= 70:
            score -= 2

    # Speed Down
    if effect in ("EFFECT_SPEED_DOWN", "EFFECT_SPEED_DOWN_2",
                   "EFFECT_SPEED_DOWN_HIT"):
        user_faster = _is_faster(user, target, state)
        if user_faster:
            score -= 3
        elif random.randint(0, 255) < 180:
            score += 2

    # --- Sleep bonus ---
    if effect == "EFFECT_SLEEP":
        # Check if user has Dream Eater or Nightmare
        has_dream = any(m.get("effect", "") in ("EFFECT_DREAM_EATER", "EFFECT_NIGHTMARE")
                        for m in all_moves)
        if has_dream and random.random() < 0.5:
            score += 1

    # --- Absorb / Drain ---
    if effect == "EFFECT_ABSORB":
        if eff <= 0.5:
            if random.randint(0, 255) < 205:  # ~80%
                score -= 3

    # --- Healing ---
    if effect in ("EFFECT_RECOVER", "EFFECT_SOFTBOILED", "EFFECT_MOONLIGHT",
                   "EFFECT_MORNING_SUN", "EFFECT_SYNTHESIS", "EFFECT_SWALLOW"):
        user_faster = _is_faster(user, target, state)
        if user_hp >= 100:
            score -= 8 if not user_faster else -3
        elif user_hp < 70:
            if not user_faster:
                if random.randint(0, 255) < 205:
                    score += 2
        elif user_hp > 50 and user_faster:
            score -= 3
        # Weather penalty for sun/moonlight/synthesis
        if effect in ("EFFECT_MOONLIGHT", "EFFECT_MORNING_SUN", "EFFECT_SYNTHESIS"):
            if state.weather in (Weather.HAIL, Weather.RAIN, Weather.SANDSTORM):
                score -= 2

    # --- Rest ---
    if effect == "EFFECT_REST":
        if user_hp >= 100:
            score -= 8
        elif user_hp < 30:
            if random.randint(0, 255) < 230:  # ~90%
                score += 3
        elif user_hp < 50:
            if random.random() < 0.5:
                score += 1

    # --- Toxic / Leech Seed (stall scoring) ---
    if effect in ("EFFECT_TOXIC", "EFFECT_LEECH_SEED"):
        has_damaging = any(m.get("power", 0) > 0 for m in all_moves)
        if has_damaging:
            if user_hp <= 50 and random.random() < 0.5:
                score -= 3
            if target_hp <= 50 and random.random() < 0.5:
                score -= 3

    # --- Light Screen / Reflect ---
    if effect == "EFFECT_LIGHT_SCREEN":
        if user_hp < 50:
            score -= 2
    if effect == "EFFECT_REFLECT":
        if user_hp < 50:
            score -= 2

    # --- Paralyze ---
    if effect == "EFFECT_PARALYZE":
        user_faster = _is_faster(user, target, state)
        if not user_faster:
            if random.randint(0, 255) < 205:
                score += 3
        elif user_hp <= 70:
            score -= 1

    # --- Confuse ---
    if effect in ("EFFECT_CONFUSE", "EFFECT_SWAGGER", "EFFECT_FLATTER"):
        if target_hp <= 70:
            if random.random() < 0.5:
                score -= 1
        if target_hp <= 50:
            score -= 1
        if target_hp <= 30:
            score -= 1

    # --- Substitute ---
    if effect == "EFFECT_SUBSTITUTE":
        if user_hp < 50:
            score -= 1
        if user_hp < 70:
            pass
        elif user_hp < 90:
            score -= 1

    # --- Protect ---
    if effect == "EFFECT_PROTECT":
        # Discouraged if user has harmful status to self
        if user.status == Status.TOXIC or user.cursed or user.seeded:
            score -= 2
        # Encouraged if target has harmful status
        if target.status == Status.TOXIC or target.cursed or target.seeded:
            score += 2

    # --- High crit ---
    if effect in ("EFFECT_HIGH_CRITICAL", "EFFECT_POISON_TAIL"):
        if eff >= 2.0 and random.random() < 0.5:
            score += 1
        elif eff >= 1.0 and random.random() < 0.5:
            score += 1

    # --- Fake Out ---
    if effect == "EFFECT_FAKE_OUT":
        score += 2

    # --- Dragon Dance ---
    if effect == "EFFECT_DRAGON_DANCE":
        user_faster = _is_faster(user, target, state)
        if not user_faster and random.random() < 0.5:
            score += 1
        if not user_faster and user_hp <= 50:
            if random.randint(0, 255) < 180:
                score -= 1

    # --- Calm Mind ---
    if effect == "EFFECT_CALM_MIND":
        if user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2

    # --- Bulk Up ---
    if effect == "EFFECT_BULK_UP":
        if user_hp >= 100:
            if random.randint(0, 255) >= 128:
                score += 2
        if user_hp < 40:
            score -= 2

    # --- Weather ---
    if effect == "EFFECT_RAIN_DANCE":
        if GEN.has_abilities and user.ability == "Swift Swim":
            score += 1
        if state.weather != Weather.NONE and state.weather != Weather.RAIN:
            score += 1
        if user_hp < 40:
            score -= 1

    if effect == "EFFECT_SUNNY_DAY":
        if state.weather != Weather.NONE and state.weather != Weather.SUN:
            score += 1
        if user_hp < 40:
            score -= 1

    if effect in ("EFFECT_SANDSTORM", "EFFECT_HAIL"):
        if state.weather != Weather.NONE:
            score += 1
        if user_hp < 40:
            score -= 1

    # --- Brick Break ---
    if effect == "EFFECT_BRICK_BREAK":
        player_side = state.player_side
        if player_side.has_reflect or player_side.has_light_screen:
            score += 1

    # --- Knock Off ---
    if effect == "EFFECT_KNOCK_OFF":
        if state.turn <= 1 and random.randint(0, 255) < 180:
            score += 1

    return score


# -------------------------------------------------------------------------
#  AI Script 2: TRY_TO_FAINT
# -------------------------------------------------------------------------

def ai_try_to_faint(move: dict, state: BattleState,
                    all_moves: list[dict]) -> int:
    """Score adjustment for KO priority.  Returns delta."""
    score = 0
    target = state.player

    if _can_faint(move, target):
        effect = move.get("effect", "")
        if effect == "EFFECT_EXPLOSION":
            return 0  # No bonus for self-KO
        if move.get("priority", 0) > 0:
            score += 2  # Priority move KO bonus
        score += 4  # Base KO bonus
    else:
        rank = _get_power_rank(move, all_moves)
        if rank == "NOT_MOST_POWERFUL":
            score -= 1

    return score


# -------------------------------------------------------------------------
#  AI Script 3: SETUP_FIRST_TURN
# -------------------------------------------------------------------------

def ai_setup_first_turn(move: dict, state: BattleState,
                        all_moves: list[dict]) -> int:
    """Encourage setup moves on turn 1."""
    if state.turn > 1:
        return 0
    effect = move.get("effect", "")
    if effect in SETUP_EFFECTS:
        if random.randint(0, 255) < 177:  # ~69%
            return 2
    return 0


# -------------------------------------------------------------------------
#  AI Script 4: RISKY
# -------------------------------------------------------------------------

def ai_risky(move: dict, state: BattleState,
             all_moves: list[dict]) -> int:
    """Encourage high-risk moves."""
    effect = move.get("effect", "")
    if effect in RISKY_EFFECTS:
        if random.random() < 0.5:
            return 2
    return 0


# -------------------------------------------------------------------------
#  AI Script 5: PREFER_STRONGEST_MOVE
# -------------------------------------------------------------------------

def ai_prefer_strongest(move: dict, state: BattleState,
                        all_moves: list[dict]) -> int:
    """Encourage the most powerful move."""
    rank = _get_power_rank(move, all_moves)
    if rank == "MOST_POWERFUL":
        if random.randint(0, 255) < 154:  # ~60%
            return 2
    return 0


# -------------------------------------------------------------------------
#  AI Script 6: PREFER_BATON_PASS (placeholder - rarely used)
# -------------------------------------------------------------------------

def ai_prefer_baton_pass(move: dict, state: BattleState,
                         all_moves: list[dict]) -> int:
    """Encourage Baton Pass (rarely used by bosses)."""
    effect = move.get("effect", "")
    if effect == "EFFECT_BATON_PASS":
        # Encourage if user has boosts
        total_boosts = sum(max(0, v) for v in state.boss.stages.values())
        if total_boosts > 3:
            return 2
        elif total_boosts > 1:
            return 1
    return 0


# -------------------------------------------------------------------------
#  AI Script 8: HP_AWARE
# -------------------------------------------------------------------------

def ai_hp_aware(move: dict, state: BattleState,
                all_moves: list[dict]) -> int:
    """HP-based tactical adjustments."""
    score = 0
    effect = move.get("effect", "")
    user_hp = _hp_pct(state.boss)
    target_hp = _hp_pct(state.player)

    _self_ko_effects = {"EFFECT_EXPLOSION", "EFFECT_MEMENTO", "EFFECT_DESTINY_BOND"}
    _heal_effects = {"EFFECT_RECOVER", "EFFECT_SOFTBOILED", "EFFECT_REST",
                     "EFFECT_MOONLIGHT", "EFFECT_MORNING_SUN", "EFFECT_SYNTHESIS"}
    _setup_effects = SETUP_EFFECTS

    # User HP high (>70%): discourage certain effects
    if user_hp > 70:
        discouraged = _self_ko_effects | _heal_effects | {"EFFECT_FLAIL", "EFFECT_ENDURE"}
        if effect in discouraged and random.random() < 0.5:
            score -= 2

    # User HP medium (30-70%): discourage setup
    elif user_hp > 30:
        if effect in _setup_effects and random.random() < 0.5:
            score -= 2

    # User HP low (<30%): discourage setup and charge moves
    else:
        if effect in _setup_effects and random.random() < 0.5:
            score -= 2

    # Target HP medium (30-70%): discourage stat changes/perish song
    if 30 < target_hp <= 70:
        stat_change_effects = {e for e in effect if "DOWN" in e or "UP" in e}
        if effect in ("EFFECT_PERISH_SONG", "EFFECT_PAIN_SPLIT"):
            if random.random() < 0.5:
                score -= 2

    # Target HP low (<30%): discourage status, encourage KO
    if target_hp <= 30:
        non_damage = {"EFFECT_SLEEP", "EFFECT_POISON", "EFFECT_TOXIC",
                      "EFFECT_PARALYZE", "EFFECT_WILL_O_WISP", "EFFECT_CONFUSE",
                      "EFFECT_LEECH_SEED"}
        if effect in (non_damage | _setup_effects):
            if random.random() < 0.5:
                score -= 2

    return score


# -------------------------------------------------------------------------
#  Master AI predict function
# -------------------------------------------------------------------------

AI_SCRIPTS = {
    AI_FLAG_CHECK_BAD_MOVE:    ai_check_bad_move,
    AI_FLAG_CHECK_VIABILITY:   ai_check_viability,
    AI_FLAG_TRY_TO_FAINT:     ai_try_to_faint,
    AI_FLAG_SETUP_FIRST_TURN:  ai_setup_first_turn,
    AI_FLAG_RISKY:             ai_risky,
    AI_FLAG_PREFER_STRONGEST:  ai_prefer_strongest,
    AI_FLAG_PREFER_BATON_PASS: ai_prefer_baton_pass,
    AI_FLAG_HP_AWARE:          ai_hp_aware,
}


_SOFTMAX_TEMPERATURE = 3.0


def _softmax(scores: list[float], temperature: float = _SOFTMAX_TEMPERATURE
             ) -> list[float]:
    """Convert scores to a probability distribution via softmax."""
    import math
    if not scores:
        return []
    max_s = max(scores)
    exps = [math.exp((s - max_s) / temperature) for s in scores]
    total = sum(exps)
    if total <= 0:
        n = len(scores)
        return [1.0 / n] * n
    return [e / total for e in exps]


def predict_move(ai_flags: int, moves: list[dict],
                 state: BattleState) -> list[tuple[dict, float]]:
    """Predict AI move selection.  Returns list of (move, probability).

    Uses softmax over AI scores to give non-zero probability to near-optimal
    moves. This produces more realistic MC simulations than the original
    binary 100%/0% split, because real game AI has randomness in scoring.

    Parameters
    ----------
    ai_flags : int
        Trainer AI flag bitmap.
    moves : list[dict]
        Available moves with keys: name, effect, power, type, category,
        damage_min, damage_max, priority, pp, secondary_chance.
    state : BattleState
        Current battle state.

    Returns
    -------
    list[(move_dict, probability)]
        Probability distribution over moves.
    """
    if not moves:
        return []

    # Filter to moves with PP remaining
    valid = [m for m in moves if m.get("pp", 1) > 0]
    if not valid:
        valid = moves  # Struggle fallback

    # Encore: force last used move if active
    if state.boss.encore_turns > 0 and state.boss.last_move:
        encored = [m for m in valid if m["name"] == state.boss.last_move]
        if encored:
            return [(encored[0], 1.0)]

    # Taunt: filter out status moves (power == 0)
    if state.boss.taunt_turns > 0:
        damaging = [m for m in valid if m.get("power", 0) > 0]
        if damaging:
            valid = damaging

    # Calculate scores
    raw_scores = []
    for m in valid:
        s = 100
        for flag, script_fn in AI_SCRIPTS.items():
            if ai_flags & flag:
                s += script_fn(m, state, valid)
        raw_scores.append(max(0, s))

    # Check if all scores are zero
    if max(raw_scores) == 0:
        p = 1.0 / len(valid)
        return [(m, p) for m in valid]

    # Apply softmax to get smooth probability distribution
    probs = _softmax(raw_scores)

    return list(zip(valid, probs))


# -------------------------------------------------------------------------
#  Helpers
# -------------------------------------------------------------------------

def _is_faster(a: FighterState, b: FighterState,
               state: BattleState) -> bool:
    """Check if fighter a is faster than b."""
    return state._effective_speed(a) > state._effective_speed(b)
