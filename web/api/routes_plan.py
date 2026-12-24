"""Encounter route planning."""

from flask import Blueprint, jsonify, request

from analysis.route_strategy import plan_routes
from core.game_data import BOSSES
from web.helpers import api_error, load_state_full, species_to_sprite

bp = Blueprint("routes_plan", __name__)


def _sprite(species):
    return species_to_sprite("Nidoran M" if species == "Nidoran-M" else species) + ".png"


@bp.route("/api/routes/plan")
def api_routes_plan():
    """Ranked plan for every unclaimed route. Query: boss= (default: next boss)."""
    state, run_state, _, next_boss, _, starter = load_state_full()
    if not state["party"] and not state.get("pc"):
        return api_error("No save data", 404)
    boss = request.args.get("boss", "").strip() or next_boss
    if not boss:
        return api_error("No boss left; choose one to plan for", 404, boss_options=list(BOSSES))
    if boss not in BOSSES:
        return api_error("Unknown boss", 404, boss_options=list(BOSSES))
    try:
        data = plan_routes(state, run_state, boss, starter)
    except RuntimeError as exc:  # damage calc unavailable
        return api_error(str(exc), 503)
    for route in data["queue"]:
        for option in route["options"]:
            for row in option["species"]:
                row["sprite"] = _sprite(row["species"])
    for trade in data["trades"]:
        trade["sprite"] = _sprite(trade["receive"])
    data["boss_options"] = list(BOSSES)
    return jsonify(data)
