"""Matchup evaluation, damage calculation, and capability assessment (moved from matchup.py).

Core combat math: AI simulation, damage prediction, and readiness checks.
All functions operate on Smogon bridge matchup dicts.
"""

import json
import math
import os

from core.boss_team import boss_key as make_boss_key
from core.game_data import (
    MOVE_EFFECTS, MULTI_TURN_MOVES,
    get_move_info, get_move_category, stat_stage_mult,
)
from core.gen_mechanics import GEN


# ── Move effects DB (lazy-loaded from data/move_effects.json) ────────────────
_MOVE_EFFECTS_DB: dict = {}


def _ensure_effects_db():
    global _MOVE_EFFECTS_DB
    if _MOVE_EFFECTS_DB:
        return
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "move_effects.json")
    path = os.path.normpath(path)
    if os.path.exists(path):
        with open(path) as f:
            _MOVE_EFFECTS_DB.update(json.load(f).get("moves", {}))


def _move_secondary_stat_drop(move_name: str):
    """Return (stat, probability) if a damaging move has a stat-lowering secondary.

    Returns None if the move has no stat-lowering secondary.
    stat is one of: 'def', 'spd', 'atk', 'spa', 'spe'.
    """
    _ensure_effects_db()
    entry = _MOVE_EFFECTS_DB.get(move_name)
    if not entry:
        return None
    effect = entry.get("effect", "")
    sec = entry.get("secondary_chance", 0)
    if sec <= 0:
        return None
    # Map effect constants to stat names
    _STAT_DROP_EFFECTS = {
        "EFFECT_ATTACK_DOWN_HIT": "atk",
        "EFFECT_DEFENSE_DOWN_HIT": "def",
        "EFFECT_SPECIAL_ATTACK_DOWN_HIT": "spa",
        "EFFECT_SPECIAL_DEFENSE_DOWN_HIT": "spd",
        "EFFECT_SPECIAL_DEFENSE_DOWN_HIT_2": "spd",
        "EFFECT_SPEED_DOWN_HIT": "spe",
    }
    stat = _STAT_DROP_EFFECTS.get(effect)
    if stat:
        return (stat, sec / 100.0)
    return None


def get_matchup(matchups, player_species, boss_species, boss_level):
    p_data = matchups.get(player_species, {})
    key = make_boss_key(boss_species, boss_level)
    return p_data.get(key)


def is_immune_to_boss(matchup):
    """Check if player takes 0 damage from all boss damaging moves."""
    incoming = matchup.get("incoming", [])
    if not incoming:
        return False
    for inc in incoming:
        if inc.get("error"):
            continue
        if inc["damage_range"][1] > 0:
            return False
    return True


def adjusted_boss_dmg(base_dmg, is_physical, boss_stages, has_screen,
                      player_def_stage=0):
    """Calculate boss damage adjusted for boss atk stages, screens, and player def drops.

    player_def_stage: player's defense stat stage (0 = neutral, negative = dropped).
    Damage scales inversely with defense: lower def = more damage.
    """
    boost_key = "atk" if is_physical else "spa"
    mult = stat_stage_mult(boss_stages.get(boost_key, 0))
    dmg = int(base_dmg * mult)
    scr_key = "physical" if is_physical else "special"
    if has_screen.get(scr_key, False):
        dmg = max(1, dmg // 2)
    # Player defense drop: damage increases as defense drops
    if player_def_stage != 0:
        def_mult = stat_stage_mult(player_def_stage)
        if def_mult > 0:
            dmg = max(1, int(dmg / def_mult))
    return max(1, dmg) if base_dmg > 0 else 0


def adjusted_player_dmg(base_dmg, player_is_phys, boss_stages, has_screen):
    def_key = "def" if player_is_phys else "spd"
    mult = stat_stage_mult(boss_stages.get(def_key, 0))
    dmg = max(1, int(base_dmg / mult))
    scr_key = "physical" if player_is_phys else "special"
    if has_screen.get(scr_key, False):
        dmg = max(1, dmg // 2)
    return dmg


def has_leech_seed(m, boss_types=None):
    """Check if the player mon has Leech Seed in this matchup's outgoing moves.

    Returns False if the boss is Grass-type (immune to Leech Seed).
    boss_types: optional list of boss type strings (e.g. ["Grass", "Poison"]).
                If not provided, reads from m["boss_types"] if available.
    """
    if boss_types is None:
        boss_types = m.get("boss_types", [])
    if boss_types and "Grass" in boss_types:
        return False
    for entry in m.get("outgoing", []):
        if entry.get("move") == "Leech Seed":
            return True
    return False


def ai_simulate(m, incoming, combat_hp, worst_case, boss_types=None):
    """Turn-by-turn Gen 3 FRLG good-AI combat simulation."""
    idx = 1 if worst_case else 0
    out_idx = 0 if worst_case else 1

    player_out_base = m["best_outgoing"]["damage_range"][out_idx]
    if player_out_base <= 0:
        return 9999

    boss_hp_max = m.get("boss_hp", 9999)
    player_faster = m["player_faster"]

    pmove_name = m["best_outgoing"]["move"]
    pmove_info = get_move_info(pmove_name)
    player_is_phys = True
    if pmove_info:
        player_is_phys = (get_move_category(pmove_info[0], pmove_name) == "Physical")

    dmg_moves = []
    ndmg_moves = []

    for entry in incoming:
        if entry.get("error"):
            continue
        mname = entry["move"]
        dmg = entry["damage_range"]
        if dmg[1] > 0:
            minfo = get_move_info(mname)
            is_phys = True
            if minfo:
                is_phys = (get_move_category(minfo[0], mname) == "Physical")
            dm_entry = {
                "name": mname, "min": dmg[0], "max": dmg[1],
                "physical": is_phys,
                "multi_turn": mname in MULTI_TURN_MOVES,
            }
            # Annotate with stat-lowering secondary (e.g., Crunch lowers Sp.Def)
            stat_drop = _move_secondary_stat_drop(mname)
            if stat_drop:
                dm_entry["stat_drop"] = stat_drop  # (stat_name, probability)
            dmg_moves.append(dm_entry)
        else:
            effect = MOVE_EFFECTS.get(mname)
            if effect:
                ndmg_moves.append({"name": mname, **effect})

    if not dmg_moves:
        return 0

    offensive_setups = [nd for nd in ndmg_moves
                        if nd.get("category") == "setup"
                        and any(k in nd.get("boosts", {}) for k in ("atk", "spa"))]
    defensive_setups = [nd for nd in ndmg_moves
                        if nd.get("category") == "setup"
                        and any(k in nd.get("boosts", {}) for k in ("def", "spd"))
                        and not any(k in nd.get("boosts", {}) for k in ("atk", "spa"))]
    all_setups = [nd for nd in ndmg_moves if nd.get("category") in ("setup",)]
    evasions = [nd for nd in ndmg_moves if nd.get("category") == "evasion"]
    sleep_moves = [nd for nd in ndmg_moves
                   if nd.get("category") == "status" and nd.get("effect") == "sleep"]
    para_moves = [nd for nd in ndmg_moves
                  if nd.get("category") == "status" and nd.get("effect") == "paralysis"]
    heals = [nd for nd in ndmg_moves if nd.get("category") == "healing"]
    screens = [nd for nd in ndmg_moves if nd.get("category") == "screen"]

    leech_seed = has_leech_seed(m, boss_types=boss_types)
    leech_dmg = boss_hp_max // 8 if leech_seed else 0

    p_hp = combat_hp
    b_hp = boss_hp_max
    boss_stages = {"atk": 0, "spa": 0, "def": 0, "spd": 0}
    player_stages = {"def": 0.0, "spd": 0.0, "atk": 0.0, "spa": 0.0,
                     "spe": 0.0}
    has_screen_state = {"physical": False, "special": False}
    total_dmg = 0
    status_inflicted = False
    heal_count = 0
    max_heals = 2 if heals else 0
    turn = 0
    seeded = False

    def _player_def_stage(is_phys):
        """Get current player defense stage for boss damage calc."""
        if is_phys:
            return int(player_stages["def"])
        return int(player_stages["spd"])

    def _apply_stat_drops(dm):
        """Apply expected stat drops from a boss damaging move."""
        stat_drop = dm.get("stat_drop")
        if not stat_drop:
            return
        stat, prob = stat_drop
        player_stages[stat] = max(-6, player_stages[stat] - prob)

    while b_hp > 0 and p_hp > 0 and turn < 50:
        turn += 1

        if leech_seed and not seeded and turn == 1:
            seeded = True
            best_atk = 0
            for dm in dmg_moves:
                boosted = adjusted_boss_dmg(
                    dm[("max" if worst_case else "min")],
                    dm["physical"], boss_stages, has_screen_state,
                    _player_def_stage(dm["physical"]))
                if boosted > best_atk:
                    best_atk = boosted
            total_dmg += best_atk
            p_hp -= best_atk
            b_hp -= leech_dmg
            p_hp = min(combat_hp, p_hp + leech_dmg)
            continue

        if player_faster:
            p_out = adjusted_player_dmg(player_out_base, player_is_phys,
                                        boss_stages, has_screen_state)
            b_hp -= p_out
            if b_hp <= 0:
                break

        best_ko_dmg = 0
        best_ko_multi = False
        non_multi_ko = False
        for dm in dmg_moves:
            boosted_max = adjusted_boss_dmg(dm["max" if worst_case else "min"],
                                            dm["physical"], boss_stages, has_screen_state,
                                            _player_def_stage(dm["physical"]))
            if boosted_max >= p_hp:
                if dm["multi_turn"]:
                    if boosted_max > best_ko_dmg and not non_multi_ko:
                        best_ko_dmg = boosted_max
                        best_ko_multi = True
                else:
                    if boosted_max > best_ko_dmg or best_ko_multi:
                        best_ko_dmg = boosted_max
                        best_ko_multi = False
                        non_multi_ko = True

        if best_ko_dmg > 0 and not best_ko_multi:
            total_dmg += best_ko_dmg
            p_hp -= best_ko_dmg
        elif best_ko_dmg > 0 and best_ko_multi:
            pass
        else:
            used_non_attack = False

            if sleep_moves and not status_inflicted:
                status_inflicted = True
                used_non_attack = True
                sleep_turns = GEN.sleep_turns[1] if worst_case else GEN.sleep_turns[0]
                for _ in range(sleep_turns):
                    if b_hp <= 0:
                        break
                    best_atk = 0
                    for dm in dmg_moves:
                        boosted = adjusted_boss_dmg(
                            dm[("max" if worst_case else "min")],
                            dm["physical"], boss_stages, has_screen_state,
                            _player_def_stage(dm["physical"]))
                        if boosted > best_atk:
                            best_atk = boosted
                        _apply_stat_drops(dm)
                    total_dmg += best_atk
                    p_hp -= best_atk

            elif para_moves and player_faster and not status_inflicted:
                status_inflicted = True
                used_non_attack = True
                player_faster = False

            elif turn == 1 and (offensive_setups or defensive_setups or all_setups):
                best_setup = (offensive_setups or all_setups)[0]
                for stat, amount in best_setup.get("boosts", {}).items():
                    if stat in boss_stages:
                        boss_stages[stat] = min(6, boss_stages[stat] + amount)
                used_non_attack = True

            elif evasions and b_hp > boss_hp_max * 0.7:
                used_non_attack = True

            elif (offensive_setups and boss_stages.get("spa", 0) < 3
                  and boss_stages.get("atk", 0) < 3 and turn <= 3):
                best_setup = offensive_setups[0]
                for stat, amount in best_setup.get("boosts", {}).items():
                    if stat in boss_stages:
                        boss_stages[stat] = min(6, boss_stages[stat] + amount)
                used_non_attack = True

            elif heals and heal_count < max_heals and b_hp < boss_hp_max * 0.5:
                heal_amt = int(boss_hp_max * heals[0].get("amount", 0.5))
                b_hp = min(boss_hp_max, b_hp + heal_amt)
                heal_count += 1
                used_non_attack = True

            elif screens:
                for scr in screens:
                    halves = scr.get("halves")
                    if halves and not has_screen_state.get(halves, False):
                        has_screen_state[halves] = True
                        used_non_attack = True
                        break

            if not used_non_attack:
                best_atk = 0
                best_dm = None
                for dm in dmg_moves:
                    boosted = adjusted_boss_dmg(
                        dm[("max" if worst_case else "min")],
                        dm["physical"], boss_stages, has_screen_state,
                        _player_def_stage(dm["physical"]))
                    if boosted > best_atk:
                        best_atk = boosted
                        best_dm = dm
                total_dmg += best_atk
                p_hp -= best_atk
                if best_dm:
                    _apply_stat_drops(best_dm)

        if not player_faster:
            if p_hp <= 0:
                break
            p_out = adjusted_player_dmg(player_out_base, player_is_phys,
                                        boss_stages, has_screen_state)
            b_hp -= p_out

        if seeded and b_hp > 0:
            b_hp -= leech_dmg
            p_hp = min(combat_hp, p_hp + leech_dmg)

    return combat_hp - p_hp


def _move_accuracy(move_name: str) -> float:
    """Get accuracy factor for a move (0.0–1.0).

    Returns 1.0 for sure-hit or unknown moves.  Used to weight
    expected damage: a move with 85% accuracy effectively deals
    85% of its listed damage over many turns.
    """
    info = get_move_info(move_name)
    if not info:
        return 1.0
    acc = info[2]  # (type, power, accuracy)
    if acc == 0 or acc is None:
        return 1.0  # Sure-hit moves (Swift, Aerial Ace) have accuracy 0 or None
    return min(1.0, max(0.0, acc / 100.0))


def combat_damage(m, worst_case=True, combat_hp=None, boss_types=None):
    if not m or not m.get("worst_incoming"):
        return 0
    if not m.get("best_outgoing"):
        return 9999

    incoming = m.get("incoming", [])
    if incoming and combat_hp is not None and combat_hp > 0:
        return ai_simulate(m, incoming, combat_hp, worst_case, boss_types=boss_types)

    idx = 1 if worst_case else 0
    boss_hp = m.get("boss_hp", 9999)
    leech_dmg = boss_hp // 8 if has_leech_seed(m, boss_types=boss_types) else 0
    out_idx = 0 if worst_case else 1
    out_per_hit = m["best_outgoing"]["damage_range"][out_idx]

    # Accuracy weighting: low-accuracy moves deal less expected damage
    move_name = m["best_outgoing"].get("move", "")
    acc_factor = _move_accuracy(move_name)
    effective_out = int(out_per_hit * acc_factor) + leech_dmg

    turns = math.ceil(boss_hp / max(1, effective_out)) if effective_out > 0 else m["turns_to_ko_boss"][idx]
    dmg_per_hit = m["worst_incoming"]["damage_range"][idx]
    hits = max(0, turns - 1) if m["player_faster"] else turns

    # Charge moves: first turn is charge (no damage taken by player)
    if move_name in ("Dig", "Fly", "Dive", "Bounce", "Solar Beam",
                     "Sky Attack", "Skull Bash", "Razor Wind"):
        hits = max(0, hits - 1)
    # Recharge moves: user can't act next turn (extra free hit for boss)
    if move_name in ("Hyper Beam", "Blast Burn", "Frenzy Plant", "Hydro Cannon"):
        hits += 1

    total_damage = hits * dmg_per_hit

    # Recoil self-damage
    _RECOIL_FRACTIONS = {
        "Double-Edge": 1/3, "Head Smash": 1/2,
    }
    _RECOIL_MOVES = {"Double-Edge", "Take Down", "Submission", "Brave Bird",
                     "Flare Blitz", "Volt Tackle", "Wood Hammer", "Head Smash"}
    if move_name in _RECOIL_MOVES:
        out_dmg = m["best_outgoing"]["damage_range"][out_idx]
        frac = _RECOIL_FRACTIONS.get(move_name, 0.25)
        recoil_per_hit = max(1, int(out_dmg * frac))
        total_damage += recoil_per_hit * turns

    # Rampage confusion cost (Thrash/Outrage/Petal Dance lock then confuse)
    if move_name in ("Thrash", "Outrage", "Petal Dance"):
        # After 2-3 turn rampage, user is confused for 2-5 turns
        # During confusion: 50% skip + self-damage each turn
        worst_in = m.get("worst_incoming", {})
        boss_dmg_max = worst_in.get("damage_range", [0, 0])[1] if worst_in else 0
        if boss_dmg_max > 0:
            # Average confusion: 3.5 turns, ~50% of turns wasted (boss hits freely)
            avg_conf_turns = 3.5
            confusion_cost = int(boss_dmg_max * avg_conf_turns * 0.5)
            total_damage += confusion_cost

    return total_damage


def can_handle(m, current_hp, is_switch=False, vol_switch_dmg=None):
    if not m or not m.get("best_outgoing"):
        return False
    switch_dmg = 0
    if is_switch:
        if vol_switch_dmg is not None:
            switch_dmg = vol_switch_dmg[1]
        else:
            switch_dmg = m.get("switch_in_damage", [0, 0])[1]
    chp = current_hp - switch_dmg
    if chp <= 0:
        return False
    damage = combat_damage(m, worst_case=True, combat_hp=chp)
    return chp > damage


def can_handle_risky(m, current_hp, is_switch=False, vol_switch_dmg=None):
    if not m or not m.get("best_outgoing"):
        return False
    switch_dmg = 0
    if is_switch:
        if vol_switch_dmg is not None:
            switch_dmg = vol_switch_dmg[0]
        else:
            switch_dmg = m.get("switch_in_damage", [0, 0])[0]
    chp = current_hp - switch_dmg
    if chp <= 0:
        return False
    damage = combat_damage(m, worst_case=False, combat_hp=chp)
    return chp > damage


def hp_after_fight(m, current_hp, is_switch=False, worst_case=True, vol_switch_dmg=None):
    idx = 1 if worst_case else 0
    switch_dmg = 0
    if is_switch:
        if vol_switch_dmg is not None:
            switch_dmg = vol_switch_dmg[idx]
        else:
            switch_dmg = m.get("switch_in_damage", [0, 0])[idx]
    chp = current_hp - switch_dmg
    if chp <= 0:
        return 0
    damage = combat_damage(m, worst_case=worst_case, combat_hp=chp)
    return max(0, chp - damage)


def voluntary_switch_dmg(matchups, pivot_damage, current, fighter,
                         b_species, b_level):
    boss_key = make_boss_key(b_species, b_level)
    pd = pivot_damage.get(boss_key, {})
    if not pd:
        return None
    current_m = get_matchup(matchups, current, b_species, b_level)
    if not current_m or not current_m.get("worst_incoming"):
        return None
    boss_move = current_m["worst_incoming"]["move"]
    dmg = pd.get(boss_move, {}).get(fighter)
    return dmg


def get_hp(matchups, species):
    p_data = matchups.get(species, {})
    for _key, m in p_data.items():
        return m.get("player_hp", 100)
    return 100


def chip_info(m, current_hp, is_switch=False, vol_switch_dmg=None, boss_types=None):
    if not m or not m.get("best_outgoing"):
        return 0, 0, 0, True
    out_min, out_max = m["best_outgoing"]["damage_range"]
    if out_max <= 0:
        return 0, 0, 0, True
    in_max = m["worst_incoming"]["damage_range"][1] if m.get("worst_incoming") else 0
    eff_hp = current_hp
    if is_switch:
        if vol_switch_dmg is not None:
            eff_hp -= vol_switch_dmg[1]
        else:
            eff_hp -= m.get("switch_in_damage", [0, 0])[1]
    if eff_hp <= 0:
        return 0, 0, 0, True
    if in_max <= 0:
        return 9999, 9999, 999, False
    boss_hp = m.get("boss_hp", 9999)
    leech_dmg = boss_hp // 8 if has_leech_seed(m, boss_types=boss_types) else 0
    turns_alive = math.ceil(eff_hp / in_max)
    if m["player_faster"]:
        hits = turns_alive
    else:
        hits = max(0, turns_alive - 1)
    chip_worst = hits * out_min + hits * leech_dmg
    chip_best = hits * out_max + hits * leech_dmg
    dies = chip_worst < boss_hp
    return chip_worst, chip_best, hits, dies
