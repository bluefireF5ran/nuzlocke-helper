"""Nuzlocke Battle Analyzer -- CLI REPL.

Usage (via app.py):
    python app.py --cli
    python app.py --cli --watch
"""

import os
import sys
import threading

import config
from core.game_data import (
    BOSSES, TMS, ENCOUNTERS, SPECIES_DATA,
    detect_player_starter, format_encounter_context, get_next_boss,
)
from core.game_logic import reload_game
from core.trainers import GAUNTLETS
from core.game_registry import registry
from analysis.gauntlet import analyze_gauntlet, format_gauntlet, format_gauntlet_list
from analysis.pivot_sack import (
    compute_future_value, recommend_sack, analyze_sack_plans,
    format_future_value, format_sack_analysis,
)
from analysis.exp_advisor import analyze_exp, format_exp_advisor
from core.save_parser import read_save
from core.run_state import (
    load_state, save_state, mark_tm_used, mark_item_collected,
    claim_encounter, record_death, mark_trainer_defeated,
    detect_tm_usage, get_used_tm_moves, format_run_state,
)
from bridge.smogon_bridge_client import call_smogon_bridge, build_smogon_party, build_smogon_boss_team
from analysis.battle import analyze_boss_fight, recommend_roster, find_best_plan, find_status_threats
from analysis.capture_helper import gen3_catch_probability, compute_wild_hp, analyze_capture, format_capture
from analysis.encounter_tracker import build_encounter_tracker, format_tracker, suggest_route_order, format_route_suggestions
from analysis.coverage import analyze_team_coverage, format_coverage, get_coverage_warnings
from analysis.recommender import (
    recommend_items, format_item_recommendations,
    recommend_tms_for_boss, format_tm_recommendations,
    check_pending_evolutions,
)
from cli.formatting import _ai_matchup_notes, _annotate_move, format_analysis, _shorten_calc


class SaveWatcher:
    """Background thread that polls the save file for changes."""

    def __init__(self, sav_path, interval=2.0):
        self.sav_path = sav_path
        self.interval = interval
        self.last_mtime = os.path.getmtime(sav_path)
        self.changed = threading.Event()
        self._stop = threading.Event()

    def start(self):
        t = threading.Thread(target=self._poll, daemon=True)
        t.start()

    def stop(self):
        self._stop.set()

    def _poll(self):
        while not self._stop.is_set():
            try:
                mtime = os.path.getmtime(self.sav_path)
                if mtime != self.last_mtime:
                    self.last_mtime = mtime
                    self.changed.set()
            except OSError:
                pass
            self._stop.wait(self.interval)

    def consume_change(self):
        if self.changed.is_set():
            self.changed.clear()
            return True
        return False


def print_help():
    print(
        """
================================================================
 NUZLOCKE BATTLE ANALYZER - Commands
----------------------------------------------------------------
 /boss [name]   Analyze a specific boss fight
 /next          Analyze the next boss (auto-detected)
 /team          Show your current team (+ evolution tracker)
 /pc            Show PC Pokemon
 /status        Show badges, money, and bag
 /coverage      Show team type coverage analysis
 /items         Show item & evolution stone recommendations
 /catch X Lv [N ball]  Capture helper
     Example: /catch Mankey 3 2 pokeball
     Example: /catch Abra 7 5 greatball 3 pokeball
 /encounters    Show available encounters
 /tracker       Show encounter route tracker
 /route         Encounter routing optimizer (best routes to visit)
 /all           Analyze ALL remaining bosses
 /gauntlet      List route sections (gauntlet planner)
 /gauntlet NAME Analyze a specific gauntlet section
 /value         Show future value of each mon (sack planner)
 /value -v      Show detailed breakdown by boss
 /exp           Show EXP advisor (grinding guide vs level cap)

 Game:
 /game          Show current game and available games
 /game ID       Switch to a different game (e.g. /game emerald)

 Run State:
 /state         Show run state (used TMs, graveyard, etc.)
 /use-tm TM## Pokemon   Mark a TM as used on a Pokemon
 /death Pokemon [cause]  Record a Pokemon death
 /graveyard     Show fallen Pokemon
 /collect item  Mark an item as collected
 /claim route species|skip  Claim or skip a route encounter

 /reload        Reload save file
 /help          Show this help
 /quit          Exit

 Flags (add to /next, /boss, /all):
   -mu    Show full matchup matrix
   -team  Show your team details
   -st    Show speed tiers
 Example: /next -mu -st  or  /boss Misty -team
================================================================
"""
    )


def _print_status(state):
    badge_count = state.get("badges", 0)
    badge_list = state.get("badge_list", [])
    badge_str = ", ".join(badge_list) if badge_list else "None"
    money = state.get("money", 0)
    coins = state.get("coins", 0)
    print(f"\n{'='*55}")
    print(f"  TRAINER: {state['trainer']} ({state['gender']}) | Playtime: {state['playtime']}")
    print(f"  Badges: {badge_count}/8 FV” {badge_str}")
    print(f"  Money: ${money:,} | Coins: {coins}")
    bag = state.get("bag", {})
    for pocket_name in ["Items", "Key Items", "Poke Balls", "TM/HM", "Berries"]:
        items = bag.get(pocket_name, [])
        if not items:
            continue
        print(f"  {pocket_name}:")
        for item_name, qty in items:
            print(f"    {item_name}" + (f" x{qty}" if qty > 1 else ""))
    print(f"{'='*55}")


def _print_team(state):
    print("\n--- YOUR TEAM ---")
    for i, mon in enumerate(state["party"], 1):
        if mon.get("is_egg"):
            print(f"  {i}. [Egg]")
            continue
        sp = SPECIES_DATA.get(mon["species"])
        types = "/".join(sp[0]) if sp else "?"
        moves = [m.split("(")[0].strip() for m in mon.get("moves", []) if m]
        st = mon["stats"]
        print(f"  {i}. {mon['species']} Lv.{mon['level']} [{types}]")
        print(f"     {mon['nature']} | Moves: {', '.join(moves)}")
        print(
            f"     HP:{st['HP']} Atk:{st['Atk']} Def:{st['Def']} "
            f"SpA:{st['SpA']} SpD:{st['SpD']} Spd:{st['Spd']}"
        )

    # Evolution tracker
    badge_count = state.get("badges", 0)
    pending = check_pending_evolutions(state["party"], badge_count)
    if pending:
        print("\n--- PENDING EVOLUTIONS ---")
        for p in pending:
            icon = "!" if p["method"] in ("level", "stone") else "~"
            print(f"  [{icon}] {p['species']} -> {p['target']}: {p['detail']}")


def _print_pc(state):
    pc_list = state.get("pc", [])
    if not pc_list:
        print("\n  (No Pokemon in PC boxes)")
        return
    print(f"\n--- PC POKEMON ({len(pc_list)}) ---")
    for mon in pc_list:
        if mon.get("is_egg"):
            continue
        sp = SPECIES_DATA.get(mon["species"])
        types = "/".join(sp[0]) if sp else "?"
        moves = ", ".join(mon.get("moves", [])[:4]) or "(none)"
        iv = mon.get("ivs", {})
        print(f"  Box {mon.get('box', '?')}: {mon['species']} Lv.{mon.get('level', '?')} [{types}]")
        print(f"     {mon['nature']} | Moves: {moves}")
        print(
            "     IVs: "
            f"{iv.get('HP',0)}/{iv.get('Atk',0)}/{iv.get('Def',0)}/"
            f"{iv.get('SpA',0)}/{iv.get('SpD',0)}/{iv.get('Spd',0)}"
        )


def main():
    sav_path = config.SAVE_PATHS.get(config.ACTIVE_GAME, "")
    watch_mode = False

    for arg in sys.argv[1:]:
        if arg == "--watch":
            watch_mode = True
        elif not arg.startswith("-"):
            sav_path = arg

    print(f"Nuzlocke Battle Analyzer v1.0 FV” {registry.game_name}")
    print(f"  Game: {registry.game_id} ({registry.region})")

    if not sav_path or not os.path.exists(sav_path):
        print(f"  Save file not found: {sav_path or '(none configured)'}")
        print("  Running in data-only mode (no save file).")
        print(f"  Tip: Set SAVE_PATHS['{config.ACTIVE_GAME}'] in config.py")
        state = {
            "party": [], "pc": [], "trainer": "?", "playtime": "?",
            "badges": 0, "badge_list": [], "money": 0, "gender": "?",
            "bag": {},
        }
        run_state = {}
        prev_bag_tms = []
        player_starter = None
        max_level = 0
        boss_name, boss_data = None, None
    else:
        print(f"  Save: {sav_path}")
        state = read_save(sav_path)
        print(f"  Trainer: {state['trainer']} | Play Time: {state['playtime']}")
        print(f"  Party: {len(state['party'])} Pokemon")

        run_state = load_state(sav_path)
        used_count = len(run_state.get("used_tms", {}))
        grave_count = len(run_state.get("graveyard", []))
        if used_count or grave_count:
            print(f"  Run state: {used_count} TMs used, {grave_count} deaths")

        prev_bag_tms = list(state.get("bag", {}).get("TM/HM", []))

        player_starter = detect_player_starter(state)
        if player_starter:
            print(f"  Starter: {player_starter}")

        max_level = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
        boss_name, boss_data = get_next_boss(max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
        if boss_name:
            print(f"  Next boss: {boss_name} (Cap: {boss_data['level_cap']})")

    watcher = None
    if watch_mode:
        watcher = SaveWatcher(sav_path)
        watcher.start()
        print("  Watch mode: ON")

    print_help()

    while True:
        try:
            if watcher and watcher.consume_change():
                print("\n  Save file changed! Reloading...")
                old_bag_tms = prev_bag_tms
                state = read_save(sav_path)
                new_bag_tms = list(state.get("bag", {}).get("TM/HM", []))
                # Auto-detect TM usage
                usages = detect_tm_usage(old_bag_tms, new_bag_tms, state["party"])
                for u in usages:
                    mark_tm_used(run_state, u["tm_key"], u["pokemon"], sav_path)
                    print(f"  [Auto] {u['tm_key']} {u['move']} used on {u['pokemon']}")
                prev_bag_tms = new_bag_tms
                max_level = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
                boss_name, boss_data = get_next_boss(max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
                player_starter = detect_player_starter(state)
                print(f"  Party: {len(state['party'])} | Max Lv: {max_level}")
                if boss_name:
                    print(f"  Next boss: {boss_name}")

            cmd = input("\n> ").strip()
            if not cmd:
                continue

            if cmd.lower() in ("/quit", "/exit", "/q"):
                print("  Goodbye")
                break

            if cmd.lower() == "/help":
                print_help()
                continue

            if cmd.lower() == "/reload":
                old_bag_tms = prev_bag_tms
                state = read_save(sav_path)
                new_bag_tms = list(state.get("bag", {}).get("TM/HM", []))
                # Auto-detect TM usage
                usages = detect_tm_usage(old_bag_tms, new_bag_tms, state["party"])
                for u in usages:
                    mark_tm_used(run_state, u["tm_key"], u["pokemon"], sav_path)
                    print(f"  [Auto] {u['tm_key']} {u['move']} used on {u['pokemon']}")
                prev_bag_tms = new_bag_tms
                max_level = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
                boss_name, boss_data = get_next_boss(max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
                player_starter = detect_player_starter(state)
                save_state(run_state, sav_path)
                print(f"  Reloaded. Party: {len(state['party'])} | Next: {boss_name}")
                continue

            if cmd.lower() == "/team":
                _print_team(state)
                continue

            if cmd.lower() == "/status":
                _print_status(state)
                continue

            if cmd.lower() == "/pc":
                _print_pc(state)
                continue

            if cmd.lower() == "/encounters":
                enc_text = format_encounter_context(boss_name) if boss_name else "No boss detected"
                print(f"\n{enc_text}")
                continue

            if cmd.lower() == "/tracker":
                tracker_data = build_encounter_tracker(state)
                print(format_tracker(tracker_data, run_state=run_state))
                continue

            if cmd.lower() == "/route":
                if not boss_name:
                    print("  No next boss detected.")
                    continue
                tracker_data = build_encounter_tracker(state)
                all_mons = state["party"] + state.get("pc", [])
                owned = [m["species"] for m in all_mons if not m.get("is_egg")]
                boss_info = BOSSES.get(boss_name)
                suggestions = suggest_route_order(
                    tracker_data, run_state, boss_name, boss_info, owned,
                )
                print(format_route_suggestions(suggestions, boss_name))
                continue

            if cmd.lower() == "/coverage":
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue
                coverage = analyze_team_coverage(state["party"])
                print(format_coverage(coverage))
                continue

            if cmd.lower() == "/items":
                recs = recommend_items(state, run_state=run_state)
                print(format_item_recommendations(recs))
                continue

            # â”€â”€ Run State Commands â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

            if cmd.lower() == "/state":
                print(format_run_state(run_state))
                continue

            if cmd.lower().startswith("/use-tm"):
                parts = cmd.split()
                if len(parts) < 3:
                    print("  Usage: /use-tm TM## Pokemon")
                    print("  Example: /use-tm TM24 Gyarados")
                    continue
                tm_key = parts[1].upper()
                poke_name = parts[2]
                if tm_key not in TMS:
                    print(f"  Unknown TM: {tm_key}")
                    continue
                # Fuzzy match Pokemon name
                matched_poke = None
                for mon in state["party"] + state.get("pc", []):
                    if mon.get("is_egg"):
                        continue
                    if poke_name.lower() == mon["species"].lower():
                        matched_poke = mon["species"]
                        break
                if not matched_poke:
                    for mon in state["party"] + state.get("pc", []):
                        if mon.get("is_egg"):
                            continue
                        if poke_name.lower() in mon["species"].lower():
                            matched_poke = mon["species"]
                            break
                if not matched_poke:
                    matched_poke = poke_name  # Accept as-is
                move = TMS[tm_key]["move"]
                mark_tm_used(run_state, tm_key, matched_poke, sav_path)
                print(f"  Recorded: {tm_key} {move} -> {matched_poke}")
                continue

            if cmd.lower().startswith("/death"):
                parts = cmd.split(maxsplit=2)
                if len(parts) < 2:
                    print("  Usage: /death Pokemon [cause]")
                    print("  Example: /death Rattata Misty's Starmie")
                    continue
                species = parts[1]
                cause = parts[2] if len(parts) > 2 else None
                # Find mon data from party/PC
                level = None
                types = None
                met_loc = None
                met_lv = None
                for mon in state["party"] + state.get("pc", []):
                    if mon.get("is_egg"):
                        continue
                    if species.lower() == mon["species"].lower():
                        level = mon.get("level")
                        species = mon["species"]
                        sp = SPECIES_DATA.get(species)
                        if sp:
                            types = sp[0]
                        met_loc = mon.get("met_location")
                        met_lv = mon.get("met_level")
                        break
                record_death(run_state, species, level=level, cause=cause,
                             sav_path=sav_path, types=types,
                             met_location=met_loc, met_level=met_lv)
                lv_str = f" Lv.{level}" if level else ""
                print(f"  RIP {species}{lv_str}. Recorded in graveyard.")
                continue

            if cmd.lower() == "/graveyard":
                grave = run_state.get("graveyard", [])
                if not grave:
                    print("\n  No deaths recorded. Keep it that way!")
                else:
                    print(f"\n{'=' * 55}")
                    print(f"  GRAVEYARD FV” {len(grave)} fallen")
                    print(f"{'=' * 55}")
                    for i, g in enumerate(grave, 1):
                        sp = g['species']
                        lv_str = f" Lv.{g['level']}" if g.get('level') else ""
                        types = g.get('types')
                        if not types:
                            sp_data = SPECIES_DATA.get(sp)
                            types = sp_data[0] if sp_data else None
                        type_str = f" [{'/'.join(types)}]" if types else ""
                        print(f"\n  {i}. {sp}{lv_str}{type_str}")
                        if g.get('cause'):
                            print(f"     Cause: {g['cause']}")
                        met = g.get('met_location')
                        met_lv = g.get('met_level')
                        if met:
                            met_parts = [f"Caught: {met}"]
                            if met_lv:
                                met_parts.append(f"at Lv.{met_lv}")
                            print(f"     {' '.join(met_parts)}")
                    print(f"\n{'=' * 55}")
                continue

            if cmd.lower().startswith("/collect"):
                parts = cmd.split(maxsplit=1)
                if len(parts) < 2:
                    print("  Usage: /collect <item name>")
                    print("  Example: /collect Leftovers")
                    continue
                item_key = parts[1].strip()
                mark_item_collected(run_state, item_key, sav_path)
                print(f"  Marked '{item_key}' as collected.")
                continue

            # â”€â”€ Game Switching â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

            if cmd.lower().startswith("/game"):
                args = cmd[len("/game"):].strip()
                if not args:
                    # Show current game + available games
                    print(f"\n  Current game: {registry.game_id} FV” {registry.game_name}")
                    print(f"  Region: {registry.region} | Generation: {registry.generation}")
                    data_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
                    print("\n  Available games:")
                    import glob, json as _json
                    for gf in sorted(glob.glob(os.path.join(data_dir, "*/game.json"))):
                        try:
                            with open(gf, encoding="utf-8") as f:
                                gdata = _json.load(f)
                            gid = gdata["id"]
                            gname = gdata.get("name", gid)
                            has_sav = "âœ“" if config.SAVE_PATHS.get(gid) else "âœ—"
                            marker = " â†" if gid == registry.game_id else ""
                            print(f"    {gid:12} {gname:35} save: {has_sav}{marker}")
                        except Exception:
                            pass
                else:
                    # Switch game
                    new_game = args.lower().strip()
                    data_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", new_game)
                    if not os.path.isdir(data_dir):
                        print(f"  Unknown game: {new_game}")
                        print("  Use /game to list available games.")
                        continue
                    reload_game(new_game)
                    sav_path = config.SAVE_PATHS.get(new_game, "")
                    print(f"\n  Switched to {registry.game_name} ({registry.region})")
                    if sav_path and os.path.exists(sav_path):
                        state = read_save(sav_path)
                        run_state = load_state(sav_path)
                        prev_bag_tms = list(state.get("bag", {}).get("TM/HM", []))
                        player_starter = detect_player_starter(state)
                        max_level = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
                        boss_name, boss_data = get_next_boss(max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
                        print(f"  Save: {sav_path}")
                        print(f"  Trainer: {state['trainer']} | Party: {len(state['party'])}")
                        if boss_name:
                            print(f"  Next boss: {boss_name}")
                    else:
                        state = {"party": [], "pc": [], "trainer": "?", "playtime": "?",
                                 "badges": 0, "badge_list": [], "money": 0, "gender": "?", "bag": {}}
                        run_state = {}
                        prev_bag_tms = []
                        player_starter = None
                        max_level = 0
                        boss_name, boss_data = None, None
                        print(f"  No save file configured for {new_game}.")
                        print(f"  Tip: SAVE_PATHS['{new_game}'] in config.py")
                continue

            if cmd.lower().startswith("/claim"):
                parts = cmd.split()
                if len(parts) < 3:
                    print("  Usage: /claim <route> <species|skip>")
                    print("  Example: /claim Route1 Pidgey")
                    print("  Example: /claim Route2 skip")
                    continue
                route = parts[1]
                species = parts[2] if parts[2].lower() != "skip" else None
                claim_encounter(run_state, route, species, sav_path)
                if species:
                    print(f"  Claimed {route}: {species}")
                else:
                    print(f"  Marked {route} as skipped.")
                continue

            # â”€â”€ Boss Analysis Commands â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

            if cmd.lower().startswith("/next"):
                if not boss_name:
                    print("  No next boss detected. Party may be empty.")
                    continue
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue
                cmd_parts = cmd.lower().split()
                show_mu = "-mu" in cmd_parts
                show_team = "-team" in cmd_parts
                show_speed = "-st" in cmd_parts
                print(f"\n  Computing matchups vs {boss_name}...")
                analysis = analyze_boss_fight(state["party"], boss_name, boss_data, player_starter, pc=state.get("pc"))
                cov_warns = get_coverage_warnings(state["party"])
                tm_sugs = []
                if "matchups" in analysis:
                    badge_count = state.get("badges", 0)
                    used_tm_moves = get_used_tm_moves(run_state)
                    tm_recs = recommend_tms_for_boss(
                        analysis["party"], analysis["boss_team"],
                        analysis["matchups"], badge_count,
                        used_tms=used_tm_moves)
                    tm_sugs = format_tm_recommendations(tm_recs)
                print(format_analysis(analysis, show_matchups=show_mu,
                                      show_team=show_team, show_speed=show_speed,
                                      coverage_warnings=cov_warns, tm_suggestions=tm_sugs))
                # Sack analysis if any plan has deaths
                plans = analysis.get("plan", [])
                if plans and any(p["deaths"] > 0 for p in plans[:3]):
                    all_mons = state["party"] + state.get("pc", [])
                    fv = compute_future_value(all_mons, boss_name)
                    sack_notes = analyze_sack_plans(plans, fv)
                    if sack_notes:
                        print(format_sack_analysis(sack_notes, fv))
                continue

            if cmd.lower().startswith("/boss"):
                parts = cmd.split(maxsplit=1)
                if len(parts) < 2:
                    print("  Available bosses:")
                    for bn in BOSSES:
                        cap = BOSSES[bn]["level_cap"]
                        print(f"    {bn} (Cap: {cap})")
                    continue

                name = parts[1].strip()
                name_lower = name.lower()
                show_mu = "-mu" in name_lower
                show_team = "-team" in name_lower
                show_speed = "-st" in name_lower
                for flag in ("-mu", "-MU", "-team", "-TEAM", "-st", "-ST"):
                    name = name.replace(flag, "")
                name = name.strip()
                if not name:
                    print("  Usage: /boss <name> [-mu] [-team] [-st]")
                    continue

                matched = None
                for bn in BOSSES:
                    if name.lower() in bn.lower():
                        matched = bn
                        break
                if not matched:
                    print(f"  Boss not found: {name}")
                    continue
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue

                print(f"\n  Computing matchups vs {matched}...")
                analysis = analyze_boss_fight(state["party"], matched, BOSSES[matched], player_starter, pc=state.get("pc"))
                cov_warns = get_coverage_warnings(state["party"])
                tm_sugs = []
                if "matchups" in analysis:
                    badge_count = state.get("badges", 0)
                    used_tm_moves = get_used_tm_moves(run_state)
                    tm_recs = recommend_tms_for_boss(
                        analysis["party"], analysis["boss_team"],
                        analysis["matchups"], badge_count,
                        used_tms=used_tm_moves)
                    tm_sugs = format_tm_recommendations(tm_recs)
                print(format_analysis(analysis, show_matchups=show_mu,
                                      show_team=show_team, show_speed=show_speed,
                                      coverage_warnings=cov_warns, tm_suggestions=tm_sugs))
                # Sack analysis if any plan has deaths
                plans = analysis.get("plan", [])
                if plans and any(p["deaths"] > 0 for p in plans[:3]):
                    all_mons = state["party"] + state.get("pc", [])
                    fv = compute_future_value(all_mons, matched)
                    sack_notes = analyze_sack_plans(plans, fv)
                    if sack_notes:
                        print(format_sack_analysis(sack_notes, fv))
                continue

            if cmd.lower().startswith("/catch"):
                parts = cmd.split()
                if len(parts) < 3:
                    print("  Usage: /catch <species> <level> [count ball_type ...]")
                    continue
                target_species = parts[1]
                matched_sp = None
                for sp_name in SPECIES_DATA:
                    if target_species.lower() == sp_name.lower():
                        matched_sp = sp_name
                        break
                if not matched_sp:
                    for sp_name in SPECIES_DATA:
                        if target_species.lower() in sp_name.lower():
                            matched_sp = sp_name
                            break
                if not matched_sp:
                    print(f"  Unknown species: {target_species}")
                    continue
                try:
                    target_level = int(parts[2])
                except ValueError:
                    print(f"  Invalid level: {parts[2]}")
                    continue

                balls = {}
                remaining = parts[3:]
                i = 0
                ball_aliases = {
                    "pokeball": "Poke Ball", "poke": "Poke Ball",
                    "greatball": "Great Ball", "great": "Great Ball",
                    "ultraball": "Ultra Ball", "ultra": "Ultra Ball",
                    "netball": "Net Ball", "net": "Net Ball",
                    "nestball": "Nest Ball", "nest": "Nest Ball",
                    "repeatball": "Repeat Ball", "repeat": "Repeat Ball",
                    "timerball": "Timer Ball", "timer": "Timer Ball",
                }
                while i < len(remaining):
                    try:
                        count = int(remaining[i])
                        if i + 1 < len(remaining):
                            ball_raw = remaining[i + 1].lower().replace(" ", "")
                            ball_name = ball_aliases.get(ball_raw, "Poke Ball")
                            balls[ball_name] = balls.get(ball_name, 0) + count
                            i += 2
                        else:
                            balls["Poke Ball"] = balls.get("Poke Ball", 0) + count
                            i += 1
                    except ValueError:
                        i += 1

                if not balls:
                    balls = {"Poke Ball": 5}
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue
                print(f"\n  Computing capture analysis for {matched_sp} Lv.{target_level}...")
                cap_analysis = analyze_capture(state["party"], matched_sp, target_level, balls)
                print(format_capture(cap_analysis))
                continue

            if cmd.lower().startswith("/value"):
                if not boss_name:
                    print("  No next boss detected.")
                    continue
                all_mons = state["party"] + state.get("pc", [])
                fv = compute_future_value(all_mons, boss_name)
                show_detail = "-v" in cmd.lower().split()
                print(format_future_value(fv, current_boss=boss_name,
                                          show_breakdown=show_detail))
                continue

            if cmd.lower().startswith("/exp"):
                if not boss_data:
                    print("  No next boss detected.")
                    continue
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue
                cap = boss_data["level_cap"]
                exp_data = analyze_exp(state["party"], cap)
                print(format_exp_advisor(exp_data, cap))
                continue

            if cmd.lower().startswith("/gauntlet"):
                args = cmd[len("/gauntlet"):].strip()
                badge_count = state.get("badges", 0)
                if not args:
                    print(format_gauntlet_list(GAUNTLETS, badge_count))
                else:
                    # Fuzzy match section name
                    key_match = None
                    for key, section in GAUNTLETS.items():
                        if args.lower() in key.lower() or args.lower() in section["name"].lower():
                            key_match = key
                            break
                    if key_match:
                        result = analyze_gauntlet(state["party"], key_match, GAUNTLETS)
                        print(format_gauntlet(result))
                    else:
                        print(f"  Unknown section: {args}")
                        print("  Use /gauntlet to list available sections.")
                continue

            if cmd.lower().startswith("/all"):
                if not state["party"]:
                    print("  No Pokemon in party")
                    continue
                cmd_parts = cmd.lower().split()
                show_mu = "-mu" in cmd_parts
                show_team = "-team" in cmd_parts
                show_speed = "-st" in cmd_parts
                cov_warns = get_coverage_warnings(state["party"])
                badge_count = state.get("badges", 0)
                used_tm_moves = get_used_tm_moves(run_state)
                for bn, bd in BOSSES.items():
                    if bd["level_cap"] >= max_level:
                        print(f"\n  Computing matchups vs {bn}...")
                        analysis = analyze_boss_fight(state["party"], bn, bd, player_starter, pc=state.get("pc"))
                        tm_sugs = []
                        if "matchups" in analysis:
                            tm_recs = recommend_tms_for_boss(
                                analysis["party"], analysis["boss_team"],
                                analysis["matchups"], badge_count,
                                used_tms=used_tm_moves)
                            tm_sugs = format_tm_recommendations(tm_recs)
                        print(format_analysis(analysis, show_matchups=show_mu,
                                              show_team=show_team, show_speed=show_speed,
                                              coverage_warnings=cov_warns, tm_suggestions=tm_sugs))
                continue

            print(f"  Unknown command: {cmd}")
            print("  Type /help for available commands")

        except KeyboardInterrupt:
            print("\n  Goodbye")
            break
        except Exception as e:
            print(f"\n  Error: {e}")
            import traceback
            traceback.print_exc()

    if watcher:
        watcher.stop()


if __name__ == "__main__":
    main()
