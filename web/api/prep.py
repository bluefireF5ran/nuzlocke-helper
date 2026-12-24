"""Pre-boss action queue and switch-in table."""
from flask import Blueprint, jsonify, request

from analysis.boss_queue import build_boss_queue
from analysis.switch_in import build_switch_table
from analysis.death_recovery import living_state
from core.game_logic import BOSSES
from web.helpers import api_error, load_state_full, species_to_sprite

bp = Blueprint("prep", __name__)


def _context():
    """Return (state, run_state, boss_name, boss_data, starter) or an error response."""
    state, run_state, _level, boss_name, boss_data, starter = load_state_full()
    wanted = request.args.get("boss", "").strip()
    if wanted:
        if wanted not in BOSSES:
            return None, api_error(f"Unknown boss: {wanted}", 404)
        boss_name, boss_data = wanted, BOSSES[wanted]
    if not boss_data:
        return None, api_error("No upcoming boss. Choose one.", 404)
    state = living_state(state, run_state)
    if not state["party"]:
        return None, api_error("No party found in the save", 404)
    return (state, run_state, boss_name, boss_data, starter), None


@bp.route("/api/boss_queue")
def api_boss_queue():
    """Ordered to-do list for a boss. Query: ?boss=<name> (default: next boss)."""
    ctx, error = _context()
    if error:
        return error
    state, run_state, boss_name, boss_data, starter = ctx
    try:
        return jsonify(build_boss_queue(
            state["party"], state.get("pc", []), boss_name, boss_data, starter,
            state.get("badges", 0), bag=state.get("bag"), used_tms=run_state.get("used_tms")))
    except RuntimeError as exc:
        return api_error(str(exc), 503)


@bp.route("/api/switch_in")
def api_switch_in():
    """Switch-in table. Query: ?boss=<name>, ?levels=current, ?pc=1."""
    ctx, error = _context()
    if error:
        return error
    state, _run, boss_name, boss_data, starter = ctx
    pc = state.get("pc", []) if request.args.get("pc") == "1" else []
    try:
        result = build_switch_table(state["party"], pc, boss_name, boss_data, starter,
                                    at_cap=request.args.get("levels") != "current")
    except RuntimeError as exc:
        return api_error(str(exc), 503)
    for boss in result["bosses"]:
        boss["sprite"] = species_to_sprite(boss["species"]) + ".png"
        for row in boss["rows"]:
            row["sprite"] = species_to_sprite(row["species"]) + ".png"
    return jsonify(result)
