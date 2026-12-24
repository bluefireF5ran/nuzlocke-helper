"""Encounter tracking, route display, and encounter routing optimizer."""

import re

from analysis.types import EncounterTrackerResult


# ─── Names and progression shared by the encounter modules ───────────────────

def _name_id(name):
    """Spelling-independent species id ("Mr. Mime" == "MrMime").

    Nidoran is written "Nidoran F", "Nidoran-F", "Nidoran\\sf" or "Nidoran♀"
    depending on the data file and the save parser.
    """
    text = str(name or "").lower()
    nidoran = re.fullmatch(r"nidoran\W*s?([♀♂fm])", text)
    if nidoran:
        return "nidoranf" if nidoran.group(1) in "♀f" else "nidoranm"
    return re.sub(r"[^a-z0-9]", "", text)


def resolve_species(name):
    """Name used by the active game's species table (unknown names pass through)."""
    from core.pokemon_data import SPECIES_DATA
    if name in SPECIES_DATA:
        return name
    wanted = _name_id(name)
    return next((sp for sp in SPECIES_DATA if _name_id(sp) == wanted), name)


def calc_species_name(name):
    """Name the damage calculator understands."""
    return {"nidoranf": "Nidoran-F", "nidoranm": "Nidoran-M"}.get(_name_id(name), name)


class _FamilyMap(dict):
    """{species: family root} that also accepts other spellings of a name."""

    def get(self, name, default=None):
        if name in self:
            return self[name]
        resolved = resolve_species(name)
        if resolved in self:
            return self[resolved]
        return resolved if default == name else default


def key_item_stages():
    """{key item: index in ROUTE_PROGRESSION from which it is available}."""
    from core.game_data import KEY_ITEM_PROGRESSION, ROUTE_PROGRESSION
    index = {boss: i for i, (boss, _) in enumerate(ROUTE_PROGRESSION)}
    return {item: index[boss] for item, boss in KEY_ITEM_PROGRESSION.items() if boss in index}


def access_before(boss_name):
    """(routes, key items) reachable before fighting *boss_name*."""
    from core.game_data import ROUTE_PROGRESSION
    stages = ROUTE_PROGRESSION
    index = next((i for i, (b, _) in enumerate(stages) if b == boss_name), None)
    if index is None:
        return [], set()
    routes = [r for _, new in stages[:index + 1] for r in new]
    return routes, {item for item, at in key_item_stages().items() if at <= index}


def build_encounter_tracker(state) -> EncounterTrackerResult:
    """Build encounter tracker data by matching party/PC mons to routes.

    Uses save-parsed met_location data (supported for all games with
    encounter_met_ids and met_locations configured).
    """
    from core.game_data import ENCOUNTERS, MET_LOCATIONS, ENCOUNTER_MET_IDS, STARTER_FAMILIES
    from core.game_registry import registry

    player_otid = state.get("player_otid", 0)
    starter_met = registry.starter_met()
    gift_loc_ids = registry.gift_location_ids()
    starter_loc = starter_met.get("location_id")
    starter_lvl = starter_met.get("level", 5)

    all_mons = []
    for m in state.get("party", []):
        if not m.get("is_egg"):
            all_mons.append({**m, "location": "Party"})
    for m in state.get("pc", []):
        if not m.get("is_egg"):
            all_mons.append({**m, "location": f"PC Box {m.get('box', '?')}"})

    mons_by_met = {}
    for m in all_mons:
        mid = m.get("met_location", -1)
        mons_by_met.setdefault(mid, []).append(m)

    route_status = {}
    for route_name in ENCOUNTERS:
        met_ids = ENCOUNTER_MET_IDS.get(route_name, [])
        caught = None
        for mid in met_ids:
            if mid in mons_by_met:
                for m in mons_by_met[mid]:
                    is_trade = m.get("otid", 0) != player_otid
                    if is_trade:
                        continue
                    # Skip starter (met at starter location at starter level)
                    if starter_loc is not None and mid == starter_loc and m.get("met_level", 0) == starter_lvl:
                        sp = m["species"]
                        if any(sp in fam for fam in STARTER_FAMILIES.values()):
                            continue
                    caught = m
                    break
            if caught:
                break
        route_status[route_name] = caught

    trade_mons = [m for m in all_mons if m.get("otid", 0) != player_otid]

    route_matched = set()
    for mon in route_status.values():
        if mon is not None:
            route_matched.add(id(mon))

    gift_mons = []
    for m in all_mons:
        if m.get("otid", 0) != player_otid:
            continue
        if id(m) in route_matched:
            continue
        mid = m.get("met_location", -1)
        loc_name = MET_LOCATIONS.get(mid, f"Unknown({mid})")
        if gift_loc_ids:
            if starter_loc is not None and mid == starter_loc and m.get("met_level", 0) == starter_lvl:
                if any(m["species"] in fam for fam in STARTER_FAMILIES.values()):
                    gift_mons.append({**m, "gift_type": "Starter", "gift_loc": loc_name})
                    continue
            if mid in gift_loc_ids:
                gift_mons.append({**m, "gift_type": "Town", "gift_loc": loc_name})

    # The data lists the starter as an area of its own, without a met id
    if "Starter" in ENCOUNTERS:
        route_status["Starter"] = next(
            (m for m in all_mons if m.get("met_location") == starter_loc
             and m.get("met_level", 0) == starter_lvl and m.get("otid", 0) == player_otid
             and any(m["species"] in fam for fam in STARTER_FAMILIES.values())), None)

    matched_mids = set()
    for met_ids in ENCOUNTER_MET_IDS.values():
        matched_mids.update(met_ids)
    if gift_loc_ids:
        matched_mids.update(gift_loc_ids)

    unmatched = []
    for m in all_mons:
        mid = m.get("met_location", -1)
        if mid not in matched_mids and m.get("otid", 0) == player_otid:
            loc_name = MET_LOCATIONS.get(mid, f"Unknown({mid})")
            unmatched.append({**m, "met_name": loc_name})

    return {
        "route_status": route_status,
        "trade_mons": trade_mons,
        "gift_mons": gift_mons,
        "unmatched": unmatched,
    }


def format_tracker(tracker_data, run_state=None):
    """Format the encounter tracker for terminal display."""
    from core.game_data import ROUTE_PROGRESSION, ENCOUNTERS, MET_LOCATIONS

    claimed = (run_state or {}).get("claimed_encounters", {})

    lines = []
    lines.append("")
    lines.append(f"{'=' * 60}")
    lines.append("  NUZLOCKE ENCOUNTER TRACKER")
    lines.append(f"{'=' * 60}")

    route_status = tracker_data["route_status"]
    total_routes = 0
    used_routes = 0

    for boss, routes in ROUTE_PROGRESSION:
        if not routes:
            continue
        lines.append(f"\n  --- Pre-{boss} ---")
        for route in routes:
            if route not in ENCOUNTERS:
                continue
            total_routes += 1
            mon = route_status.get(route)
            enc = ENCOUNTERS[route]
            if mon:
                used_routes += 1
                sp = mon["species"]
                lv = mon.get("level", mon.get("met_level", "?"))
                loc_tag = f" [{mon['location']}]"
                lines.append(f"  CAUGHT {route:20s} - {sp} Lv{lv}{loc_tag}")
            elif route in claimed:
                used_routes += 1
                claim = claimed[route]
                if claim:
                    lines.append(f"  CLAIM  {route:20s} - {claim} (manual)")
                else:
                    lines.append(f"  SKIP   {route:20s} - (skipped)")
            else:
                from config import get_game_version
                from core.game_registry import registry
                version = get_game_version()
                available = list(enc.get("pokemon", []))
                for suffix in registry.get_version_include_suffixes(version):
                    available += enc.get(suffix, [])
                if enc.get("static"):
                    available += [f"{p}(static)" for p in enc["static"]]
                pool = ", ".join(available[:6])
                if len(available) > 6:
                    pool += "..."
                lines.append(f"  OPEN   {route:20s} - Available: {pool}")

    gift_mons = tracker_data.get("gift_mons", [])
    if gift_mons:
        lines.append("\n  --- Gifts / Town Catches ---")
        for m in gift_mons:
            sp = m["species"]
            lv = m.get("level", m.get("met_level", "?"))
            loc = m.get("gift_loc", "?")
            gtype = m.get("gift_type", "")
            loc_tag = f" [{m['location']}]"
            lines.append(f"  GIFT {sp} Lv{lv} - {loc} ({gtype}){loc_tag}")

    trade_mons = tracker_data.get("trade_mons", [])
    if trade_mons:
        lines.append("\n  --- Trade Pokemon ---")
        for m in trade_mons:
            sp = m["species"]
            lv = m.get("level", m.get("met_level", "?"))
            ot = m.get("ot", "?")
            mid = m.get("met_location", -1)
            loc_name = MET_LOCATIONS.get(mid, f"Unknown({mid})")
            loc_tag = f" [{m['location']}]"
            lines.append(f"  TRADE {sp} Lv{lv} - OT: {ot}, from {loc_name}{loc_tag}")

    unmatched = tracker_data.get("unmatched", [])
    if unmatched:
        lines.append("\n  --- Unmatched Locations (report these) ---")
        for m in unmatched:
            sp = m["species"]
            mid = m.get("met_location", -1)
            loc_name = m.get("met_name", f"ID {mid}")
            lines.append(f"  UNKNOWN {sp} - met_location={mid} ({loc_name}) [{m['location']}]")

    lines.append(f"\n  --- Summary: {used_routes}/{total_routes} routes used ---")
    lines.append("")
    return "\n".join(lines)


# ─── Encounter Routing Optimizer ─────────────────────────────────────────────

def _build_evo_families():
    """Build dict mapping every species to its base-form family root.

    Uses the full evolutions.json from the registry, which includes level,
    stone, trade, and friendship evolutions for proper dupes clause support.
    """
    from core.game_registry import registry

    evolutions = registry.evolutions()

    # Build reverse map: evolved -> pre-evo (from ALL evolution methods)
    pre_evo = {}
    for base, evo_data in evolutions.items():
        entries = evo_data if isinstance(evo_data, list) else [evo_data]
        for entry in entries:
            target = entry.get("evolves_to", "")
            if target and target not in pre_evo:
                pre_evo[target] = base

    def _root(sp):
        seen = set()
        while sp in pre_evo and sp not in seen:
            seen.add(sp)
            sp = pre_evo[sp]
        return sp

    # Collect all species mentioned in evolutions
    all_species = set(evolutions.keys())
    for base, evo_data in evolutions.items():
        entries = evo_data if isinstance(evo_data, list) else [evo_data]
        for entry in entries:
            target = entry.get("evolves_to", "")
            if target:
                all_species.add(target)

    family_map = _FamilyMap()
    for sp in all_species:
        family_map[sp] = _root(sp)

    return family_map


def suggest_route_order(tracker_data, run_state, boss_name, boss_data,
                        owned_species):
    """Suggest optimal encounter route visit order with dupes clause filtering.

    Filters encounters by key item accessibility (HMs, fishing rods).
    Returns list of dicts sorted by score:
      [{route, best_pokemon, score, reason, all_available, access_methods}, ...]
    """
    from core.game_data import (
        ENCOUNTERS, get_accessible_encounters, ROUTE_ACCESS_REQUIREMENTS,
    )
    from core.pokemon_data import (
        SPECIES_DATA, project_evolution, get_effectiveness,
    )

    if not boss_data:
        return []

    level_cap = boss_data.get("level_cap", 50)
    boss_team = boss_data.get("pokemon", [])

    family_map = _build_evo_families()
    owned_families = set()
    for sp in owned_species:
        root = family_map.get(sp, sp)
        owned_families.add(root)

    # Team type coverage
    owned_types = set()
    for sp in owned_species:
        sp_data = SPECIES_DATA.get(sp)
        if sp_data:
            for t in sp_data[0]:
                owned_types.add(t)

    # Boss weakness types
    boss_weak_types = set()
    for bmon in boss_team:
        btypes = bmon.get("types", [])
        for atk_type in ["Normal", "Fire", "Water", "Electric", "Grass", "Ice",
                         "Fighting", "Poison", "Ground", "Flying", "Psychic",
                         "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel"]:
            eff = get_effectiveness(atk_type, btypes)
            if eff >= 2.0:
                boss_weak_types.add(atk_type)

    claimed = (run_state or {}).get("claimed_encounters", {})
    route_status = tracker_data["route_status"]

    # Routes and key items available up to the current boss
    routes, available_items = access_before(boss_name)
    available_routes = set(routes)

    results = []
    for route in available_routes:
        if route_status.get(route) is not None:
            continue
        if route in claimed:
            continue

        enc = ENCOUNTERS.get(route)
        if not enc:
            continue

        # Get accessible encounters based on key items
        grass_pool, water_pool, methods = get_accessible_encounters(route, available_items)

        # Route completely inaccessible (missing required HM)
        if not grass_pool and not water_pool:
            requirements = ROUTE_ACCESS_REQUIREMENTS.get(route, [])
            missing = [r for r in requirements if r not in available_items]
            if missing:
                results.append({
                    "route": route, "best_pokemon": None, "score": -2,
                    "reason": f"needs {', '.join(missing)}",
                    "all_available": [], "access_methods": set(),
                })
                continue

        # Build full pool (grass + water species names)
        pool = list(grass_pool)
        for sp, _method in water_pool:
            if sp not in pool:
                pool.append(sp)

        available = []
        for sp in pool:
            root = family_map.get(sp, sp)
            if root not in owned_families:
                available.append(sp)

        if not available:
            results.append({
                "route": route, "best_pokemon": None, "score": -1,
                "reason": "all dupes", "all_available": [],
                "access_methods": methods,
            })
            continue

        best_score = -1
        best_sp = None
        best_reasons = []

        for sp in available:
            score = 0
            reasons = []
            known = resolve_species(sp)
            projected = project_evolution(known, level_cap)
            sp_info = SPECIES_DATA.get(projected) or SPECIES_DATA.get(known)
            if not sp_info:
                continue

            sp_types = sp_info[0]
            sp_bst = sum(sp_info[1])

            for st in sp_types:
                if st in boss_weak_types:
                    score += 3
                    reasons.append(f"{st} hits boss SE")
            for st in sp_types:
                if st not in owned_types:
                    score += 2
                    reasons.append(f"new {st} coverage")
            if sp_bst >= 450:
                score += 1
                reasons.append(f"strong ({sp_bst} BST)")

            evo_note = f" \u2192 {projected}" if projected != known else ""
            if score > best_score:
                best_score = score
                best_sp = f"{sp}{evo_note}"
                best_reasons = reasons

        results.append({
            "route": route, "best_pokemon": best_sp, "score": best_score,
            "reason": ", ".join(best_reasons) if best_reasons else "filler",
            "all_available": available,
            "access_methods": methods,
        })

    results.sort(key=lambda r: (-r["score"] if r["score"] >= -1 else 100, r["route"]))
    return results


# ── Badge-group mapping ──────────────────────────────────────────────────────

def _build_boss_badge_groups():
    """Derive boss→badge_count mapping from route_progression + gym_leaders.

    Badge count = number of gym badges the player holds when facing that boss.
    Increments after each gym leader is defeated.
    For bosses appearing multiple times (rival rematches), keeps the first
    occurrence's badge count.
    """
    from core.game_data import GYM_LEADERS, ROUTE_PROGRESSION

    gym_set = set(GYM_LEADERS)
    groups = {}
    badge_count = 0
    for boss, _routes in ROUTE_PROGRESSION:
        if boss not in groups:
            groups[boss] = badge_count
        if boss in gym_set:
            badge_count += 1
    return groups


def _score_pokemon(sp, level_cap, boss_team, owned_types, SPECIES_DATA,
                   project_evolution, get_effectiveness):
    """Score a single Pokemon against a boss team. Returns (score, projected, reasons)."""
    from analysis.battle.simulator import BattleSimulator
    result = BattleSimulator.greedy(resolve_species(sp), boss_team, level_cap=level_cap,
                                    owned_types=owned_types)
    return result["score"], result["projected"], result["reasons"]


def compute_best_encounters(tracker_data, run_state, boss_name,
                            owned_species):
    """Compute best encounter picks grouped by boss for the current badge stage.

    Returns dict:
      {
        "badge": int,
        "bosses": [
          {"boss_name": str, "level_cap": int, "picks": [
            {"pokemon": str, "route": str, "score": int, "reason": str,
             "access_methods": [str]}, ...]},
          ...
        ],
        "overall": [same pick format, scored across all bosses in stage]
      }
    """
    from core.game_data import (
        ENCOUNTERS, BOSSES, get_accessible_encounters,
    )
    from core.pokemon_data import (
        SPECIES_DATA, project_evolution, get_effectiveness,
    )

    current_badge_groups = _build_boss_badge_groups()
    current_badge = current_badge_groups.get(boss_name, 0)

    # Only include unbeaten bosses: current boss and later ones in the group.
    # BOSSES is ordered by level_cap, so iterate and skip until we reach boss_name.
    reached_current = False
    stage_bosses = []
    for bn in BOSSES:
        if bn == boss_name:
            reached_current = True
        if reached_current and current_badge_groups.get(bn) == current_badge:
            stage_bosses.append(bn)

    if not stage_bosses:
        return {"badge": current_badge, "bosses": [], "overall": []}

    family_map = _build_evo_families()
    owned_families = set()
    for sp in owned_species:
        root = family_map.get(sp, sp)
        owned_families.add(root)

    owned_types = set()
    for sp in owned_species:
        sp_data = SPECIES_DATA.get(sp)
        if sp_data:
            for t in sp_data[0]:
                owned_types.add(t)

    claimed = (run_state or {}).get("claimed_encounters", {})
    route_status = tracker_data["route_status"]

    # Get all available routes up to current boss
    routes, available_items = access_before(boss_name)
    available_routes = set(routes)

    # Build pool of open routes with their accessible encounters
    open_routes = {}   # route -> {grass_pool, water_pool, methods, all_available}
    for route in available_routes:
        if route_status.get(route) is not None:
            continue
        if route in claimed:
            continue
        enc = ENCOUNTERS.get(route)
        if not enc:
            continue

        grass_pool, water_pool, methods = get_accessible_encounters(route, available_items)
        if not grass_pool and not water_pool:
            continue

        pool = list(grass_pool)
        for sp, _m in water_pool:
            if sp not in pool:
                pool.append(sp)

        available = []
        for sp in pool:
            root = family_map.get(sp, sp)
            if root not in owned_families:
                available.append(sp)

        if available:
            open_routes[route] = {
                "available": available,
                "methods": methods,
            }

    # Per-boss scoring
    boss_sections = []
    overall_scores = {}  # pokemon -> {total_score, best_route, methods, reasons}

    for bn in stage_bosses:
        bdata = BOSSES[bn]
        boss_team = bdata.get("pokemon", [])
        level_cap = bdata.get("level_cap", 50)

        best_per_route = {}  # route -> best pick
        for route, rdata in open_routes.items():
            best_score = -1
            best_pick = None
            for sp in rdata["available"]:
                sc, projected, reasons = _score_pokemon(
                    sp, level_cap, boss_team, owned_types,
                    SPECIES_DATA, project_evolution, get_effectiveness)
                if sc > best_score:
                    best_score = sc
                    evo_note = f" \u2192 {projected}" if projected != resolve_species(sp) else ""
                    best_pick = {
                        "pokemon": f"{sp}{evo_note}",
                        "route": route,
                        "score": sc,
                        "reason": ", ".join(reasons) if reasons else "filler",
                        "access_methods": sorted(rdata["methods"]),
                    }

                # Accumulate overall scores
                key = sp
                if key not in overall_scores:
                    overall_scores[key] = {
                        "total_score": 0, "route": route,
                        "methods": rdata["methods"],
                        "projected": projected, "reasons": set(),
                    }
                overall_scores[key]["total_score"] += sc
                for r in reasons:
                    overall_scores[key]["reasons"].add(r)

            if best_pick and best_pick["score"] > 0:
                best_per_route[route] = best_pick

        picks = sorted(best_per_route.values(),
                       key=lambda p: -p["score"])[:8]
        boss_sections.append({
            "boss_name": bn,
            "level_cap": bdata.get("level_cap", 0),
            "picks": picks,
        })

    # Overall top picks (across all bosses in stage)
    overall_list = []
    seen_pokemon = set()
    for sp, data in sorted(overall_scores.items(),
                           key=lambda x: -x[1]["total_score"]):
        if data["total_score"] <= 0:
            continue
        projected = data["projected"]
        evo_note = f" \u2192 {projected}" if projected != resolve_species(sp) else ""
        pname = f"{sp}{evo_note}"
        if pname in seen_pokemon:
            continue
        seen_pokemon.add(pname)
        overall_list.append({
            "pokemon": pname,
            "route": data["route"],
            "score": data["total_score"],
            "reason": ", ".join(sorted(data["reasons"])) if data["reasons"] else "filler",
            "access_methods": sorted(data["methods"]),
        })
        if len(overall_list) >= 10:
            break

    return {
        "badge": current_badge,
        "bosses": boss_sections,
        "overall": overall_list,
    }


def format_route_suggestions(suggestions, boss_name):
    """Format route suggestions for terminal display."""
    lines = []
    lines.append("")
    lines.append(f"{'=' * 60}")
    lines.append(f"  ENCOUNTER ROUTING: Pre-{boss_name}")
    lines.append(f"{'=' * 60}")

    if not suggestions:
        lines.append("  No open routes available.")
        lines.append("")
        return "\n".join(lines)

    priority = [s for s in suggestions if s["score"] > 0]
    filler = [s for s in suggestions if s["score"] == 0]
    dupes = [s for s in suggestions if s["score"] == -1]
    inaccessible = [s for s in suggestions if s["score"] == -2]

    if priority:
        lines.append("\n  --- PRIORITY CATCHES ---")
        for s in priority:
            pool = ", ".join(s["all_available"][:4])
            if len(s["all_available"]) > 4:
                pool += "..."
            lines.append(f"  [{s['score']:2d}] {s['route']:20s} -> {s['best_pokemon']}")
            lines.append(f"       Why: {s['reason']}")
            lines.append(f"       Pool: {pool}")

    if filler:
        lines.append("\n  --- FILLER (no boss advantage) ---")
        for s in filler:
            pool = ", ".join(s["all_available"][:3])
            lines.append(f"  [ 0] {s['route']:20s} - Pool: {pool}")

    if dupes:
        lines.append(f"\n  --- DUPED ({len(dupes)} routes: all encounters already owned) ---")
        for s in dupes[:5]:
            lines.append(f"       {s['route']}")
        if len(dupes) > 5:
            lines.append(f"       ...and {len(dupes) - 5} more")

    if inaccessible:
        lines.append(f"\n  --- INACCESSIBLE ({len(inaccessible)} routes: missing key items) ---")
        for s in inaccessible:
            lines.append(f"       {s['route']:20s} - {s['reason']}")

    lines.append(f"\n  Tip: Visit PRIORITY routes first. Save filler routes for later boss needs.")
    lines.append("")
    return "\n".join(lines)


# ── Cross-section enrichment (boss relevance + coverage gaps) ────────────────

def _get_remaining_bosses(boss_name):
    """Return ordered list of bosses from current boss onward."""
    from core.game_data import BOSSES
    if not boss_name:
        return list(BOSSES.keys())
    boss_order = list(BOSSES.keys())
    try:
        start = boss_order.index(boss_name)
        return boss_order[start:]
    except ValueError:
        return boss_order


def _get_boss_weak_types(boss_team):
    """Return set of types that are super-effective against boss team members."""
    from core.pokemon_data import get_effectiveness
    weak = set()
    for bmon in boss_team:
        btypes = bmon.get("types", [])
        for atk_type in ["Normal", "Fire", "Water", "Electric", "Grass", "Ice",
                         "Fighting", "Poison", "Ground", "Flying", "Psychic",
                         "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel"]:
            if get_effectiveness(atk_type, btypes) >= 2.0:
                weak.add(atk_type)
    return weak


def enrich_route_boss_relevance(route_status, ctx):
    """Tag each open route's encounter pool with boss relevance data.

    For every open route, checks each non-dupe species in the pool against
    all remaining bosses and tags the route with relevance levels:
      "counter" — species typing is SE against 2+ of a boss's Pokemon
      "resist"  — species typing fills an offensive coverage gap
      "neutral" — no direct boss relevance

    Parameters
    ----------
    route_status : dict
        Route entries from api_tracker (must have "status", "pool" keys).
    ctx : AnalysisContext
        Shared context with boss data and coverage gaps.

    Returns
    -------
    dict
        {route: {boss_tags, best_boss, best_relevance}}
    """
    from core.game_data import BOSSES
    from core.pokemon_data import SPECIES_DATA, project_evolution, get_effectiveness

    if not ctx.boss_name:
        return {}

    family_map = ctx.family_map
    owned_families = ctx.owned_families

    remaining = _get_remaining_bosses(ctx.boss_name)
    if not remaining:
        return {}

    # Pre-compute boss weak types
    boss_weak = {}
    boss_teams = {}
    for bn in remaining:
        bd = BOSSES.get(bn)
        if bd:
            boss_teams[bn] = bd.get("pokemon", [])
            boss_weak[bn] = _get_boss_weak_types(boss_teams[bn])

    gap_types = ctx.coverage_gap_types
    result = {}

    for route, entry in route_status.items():
        if entry.get("status") not in ("open", "duped"):
            continue

        pool = entry.get("pool", [])
        non_dupe = [sp for sp in pool
                    if family_map.get(sp, sp) not in owned_families]
        if not non_dupe:
            continue

        # Project species types (account for evolution)
        species_types = {}
        for sp in non_dupe:
            for bn in remaining:
                level_cap = BOSSES.get(bn, {}).get("level_cap", 50)
                projected = project_evolution(sp, level_cap)
                sd = SPECIES_DATA.get(projected) or SPECIES_DATA.get(sp)
                if sd:
                    species_types[sp] = sd[0]
                    break
            if sp not in species_types:
                sd = SPECIES_DATA.get(sp)
                if sd:
                    species_types[sp] = sd[0]

        boss_tags = []
        for bn in remaining:
            weak = boss_weak.get(bn, set())
            team = boss_teams.get(bn, [])
            level_cap = BOSSES.get(bn, {}).get("level_cap", 50)

            is_counter = False
            is_gap_fill = False

            for sp in non_dupe:
                projected = project_evolution(sp, level_cap)
                sd = SPECIES_DATA.get(projected) or SPECIES_DATA.get(sp)
                if not sd:
                    continue
                sp_types = sd[0]

                # Counter: SE against 2+ boss mons
                se_count = sum(
                    1 for bmon in team
                    if any(get_effectiveness(t, bmon.get("types", [])) >= 2.0
                           for t in sp_types)
                ) if team else 0
                if se_count >= 2:
                    is_counter = True

                # Gap fill: species type matches an uncovered offensive type
                if gap_types:
                    for t in sp_types:
                        if t in gap_types:
                            is_gap_fill = True
                            break

                if is_counter and is_gap_fill:
                    break

            relevance = "counter" if is_counter else ("resist" if is_gap_fill else "neutral")
            if relevance != "neutral":
                boss_tags.append({
                    "boss": bn,
                    "relevance": relevance,
                    "fills_coverage_gap": is_gap_fill,
                })

        # Filter neutral tags — only keep counter and resist
        relevant_tags = [t for t in boss_tags if t["relevance"] != "neutral"]

        best_boss = None
        best_relevance = "neutral"
        if relevant_tags:
            # Pick the best relevance (counter > resist)
            best = max(relevant_tags,
                       key=lambda t: (t["relevance"] == "counter", t["relevance"] == "resist"))
            best_boss = best["boss"]
            best_relevance = best["relevance"]

        result[route] = {
            "boss_tags": relevant_tags,
            "best_boss": best_boss,
            "best_relevance": best_relevance,
        }

    return result


def enrich_coverage_gaps(route_status, ctx):
    """Tag each open route with coverage gap filling information.

    For every open route, checks which non-dupe species can provide
    STAB coverage for offensive types the team currently cannot hit
    super-effectively.

    Parameters
    ----------
    route_status : dict
        Route entries from api_tracker (must have "status", "pool" keys).
    ctx : AnalysisContext
        Shared context with coverage_gap_types populated.

    Returns
    -------
    dict
        {route: {fills_gaps, gap_filling_species}}
    """
    from core.pokemon_data import SPECIES_DATA, get_effectiveness

    gap_types = ctx.coverage_gap_types
    if not gap_types:
        return {}

    family_map = ctx.family_map
    owned_families = ctx.owned_families

    result = {}

    for route, entry in route_status.items():
        if entry.get("status") not in ("open", "duped"):
            continue

        pool = entry.get("pool", [])
        non_dupe = [sp for sp in pool
                    if family_map.get(sp, sp) not in owned_families]
        if not non_dupe:
            continue

        fills = set()
        gap_filling_species = []

        for sp in non_dupe:
            sd = SPECIES_DATA.get(sp)
            if not sd:
                continue
            sp_types = sd[0]
            sp_fills = [t for t in sp_types if t in gap_types]
            if sp_fills:
                fills.update(sp_fills)
                gap_filling_species.append({
                    "species": sp,
                    "types": list(sp_types),
                    "fills": sp_fills,
                })

        if fills:
            result[route] = {
                "fills_gaps": sorted(fills),
                "gap_filling_species": gap_filling_species,
            }

    return result
