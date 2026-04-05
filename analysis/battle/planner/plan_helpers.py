"""Shared constants, XP/level helpers, move classification, and discount helpers.

Extracted from the original monolithic planner.py for modularity.
"""

import json
import math
from pathlib import Path

from analysis.battle.matchup import (
    get_matchup, is_immune_to_boss, has_leech_seed,
    combat_damage, can_handle, can_handle_risky, hp_after_fight,
    voluntary_switch_dmg, get_hp, chip_info,
)
from core.game_data import MOVE_EFFECTS
from core.gen_mechanics import GEN
from core.pokemon_data import SPECIES_DATA
from core.mechanics import exp_for_level
from core.game_logic import BASE_EXP, LEARNSETS


# Sleep move base accuracies (not stored in shared MOVE_EFFECTS)
SLEEP_MOVE_ACCURACY = {
    "Sleep Powder": 75,
    "Spore": 100,
    "Hypnosis": 60,
    "Sing": 55,
    "Lovely Kiss": 75,
    "Grass Whistle": 55,
}


# ─── XP / Level-up helpers (edging) ──────────────────────────────────────────

def xp_from_defeat(boss_species, boss_level, num_participants=1):
    """Gen 3 XP from defeating a trainer's Pokémon.

    Formula: XP = (a × b × L) / (7 × s)
    a = 1.5 (trainer battle), b = base XP yield, L = defeated level, s = participants.
    """
    base = BASE_EXP.get(boss_species, 0)
    if base == 0:
        return 0
    return int(1.5 * base * boss_level / (7 * num_participants))


def would_level_up(species, current_level, xp_gained):
    """Check if defeating a boss would cause a level-up when edging.

    Assumes the mon is at exactly 1 XP below the next level (edging).
    Returns (did_level, new_level, new_moves).
    """
    next_level_exp = exp_for_level(species, current_level + 1)
    projected_exp = next_level_exp - 1 + xp_gained

    if projected_exp < next_level_exp:
        return False, current_level, []

    new_level = current_level + 1
    while new_level < 100:
        if projected_exp < exp_for_level(species, new_level + 1):
            break
        new_level += 1

    new_moves = moves_at_level(species, current_level, new_level)
    return True, new_level, new_moves


def moves_at_level(species, from_level, to_level):
    """Return moves learned between from_level+1 and to_level (inclusive)."""
    learnset = LEARNSETS.get(species, [])
    return [(lvl, mv) for lvl, mv in learnset if from_level < lvl <= to_level]


def boss_types(boss_team, b_species):
    """Get boss types from boss_team list or SPECIES_DATA fallback."""
    for bm in boss_team:
        if bm.get("species") == b_species:
            return bm.get("types", [])
    sp = SPECIES_DATA.get(b_species, {})
    return sp.get("types", [])


# ── Move classification from matchup outgoing data ──────────────────────────

def get_non_damage_moves(matchups, species):
    """Get status/setup/screen/debuff moves for a species from any available matchup.

    Returns dict: {"status": [...], "setup": [...], "screen": [...], "debuff": [...]}.
    Each entry has: {"name": str, "category": str, ...} from MOVE_EFFECTS.
    """
    result = {"status": [], "setup": [], "screen": [], "debuff": []}
    species_data = matchups.get(species, {})
    if not species_data:
        return result
    # Use first available matchup to read outgoing moves
    m = next(iter(species_data.values()), None)
    if not m:
        return result
    for out in m.get("outgoing", []):
        if out.get("error"):
            continue
        name = out["move"]
        if out.get("damage_range", [0, 0])[1] > 0:
            continue  # Damaging move
        info = MOVE_EFFECTS.get(name)
        if not info:
            continue
        cat = info.get("category", "")
        entry = {"name": name, **info}
        if cat == "status":
            result["status"].append(entry)
        elif cat == "setup":
            result["setup"].append(entry)
        elif cat == "screen":
            result["screen"].append(entry)
        elif cat == "debuff":
            result["debuff"].append(entry)
    return result


def has_useful_status(species_moves, boss_types):
    """Check if any status move is useful vs the given boss types."""
    boss_types_set = set(boss_types) if boss_types else set()
    for m in species_moves.get("status", []):
        eff = m.get("effect", "")
        if eff == "sleep":
            return m  # Sleep is always useful
        if eff == "paralysis":
            # Electric-type immunity only in Gen 6+, not Gen 3
            return m
        if eff == "burn":
            if "Fire" not in boss_types_set:
                return m
        if eff == "poison":
            if not (boss_types_set & {"Poison", "Steel"}):
                return m
    return None


def has_useful_screen(species_moves, boss_matchup):
    """Check if any screen is useful vs the boss's attack profile.

    Only recommends a screen if >50% of the boss's max damage output
    matches the screen's category (physical for Reflect, special for
    Light Screen). This avoids wasted turns against mixed/special attackers.
    """
    from analysis.battle.ai_scripts import move_category as _move_category
    for m in species_moves.get("screen", []):
        halves = m.get("halves", "")
        total_physical = 0
        total_special = 0
        for inc in boss_matchup.get("incoming", []):
            if inc.get("error"):
                continue
            dmg_max = inc.get("damage_range", [0, 0])[1]
            if dmg_max <= 0:
                continue
            move_type = inc.get("type", "Normal")
            cat = _move_category(move_type)
            if cat == "Physical":
                total_physical += dmg_max
            else:
                total_special += dmg_max
        total = total_physical + total_special
        if total <= 0:
            continue
        threshold = 0.50  # >50% of damage must be the matching category
        if halves == "physical" and total_physical / total > threshold:
            return m
        elif halves == "special" and total_special / total > threshold:
            return m
    return None


def has_useful_debuff(species_moves, boss_matchup):
    """Check if any debuff move is useful vs the boss.

    Returns the best debuff move dict or None.
    Priority: atk-down > acc-down > speed-down.
    Atk-down is valued highest because it directly reduces damage taken.
    Def-down is NOT included — it boosts our damage output, a different pattern.
    """
    best_move = None
    best_value = 0.30  # Minimum value threshold

    for m in species_moves.get("debuff", []):
        boosts = m.get("target_boosts", {})
        value = 0.0

        # Atk-down: scales with boss physical damage fraction
        if "atk" in boosts and boosts["atk"] < 0:
            stage = abs(boosts["atk"])
            phys_frac = physical_damage_fraction(boss_matchup)
            value = stage * phys_frac  # Charm (-2) vs physical boss = 2.0

        # Accuracy-down: each stage ≈ 25% miss chance, less reliable
        elif "acc" in boosts and boosts["acc"] < 0:
            stage = abs(boosts["acc"])
            value = stage * 0.40

        # Speed-down: niche value (lets us go first for more damage)
        elif "spe" in boosts and boosts["spe"] < 0:
            stage = abs(boosts["spe"])
            value = stage * 0.25

        if value > best_value:
            best_value = value
            best_move = m

    return best_move


def estimate_setup_benefit(matchup, species_moves):
    """Estimate how many turns a setup move saves in a fight.

    Returns (best_setup_move, turns_saved) or (None, 0).
    """
    if not matchup or not matchup.get("best_outgoing"):
        return None, 0
    boss_hp = matchup.get("boss_hp", 9999)
    out_avg = sum(matchup["best_outgoing"]["damage_range"]) / 2
    if out_avg <= 0:
        return None, 0
    current_turns = max(1, math.ceil(boss_hp / out_avg))

    best_move = None
    best_saved = 0
    for m in species_moves.get("setup", []):
        boosts = m.get("boosts", {})
        # Only consider offensive boosts
        atk_boost = boosts.get("atk", 0)
        spa_boost = boosts.get("spa", 0)
        max_boost = max(atk_boost, spa_boost)
        if max_boost <= 0:
            continue
        # Approximate multiplier: +1 stage = 1.5x, +2 = 2.0x
        mult = 1.0 + max_boost * 0.5
        boosted_turns = max(1, math.ceil(boss_hp / (out_avg * mult)))
        saved = current_turns - boosted_turns - 1  # -1 for the setup turn
        if saved > best_saved:
            best_saved = saved
            best_move = m
    return best_move, best_saved


# ─── Discount / effect helpers ────────────────────────────────────────────────

def status_damage_discount(status_effect, boss_matchup=None, turns_to_ko=None):
    """Fraction of normal fight damage when boss has a status condition.

    Enhanced to account for boss damage profile and fight duration:
    - Burn scales with physical vs special damage ratio
    - Sleep scales with fight duration (more value in longer fights)
    - Poison scales with fight duration (residual accumulates)
    """
    if status_effect == "sleep":
        avg_sleep = sum(GEN.sleep_turns) / 2
        base_discount = max(0.20, 1.0 - avg_sleep / (avg_sleep + 2))
        # Sleep is more valuable in longer fights (boss misses more turns)
        if turns_to_ko and turns_to_ko > 3:
            # Scale discount: longer fight = deeper discount, cap at 0.15
            scale = min(1.0, turns_to_ko / 6.0)
            return max(0.15, base_discount - 0.10 * scale)
        return base_discount
    if status_effect == "paralysis":
        return 1.0 - GEN.paralysis_skip_chance
    if status_effect == "burn":
        # Burn halves physical damage — scale by boss's physical damage fraction
        phys_fraction = physical_damage_fraction(boss_matchup)
        # If boss is 100% physical: discount = 0.50 (half damage)
        # If boss is 100% special: discount = 1.0 (no benefit from burn)
        # Linear interpolation between 0.50 and 1.0 based on physical fraction
        return 0.50 + 0.50 * (1.0 - phys_fraction)
    if status_effect == "poison":
        base = 0.85
        # Poison residual damage is more valuable in longer fights
        if turns_to_ko and turns_to_ko > 3:
            scale = min(1.0, turns_to_ko / 8.0)
            return max(0.70, base - 0.15 * scale)
        return base
    return 0.90


def confusion_damage_discount(confuse_chance, turns_to_ko):
    """Fraction of normal boss damage when confusion secondary is in play.

    Models the expected DPS reduction from a move with a confusion secondary
    effect (e.g., Confusion move: 10% confuse chance).

    Each turn the confuse_chance to apply confusion. Once confused (Gen 3:
    2-5 turns, avg 3.5), boss hits itself 50% of confused turns instead
    of attacking the player.

    Args:
        confuse_chance: Probability of confusion secondary per hit (0.0-1.0)
        turns_to_ko: Expected turns to KO the boss

    Returns:
        Float 0.5-1.0 — fraction of normal boss damage expected
    """
    if confuse_chance <= 0 or turns_to_ko <= 0:
        return 1.0
    avg_confuse_turns = sum(GEN.confusion_turns) / 2  # (2+5)/2 = 3.5
    # Expected confused turns over the fight:
    # Each attack has confuse_chance to trigger confusion
    # Once triggered, lasts avg_confuse_turns
    # During confusion, 50% of turns boss hits self (no damage to player)
    # Simplified model: expected fraction of turns where boss doesn't attack
    expected_confused = 0.0
    remaining = turns_to_ko
    while remaining > 0:
        # This turn: chance to apply confusion
        prob_apply = confuse_chance * min(1.0, remaining / max(1, avg_confuse_turns))
        if prob_apply <= 0:
            break
        # Confusion lasts avg_confuse_turns, during which 50% of turns no boss damage
        duration = min(avg_confuse_turns, remaining)
        expected_confused += prob_apply * duration
        remaining -= duration + 1  # +1 for the turn confusion was applied
    if turns_to_ko <= 0:
        return 1.0
    # During confused turns, boss deals 0 damage 50% of the time
    damage_fraction = 1.0 - (expected_confused / turns_to_ko) * 0.5
    return max(0.50, damage_fraction)


# ── Confusion secondary lookup ────────────────────────────────────────────

_CONFUSE_MOVE_CACHE = None


def get_move_confuse_chance(move_name):
    """Get confusion secondary chance for a damage move (0.0-1.0).

    Loads from data/move_effects.json which has secondary effect data
    for damage moves (not in the shared MOVE_EFFECTS dict).
    Returns 0.0 if the move has no confusion secondary.
    """
    global _CONFUSE_MOVE_CACHE
    if _CONFUSE_MOVE_CACHE is None:
        try:
            data_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "move_effects.json"
            with open(data_path) as f:
                data = json.load(f)
            moves = data.get("moves", {})
            _CONFUSE_MOVE_CACHE = {}
            for name, mdata in moves.items():
                effect = mdata.get("effect", "")
                if "CONFUSE" in effect.upper():
                    chance = mdata.get("secondary_chance", 0)
                    _CONFUSE_MOVE_CACHE[name] = chance / 100.0
        except Exception:
            _CONFUSE_MOVE_CACHE = {}
    return _CONFUSE_MOVE_CACHE.get(move_name, 0.0)


def debuff_damage_discount(debuff_move, boss_matchup):
    """Fraction of normal fight damage when boss has been debuffed.

    For atk-down: scales with stage drop and physical damage fraction.
      Charm (-2 atk) vs physical boss: ~0.40 overall
      Growl (-1 atk) vs physical boss: ~0.67 overall
    For acc-down: ~0.75 per stage (each stage reduces accuracy)
    For speed-down: minimal direct damage reduction (~0.90)
    """
    boosts = debuff_move.get("target_boosts", {})

    # Atk-down: Gen 3 stage modifiers: -1 = 2/3, -2 = 2/5
    if "atk" in boosts and boosts["atk"] < 0:
        stage = abs(boosts["atk"])
        if stage >= 2:
            atk_mult = 2 / 5   # 0.400
        else:
            atk_mult = 2 / 3   # 0.667
        phys_fraction = physical_damage_fraction(boss_matchup)
        # Boss damage = phys_portion * atk_mult + special_portion * 1.0
        return phys_fraction * atk_mult + (1.0 - phys_fraction)

    # Accuracy-down: Gen 3 accuracy modifiers: -1 = 0.75, -2 = 0.50
    if "acc" in boosts and boosts["acc"] < 0:
        stage = abs(boosts["acc"])
        if stage >= 2:
            acc_mult = 0.50
        else:
            acc_mult = 0.75
        # Boss misses (1 - acc_mult) of the time → discount damage
        miss_chance = 1.0 - acc_mult
        return 1.0 - miss_chance * 0.6  # Partial credit (boss may still hit)

    # Speed-down: doesn't directly reduce damage, small benefit
    if "spe" in boosts and boosts["spe"] < 0:
        return 0.90

    return 0.95


def physical_damage_fraction(boss_matchup) -> float:
    """Compute the fraction of boss max damage that is physical-category."""
    if not boss_matchup:
        return 0.5  # Default assumption
    from analysis.battle.ai_scripts import move_category as _move_category
    total_physical = 0
    total = 0
    for inc in boss_matchup.get("incoming", []):
        if inc.get("error"):
            continue
        dmg_max = inc.get("damage_range", [0, 0])[1]
        if dmg_max <= 0:
            continue
        move_type = inc.get("type", "Normal")
        cat = _move_category(move_type)
        if cat == "Physical":
            total_physical += dmg_max
        total += dmg_max
    if total <= 0:
        return 0.5
    return total_physical / total


def calc_secondary_effect_value(move_name, n_hits, boss_hp):
    """Calculate expected damage from cumulative secondary effects over N hits.

    Uses the MOVE_EFFECTS database to look up secondary chance and effect type.
    Returns (expected_extra_damage, cumulative_probability).

    Examples:
        Poison Sting (30% poison) over 3 hits vs 30 HP boss:
          cum_prob = 1 - 0.7^3 = 0.657
          poison_dpt = 30/8 = 3
          expected_damage = 0.657 * 3 * 2 = ~3.9
    """
    move_info = MOVE_EFFECTS.get(move_name, {})
    chance = move_info.get("secondary_chance", 0)
    if chance <= 0 or boss_hp <= 0:
        return 0, 0.0

    effect = move_info.get("effect", "")
    chance_pct = chance / 100.0  # e.g. 0.30 for 30%

    # Cumulative probability: 1 - (1 - chance)^N
    cum_prob = 1.0 - (1.0 - chance_pct) ** n_hits

    # Classify effect type
    poison_effects = {
        "EFFECT_POISON_HIT", "EFFECT_POISON", "EFFECT_POISON_FANG",
        "EFFECT_POISON_TAIL", "EFFECT_TOXIC",
    }
    burn_effects = {"EFFECT_BURN_HIT"}

    if effect in poison_effects:
        # Gen 3 poison: 1/8 max HP per turn
        poison_dpt = max(1, boss_hp // 8)
        # Expected turn poison starts: average of hit 1..N
        avg_start = max(1, n_hits // 2)
        remaining_turns = max(1, n_hits - avg_start + 1)
        expected_damage = cum_prob * poison_dpt * remaining_turns
        return expected_damage, cum_prob

    if effect in burn_effects:
        # Gen 3 burn: 1/8 max HP per turn
        burn_dpt = max(1, boss_hp // 8)
        avg_start = max(1, n_hits // 2)
        remaining_turns = max(1, n_hits - avg_start + 1)
        expected_damage = cum_prob * burn_dpt * remaining_turns
        return expected_damage, cum_prob

    # Other secondary effects (paralyze, flinch, etc.) — no direct damage
    return 0, cum_prob


# ─── Boss AI helper ──────────────────────────────────────────────────────────

def ai_next_boss(remaining_bosses, matchups, current_player):
    """Pick the next boss to fight based on which deals most damage to current mon."""
    best_idx = 0
    best_dmg = -1
    for i, boss in enumerate(remaining_bosses):
        b_key = f"{boss['species']}_Lv{boss['level']}"
        m = matchups.get(current_player, {}).get(b_key)
        if m and m.get("worst_incoming"):
            dmg = m["worst_incoming"]["damage_range"][1]
            if dmg > best_dmg:
                best_dmg = dmg
                best_idx = i
    return best_idx
