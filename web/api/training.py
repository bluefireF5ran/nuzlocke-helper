"""HM planner and grinding optimizer."""
from flask import Blueprint, jsonify, request

from analysis.grinding import build_grinding_plan
from analysis.hm_planner import build_hm_plan
from analysis.death_recovery import living_state
from core.game_logic import BOSSES
from web.helpers import api_error, load_state_full, species_to_sprite

bp = Blueprint("training", __name__)

MAX_AHEAD = 10


def _context():
    """Return ((state, run_state, boss_name, boss_data, starter), None) or (None, error)."""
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


def _add_sprites(rows):
    for row in rows:
        row["sprite"] = species_to_sprite(row["species"]) + ".png"


@bp.route("/api/hm_planner")
def api_hm_planner():
    """HMs needed and who carries them. Query: ?boss=<name>, ?ahead=<bosses> (default 3)."""
    ctx, error = _context()
    if error:
        return error
    state, _run, boss_name, _boss_data, starter = ctx
    ahead = min(MAX_AHEAD, max(1, request.args.get("ahead", 3, type=int)))
    try:
        result = build_hm_plan(state["party"], state.get("pc", []), boss_name, starter or "",
                               bag=state.get("bag"), ahead=ahead)
    except ValueError as exc:
        return api_error(str(exc), 404)
    except RuntimeError as exc:
        return api_error(str(exc), 503)
    _add_sprites(result["party_plan"]["carriers"])
    _add_sprites(result["box_options"])
    for option in result["box_options"]:
        _add_sprites(option["rest"])
    _add_sprites(result["catch_options"])
    return jsonify(result)


@bp.route("/api/grinding")
def api_grinding():
    """EXP plan up to a boss's cap. Query: ?boss=<name>, ?pc=1 to include the box."""
    ctx, error = _context()
    if error:
        return error
    state, run_state, boss_name, boss_data, starter = ctx
    try:
        result = build_grinding_plan(
            state["party"], state.get("pc", []), boss_name, boss_data, starter or "",
            bag=state.get("bag"), defeated=run_state.get("defeated_trainers", ()),
            player_otid=state.get("player_otid"), include_pc=request.args.get("pc") == "1")
    except RuntimeError as exc:
        return api_error(str(exc), 503)
    _add_sprites(result["mons"])
    return jsonify(result)
