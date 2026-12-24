"""Analysis routes — coverage, E4 prep, EXP, future value, gauntlets (moved from analysis.py)."""

import json
import queue
import threading

from flask import Blueprint, Response, jsonify, request

from core.trainers import GAUNTLETS
from core.run_state import get_used_tm_moves
from analysis.coverage import analyze_team_coverage
from analysis.exp_advisor import analyze_exp
from analysis.pivot_sack import compute_future_value
from analysis.gauntlet import analyze_gauntlet
from web.helpers import load_state_full, species_to_sprite, api_error

bp = Blueprint("analysis", __name__)


@bp.route("/api/coverage")
def api_coverage():
    state, *_ = load_state_full()
    if not state["party"]:
        return api_error("No party", 404)
    coverage = analyze_team_coverage(state["party"])
    return jsonify(coverage)


@bp.route("/api/e4_prep")
def api_e4_prep():
    """E4 team builder — optimal team, movesets, items, fight plans."""
    from analysis.e4_prep import compute_e4_prep
    from core.pokemon_data import MOVE_DATA as _MD2

    state, run_state, _, _, _, player_starter = load_state_full()
    if not state["party"]:
        return api_error("No party data", 404)

    result = compute_e4_prep(
        party=state["party"],
        pc=state.get("pc", []),
        starter=player_starter or "",
        run_state=run_state,
    )
    if "error" in result:
        return jsonify(result)

    for tm in result.get("team", []):
        tm["sprite"] = species_to_sprite(tm["species"]) + ".png"
        typed = []
        for mv in tm.get("moves", []):
            mi = _MD2.get(mv)
            typed.append({"name": mv, "type": mi[0] if mi else "Normal"})
        tm["moveset_typed"] = typed

    for fight in result.get("fights", []):
        for bm in fight.get("boss_team", []):
            bm["sprite"] = species_to_sprite(bm.get("species", "")) + ".png"
        for plan in fight.get("plans", []):
            prev_player = plan.get("lead", "")
            for step in plan.get("steps", []):
                step["player_sprite"] = species_to_sprite(step.get("player", "")) + ".png"
                boss_str = step.get("boss", "")
                boss_sp = boss_str.rsplit(" Lv", 1)[0] if " Lv" in boss_str else boss_str
                step["boss_sprite"] = species_to_sprite(boss_sp) + ".png"
                action = step.get("action", "")
                is_switch = "switch" in action.lower() or "pivot" in action.lower()
                if is_switch and prev_player != step.get("player", ""):
                    step["prev_player_sprite"] = species_to_sprite(prev_player) + ".png"
                    step["prev_player"] = prev_player
                prev_player = step.get("player", "")

    return jsonify(result)


@bp.route("/api/exp")
def api_exp():
    state, _, _, _, boss_data, _ = load_state_full()
    if not boss_data or not state["party"]:
        return api_error("No data", 404)
    cap = boss_data["level_cap"]
    exp_data = analyze_exp(state["party"], cap)
    return jsonify({"level_cap": cap, "data": exp_data})


@bp.route("/api/value")
def api_value():
    state, _, _, boss_name, _, _ = load_state_full()
    if not boss_name:
        return api_error("No boss", 404)
    all_mons = state["party"] + state.get("pc", [])
    fv = compute_future_value(all_mons, boss_name)
    for sp, data in fv.items():
        data["sprite"] = species_to_sprite(sp) + ".png"
    return jsonify({"boss": boss_name, "values": fv})


@bp.route("/api/gauntlets")
def api_gauntlets():
    """List available gauntlet sections."""
    sections = []
    for key, data in GAUNTLETS.items():
        trainers = data.get("trainers", [])
        sections.append({
            "key": key,
            "name": data.get("name", key),
            "trainers": len(trainers),
        })
    return jsonify({"sections": sections})


@bp.route("/api/gauntlet")
def api_gauntlet():
    """Analyze a single gauntlet section."""
    section_key = request.args.get("section", "")
    if not section_key:
        return api_error("Missing section parameter")
    state, *_ = load_state_full()
    if not state["party"]:
        return api_error("No party", 404)
    result = analyze_gauntlet(state["party"], section_key, GAUNTLETS,
                              pc=state.get("pc", []))
    if result is None:
        return api_error(f"Section '{section_key}' not found", 404)

    def _serialize_scores(scores):
        return [
            {"species": sp, "score": sc,
             "counters": counters[:5], "weak_to": weak_to[:5]}
            for sp, sc, counters, weak_to in scores
        ]
    if "team_scores" in result:
        result["team_scores"] = _serialize_scores(result["team_scores"])
    if "pc_scores" in result:
        result["pc_scores"] = _serialize_scores(result["pc_scores"])
    return jsonify(result)


@bp.route("/api/boss_prep")
def api_boss_prep():
    """Team optimizer for any boss sequence — generalized E4 prep.

    Query params:
      bosses — comma-separated boss names (explicit list), OR
      from   — starting boss name (uses remaining progression)
      count  — max number of bosses (default: all remaining)
    """
    from analysis.e4_prep import compute_boss_prep
    from core.game_logic import get_remaining_bosses
    from core.pokemon_data import MOVE_DATA as _MD2

    state, run_state, max_level, current_boss, _, player_starter = load_state_full()
    if not state["party"]:
        return api_error("No party data", 404)

    bosses_param = request.args.get("bosses", "")
    from_param = request.args.get("from", "")
    count = request.args.get("count", type=int, default=0)

    if bosses_param:
        boss_names = [b.strip() for b in bosses_param.split(",") if b.strip()]
    elif from_param:
        boss_names = get_remaining_bosses(from_param)
    elif current_boss:
        boss_names = get_remaining_bosses(current_boss)
    else:
        return api_error("No boss specified")

    if count > 0:
        boss_names = boss_names[:count]

    if not boss_names:
        return api_error("No valid bosses found")

    result = compute_boss_prep(
        party=state["party"],
        pc=state.get("pc", []),
        starter=player_starter or "",
        run_state=run_state,
        boss_names=boss_names,
    )
    if "error" in result:
        return jsonify(result)

    # Enrich with sprites and typed moves (same as e4_prep)
    for tm in result.get("team", []):
        tm["sprite"] = species_to_sprite(tm["species"]) + ".png"
        typed = []
        for mv in tm.get("moves", []):
            mi = _MD2.get(mv)
            typed.append({"name": mv, "type": mi[0] if mi else "Normal"})
        tm["moveset_typed"] = typed

    for fight in result.get("fights", []):
        for bm in fight.get("boss_team", []):
            bm["sprite"] = species_to_sprite(bm.get("species", "")) + ".png"
        for plan in fight.get("plans", []):
            prev_player = plan.get("lead", "")
            for step in plan.get("steps", []):
                step["player_sprite"] = species_to_sprite(step.get("player", "")) + ".png"
                boss_str = step.get("boss", "")
                boss_sp = boss_str.rsplit(" Lv", 1)[0] if " Lv" in boss_str else boss_str
                step["boss_sprite"] = species_to_sprite(boss_sp) + ".png"
                action = step.get("action", "")
                is_switch = "switch" in action.lower() or "pivot" in action.lower()
                if is_switch and prev_player != step.get("player", ""):
                    step["prev_player_sprite"] = species_to_sprite(prev_player) + ".png"
                    step["prev_player"] = prev_player
                prev_player = step.get("player", "")

    result["boss_names"] = boss_names
    return jsonify(result)


@bp.route("/api/boss_prep_stream")
def api_boss_prep_stream():
    """SSE endpoint — streams progress events then final result for boss_prep."""
    from analysis.e4_prep import compute_boss_prep
    from core.game_logic import get_remaining_bosses
    from core.pokemon_data import MOVE_DATA as _MD2

    state, run_state, max_level, current_boss, _, player_starter = load_state_full()
    if not state["party"]:
        def _err():
            yield f"data: {json.dumps({'type': 'error', 'message': 'No party data'})}\n\n"
        return Response(_err(), mimetype="text/event-stream")

    bosses_param = request.args.get("bosses", "")
    from_param = request.args.get("from", "")
    count = request.args.get("count", type=int, default=0)
    e4_only = request.args.get("e4_only", "") == "1"

    if e4_only:
        from core.game_data import registry
        boss_names = list(registry.e4_sequence())
    elif bosses_param:
        boss_names = [b.strip() for b in bosses_param.split(",") if b.strip()]
    elif from_param:
        boss_names = get_remaining_bosses(from_param)
    elif current_boss:
        boss_names = get_remaining_bosses(current_boss)
    else:
        def _err():
            yield f"data: {json.dumps({'type': 'error', 'message': 'No boss specified'})}\n\n"
        return Response(_err(), mimetype="text/event-stream")

    if count > 0:
        boss_names = boss_names[:count]

    if not boss_names:
        def _err():
            yield f"data: {json.dumps({'type': 'error', 'message': 'No valid bosses found'})}\n\n"
        return Response(_err(), mimetype="text/event-stream")

    q = queue.Queue()

    def progress_cb(msg):
        q.put(("progress", msg))

    def run():
        try:
            result = compute_boss_prep(
                party=state["party"],
                pc=state.get("pc", []),
                starter=player_starter or "",
                run_state=run_state,
                boss_names=boss_names,
                progress_cb=progress_cb,
            )
            q.put(("result", result))
        except Exception as exc:
            q.put(("error", str(exc)))

    t = threading.Thread(target=run, daemon=True)
    t.start()

    def generate():
        step = 0
        total_steps = 6 + len(boss_names) * 3  # rough estimate
        while True:
            kind, payload = q.get()
            if kind == "progress":
                step += 1
                pct = min(int(step / total_steps * 100), 95)
                yield f"data: {json.dumps({'type': 'progress', 'message': payload, 'pct': pct})}\n\n"
            elif kind == "error":
                yield f"data: {json.dumps({'type': 'error', 'message': payload})}\n\n"
                break
            elif kind == "result":
                result = payload
                if "error" in result:
                    yield f"data: {json.dumps({'type': 'error', 'message': result['error']})}\n\n"
                    break
                # Enrich with sprites and typed moves
                for tm in result.get("team", []):
                    tm["sprite"] = species_to_sprite(tm["species"]) + ".png"
                    typed = []
                    for mv in tm.get("moves", []):
                        mi = _MD2.get(mv)
                        typed.append({"name": mv, "type": mi[0] if mi else "Normal"})
                    tm["moveset_typed"] = typed
                for fight in result.get("fights", []):
                    for bm in fight.get("boss_team", []):
                        bm["sprite"] = species_to_sprite(bm.get("species", "")) + ".png"
                    for plan in fight.get("plans", []):
                        prev_player = plan.get("lead", "")
                        for s in plan.get("steps", []):
                            s["player_sprite"] = species_to_sprite(s.get("player", "")) + ".png"
                            boss_str = s.get("boss", "")
                            boss_sp = boss_str.rsplit(" Lv", 1)[0] if " Lv" in boss_str else boss_str
                            s["boss_sprite"] = species_to_sprite(boss_sp) + ".png"
                            action = s.get("action", "")
                            is_switch = "switch" in action.lower() or "pivot" in action.lower()
                            if is_switch and prev_player != s.get("player", ""):
                                s["prev_player_sprite"] = species_to_sprite(prev_player) + ".png"
                                s["prev_player"] = prev_player
                            prev_player = s.get("player", "")
                result["boss_names"] = boss_names
                yield f"data: {json.dumps({'type': 'done', 'pct': 100, 'result': result})}\n\n"
                break

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/api/boss_list")
def api_boss_list():
    """Return all bosses in progression order for the UI selector."""
    from core.game_logic import ROUTE_PROGRESSION, BOSSES
    bosses = []
    for boss_name, _ in ROUTE_PROGRESSION:
        bd = BOSSES.get(boss_name)
        if bd:
            bosses.append({
                "name": boss_name,
                "level_cap": bd["level_cap"],
            })
    return jsonify({"bosses": bosses})


@bp.route("/api/learnable_moves")
def api_learnable_moves():
    """Return all learnable moves for a species, grouped by source.

    Query params:
      species — Pokemon species name (required)
    """
    species = request.args.get("species", "").strip()
    if not species:
        return api_error("Missing species parameter")

    from core.game_registry import registry
    from core.game_data import get_move_info, get_move_category

    # Load data sources
    learnsets = registry.learnsets()
    tm_compat = registry.tm_compat()
    tms = registry.tms()
    move_tutors = registry.move_tutors()

    # Find the party mon to get current moves
    state, *_ = load_state_full()
    current_moves = []
    for mon in state["party"]:
        if mon["species"] == species and not mon.get("is_egg"):
            current_moves = [m.split(" (")[0].strip() for m in mon.get("moves", [])]
            break
    current_set = set(current_moves)

    # Level-up moves
    levelup = []
    for entry in learnsets.get(species, []):
        lvl, move_name = entry[0], entry[1]
        if move_name not in current_set:
            mi = get_move_info(move_name)
            if mi:
                mtype, power, acc = mi
                cat = get_move_category(mtype, move_name)
                levelup.append({
                    "move": move_name, "type": mtype, "power": power,
                    "category": cat, "level": lvl, "source": "levelup",
                })

    # TM moves
    tm_moves = []
    run_state = state.get("_run_state") or {}
    used_tm_moves = get_used_tm_moves(run_state)
    for move_name in tm_compat.get(species, []):
        if move_name in current_set:
            continue
        mi = get_move_info(move_name)
        if not mi:
            continue
        mtype, power, acc = mi
        cat = get_move_category(mtype, move_name)
        # Find TM key for this move
        tm_key = None
        tm_info = None
        for tk, td in tms.items():
            if td.get("move") == move_name:
                tm_key = tk
                tm_info = td
                break
        entry = {
            "move": move_name, "type": mtype, "power": power,
            "category": cat, "source": "tm",
            "tm_key": tm_key,
            "renewable": tm_info.get("renewable", False) if tm_info else True,
            "location": tm_info.get("location", "") if tm_info else "",
            "used": move_name in used_tm_moves,
        }
        tm_moves.append(entry)

    # Tutor moves
    tutor_moves = []
    for td in move_tutors:
        move_name = td.get("move", "")
        if move_name in current_set:
            continue
        mi = get_move_info(move_name)
        if not mi:
            continue
        mtype, power, acc = mi
        cat = get_move_category(mtype, move_name)
        tutor_moves.append({
            "move": move_name, "type": mtype, "power": power,
            "category": cat, "source": "tutor",
            "location": td.get("location", ""),
            "one_time": td.get("one_time", True),
        })

    return jsonify({
        "species": species,
        "current_moves": current_moves,
        "levelup": levelup,
        "tm": tm_moves,
        "tutor": tutor_moves,
    })


@bp.route("/api/what_if_move")
def api_what_if_move():
    """Analyze the impact of teaching a move to a species.

    Query params:
      species — Pokemon species name (required)
      move    — Move name to analyze (required)
    """
    species = request.args.get("species", "").strip()
    move = request.args.get("move", "").strip()
    if not species or not move:
        return api_error("Missing species or move parameter")

    from core.game_registry import registry
    from core.game_data import (
        get_move_info, get_move_category, get_effectiveness,
        SPECIES_DATA, project_mon_to_cap,
    )
    from core.game_logic import BOSSES, get_next_boss, get_remaining_bosses
    from core.pokemon_data import MOVE_DATA

    state, run_state, max_level, boss_name, boss_data, player_starter = load_state_full()

    # Find the mon in party
    mon = None
    for m in state["party"]:
        if m["species"] == species and not m.get("is_egg"):
            mon = m
            break
    if not mon:
        return api_error(f"{species} not in party")

    current_moves = [mv.split(" (")[0].strip() for mv in mon.get("moves", [])]
    if move in current_moves:
        return api_error(f"{species} already knows {move}")

    move_info = get_move_info(move)
    if not move_info:
        return api_error(f"Unknown move: {move}")

    move_type, move_power, move_acc = move_info
    move_cat = get_move_category(move_type, move)

    # Species types for STAB
    sp_data = SPECIES_DATA.get(species)
    species_types = sp_data[0] if sp_data else []
    stab = move_type in species_types

    # ── Coverage analysis ──
    # Current coverage: types that at least one current move is SE against
    all_types = ["Normal", "Fire", "Water", "Electric", "Grass", "Ice",
                 "Fighting", "Poison", "Ground", "Flying", "Psychic",
                 "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel"]

    def _move_hits_se(mv_name):
        """Return set of types this move is super effective against."""
        mi = get_move_info(mv_name)
        if not mi or mi[1] <= 0:
            return set()
        mt = mi[0]
        hits = set()
        for dt in all_types:
            eff = get_effectiveness(mt, [dt])
            if eff > 1.0:
                hits.add(dt)
        return hits

    current_coverage = set()
    for mv in current_moves:
        current_coverage |= _move_hits_se(mv)
    new_coverage = _move_hits_se(move)
    gained_types = sorted(new_coverage - current_coverage)
    lost_types = set()  # We're not replacing yet, just adding

    # ── Boss matchup analysis ──
    bosses_improved = []
    if boss_name and boss_data:
        boss_team = boss_data.get("team", [])
        from web.helpers import filter_boss_team
        boss_team = filter_boss_team(boss_team, player_starter)
        cap = boss_data["level_cap"]

        for bm in boss_team:
            target = bm.get("species", "")
            if not target:
                continue
            tgt_data = SPECIES_DATA.get(target)
            if not tgt_data:
                continue
            tgt_types = tgt_data[0]

            # Effectiveness of new move vs this boss mon
            eff_new = get_effectiveness(move_type, tgt_types)
            # Best current move effectiveness
            best_current_eff = 0
            best_current_move = ""
            for mv in current_moves:
                mi = get_move_info(mv)
                if not mi or mi[1] <= 0:
                    continue
                eff = get_effectiveness(mi[0], tgt_types)
                has_stab = mi[0] in species_types
                # Rough power comparison: power * eff * stab
                power_score = mi[1] * eff * (1.5 if has_stab else 1.0)
                if power_score > best_current_eff:
                    best_current_eff = power_score
                    best_current_move = mv

            new_power_score = (move_power or 0) * eff_new * (1.5 if stab else 1.0)
            improvement = new_power_score - best_current_eff

            if improvement > 0 or eff_new > 1.0:
                bosses_improved.append({
                    "target": target,
                    "target_types": list(tgt_types),
                    "effectiveness": eff_new,
                    "power_score": round(new_power_score, 1),
                    "best_current": best_current_move,
                    "best_current_score": round(best_current_eff, 1),
                    "improvement": round(improvement, 1),
                })

    # ── Future bosses (next 3) ──
    future_improved = []
    if boss_name:
        remaining = get_remaining_bosses(boss_name)
        for fb_name in remaining[1:4]:  # Skip current, take next 3
            fb_data = BOSSES.get(fb_name)
            if not fb_data:
                continue
            fb_team = filter_boss_team(fb_data.get("team", []), player_starter)
            for bm in fb_team:
                target = bm.get("species", "")
                tgt_data = SPECIES_DATA.get(target)
                if not tgt_data:
                    continue
                eff = get_effectiveness(move_type, tgt_data[0])
                if eff > 1.0:
                    future_improved.append({
                        "boss": fb_name,
                        "target": target,
                        "effectiveness": eff,
                    })

    # ── TM future value (if TM move) ──
    tm_status = None
    future_value_score = None
    tm_compat = registry.tm_compat()
    tms = registry.tms()
    if move in tm_compat.get(species, []):
        for tk, td in tms.items():
            if td.get("move") == move:
                tm_status = "renewable" if td.get("renewable") else "single_use"
                break
        # Compute future value
        try:
            from analysis.recommender import compute_tm_future_value
            used_tms = get_used_tm_moves(run_state or {})
            badge_count = state.get("badges", 0)
            all_mons = state["party"] + state.get("pc", [])
            fv_data = compute_tm_future_value(boss_name, all_mons, used_tms, badge_count)
            for tk, td in tms.items():
                if td.get("move") == move and tk in fv_data:
                    future_value_score = fv_data[tk].get("total_score")
                    break
        except Exception:
            pass

    # ── Recommendation ──
    has_se_vs_boss = any(b["effectiveness"] > 1.0 for b in bosses_improved)
    has_gain = len(gained_types) > 0
    if has_se_vs_boss and (len(bosses_improved) >= 2 or has_gain):
        recommendation = "TEACH"
        reason = f"Strong improvement vs {boss_name}"
        if gained_types:
            reason += f" — new SE coverage: {', '.join(gained_types)}"
    elif has_se_vs_boss:
        recommendation = "CONSIDER"
        reason = f"Super effective vs {boss_name} but niche"
    elif has_gain:
        recommendation = "CONSIDER"
        reason = f"New coverage: {', '.join(gained_types)}"
    else:
        recommendation = "SKIP"
        reason = "No significant improvement for current boss"

    return jsonify({
        "species": species,
        "current_moves": current_moves,
        "new_move": move,
        "move_type": move_type,
        "move_power": move_power or 0,
        "move_category": move_cat,
        "stab": stab,
        "coverage_change": {
            "new_types_hit": gained_types,
            "current_coverage": sorted(current_coverage),
            "new_coverage": sorted(current_coverage | new_coverage),
        },
        "bosses_improved": bosses_improved,
        "future_improved": future_improved,
        "tm_status": tm_status,
        "future_value_score": future_value_score,
        "recommendation": recommendation,
        "reason": reason,
        "boss_name": boss_name,
    })
