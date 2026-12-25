"""State management routes — game switching, save reload, mutations."""

import os
import json
from flask import Blueprint, jsonify, request

from core.game_data import SPECIES_DATA
from core.game_logic import reload_game
from core.game_registry import registry
from core.run_state import (
    claim_encounter, record_death, mark_item_collected,
    set_boss_note, get_boss_notes, undo_last, get_undo_count,
    snapshot_team, detect_changes, mon_identity,
)

import config
from web.helpers import (
    _HERE, ENABLED_GAMES, has_save, load_state_full, get_sav_path, species_to_sprite,
    api_error,
)

bp = Blueprint("state", __name__)


@bp.route("/api/games")
def api_games():
    """List available game IDs with names."""
    import glob
    data_dir = os.path.join(os.path.dirname(_HERE), "data")
    games = []
    seen_ids = set()
    for game_dir in sorted(glob.glob(os.path.join(data_dir, "*/game.json"))):
        try:
            with open(game_dir, encoding="utf-8") as f:
                gdata = json.load(f)
            gid = gdata["id"]
            if gid not in ENABLED_GAMES or gid in seen_ids:
                continue
            seen_ids.add(gid)
            ve = gdata.get("version_exclusives", {})
            games.append({
                "id": gdata["id"],
                "name": gdata.get("name", gdata["id"]),
                "region": gdata.get("region", ""),
                "generation": gdata.get("generation", 0),
                "has_save": has_save(gdata["id"]),
                "versions": [{"id": version, "label": ve.get("labels", {}).get(suffixes[0], version)}
                             for version, suffixes in ve.get("versions", {}).items()],
            })
        except Exception:
            pass
    return jsonify({
        "current": registry.game_id,
        "current_version": config.get_game_version(),
        "games": games,
    })


@bp.route("/api/switch_game", methods=["POST"])
def api_switch_game():
    """Switch the active game. Body: {game_id: string}."""
    body = request.get_json(force=True)
    game_id = body.get("game_id", "").strip()
    if not game_id:
        return api_error("Missing game_id")
    data_dir = os.path.join(os.path.dirname(_HERE), "data", game_id)
    if not os.path.isdir(data_dir):
        return api_error(f"Unknown game: {game_id}", 404)
    reload_game(game_id)
    config.set_game_version(None)
    return jsonify({
        "ok": True,
        "game_id": registry.game_id,
        "game_name": registry.game_name,
        "region": registry.region,
        "has_save": has_save(game_id),
    })


@bp.route("/api/set_version", methods=["POST"])
def api_set_version():
    """Set the active game version (e.g. firered/leafgreen)."""
    body = request.get_json(force=True)
    version = body.get("version")
    ve = registry.version_exclusive_config()
    known = list(ve.get("versions", {}).keys())
    if version and version not in known:
        return api_error(f"Unknown version: {version}", known=known)
    config.set_game_version(version)
    return jsonify({"ok": True, "version": config.get_game_version()})


@bp.route("/api/reload", methods=["POST"])
def api_reload():
    """Force reload save data, detect changes, and snapshot team history."""
    sav_path = get_sav_path()
    state, run_state, max_level, boss_name, boss_data, starter = load_state_full()
    badges = state.get("badges", 0)

    # Detect changes before updating snapshot
    suggestions = {}
    history = run_state.get("team_history", [])
    if history and history[-1].get("party"):
        try:
            suggestions = detect_changes(history[-1], state, run_state)
        except Exception:
            pass  # Non-critical: detection is best-effort

    # Snapshot team composition for history tracking
    # (an unreadable save must not replace the last good baseline)
    if state["party"]:
        snapshot_team(run_state, state["party"], badges=badges, sav_path=sav_path,
                      pc=state.get("pc", []))

    return jsonify({
        "ok": True,
        "trainer": state.get("trainer"),
        "party_count": len(state["party"]),
        "boss": boss_name,
        "suggestions": suggestions,
    })


@bp.route("/api/auto_detect", methods=["POST"])
def api_auto_detect():
    """Detect changes between current and previous save state.

    Compares current party/PC against last snapshot's PIDs.
    Returns suggestions for potential deaths and new encounters.
    """
    sav_path = get_sav_path()
    if not sav_path or not os.path.exists(sav_path):
        return api_error("No save file configured")

    state, run_state, *_ = load_state_full()
    history = run_state.get("team_history", [])

    if not history or not history[-1].get("party"):
        return jsonify({
            "suggestions": {
                "potential_deaths": [],
                "potential_encounters": [],
            },
        })

    # Compare current save against last snapshot
    try:
        suggestions = detect_changes(history[-1], state, run_state)
    except Exception as e:
        return api_error(f"Detection failed: {e}", 500)

    return jsonify({"suggestions": suggestions})


def _from_history(run_state, living, species, level, pid):
    """Last known data of a mon that left the save, or None."""
    present = {mon_identity(m) for m in living}
    for snapshot in reversed(run_state.get("team_history", [])):
        for mon in (snapshot.get("party") or []) + (snapshot.get("pc") or []):
            if mon.get("species") != species or mon_identity(mon) in present:
                continue
            if mon.get("pid") == pid if pid else level in (None, mon.get("level")):
                return mon
    return None


@bp.route("/api/death", methods=["POST"])
def api_death():
    """Record a Pokemon death. Body: {species, level, cause, pid, missing}.

    *missing* means the mon is no longer in the save, so its data is taken from
    the team history and never from a living mon of the same species.
    """
    body = request.get_json(force=True)
    species = body.get("species", "").strip()
    if not species:
        return api_error("Missing species")
    cause = body.get("cause", "")
    level = body.get("level")
    pid = body.get("pid")

    sav_path = get_sav_path()
    state, run_state, *_ = load_state_full()

    all_mons = state["party"] + state.get("pc", [])
    found = None
    if not body.get("missing"):
        # Tell mons of the same species apart: by PID if given, else by level
        same = [m for m in all_mons if m["species"] == species]
        if pid:
            found = next((m for m in same if m.get("pid") == pid), None)
        elif same:
            found = next((m for m in same if m.get("level") == level), same[0])
    if not found and (pid or body.get("missing")):
        found = _from_history(run_state, all_mons, species, level, pid)
        if not found:  # boxed mons only stay in the latest snapshot
            found = {k: body[k] for k in ("pid", "met_location", "met_level")
                     if isinstance(body.get(k), int)}
    types = found.get("types", []) if found else []
    if not types:
        sp_data = SPECIES_DATA.get(species)
        types = sp_data[0] if sp_data else []
    met_loc = found.get("met_location") if found else None
    met_lvl = found.get("met_level") if found else None

    record_death(
        run_state, species,
        level=level or (found.get("level") if found else None),
        cause=cause,
        sav_path=sav_path,
        types=types,
        met_location=met_loc,
        met_level=met_lvl,
        mon=found,
    )

    graveyard = run_state.get("graveyard", [])
    for g in graveyard:
        g["sprite"] = species_to_sprite(g["species"]) + ".png"
    return jsonify({"ok": True, "graveyard": graveyard})


@bp.route("/api/claim", methods=["POST"])
def api_claim():
    """Claim or skip an encounter route."""
    body = request.get_json(force=True)
    route = body.get("route", "").strip()
    if not route:
        return api_error("Missing route")
    species = body.get("species")
    if isinstance(species, str):
        species = species.strip() or None

    sav_path = get_sav_path()
    _, run_state, *_ = load_state_full()
    claim_encounter(run_state, route, species, sav_path)

    status = "claimed" if species else "skipped"
    return jsonify({
        "ok": True,
        "route": route,
        "status": status,
        "species": species,
    })


@bp.route("/api/collect", methods=["POST"])
def api_collect():
    """Mark an item as collected."""
    body = request.get_json(force=True)
    item_key = body.get("item_key", "").strip()
    if not item_key:
        return api_error("Missing item_key")

    sav_path = get_sav_path()
    _, run_state, *_ = load_state_full()
    mark_item_collected(run_state, item_key, sav_path)
    return jsonify({"ok": True, "item_key": item_key})


@bp.route("/api/undo", methods=["POST"])
def api_undo():
    """Undo the last mutating action (death, claim, or collect)."""
    sav_path = get_sav_path()
    _, run_state, *_ = load_state_full()
    result = undo_last(run_state, sav_path)
    if result is None:
        return api_error("Nothing to undo", 404)
    action_label = {
        "death": "death record",
        "claim_encounter": "route claim",
        "collect_item": "item collection",
    }.get(result["action"], result["action"])
    return jsonify({"ok": True, "undone": action_label, "detail": result})


@bp.route("/api/boss_note", methods=["POST"])
def api_boss_note():
    """Save a free-text note for a boss fight. Body: {boss_name, note}."""
    body = request.get_json(force=True)
    boss_name = body.get("boss_name", "").strip()
    note = body.get("note", "").strip()
    if not boss_name:
        return api_error("Missing boss_name")
    sav_path = get_sav_path()
    _, run_state, *_ = load_state_full()
    set_boss_note(run_state, boss_name, note, sav_path)
    return jsonify({"ok": True, "boss_name": boss_name, "note": note})


@bp.route("/api/boss_notes")
def api_boss_notes():
    """Return all saved boss notes."""
    _, run_state, *_ = load_state_full()
    return jsonify({"notes": get_boss_notes(run_state)})


@bp.route("/api/species_list")
def api_species_list():
    """Return list of all species names for autocomplete."""
    return jsonify(sorted(SPECIES_DATA.keys()))


@bp.route("/api/save_status")
def api_save_status():
    """Return save file modification time for change detection (polling)."""
    sav_path = get_sav_path()
    if not sav_path or not os.path.exists(sav_path):
        return jsonify({"exists": False, "mtime": 0, "size": 0})
    try:
        st = os.stat(sav_path)
        return jsonify({
            "exists": True,
            "mtime": st.st_mtime,
            "size": st.st_size,
            "game": config.ACTIVE_GAME,
        })
    except OSError:
        return jsonify({"exists": False, "mtime": 0, "size": 0})


@bp.route("/api/run_history")
def api_run_history():
    """Return team history snapshots and graveyard for run timeline."""
    state, run_state, *_ = load_state_full()
    history = run_state.get("team_history", [])
    graveyard = run_state.get("graveyard", [])
    claimed = run_state.get("claimed_encounters", {})
    defeated = run_state.get("defeated_trainers", [])

    # Compute milestones from history
    milestones = []
    for snap in history:
        milestones.append({
            "timestamp": snap.get("timestamp", ""),
            "badges": snap.get("badges", 0),
            "party_size": len(snap.get("party", [])),
            "party": snap.get("party", []),
        })

    return jsonify({
        "milestones": milestones,
        "graveyard": graveyard,
        "claimed_encounters": claimed,
        "defeated_trainers": defeated,
        "total_snapshots": len(history),
    })
