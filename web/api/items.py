"""Item and catch routes."""

from flask import Blueprint, jsonify, request

from analysis.recommender import recommend_items
from analysis.capture_helper import analyze_capture
from web.helpers import load_living_state, load_state_full, api_error

bp = Blueprint("items", __name__)


@bp.route("/api/items")
def api_items():
    state, run_state, *_ = load_living_state()
    try:
        recs = recommend_items(state, run_state=run_state)
    except Exception:
        recs = {"held_items": [], "evolution_stones": [], "badge_count": 0}
    recs["collected_items"] = list((run_state or {}).get("collected_items", []))
    from core.game_logic import SHOPS
    recs["shops"] = SHOPS
    return jsonify(recs)


@bp.route("/api/catch")
def api_catch():
    """Catch probability analysis for a target species/level."""
    species = request.args.get("species", "").strip()
    level = request.args.get("level", type=int)
    if not species or not level:
        return api_error("Missing species or level")
    state, *_ = load_state_full()
    if not state["party"]:
        return api_error("No party", 404)
    bag = state.get("bag", {})
    balls = {}
    ball_pocket = bag.get("balls", bag.get("Poke\u0301 Balls", []))
    if isinstance(ball_pocket, list):
        for item in ball_pocket:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                name, qty = item[0], item[1]
            elif isinstance(item, dict):
                name = item.get("name", item.get("item", ""))
                qty = item.get("quantity", item.get("count", 0))
            else:
                continue
            if name and qty:
                balls[name] = qty
    elif isinstance(ball_pocket, dict):
        balls = ball_pocket
    turns = request.args.get("turns", 0, type=int)
    result = analyze_capture(state["party"], species, level, balls or None, turns=turns)
    return jsonify(result)
