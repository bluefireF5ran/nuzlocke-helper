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
from core.boss_team import boss_key as make_boss_key
from core.game_data import MOVE_EFFECTS
from core.gen_mechanics import GEN
from core.pokemon_data import SPECIES_DATA
from core.mechanics import exp_for_level
from core.game_logic import BASE_EXP, BERRY_LOCATIONS, LEARNSETS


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


def can_already_ohko(matchups, species, boss_species, boss_level):
    """Check if any existing damaging move can guaranteed OHKO the boss.

    Uses the bridge-pre-calculated damage ranges from matchup data.
    Returns True if the best damaging move's min damage >= boss HP.
    """
    boss_key = make_boss_key(boss_species, boss_level)
    m = matchups.get(species, {}).get(boss_key)
    if not m:
        return False
    boss_hp = m.get("boss_hp", 0)
    if boss_hp <= 0:
        return False
    for out in m.get("outgoing", []):
        if out.get("error"):
            continue
        dmg = out.get("damage_range", [0, 0])
        if dmg[0] >= boss_hp:  # min damage >= boss HP = guaranteed OHKO
            return True
    return False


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
    result = {"status": [], "setup": [], "screen": [], "debuff": [], "encore": []}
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
        elif cat == "encore":
            result["encore"].append(entry)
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


def has_useful_encore(species_moves, boss_matchup):
    """Check if Encore is useful vs the boss.

    Encore is valuable when the boss has both:
      - A dangerous non-damaging move (Sleep Powder, Poison Powder, etc.)
      - At least one safe damaging move (that the Encore mon can tank)

    If Encore locks the boss into the damaging move, the player avoids
    the dangerous status entirely.
    """
    encore_moves = species_moves.get("encore", [])
    if not encore_moves:
        return None

    incoming = boss_matchup.get("incoming", [])
    if not incoming:
        return None

    has_dangerous = False
    has_safe_damage = False
    for inc in incoming:
        if inc.get("error"):
            continue
        dmg = inc.get("damage_range", [0, 0])
        if dmg[1] > 0:
            has_safe_damage = True
        else:
            # Non-damaging boss move — could be dangerous (Sleep Powder etc.)
            move_name = inc.get("move", "")
            info = MOVE_EFFECTS.get(move_name, {})
            if info.get("category") == "status":
                has_dangerous = True

    if has_dangerous and has_safe_damage:
        return encore_moves[0]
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

    # Accuracy-down: Gen 3 accuracy modifiers: -1 = 0.75, -2 = 0.60, -3 = 0.50
    # In practice, debuff-pivot uses one debuff turn then switches, so single application
    if "acc" in boosts and boosts["acc"] < 0:
        stage = abs(boosts["acc"])
        if stage >= 3:
            acc_mult = 0.50
        elif stage >= 2:
            acc_mult = 0.60
        else:
            acc_mult = 0.75
        # Boss misses (1 - acc_mult) of the time → discount damage
        miss_chance = 1.0 - acc_mult
        # Sand Attack is more reliable than often given credit for:
        # -1 acc = 25% miss, but over N turns the cumulative avoidance is significant
        return 1.0 - miss_chance * 0.65  # Partial credit (boss may still hit)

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
    has_any_moves = False
    for inc in boss_matchup.get("incoming", []):
        if inc.get("error"):
            continue
        has_any_moves = True
        dmg_max = inc.get("damage_range", [0, 0])[1]
        if dmg_max <= 0:
            continue
        move_type = inc.get("type", "Normal")
        cat = _move_category(move_type)
        if cat == "Physical":
            total_physical += dmg_max
        total += dmg_max
    if total <= 0:
        if has_any_moves:
            return 0.0   # All known moves deal 0 damage — non-threatening
        return 0.5       # No move data, use default assumption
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

    # Paralysis effects: Secret Power (30%), Body Slam (30%), Thunderbolt (10%)
    # Paralysis doesn't do direct damage but reduces boss DPS by ~25% (skip chance)
    # Model as effective damage reduction: paralyzed boss misses 25% of turns
    paralysis_effects = {
        "EFFECT_SECRET_POWER", "EFFECT_PARALYZE_HIT", "EFFECT_PARALYZE",
        "EFFECT_THUNDER_SHOCK", "EFFECT_SPARK",
    }
    if effect in paralysis_effects:
        # Paralysis: 25% skip chance per turn, halves speed
        # Expected turns with paralysis active ≈ remaining turns after it applies
        avg_start = max(1, n_hits // 2)
        remaining_turns = max(1, n_hits - avg_start + 1)
        # Effective "damage saved" = 25% of boss damage * turns paralyzed
        # Approximate as a fraction of boss HP equivalent
        para_dmg_equiv = max(1, int(boss_hp * 0.05 * remaining_turns))
        expected_damage = int(cum_prob * para_dmg_equiv)
        return expected_damage, cum_prob

    # Other secondary effects (flinch, etc.) — no direct damage
    return 0, cum_prob


# ── Boss recovery awareness ────────────────────────────────────────────────────

def boss_has_recovery(matchup):
    """Check if the boss has a healing move from matchup incoming data.

    Returns the healing move info dict or None.
    """
    for inc in matchup.get("incoming", []):
        if inc.get("error"):
            continue
        name = inc["move"]
        info = MOVE_EFFECTS.get(name)
        if info and info.get("category") == "healing":
            return info
    return None


def recovery_vulnerability(matchup, player_dmg_per_hit, boss_hp):
    """Assess whether a boss with Recover/Softboiled can stall the player.

    Returns dict with:
        vulnerable:     bool — can the boss out-heal the player's damage?
        heal_amount:    int   — HP restored per heal
        dmg_threshold:  int   — minimum damage/hit needed to prevent stalling
        extra_turns:    int   — estimated extra turns from boss healing
        recovery_mult:  float — multiplier for damage taken (>1.0 = stalling risk)
    """
    heal_info = boss_has_recovery(matchup)
    if not heal_info:
        return {"vulnerable": False, "heal_amount": 0, "dmg_threshold": 0,
                "extra_turns": 0, "recovery_mult": 1.0}

    heal_pct = heal_info.get("amount", 0.5)
    heal_amount = int(boss_hp * heal_pct)
    dmg_threshold = heal_amount  # Must exceed heal amount per hit to prevent stall

    if player_dmg_per_hit > dmg_threshold:
        return {"vulnerable": False, "heal_amount": heal_amount,
                "dmg_threshold": dmg_threshold, "extra_turns": 0,
                "recovery_mult": 1.0}

    # Boss can stall: model healing cycles
    # Each cycle: player deals damage over N turns, boss heals once
    # Net progress per cycle: N*dmg - heal_amount
    net_per_cycle = max(1, player_dmg_per_hit * 2 - heal_amount)
    if net_per_cycle <= 0:
        # Boss heals faster than player can damage — fight is unwinnable
        return {"vulnerable": True, "heal_amount": heal_amount,
                "dmg_threshold": dmg_threshold, "extra_turns": 999,
                "recovery_mult": 3.0}

    full_cycles = max(1, boss_hp // net_per_cycle)
    extra_turns = full_cycles  # Each cycle adds ~1 extra turn from the heal turn
    recovery_mult = 1.0 + min(2.0, heal_amount / max(1, player_dmg_per_hit * 2))

    return {
        "vulnerable": True,
        "heal_amount": heal_amount,
        "dmg_threshold": dmg_threshold,
        "extra_turns": extra_turns,
        "recovery_mult": min(3.0, recovery_mult),
    }


# ── Boss confusion risk from boss moves ────────────────────────────────────────

def boss_confusion_risk(matchup, turns_to_ko):
    """Calculate cumulative confusion risk from boss moves hitting the player.

    Models Water Pulse (20% confuse chance) and similar moves over N turns.
    Returns dict:
        confuse_moves:          list of boss move names with confusion secondary
        confuse_chance_per_hit: float — per-hit confusion probability
        cumulative_risk:        float — P(confused at least once over N turns)
        expected_self_dmg_pct:  float — estimated HP% lost from confusion self-hits
        risk_level:             str — "none", "low", "medium", "high"
    """
    confuse_moves = []
    max_chance = 0.0

    for inc in matchup.get("incoming", []):
        if inc.get("error"):
            continue
        name = inc["move"]
        chance = get_move_confuse_chance(name)
        if chance > 0:
            confuse_moves.append(name)
            max_chance = max(max_chance, chance)

    if not confuse_moves or turns_to_ko <= 0:
        return {
            "confuse_moves": confuse_moves,
            "confuse_chance_per_hit": max_chance,
            "cumulative_risk": 0.0,
            "expected_self_dmg_pct": 0.0,
            "risk_level": "none",
        }

    # Cumulative probability: 1 - (1 - chance)^N
    cum_risk = 1.0 - (1.0 - max_chance) ** turns_to_ko

    # Expected confusion turns if it lands: Gen 3 = 2-4 turns (avg 3)
    avg_confuse_turns = sum(GEN.confusion_turns) / 2
    expected_confused_turns = cum_risk * avg_confuse_turns
    self_hit_turns = expected_confused_turns * 0.5  # 50% self-hit rate

    # Confusion self-hit is a ~40 BP typeless physical hit on yourself
    # Approximate as 5-8% of player HP per self-hit
    estimated_self_dmg_pct = self_hit_turns * 0.07

    risk = "low"
    if cum_risk > 0.5:
        risk = "high"
    elif cum_risk > 0.25:
        risk = "medium"

    return {
        "confuse_moves": confuse_moves,
        "confuse_chance_per_hit": max_chance,
        "cumulative_risk": cum_risk,
        "expected_self_dmg_pct": estimated_self_dmg_pct,
        "risk_level": risk,
    }


# ─── Boss AI helper ──────────────────────────────────────────────────────────

def ai_next_boss(remaining_bosses, matchups, current_player):
    """Pick the next boss to fight based on which deals most damage to current mon."""
    best_idx = 0
    best_dmg = -1
    for i, boss in enumerate(remaining_bosses):
        b_key = make_boss_key(boss["species"], boss["level"])
        m = matchups.get(current_player, {}).get(b_key)
        if m and m.get("worst_incoming"):
            dmg = m["worst_incoming"]["damage_range"][1]
            if dmg > best_dmg:
                best_dmg = dmg
                best_idx = i
    return best_idx


# ── Held item helpers ─────────────────────────────────────────────────────────

# Berries that cure confusion (Persim = specific, Lum = universal)
_CONFUSE_CURE_BERRIES = {"Persim Berry", "Lum Berry"}

# Berries that cure specific status conditions
_STATUS_CURE_BERRIES = {
    "Chesto Berry": "sleep",
    "Cheri Berry": "paralysis",
    "Rawst Berry": "burn",
    "Pecha Berry": "poison",
    "Aspear Berry": "freeze",
    "Lum Berry": "any",  # cures any status + confusion
}


def mon_has_berry(mon_dict, berry_name=None, berry_type=None):
    """Check if a mon holds a specific berry or a berry of a given type.

    Args:
        mon_dict: party mon dict with 'item' key
        berry_name: exact berry name to check (e.g. "Persim Berry")
        berry_type: "confuse", "status", "sleep", "paralysis", "any"

    Returns the held item name if match, else None.
    """
    item = mon_dict.get("item", "")
    if not item:
        return None
    if berry_name:
        return item if item == berry_name else None
    if berry_type == "confuse":
        return item if item in _CONFUSE_CURE_BERRIES else None
    if berry_type == "status":
        return item if item in _STATUS_CURE_BERRIES else None
    if berry_type in ("sleep", "paralysis", "burn", "poison", "freeze"):
        for berry, status in _STATUS_CURE_BERRIES.items():
            if status == berry_type and item == berry:
                return item
        return None
    return None


def confusion_discount_with_berry(mon_dict, base_confusion_risk):
    """Calculate effective confusion risk when mon holds a confusion-cure berry.

    With Persim/Lum Berry, the first confusion is auto-cured (no self-damage).
    After that, subsequent confusion applications have normal risk.

    Returns:
        effective_risk: float — reduced cumulative confusion risk
        berry_used: bool — whether the berry is consumed
    """
    item = mon_dict.get("item", "")
    if item in _CONFUSE_CURE_BERRIES:
        # Berry absorbs the first confusion completely.
        # For a fight with N hits, the risk of getting confused more than once
        # is: P(confused at least twice) ≈ risk² (approximation)
        # More precisely: effective risk ≈ risk * (1 - (1 - risk))
        # Simple model: first confusion is free, subsequent ones matter
        # For typical fights (2-4 hits), berry removes ~60-80% of confusion risk
        effective_risk = base_confusion_risk * 0.15  # Only residual risk remains
        return effective_risk, True
    return base_confusion_risk, False


def effective_confusion_hp_cost(boss_confuse_risk_dict, mon_dict, turns_to_ko,
                                 player_hp):
    """Calculate HP cost from confusion, accounting for held berries.

    Args:
        boss_confuse_risk_dict: output of boss_confusion_risk()
        mon_dict: party mon dict with 'item' key
        turns_to_ko: expected turns to KO
        player_hp: mon's current HP

    Returns:
        hp_cost: int — estimated HP lost to confusion self-hits
        berry_consumed: bool — whether a berry was used
    """
    if boss_confuse_risk_dict.get("risk_level") == "none":
        return 0, False

    base_risk = boss_confuse_risk_dict.get("cumulative_risk", 0)
    self_dmg_pct = boss_confuse_risk_dict.get("expected_self_dmg_pct", 0)

    item = mon_dict.get("item", "")
    if item in _CONFUSE_CURE_BERRIES:
        # Berry cures first confusion → dramatically reduced self-damage
        hp_cost = int(player_hp * self_dmg_pct * 0.10)  # ~10% of base cost
        return max(0, hp_cost), True

    # No berry — full confusion cost
    hp_cost = int(player_hp * self_dmg_pct)
    return max(0, hp_cost), False


# ── Berry availability by progression ─────────────────────────────────────────

def berry_available_at_badge(berry_name, badge_count):
    """Check if a specific berry has been unlocked at the current badge count.

    Uses BERRY_LOCATIONS data (loaded from data/{game}/berry_locations.json).
    Returns True if any location for the berry has badge_req <= badge_count.
    Returns True if BERRY_LOCATIONS has no data (graceful fallback).
    """
    if not BERRY_LOCATIONS:
        return True  # No location data — assume available

    berry_data = BERRY_LOCATIONS.get(berry_name)
    if not berry_data:
        return False  # Berry not in data — unknown berry, not available

    locations = berry_data.get("locations", [])
    if not locations:
        return False

    for loc in locations:
        if loc.get("badge_req", 99) <= badge_count:
            return True
    return False


def available_berries_of_type(berry_type, badge_count):
    """Get all available berries of a given type at the current badge count.

    Args:
        berry_type: "confuse", "status", "sleep", "paralysis", "burn", "poison", "freeze", "any"
        badge_count: Current number of badges

    Returns list of available berry names.
    """
    if berry_type == "confuse":
        candidates = _CONFUSE_CURE_BERRIES
    elif berry_type == "status":
        candidates = set(_STATUS_CURE_BERRIES.keys())
    elif berry_type in ("sleep", "paralysis", "burn", "poison", "freeze", "any"):
        candidates = {b for b, t in _STATUS_CURE_BERRIES.items() if t == berry_type or t == "any"}
    else:
        return []

    return [b for b in candidates if berry_available_at_badge(b, badge_count)]


# ── AI free-turn prediction ────────────────────────────────────────────────

def predict_free_turn(matchup, boss_team_data=None, turn=1):
    """Predict the probability that the boss uses a non-damaging move.

    This models AI behavior from the pret decompilation:
    - Bosses with stat-up moves (Harden) get +2 score at full HP ~50% of time
    - Bosses with Recover get boosted when HP < 50% but not at full HP
    - SETUP_FIRST_TURN flag gives +2 to setup moves on turn 1 (~69% chance)

    Returns dict:
        free_turn_prob: float — probability boss uses a non-damaging move
        setup_moves: list of move names that are non-damaging
        reason: str — why the boss might use a setup move
    """
    setup_moves = []
    damage_moves = []
    recovery_moves = []

    for inc in matchup.get("incoming", []):
        if inc.get("error"):
            continue
        name = inc.get("move", "")
        dmg = inc.get("damage_range", [0, 0])
        info = MOVE_EFFECTS.get(name, {})
        effect = info.get("effect", "")
        if dmg[1] <= 0:
            if info.get("category") == "healing":
                recovery_moves.append(name)
            elif effect.startswith("EFFECT_") and "UP" in effect:
                setup_moves.append(name)
            else:
                setup_moves.append(name)  # Other non-damage (Harden, etc.)
        else:
            damage_moves.append(name)

    if not setup_moves and not recovery_moves:
        return {"free_turn_prob": 0.0, "setup_moves": [], "reason": ""}

    # Estimate probability of non-damaging move selection
    # Based on AI scoring: stat-up moves get +2 at full HP with ~50% random check
    # This means ~50% chance the setup move outscores damage moves on turn 1
    # On later turns, setup is less likely (HP drops, scores adjust)
    n_damage = len(damage_moves)
    n_setup = len(setup_moves)

    if turn == 1 and n_setup > 0:
        # Turn 1: full HP, setup moves get +2 with ~50% random chance
        # Rough estimate: setup move wins ~40-60% of the time
        setup_prob = min(0.60, 0.30 + 0.10 * n_setup)
        reason = f"Boss may use {setup_moves[0]} on turn 1 (AI scores setup +2 at full HP)"
    elif turn == 1 and recovery_moves and not setup_moves:
        # Turn 1 with only recovery moves: boss won't heal at full HP
        setup_prob = 0.0
        reason = ""
    else:
        # Later turns: much less likely to setup
        setup_prob = max(0.05, 0.15 - turn * 0.05) if n_setup > 0 else 0.0
        reason = ""

    # Recovery moves at full HP: 0% chance (boss won't Recover at 100%)
    # Recovery moves at low HP: high chance (boss tries to heal)
    # This is already handled in the Monte Carlo simulation, so we don't
    # add recovery to free_turn_prob here

    return {
        "free_turn_prob": setup_prob,
        "setup_moves": setup_moves,
        "reason": reason,
    }


# ── Stone evolution helpers ────────────────────────────────────────────────

def get_available_stone_evolutions(party, badge_count=None):
    """Check which party members can evolve via available evolution stones.

    Returns list of dicts:
        mon_species: str — current species
        evolved_species: str — evolved form
        stone: str — required stone name
        moves_lost: list of (move_name, level) — moves the base form learns but evo doesn't
        moves_gained: list — moves only the evo learns (from Lv1)
        stat_gains: dict — stat name → (old_base, new_base) gains
        safe: bool — whether evolving is generally safe (few key moves lost)
    """
    from core.game_logic import EVOLUTION_STONES as _EVO_STONES

    results = []

    for mon in party:
        species = mon.get("species", "")
        for stone_name, stone_data in _EVO_STONES.items():
            evolves = stone_data.get("evolves", {})
            if species not in evolves:
                continue

            # Check badge requirement
            locations = stone_data.get("locations", [])
            if not locations:
                continue
            min_badge = min(loc.get("badge_req", 99) for loc in locations)
            if badge_count is not None and min_badge > badge_count:
                continue

            evolved_species = evolves[species]

            # Compare learnsets
            base_learnset = LEARNSETS.get(species, [])
            evo_learnset = LEARNSETS.get(evolved_species, [])

            base_moves = {mv: lvl for lvl, mv in base_learnset}
            evo_moves = {mv: lvl for lvl, mv in evo_learnset}

            # Moves lost: base learns them at later levels, evo doesn't
            mon_level = mon.get("level", 50)
            moves_lost = [(mv, lvl) for mv, lvl in base_moves.items()
                          if mv not in evo_moves and lvl > mon_level]

            # Moves gained: evo learns at Lv1 that base doesn't have yet
            moves_gained = [mv for lvl, mv in evo_learnset
                           if mv not in base_moves or base_moves[mv] <= mon_level]

            # Stat comparison
            base_sp = SPECIES_DATA.get(species)
            evo_sp = SPECIES_DATA.get(evolved_species)
            stat_gains = {}
            if base_sp and evo_sp:
                stat_names = ["HP", "Atk", "Def", "SpA", "SpD", "Spe"]
                for i, stat in enumerate(stat_names):
                    old = base_sp[1][i] if len(base_sp) > 1 else 0
                    new = evo_sp[1][i] if len(evo_sp) > 1 else 0
                    if new != old:
                        stat_gains[stat] = (old, new)

            # Safety assessment: key moves lost?
            # "Key" moves = STAB, high-power, status heals
            key_moves_lost = []
            for mv, lvl in moves_lost:
                info = MOVE_EFFECTS.get(mv, {})
                if info.get("power", 0) >= 60:
                    key_moves_lost.append(mv)
                elif info.get("category") == "healing":
                    key_moves_lost.append(mv)
                elif info.get("effect") in ("EFFECT_SLEEP", "EFFECT_PARALYZE",
                                            "EFFECT_CONFUSE"):
                    key_moves_lost.append(mv)

            # Safe to evolve if few key moves are lost
            safe = len(key_moves_lost) <= 1

            results.append({
                "mon_species": species,
                "evolved_species": evolved_species,
                "stone": stone_name,
                "moves_lost": moves_lost,
                "moves_gained": moves_gained,
                "key_moves_lost": key_moves_lost,
                "stat_gains": stat_gains,
                "safe": safe,
                "min_badge": min_badge,
            })

    return results
