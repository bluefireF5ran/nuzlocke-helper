"""Run viability score and archive of past runs."""
from datetime import date

from flask import Blueprint, jsonify, request

from analysis.viability import build_viability
from core.run_archive import OUTCOMES, archive_run, load_runs
from web.helpers import api_error, get_sav_path, load_state_full

bp = Blueprint("viability", __name__)


@bp.route("/api/viability")
def api_viability():
    """Health of the current run against every boss that is left."""
    state, run_state, _level, boss_name, _data, starter = load_state_full()
    if not state["party"]:
        return api_error("No party found in the save", 404)
    try:
        report = build_viability(state, run_state, boss_name, starter)
    except RuntimeError as exc:
        return api_error(str(exc), 503)
    if report is None:
        return api_error("No bosses left: this run is finished", 404)
    return jsonify(report)


@bp.route("/api/runs", methods=["GET", "POST"])
def api_runs():
    """List past runs, or archive the current one: {outcome, note}."""
    sav_path = get_sav_path()
    try:
        if request.method == "GET":
            return jsonify({"runs": load_runs(sav_path) if sav_path else []})
        body = request.get_json(silent=True) or {}
        if body.get("outcome") not in OUTCOMES:
            return api_error(f"outcome must be one of: {', '.join(OUTCOMES)}", 400)
        state, run_state, max_level, boss_name, _data, _starter = load_state_full()
        if not state["party"]:
            return api_error("No party found in the save", 404)
        runs = archive_run(sav_path, {
            "date": date.today().isoformat(), "outcome": body["outcome"],
            "note": str(body.get("note") or "")[:200],
            "badges": state.get("badges", 0), "deaths": len(run_state.get("graveyard", [])),
            "max_level": max_level, "next_boss": boss_name, "playtime": state.get("playtime", ""),
            "team": [m["species"] for m in state["party"] if not m.get("is_egg")],
        })
    except (OSError, ValueError) as exc:
        return api_error(f"Run archive could not be used: {exc}", 500)
    return jsonify({"runs": runs}), 201
