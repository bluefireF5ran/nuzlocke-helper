#!/usr/bin/env python3
"""
Battle Test Harness — run simulator on generated test teams and compare with expectations.

Usage:
    cd Nuzlocke_Helper
    python3 scripts/run_battle_test.py                          # All Squirtle teams, Route 22
    python3 scripts/run_battle_test.py --boss "Rival - Route 22"  # Specific boss
    python3 scripts/run_battle_test.py --team team1_lucky       # Specific quality tier
    python3 scripts/run_battle_test.py --starter Bulbasaur      # Different starter
    python3 scripts/run_battle_test.py --verbose                # Detailed turn-by-turn output
    python3 scripts/run_battle_test.py --quick                  # 100 trials instead of 1000
"""

import argparse
import json
import sys
from pathlib import Path

# Ensure Nuzlocke_Helper is in path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.game_registry import registry
from core.gen_mechanics import GEN
from bridge.smogon_bridge_client import (
    build_smogon_party, build_smogon_boss_team, call_smogon_bridge,
)
from analysis.battle.monte_carlo import simulate_battle
from analysis.battle.roster import _get_hp_from_matchups
from analysis.battle.planner import find_best_plan
from analysis.battle.planner.plan_helpers import get_available_stone_evolutions
from core.pokemon_data import SPECIES_DATA


# ── Constants ────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
TEST_DATA_DIR = PROJECT_DIR / "tests" / "battle_test_data" / "frlg"

QUALITY_DIRS = [
    "team1_lucky",
    "team2_above_average",
    "team3_average",
    "team4_below_average",
    "team5_unlucky",
]


# ── Helpers ──────────────────────────────────────────────────────────────────

def find_boss_dir(starter: str, boss_name: str) -> Path | None:
    """Find the boss directory matching the given name (fuzzy)."""
    starter_dir = TEST_DATA_DIR / starter.lower()
    if not starter_dir.exists():
        return None
    # Boss name to directory slug mapping (for names that don't fuzzy-match)
    _BOSS_DIR_MAP = {
        "Rival - Oak's Lab": "01_rival_oaks_lab",
        "Rival - Route 22": "02_pre-22",
    }
    # Try exact mapped directory first
    mapped = _BOSS_DIR_MAP.get(boss_name)
    if mapped:
        target = starter_dir / mapped
        if target.is_dir():
            return target
    for d in sorted(starter_dir.iterdir()):
        if not d.is_dir():
            continue
        # Match: "02_rival_route_22" matches "Rival - Route 22"
        dir_name = d.name.lower()
        boss_clean = boss_name.lower().replace(" - ", "_").replace(" ", "_").replace("'", "")
        if boss_clean in dir_name or dir_name.split("_", 1)[1] in boss_clean:
            return d
    return None


def list_available_bosses(starter: str) -> list[str]:
    """List all available boss directories for a starter."""
    starter_dir = TEST_DATA_DIR / starter.lower()
    if not starter_dir.exists():
        return []
    bosses = []
    for d in sorted(starter_dir.iterdir()):
        if d.is_dir():
            bosses.append(d.name)
    return bosses


def load_team(team_dir: Path) -> dict:
    """Load team_info.json from a team directory."""
    info_path = team_dir / "team_info.json"
    if not info_path.exists():
        raise FileNotFoundError(f"No team_info.json in {team_dir}")
    return json.loads(info_path.read_text())


def build_player_party(team_info: dict) -> list[dict]:
    """Convert team_info party to the format expected by build_smogon_party."""
    party = []
    for p in team_info["party"]:
        party.append({
            "species": p["species"],
            "level": p["level"],
            "nature": p.get("nature", "Hardy"),
            "ability": p.get("ability", ""),
            "item": p.get("item") or "",
            "ivs": p.get("ivs", {}),
            "evs": p.get("evs", {}),
            "moves": p.get("moves", []),
            "types": p.get("types", []),
            # No is_egg flag
        })
    return party


def build_boss_team_for_sim(team_info: dict) -> list[dict]:
    """Build boss team from team_info for the Smogon bridge."""
    boss_data = {
        "pokemon": team_info["boss_team"],
        "level_cap": team_info["level_cap"],
    }
    starter = team_info.get("starter", "")
    return build_smogon_boss_team(boss_data, starter)


def run_simulation(team_info: dict, n_trials: int = 1000, verbose: bool = False) -> dict:
    """Run the full simulation pipeline for one team.

    Returns dict with:
        - team_info: original team info
        - matchup_summary: key damage ranges
        - monte_carlo: BattleResults.to_dict()
        - plan: best plan from planner (if available)
        - verbose_log: turn-by-turn data if verbose
    """
    level_cap = team_info["level_cap"]

    # Build party for bridge
    party = build_player_party(team_info)
    smogon_party = build_smogon_party(party, level_cap)

    # Build boss team for bridge
    smogon_boss = build_boss_team_for_sim(team_info)

    if not smogon_party:
        return {"error": "No valid party Pokemon"}
    if not smogon_boss:
        return {"error": "No boss Pokemon determined"}

    # ── Virtual evolved mons from available evolution stones ──────────────
    badge_count = team_info.get("badge_count", 0)
    stone_evos = []
    try:
        stone_evos = get_available_stone_evolutions(party, badge_count=badge_count)
    except Exception:
        pass
    for evo in stone_evos:
        if not evo.get("safe"):
            continue
        base_sp = evo["mon_species"]
        evolved_sp = evo["evolved_species"]
        if any(p["species"] == evolved_sp for p in smogon_party):
            continue
        base_mon = next((p for p in smogon_party if p["species"] == base_sp), None)
        if not base_mon:
            continue
        sp_data = SPECIES_DATA.get(evolved_sp)
        if not sp_data:
            continue
        types = sp_data[0] if isinstance(sp_data[0], (list, tuple)) else [sp_data[0]]
        virtual_mon = dict(base_mon)
        virtual_mon["species"] = evolved_sp
        virtual_mon["original"] = base_sp
        virtual_mon["types"] = types
        virtual_mon["evolved"] = True
        virtual_mon["_stone_evo_from"] = base_sp
        virtual_mon["_stone_name"] = evo["stone"]
        smogon_party.append(virtual_mon)

    # Call Smogon bridge for matchup data
    bridge_result = call_smogon_bridge({
        "mode": "batch",
        "party": smogon_party,
        "boss_team": smogon_boss,
        "doubles": False,
    })

    if "error" in bridge_result:
        return {"error": f"Bridge error: {bridge_result['error']}"}

    matchups = bridge_result["matchups"]

    # Build matchup summary
    matchup_summary = _summarize_matchups(matchups, smogon_party, smogon_boss)

    # Build player_mons and boss_mons for Monte Carlo
    player_mons = []
    for pm in smogon_party:
        hp = _get_hp_from_matchups(matchups, pm["species"], smogon_boss, is_player=True)
        player_mons.append({
            "species": pm["species"],
            "types": pm.get("types", []),
            "hp": hp,
            "level": pm["level"],
            "ability": pm.get("ability", ""),
            "item": pm.get("item", ""),
        })

    boss_mons = []
    for bm in smogon_boss:
        boss_key = f"{bm['species']}_Lv{bm['level']}"
        hp = _get_hp_from_matchups(matchups, bm["species"], smogon_boss, is_player=False,
                                   boss_key=boss_key)
        boss_mons.append({
            "species": bm["species"],
            "types": bm.get("types", []),
            "hp": hp,
            "level": bm["level"],
            "ability": bm.get("ability", ""),
            "item": bm.get("item", ""),
            "moves": bm.get("moves", []),
        })

    # Use planner to find optimal lead order
    plan_order = None
    best_plan = None
    try:
        plans = find_best_plan(smogon_party, smogon_boss, bridge_result,
                               badge_count=badge_count, stone_evos=stone_evos)
        if plans:
            best_plan = plans[0]
            # Extract species order from plan steps
            for step in best_plan.get("steps", []):
                sp = step.get("player")
                if sp and (plan_order is None or sp not in plan_order):
                    if plan_order is None:
                        plan_order = []
                    plan_order.append(sp)
    except Exception as e:
        print(f"    (Planner warning: {e})")

    # Run Monte Carlo
    ai_flags = team_info.get("ai_flags", 7)
    trainer_items = team_info.get("trainer_items", [])

    mc_result = simulate_battle(
        player_mons, boss_mons, matchups,
        ai_flags=ai_flags,
        trainer_items=trainer_items,
        plan_order=plan_order,
        n_trials=n_trials,
    )

    return {
        "matchup_summary": matchup_summary,
        "monte_carlo": mc_result.to_dict(),
        "player_mons": player_mons,
        "boss_mons": boss_mons,
        "plan": best_plan,
        "plan_order": plan_order,
    }


def _summarize_matchups(matchups: dict, party: list, boss_team: list) -> dict:
    """Create a human-readable summary of key matchup data."""
    summary = {}
    for pm in party:
        sp = pm["species"]
        sp_data = matchups.get(sp, {})
        if not sp_data:
            continue
        summary[sp] = {}
        for bm in boss_team:
            boss_key = f"{bm['species']}_Lv{bm['level']}"
            mu = sp_data.get(boss_key, {})
            if not mu:
                continue

            # Outgoing (player → boss)
            outgoing = []
            for out in mu.get("outgoing", []):
                if out.get("error"):
                    continue
                outgoing.append({
                    "move": out["move"],
                    "damage_range": out.get("damage_range", [0, 0]),
                    "type": out.get("type", ""),
                    "ko_chance": out.get("ko_chance"),
                })

            # Incoming (boss → player)
            incoming = []
            for inc in mu.get("incoming", []):
                if inc.get("error"):
                    continue
                incoming.append({
                    "move": inc["move"],
                    "damage_range": inc.get("damage_range", [0, 0]),
                    "type": inc.get("type", ""),
                })

            summary[sp][boss_key] = {
                "outgoing": outgoing,
                "incoming": incoming,
                "player_faster": mu.get("player_faster", False),
                "player_speed": mu.get("player_speed"),
                "boss_speed": mu.get("boss_speed"),
                "player_hp": mu.get("player_hp"),
                "boss_hp": mu.get("boss_hp"),
                "can_solo_safely": mu.get("can_solo_safely", False),
                "can_solo_risky": mu.get("can_solo_risky", False),
                "hp_remaining": mu.get("hp_remaining", [0, 0]),
                "turns_to_ko_boss": mu.get("turns_to_ko_boss"),
                "boss_turns_to_ko_player": mu.get("boss_turns_to_ko_player"),
                "switch_in_damage": mu.get("switch_in_damage", [0, 0]),
            }
    return summary


# ── Display ──────────────────────────────────────────────────────────────────

def display_header(team_info: dict):
    """Print team and boss header."""
    print("\n" + "=" * 72)
    print(f"  {team_info['boss_name']}  |  Starter: {team_info['starter']}  |  "
          f"Quality: {team_info['quality']}  |  Level Cap: {team_info['level_cap']}")
    print("=" * 72)

    # Boss team
    print("\n  BOSS TEAM:")
    for bm in team_info["boss_team"]:
        print(f"    {bm['name']:15s} Lv{bm['level']}  {bm['types']}  moves={bm['moves']}")

    # Player party
    print("\n  PLAYER PARTY:")
    for p in team_info["party"]:
        ivs_str = f"IVs={p['ivs']}" if p.get('ivs') else ""
        print(f"    {p['species']:15s} Lv{p['level']}  {p['types']}  "
              f"moves={p['moves']}  {p.get('nature','')}  {ivs_str}")


def _hp_bar(current: int, maximum: int, width: int = 10) -> str:
    """Return a small text HP bar like [████░░░░░░] 72%."""
    if maximum <= 0:
        return "[──────────] ???"
    pct = max(0, min(1, current / maximum))
    filled = round(pct * width)
    empty = width - filled
    # Color: green > 50%, yellow 25-50%, red < 25%
    if pct > 0.5:
        bar = "█" * filled + "░" * empty
    elif pct > 0.25:
        bar = "▓" * filled + "░" * empty
    else:
        bar = "▒" * filled + "░" * empty
    return f"[{bar}] {current}/{maximum} ({pct:.0%})"


def display_plan(result: dict):
    """Print the planner's recommended plan with rich battle-flow detail.

    Shows leads, switches, pivots, deaths, HP changes, and turn estimates
    in a clear visual format.
    """
    plan = result.get("plan")
    plan_order = result.get("plan_order")
    if not plan and not plan_order:
        print("\n  PLAN: (no plan generated)")
        return

    player_mons = result.get("player_mons", [])
    boss_mons = result.get("boss_mons", [])

    # Build initial HP lookup
    initial_hp = {}
    for pm in player_mons:
        initial_hp[pm["species"]] = pm.get("hp", 0)
    boss_max_hp = {}
    for bm in boss_mons:
        boss_max_hp[bm["species"]] = bm.get("hp", 0)

    # ── Header ──────────────────────────────────────────────────────────
    print("\n  ╔══════════════════════════════════════════════════════════════════╗")
    print("  ║                       BATTLE PLAN                              ║")
    print("  ╚══════════════════════════════════════════════════════════════════╝")

    if not plan:
        if plan_order:
            print(f"  Lead order: {' → '.join(plan_order)}")
        return

    # Strategy type
    strategy = plan.get("strategy", "")
    if strategy:
        strat_label = strategy.replace("_", " ").title()
        print(f"  Strategy: {strat_label}")

    # Preparations (evolve stones, equip berries)
    preparations = plan.get("preparations", [])
    if preparations:
        print(f"  Preparations:")
        for prep in preparations:
            if prep["type"] == "evolve":
                print(f"    * Evolve {prep['from']} -> {prep['to']} with {prep['stone']}")
            elif prep["type"] == "equip_berry":
                print(f"    * Equip {prep['berry']} to {prep['species']}")

    # Lead
    lead = plan.get("lead", plan_order[0] if plan_order else "?")
    lead_hp = initial_hp.get(lead, 0)
    print(f"  Lead:    {lead}  {_hp_bar(lead_hp, lead_hp)}")

    if plan_order:
        print(f"  Order:   {' → '.join(plan_order)}")

    steps = plan.get("steps", [])
    if not steps:
        return

    print()

    # ── Track HP across steps ───────────────────────────────────────────
    hp_tracker = dict(initial_hp)   # species → current worst-case HP
    current_player = lead
    death_list = []                 # species that die during the plan
    boss_idx = 0                    # which boss we're on
    prev_boss_key = None

    for i, step in enumerate(steps):
        action = step.get("action", "fight")
        player = step.get("player", "?")
        boss_key = step.get("boss", "?")
        move = step.get("move", "?")
        hp_after = step.get("hp_after", None)
        safe = step.get("safe", True)
        turns = step.get("turns")
        desc = step.get("desc", "")
        boss_move_desc = step.get("boss_move_desc", "")

        # Extract boss species from key like "Pidgey Lv9"
        boss_species = boss_key.split(" Lv")[0] if " Lv" in boss_key else boss_key

        # ── Boss transition marker ──────────────────────────────────────
        if boss_key != prev_boss_key:
            if prev_boss_key is not None:
                print(f"  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ")
            prev_boss_species = prev_boss_key.split(" Lv")[0] if prev_boss_key and " Lv" in prev_boss_key else None
            print(f"  📍 BOSS #{boss_idx + 1}: {boss_key}")
            boss_idx += 1
            prev_boss_key = boss_key

        # ── Determine action type ───────────────────────────────────────
        is_switch_action = action in ("switch", "pivot_switch")
        is_pivot_bait = action == "pivot_bait"
        is_tag_chip = action == "tag_chip"
        is_tag_finish = action == "tag_finish"
        is_status_lead = "status_lead" in action
        is_status_loop = "status_loop" in action
        is_screen_lead = "screen_lead" in action
        is_debuff_pivot = "debuff_pivot" in action
        is_level_up = action == "level_up"
        is_death_fight = "DEATH" in action
        is_risky_fight = "RISKY" in action
        is_post_status = "after" in action
        is_normal_fight = action == "fight"

        # ── HP before/after ─────────────────────────────────────────────
        hp_before = hp_tracker.get(player, 0)
        if hp_after is not None:
            hp_worst = hp_after[0] if isinstance(hp_after, (list, tuple)) and len(hp_after) >= 2 else hp_after
            hp_best = hp_after[1] if isinstance(hp_after, (list, tuple)) and len(hp_after) >= 2 else hp_after
        else:
            hp_worst, hp_best = hp_before, hp_before

        is_death = hp_worst <= 0 and not is_switch_action and not is_pivot_bait

        # ── Format step header ──────────────────────────────────────────
        if is_status_lead:
            icon = "✨"
            label = "STATUS LEAD"
        elif is_status_loop:
            icon = "🔄"
            label = "STATUS LOOP"
        elif is_level_up:
            icon = "⚡"
            label = "LEVEL UP"
        elif is_screen_lead:
            icon = "🛡️"
            label = "SCREEN LEAD"
        elif is_debuff_pivot:
            icon = "📉"
            label = "DEBUFF PIVOT"
        elif is_pivot_bait:
            icon = "🎯"
            label = "PIVOT BAIT"
        elif is_switch_action and "pivot" in action:
            icon = "🔄"
            label = "PIVOT SWITCH IN"
        elif is_switch_action:
            icon = "🔄"
            label = "SWITCH IN"
        elif is_tag_chip:
            icon = "⚔️ "
            label = "TAG CHIP"
        elif is_tag_finish:
            icon = "🏁"
            label = "TAG FINISH"
        elif is_death_fight:
            icon = "💀"
            label = "FIGHT TO THE DEATH"
        elif is_risky_fight:
            icon = "⚠️ "
            label = "RISKY FIGHT"
        elif is_post_status:
            icon = "⚔️ "
            label = "FIGHT (post-status)"
        else:
            icon = "⚔️ "
            label = "FIGHT"

        # ── Print step block ────────────────────────────────────────────
        if is_level_up:
            new_lv = step.get("new_level", "?")
            new_moves = step.get("new_moves", [])
            print(f"  ┌─ Step {i+1}: {icon} {label}")
            print(f"  │")
            print(f"  │  ⚡ {player} → Lv{new_lv}!")
            for mv in new_moves:
                print(f"  │  📝 Learned {mv}!")
            print(f"  └{'─' * 65}")
            continue

        print(f"  ┌─ Step {i+1}: {icon} {label}")
        print(f"  │")
        # Who is fighting
        if is_switch_action or is_pivot_bait:
            prev_mon = current_player
            print(f"  │  {prev_mon} → {player}   (vs {boss_key})")
            current_player = player
        else:
            print(f"  │  {player}   vs   {boss_key}")

        # Move used
        if move and move != "?":
            print(f"  │  Use: {move}")

        # Turn estimate
        if turns is not None and turns < 900:
            print(f"  │  Est. turns: ~{turns}")

        # HP change (skip for switch/pivot_bait — HP doesn't change in those steps)
        if not is_switch_action and not is_pivot_bait:
            max_hp = initial_hp.get(player, 0)
            if max_hp > 0 and hp_before > 0:
                pct_w = 100 * hp_worst / max_hp
                pct_b = 100 * hp_best / max_hp
                lost_w = hp_before - hp_worst
                print(f"  │  HP: {hp_before} → {hp_worst}-{hp_best}  "
                      f"(lose {lost_w}-{hp_before - hp_best}, {pct_w:.0f}-{pct_b:.0f}% left)")
            elif hp_before > 0:
                print(f"  │  HP: {hp_before} → {hp_worst}-{hp_best}")

        # Safety
        if is_death:
            print(f"  │  💀 {player} FAINTS!")
        elif is_risky_fight:
            print(f"  │  ⚠️  Risky — may faint")
        elif not safe and not is_switch_action and not is_pivot_bait:
            print(f"  │  ⚠️  Unsafe")

        # Extra detail per action type
        if is_pivot_bait:
            takes_move = step.get("takes_move", "?")
            takes_dmg = step.get("takes_dmg", 0)
            print(f"  │  Bait absorbs: {takes_move} ({takes_dmg} dmg)")
        elif action == "pivot_switch":
            sd = step.get("switch_damage", [0, 0])
            saved = step.get("hp_saved", 0)
            print(f"  │  Switch-in dmg: {sd[0]}-{sd[1]}   HP saved by pivot: {saved}")
        elif action == "switch":
            sd = step.get("switch_damage", [0, 0])
            print(f"  │  Switch-in dmg: {sd[0]}-{sd[1]}")
        elif is_tag_chip:
            chip_hits = step.get("chip_hits", "?")
            chip_dmg = step.get("chip_damage", [0, 0])
            boss_rem = step.get("boss_remaining", [0, 0])
            print(f"  │  Chip: {chip_hits} hits → {chip_dmg[0]}-{chip_dmg[1]} dmg")
            b_max = boss_max_hp.get(boss_species, 0)
            if b_max > 0:
                print(f"  │  Boss HP left: {boss_rem[0]}-{boss_rem[1]} / {b_max}")
        elif is_tag_finish:
            sd = step.get("switch_damage", [0, 0])
            print(f"  │  Finish switch-in dmg: {sd[0]}-{sd[1]}")

        # Descriptions from matchup data
        if desc:
            print(f"  │  → {desc}")
        if boss_move_desc:
            print(f"  │  ← Boss: {boss_move_desc}")

        print(f"  └{'─' * 65}")

        # Update tracker
        if not is_pivot_bait:   # bait mon isn't the one fighting
            hp_tracker[player] = hp_worst
            if not is_switch_action:
                current_player = player
        else:
            hp_tracker[player] = hp_worst   # bait still loses HP

        if is_death:
            death_list.append(player)

    # ── Plan Summary ────────────────────────────────────────────────────
    plan_deaths = plan.get("deaths", "?")
    hp_lost = plan.get("total_hp_lost", "?")
    risk = plan.get("max_death_risk", "?")

    print()
    print(f"  ╔══════════════════════════════════════════════════════════════╗")
    print(f"  ║  PLAN SUMMARY                                              ║")
    print(f"  ╠══════════════════════════════════════════════════════════════╣")
    print(f"  ║  Deaths: {plan_deaths}   HP Lost: {hp_lost}   Max Risk: {risk}%          ║")

    if death_list:
        fatality_str = ", ".join(death_list)
        print(f"  ║  Fatalities: {fatality_str:<46s}║")

    print(f"  ╠══════════════════════════════════════════════════════════════╣")
    print(f"  ║  Team HP after battle:                                      ║")

    # Show ALL team members, not just fighters
    all_species = list(initial_hp.keys())
    for sp in all_species:
        init = initial_hp.get(sp, 0)
        if init <= 0:
            continue
        cur = hp_tracker.get(sp, init)
        pct = cur / init if init > 0 else 0
        if cur <= 0:
            tag = "FAINTED"
        elif pct > 0.75:
            tag = "Healthy"
        elif pct > 0.5:
            tag = "Moderate"
        elif pct > 0.25:
            tag = "Low"
        else:
            tag = "Critical"
        hp_str = f"{cur}/{init} ({pct:.0%})"
        line = f"    {sp:15s}  {hp_str:>12s}  {tag}"
        print(f"  ║ {line:<61s}║")

    print(f"  ╚══════════════════════════════════════════════════════════════╝")


def display_matchups(result: dict):
    """Print matchup summary."""
    summary = result.get("matchup_summary", {})
    if not summary:
        print("\n  (No matchup data)")
        return

    print("\n  MATCHUP SUMMARY:")
    print("  " + "-" * 68)

    for sp, boss_data in summary.items():
        print(f"\n    {sp}:")
        for boss_key, mu in boss_data.items():
            # Speed comparison
            faster = mu.get("player_faster")
            p_spd = mu.get("player_speed", "?")
            b_spd = mu.get("boss_speed", "?")
            speed_str = "OUTSPEED" if faster else "UNDERSPEED"
            speed_str += f" (Spd {p_spd} vs {b_spd})"

            # Solo info
            solo = ""
            if mu.get("can_solo_safely"):
                solo = " [CAN SOLO SAFE]"
            elif mu.get("can_solo_risky"):
                solo = " [CAN SOLO RISKY]"

            # HP info
            hp_info = ""
            p_hp = mu.get("player_hp")
            b_hp = mu.get("boss_hp")
            if p_hp and b_hp:
                hp_info = f"  (HP: {p_hp} vs {b_hp})"

            # Turns to KO
            tko = mu.get("turns_to_ko_boss")
            btko = mu.get("boss_turns_to_ko_player")
            turns_info = ""
            if tko and btko:
                turns_info = f"  KO in {tko[0]}-{tko[1]}t, die in {btko[0]}-{btko[1]}t"

            # HP remaining after solo
            hp_rem = mu.get("hp_remaining", [0, 0])
            rem_str = f"  HP left: {hp_rem[0]}-{hp_rem[1]}"

            print(f"      vs {boss_key}: {speed_str}{solo}")
            print(f"        {hp_info}{turns_info}{rem_str}")

            # Outgoing
            for out in mu.get("outgoing", []):
                dr = out["damage_range"]
                pct = ""
                if out.get("ko_chance"):
                    pct = f" ({out['ko_chance']:.0%} KO)" if isinstance(out['ko_chance'], float) else f" ({out['ko_chance']})"
                # Show % of boss HP
                pct_hp = ""
                if b_hp and b_hp > 0:
                    pct_hp = f" ({100*dr[0]/b_hp:.0f}-{100*dr[1]/b_hp:.0f}% HP)"
                print(f"        → {out['move']:18s}  {dr[0]:4d}-{dr[1]:4d} dmg  [{out['type']}]{pct}{pct_hp}")

            # Incoming
            for inc in mu.get("incoming", []):
                dr = inc["damage_range"]
                pct_hp = ""
                if p_hp and p_hp > 0:
                    pct_hp = f" ({100*dr[0]/p_hp:.0f}-{100*dr[1]/p_hp:.0f}% HP)"
                print(f"        ← {inc['move']:18s}  {dr[0]:4d}-{dr[1]:4d} dmg  [{inc['type']}]{pct_hp}")


def display_monte_carlo(result: dict, team_info: dict):
    """Print Monte Carlo results."""
    mc = result.get("monte_carlo", {})
    if not mc:
        print("\n  (No Monte Carlo data)")
        return

    print("\n  MONTE CARLO RESULTS:")
    print("  " + "-" * 68)
    print(f"    Trials:          {mc.get('n_trials', 0)}")
    print(f"    Win Rate:         {mc.get('win_rate', 0):.1%}")
    print(f"    Expected Deaths:  {mc.get('expected_deaths', 0):.2f}")
    print(f"    Avg Turns:        {mc.get('avg_turns', 0):.1f}")

    # Death distribution
    dd = mc.get("death_distribution", {})
    if dd:
        print(f"    Death Distribution:")
        for k in sorted(dd.keys(), key=int):
            print(f"      {k} deaths: {dd[k]:.1%}")

    # Per-mon death counts
    mdc = mc.get("mon_death_counts", {})
    if mdc:
        n_trials = mc.get("n_trials", 1)
        print(f"    Who Dies:")
        for sp, cnt in sorted(mdc.items(), key=lambda x: -x[1]):
            pct = cnt / n_trials
            print(f"      {sp:15s}  {cnt:4d}/{n_trials}  ({pct:.1%})")

    # Switch targets — who the AI switches to
    sl = mc.get("switch_log", {})
    if sl:
        n_trials = mc.get("n_trials", 1)
        print(f"    Switch Targets:")
        for to_sp in sorted(sl.keys()):
            boss_counts = sl[to_sp]
            total_switches = sum(boss_counts.values())
            boss_parts = [f"{bsp}:{cnt}" for bsp, cnt in
                          sorted(boss_counts.items(), key=lambda x: -x[1])]
            pct = total_switches / n_trials
            print(f"      → {to_sp:15s}  {total_switches:4d} switches  ({pct:.1%}/trial)  [{', '.join(boss_parts)}]")

    # Boss move frequency
    mf = mc.get("move_frequency", {})
    if mf:
        print(f"    Boss Move Frequency:")
        for mv, cnt in sorted(mf.items(), key=lambda x: -x[1])[:10]:
            print(f"      {mv:25s}  {cnt:5d} uses")

    # Revealed moves
    rm = mc.get("revealed_moves", {})
    if rm:
        print(f"    Revealed Boss Moves:")
        for bsp, moves in rm.items():
            move_str = ", ".join(f"{m} {p:.0f}%" for m, p in moves.items())
            print(f"      {bsp}: {move_str}")

    # Turn timeline (first 10 turns)
    tl = mc.get("turn_timeline", [])
    if tl:
        print(f"    Turn Timeline (first 10 turns):")
        print(f"      {'Turn':>4s}  {'Player HP':>30s}  {'Boss HP':>30s}")
        for t in tl[:10]:
            print(f"      {t['turn']:4d}  "
                  f"avg={t['player_hp_avg']:6.0f}  "
                  f"p10={t['player_hp_p10']:6.0f}  p90={t['player_hp_p90']:6.0f}  "
                  f"avg={t['boss_hp_avg']:6.0f}  "
                  f"p10={t['boss_hp_p10']:6.0f}  p90={t['boss_hp_p90']:6.0f}")


def display_expert_analysis_section(team_info: dict):
    """Print a section for expert to fill in expected results."""
    print("\n  EXPERT EXPECTATIONS (fill in):")
    print("  " + "-" * 68)
    print(f"    Expected outcome:      ___________ (win/loss)")
    print(f"    Expected deaths:       ___________")
    print(f"    Best lead:             ___________")
    print(f"    Key strategy notes:    ___________")
    print(f"    Simulator accuracy:    ___________ (good/overestimates/underestimates)")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Battle Test Harness")
    parser.add_argument("--starter", default="Squirtle", help="Starter pokemon (default: Squirtle)")
    parser.add_argument("--boss", default="Rival - Route 22", help="Boss name (default: 'Rival - Route 22')")
    parser.add_argument("--team", default=None, help="Specific quality tier (e.g. team1_lucky)")
    parser.add_argument("--quick", action="store_true", help="100 trials instead of 1000")
    parser.add_argument("--verbose", action="store_true", help="Show detailed matchup data")
    parser.add_argument("--list", action="store_true", help="List available bosses")
    parser.add_argument("--badges", type=int, default=None, help="Override badge count (e.g. 0 for pre-badges)")
    args = parser.parse_args()

    # Initialize game registry
    registry.load("frlg")

    if args.list:
        bosses = list_available_bosses(args.starter)
        print(f"Available bosses for {args.starter}:")
        for b in bosses:
            print(f"  {b}")
        return

    # Find boss directory
    boss_dir = find_boss_dir(args.starter, args.boss)
    if not boss_dir:
        print(f"ERROR: No test data found for starter={args.starter}, boss={args.boss}")
        print(f"Available bosses: {list_available_bosses(args.starter)}")
        sys.exit(1)

    n_trials = 100 if args.quick else 1000

    # Determine which teams to run
    if args.team:
        team_dirs = [boss_dir / args.team]
    else:
        team_dirs = [boss_dir / q for q in QUALITY_DIRS]

    all_results = {}

    for team_dir in team_dirs:
        if not team_dir.exists():
            print(f"\n  SKIP: {team_dir.name} (not found)")
            continue

        team_info = load_team(team_dir)
        # Apply CLI badge override
        if args.badges is not None:
            team_info["badge_count"] = args.badges
        display_header(team_info)

        result = run_simulation(team_info, n_trials=n_trials, verbose=args.verbose)

        if "error" in result:
            print(f"\n  ERROR: {result['error']}")
            continue

        display_plan(result)
        display_matchups(result)
        display_monte_carlo(result, team_info)
        display_expert_analysis_section(team_info)

        all_results[team_dir.name] = {
            "team_info": team_info,
            "result": result,
        }

    # Summary across all teams
    if len(all_results) > 1:
        print("\n" + "=" * 72)
        print("  CROSS-TEAM SUMMARY")
        print("=" * 72)
        print(f"  {'Team':<25s} {'Win Rate':>10s} {'Exp Deaths':>12s} {'Avg Turns':>10s}")
        print("  " + "-" * 60)
        for name, data in all_results.items():
            mc = data["result"].get("monte_carlo", {})
            wr = mc.get("win_rate", 0)
            ed = mc.get("expected_deaths", 0)
            at = mc.get("avg_turns", 0)
            print(f"  {name:<25s} {wr:>9.1%} {ed:>11.2f} {at:>10.1f}")

    print()


if __name__ == "__main__":
    main()
