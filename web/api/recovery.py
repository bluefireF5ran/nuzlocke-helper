"""Death recovery routes."""

from flask import Blueprint, jsonify, request

from analysis.death_recovery import (
    RecoveryError, compute_death_recovery, list_recovery_options,
)
from web.helpers import api_error, load_state_full, species_to_sprite

bp = Blueprint("recovery", __name__)


def _int_arg(name):
    """Optional non-negative integer query argument."""
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    if not raw.isdigit():
        raise RecoveryError(f"Invalid {name}")
    return int(raw)


def _with_sprites(rows):
    for r in rows:
        r["sprite"] = species_to_sprite(r["species"] or "") + ".png"
    return rows


@bp.route("/api/recovery/options")
def api_recovery_options():
    """Living mons and graveyard entries that can be analysed."""
    state, run_state, *_ = load_state_full()
    data = list_recovery_options(state, run_state)
    _with_sprites(data["alive"])
    _with_sprites(data["graveyard"])
    return jsonify(data)


@bp.route("/api/recovery")
def api_recovery():
    """Recovery analysis. Query: grave=<index>, or species=[&level=][&pid=]; boss= optional."""
    species = request.args.get("species", "").strip() or None
    try:
        grave, level, pid = _int_arg("grave"), _int_arg("level"), _int_arg("pid")
        if grave is None and not species and pid is None:
            return api_error("Missing species or grave parameter")
        state, run_state, *_ = load_state_full()
        if not state["party"] and not state.get("pc"):
            return api_error("No save data", 404)
        data = compute_death_recovery(
            state, run_state, species=species, level=level, pid=pid, grave_index=grave,
            boss_name=request.args.get("boss", "").strip() or None)
    except RecoveryError as exc:
        return api_error(str(exc), 404 if "Invalid" not in str(exc) else 400)
    data["dead"]["sprite"] = species_to_sprite(data["dead"]["species"]) + ".png"
    for key in ("party_cover", "box", "wild"):
        _with_sprites(data[key])
    return jsonify(data)
