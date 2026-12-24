"""Evolution timing route."""

from flask import Blueprint, jsonify, request

from analysis.death_recovery import living_state
from analysis.evolution_timing import analyze_evolutions
from core.game_logic import BOSSES
from web.helpers import api_error, load_state_full, species_to_sprite

bp = Blueprint("evolution", __name__)


@bp.route("/api/evolution")
def api_evolution():
    """Evolve-now-or-wait advice. Query: ?boss=<name>&pc=0 (skip boxed mons)."""
    state, run_state, _, boss_name, boss_data, starter = load_state_full()
    target = request.args.get("boss", "").strip()
    if target:
        if target not in BOSSES:
            return api_error(f"Unknown boss: {target}", 404)
        boss_name, boss_data = target, BOSSES[target]
    state = living_state(state, run_state)
    if not state["party"] and not state.get("pc"):
        return api_error("No Pokemon in the save", 404)

    result = analyze_evolutions(
        state, run_state, boss_name, boss_data, starter,
        include_pc=request.args.get("pc", "1") != "0",
    )
    for mon in result["mons"]:
        mon["sprite"] = species_to_sprite(mon["species"]) + ".png"
        for opt in mon["options"]:
            opt["sprite"] = species_to_sprite(opt["target"]) + ".png"
    return jsonify(result)
