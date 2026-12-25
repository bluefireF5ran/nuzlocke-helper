"""Tracker routes — encounter tracking, progression, deep encounter analysis."""

from flask import Blueprint, jsonify, request

from core.game_data import (
    BOSSES, ENCOUNTERS, SPECIES_DATA,
    WATER_ENCOUNTERS, SURF_ONLY_ROUTES, ROUTE_ACCESS_REQUIREMENTS,
    ROUTE_PROGRESSION, KEY_ITEM_PROGRESSION,
    get_available_key_items,
)
from analysis.encounter_tracker import (
    build_encounter_tracker, suggest_route_order,
    enrich_route_boss_relevance, enrich_coverage_gaps,
)
from analysis.context import build_context
from core.game_logic import within_reach
from web.helpers import load_state_full, species_to_sprite, api_error

bp = Blueprint("tracker", __name__)


@bp.route("/api/tracker")
def api_tracker():
    """Encounter tracker with route status and routing suggestions."""
    ctx = build_context()
    state, run_state = ctx.state, ctx.run_state
    boss_name, boss_data = ctx.boss_name, ctx.boss_data
    tracker = build_encounter_tracker(state)
    ctx._tracker_data = tracker  # prime cache so enrichment reuses it

    route_status = {}
    family_map = ctx.family_map
    owned_families = ctx.owned_families

    available_items_set = set(
        get_available_key_items(boss_name)
    ) if boss_name else set()

    from config import get_game_version
    from core.game_registry import registry
    version = get_game_version()
    include_suffixes = registry.get_version_include_suffixes(version)

    for route, mon in tracker["route_status"].items():
        if mon:
            route_status[route] = {
                "status": "caught",
                "species": mon["species"],
                "level": mon.get("level", mon.get("met_level", "?")),
                "sprite": species_to_sprite(mon["species"]) + ".png",
            }
        else:
            claimed = (run_state or {}).get("claimed_encounters", {})
            if route in claimed:
                claim = claimed[route]
                route_status[route] = {
                    "status": "claimed" if claim else "skipped",
                    "species": claim,
                    "sprite": species_to_sprite(claim) + ".png" if claim else None,
                }
            else:
                enc = ENCOUNTERS.get(route, {})
                grass = list(enc.get("pokemon", []))
                for suffix in include_suffixes:
                    grass += enc.get(suffix, [])
                grass = [sp for sp in grass if within_reach(enc, sp, available_items_set)]
                grass += enc.get("static", [])

                # Encounter rates from data (may not exist for all games)
                grass_rates = dict(enc.get("encounter_rates", {}))
                # Include version-exclusive rates
                for suffix in include_suffixes:
                    grass_rates.update(enc.get(f"{suffix}_rates", {}))

                water = WATER_ENCOUNTERS.get(route, {})
                water_by_method = {}
                water_rates_by_method = {}
                for method in ["surf", "old_rod", "good_rod", "super_rod"]:
                    species = list(water.get(method, []))
                    for suffix in include_suffixes:
                        species += water.get(f"{suffix}_{method}", [])
                    if not species:
                        continue
                    water_by_method[method] = species
                    # Per-method rates
                    method_rates = dict(water.get(f"{method}_rates", {}))
                    if method_rates:
                        water_rates_by_method[method] = method_rates

                pool = list(grass)
                for method_species in water_by_method.values():
                    for sp in method_species:
                        if sp not in pool:
                            pool.append(sp)

                requirements = ROUTE_ACCESS_REQUIREMENTS.get(route, [])
                missing_reqs = [r for r in requirements
                                if r not in available_items_set]
                is_surf_only = route in SURF_ONLY_ROUTES
                locked = (bool(missing_reqs)
                          or (is_surf_only and "surf" not in available_items_set))

                non_dupe = [sp for sp in pool
                            if family_map.get(sp, sp) not in owned_families]
                is_duped = len(pool) > 0 and len(non_dupe) == 0

                route_entry = {
                    "status": "duped" if is_duped else "open",
                    "pool": pool,
                    "grass": grass,
                    "water": water_by_method,
                    "access_requirements": requirements,
                    "locked": locked,
                    "notes": enc.get("notes", ""),
                }
                if grass_rates:
                    route_entry["grass_rates"] = grass_rates
                    route_entry["rates_vary"] = bool(enc.get("rates_vary"))
                if water_rates_by_method:
                    route_entry["water_rates"] = water_rates_by_method
                route_status[route] = route_entry

    from core.game_logic import TRAINER_MAP
    for route in route_status:
        tm = TRAINER_MAP.get(route)
        if tm:
            route_status[route]["trainer_count"] = tm["count"]

    # Cross-section enrichment (I1: boss relevance, I2: coverage gaps)
    boss_tags_map = {}
    coverage_enrichment = {}
    try:
        if boss_name:
            boss_tags_map = enrich_route_boss_relevance(route_status, ctx)
            coverage_enrichment = enrich_coverage_gaps(route_status, ctx)
    except Exception:
        import logging
        logging.getLogger(__name__).debug("Enrichment failed", exc_info=True)

    for route, tags in boss_tags_map.items():
        if route in route_status:
            route_status[route]["boss_tags"] = tags.get("boss_tags", [])
            route_status[route]["best_boss"] = tags.get("best_boss")
            route_status[route]["best_relevance"] = tags.get("best_relevance", "neutral")
    for route, cov in coverage_enrichment.items():
        if route in route_status:
            route_status[route]["fills_gaps"] = cov.get("fills_gaps", [])
            route_status[route]["gap_filling_species"] = cov.get("gap_filling_species", [])

    from analysis.encounter_tracker import compute_best_encounters

    suggestions = []
    available_items = sorted(available_items_set)
    best_encounters = {"badge": 0, "bosses": [], "overall": []}
    if boss_name and boss_data:
        all_mons = state["party"] + state.get("pc", [])
        owned = [m["species"] for m in all_mons if not m.get("is_egg")]
        suggestions = suggest_route_order(
            tracker, run_state, boss_name, boss_data, owned,
        )
        for s in suggestions:
            s["access_methods"] = sorted(s.get("access_methods", set()) or set())
        best_encounters = compute_best_encounters(
            tracker, run_state, boss_name, owned,
        )

    gift_mons = []
    for gm in tracker.get("gift_mons", []):
        gift_mons.append({
            "species": gm["species"],
            "level": gm.get("level", gm.get("met_level", "?")),
            "gift_type": gm.get("gift_type", ""),
            "gift_loc": gm.get("gift_loc", ""),
            "location": gm.get("location", ""),
            "sprite": species_to_sprite(gm["species"]) + ".png",
        })
    trade_mons = []
    for tm in tracker.get("trade_mons", []):
        trade_mons.append({
            "species": tm["species"],
            "level": tm.get("level", tm.get("met_level", "?")),
            "ot": tm.get("ot", "?"),
            "location": tm.get("location", ""),
            "sprite": species_to_sprite(tm["species"]) + ".png",
        })

    # Build progression ordering for the frontend
    route_progression = []
    for boss, routes in ROUTE_PROGRESSION:
        route_progression.append({
            "boss": boss,
            "routes": routes,
        })

    return jsonify({
        "route_status": route_status,
        "route_progression": route_progression,
        "suggestions": suggestions,
        "boss_name": boss_name,
        "available_items": available_items,
        "best_encounters": best_encounters,
        "gift_mons": gift_mons,
        "trade_mons": trade_mons,
        "coverage_gaps": sorted(ctx.coverage_gap_types) if ctx.coverage_gap_types else [],
    })


@bp.route("/api/progression")
def api_progression():
    """HM/key-item progression chain showing what unlocks at each boss stage."""
    state, _, _, boss_name, _, _ = load_state_full()

    boss_unlocks = {}
    for item, item_boss in KEY_ITEM_PROGRESSION.items():
        boss_unlocks.setdefault(item_boss, []).append(item)

    item_routes = {}
    for route, reqs in ROUTE_ACCESS_REQUIREMENTS.items():
        for req in reqs:
            item_routes.setdefault(req, []).append(route)

    chain = []
    reached_current = False
    for boss, routes in ROUTE_PROGRESSION:
        items = sorted(boss_unlocks.get(boss, []))
        opens = set()
        for item in items:
            for r in item_routes.get(item, []):
                opens.add(r)
        is_current = (boss == boss_name)
        entry = {
            "boss": boss,
            "routes": routes,
            "unlocks": items,
            "opens": sorted(opens),
            "passed": not reached_current and not is_current,
        }
        if is_current:
            entry["current"] = True
            reached_current = True
        chain.append(entry)

    if boss_name is None:
        for entry in chain:
            entry["passed"] = True

    return jsonify({"progression": chain})


@bp.route("/api/best_encounters")
def api_best_encounters():
    """Deep encounter analysis — bridge-backed evaluation of all open catches."""
    from analysis.death_recovery import living_state
    from analysis.encounter_evaluator import compute_deep_encounters

    ctx = build_context()
    state, run_state = ctx.state, ctx.run_state
    boss_name, boss_data, player_starter = ctx.boss_name, ctx.boss_data, ctx.player_starter
    if not boss_name or not boss_data:
        return api_error("No boss data", 404)

    tracker = build_encounter_tracker(state)
    all_mons = state["party"] + state.get("pc", [])
    owned = [m["species"] for m in all_mons if not m.get("is_egg")]
    starter = player_starter or ""

    alive = living_state(state, run_state)  # the dead still count for the dupes clause
    result = compute_deep_encounters(
        party=alive["party"],
        pc=alive["pc"],
        boss_name=boss_name,
        boss_data_map=BOSSES,
        owned_species=owned,
        starter=starter,
        tracker_data=tracker,
        run_state=run_state,
    )

    for section in ("strategic_picks", "near_term", "long_term"):
        for pick in result.get(section, []):
            sp = pick.get("projected_species") or pick.get("species", "")
            pick["sprite"] = species_to_sprite(sp) + ".png" if sp else ""
            orig = pick.get("species", "")
            proj = pick.get("projected_species", "")
            if proj and proj != orig:
                pick["pokemon"] = f"{orig} \u2192 {proj}"
            else:
                pick["pokemon"] = orig

            # Add evo method badge to display name
            evo_method = pick.get("evo_method")
            if evo_method:
                icon = {"stone": "\U0001FAA8", "trade": "\U0001F517", "friendship": "\U0001F49B"}.get(evo_method, "")
                detail = pick.get("evo_detail", "")
                pick["pokemon"] += f" ({icon} {detail})" if detail else f" ({icon})"

            from core.pokemon_data import MOVE_DATA as _MD
            typed_moves = []
            for mv in pick.get("moveset", []):
                minfo = _MD.get(mv)
                typed_moves.append({
                    "name": mv,
                    "type": minfo[0] if minfo else "Normal",
                })
            pick["moveset_typed"] = typed_moves

            # Cross-section: coverage gap fill info (I2)
            try:
                gap_types = ctx.coverage_gap_types
                sp_data = SPECIES_DATA.get(sp)
                if sp_data and gap_types:
                    pick["fills_coverage_gaps"] = sorted(
                        t for t in sp_data[0] if t in gap_types
                    )
                else:
                    pick["fills_coverage_gaps"] = []
            except Exception:
                import logging as _log
                _log.getLogger(__name__).debug("Coverage gap enrichment failed", exc_info=True)
                pick["fills_coverage_gaps"] = []

    return jsonify(result)
