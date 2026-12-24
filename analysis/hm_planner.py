"""HM planner: which HMs the road ahead needs and who should carry them.

Everything comes from the active game's data. What the data does not say (HM or
move deleter locations) is returned as None, never guessed.
"""
from __future__ import annotations

import re
import unicodedata
from itertools import combinations

from analysis.boss_queue import bag_counts
from analysis.encounter_tracker import (
    access_before, calc_species_name, key_item_stages, resolve_species,
)
from analysis.matchup_eval import (
    best_duel, boss_key, build_payload, clean_moves, fetch_matchups, roster_entries,
)
from core.game_logic import (
    BOSSES, HM_MOVES, ROUTE_ACCESS_REQUIREMENTS, ROUTE_PROGRESSION, TM_COMPAT, TMS,
    get_accessible_encounters,
)
from core.game_registry import registry
from core.pokemon_data import MOVE_DATA

MOVE_SLOTS = 4
PARTY_SIZE = 6
BEAM_WIDTH = 60
MAX_BOX_OPTIONS = 5
MAX_CATCH_OPTIONS = 6


# ── Route names ──────────────────────────────────────────────────────────────

def _tokens(name):
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", text.replace("'", "").replace("mount ", "mt "))
    return [w.rstrip("s") or w for w in words]


def _contains(words, part):
    size = len(part)
    return any(words[i:i + size] == part for i in range(len(words) - size + 1))


def match_route(area, routes):
    """Route that a map belongs to ("Granite Cave B2F" -> "Granite Cave"), or None."""
    words = _tokens(area)
    for route in sorted(routes, key=lambda r: -len(_tokens(r))):
        if _contains(words, _tokens(route)):
            return route
    head = words[:2]  # "Magma Hideout 1F" -> "Team Magma Hideout"
    if len(head) == 2:
        return next((r for r in routes if _contains(_tokens(r), head)), None)
    return None


# ── What the road needs ──────────────────────────────────────────────────────

def hm_table():
    """{move: {code, item, where}} for the active game."""
    table = {}
    for key, info in TMS.items():
        code = key.split(" ")[0]
        if code.startswith("HM"):
            table[info["move"]] = {"code": code, "item": info["move"].lower().replace(" ", "_"),
                                   "where": info.get("location")}
    return table


def hm_uses(start, end):
    """{move: {required, optional, later}} for boss stages start..end (inclusive).

    required: area that opens in this stretch and the HM is usable by then.
    optional: older area that the HM opens (or already opened).
    later:    area of this stretch whose HM only becomes usable afterwards.
    """
    route_stage = {}
    for index, (_boss, routes) in enumerate(ROUTE_PROGRESSION):
        for route in routes:
            route_stage.setdefault(route, index)
    stages = key_item_stages()
    by_item = {info["item"]: move for move, info in hm_table().items()}
    uses = {}
    for area, items in ROUTE_ACCESS_REQUIREMENTS.items():
        route = match_route(area, route_stage)
        if route is None or route_stage[route] > end:
            continue
        opens = route_stage[route]
        for item in items:
            move = by_item.get(item)
            if not move:
                continue
            usable = stages.get(item)
            entry = uses.setdefault(move, {"required": [], "optional": [], "later": []})
            if usable is None or usable > end:
                if opens >= start:
                    entry["later"].append({"area": area, "before": None})
            elif opens >= start:
                entry["required"].append(
                    {"area": area, "before": ROUTE_PROGRESSION[max(opens, usable)][0]})
            else:
                entry["optional"].append({"area": area, "before": None})
    return {move: entry for move, entry in uses.items() if any(entry.values())}


# ── Combat cost ──────────────────────────────────────────────────────────────

class _Mon:
    """One roster mon: what it can carry and what each HM set costs in battle."""

    def __init__(self, entry, hms):
        self.key, self.species = entry["key"], entry["mon"]["species"]
        self.in_party = entry["in_party"]
        self.moves = clean_moves(entry["mon"].get("moves"))
        self.known_hms = [m for m in self.moves if m in HM_MOVES]
        compat = set(TM_COMPAT.get(resolve_species(self.species), []))
        self.usable = {m for m in hms if m in compat or m in self.moves}
        self.matchups = []  # one per boss mon
        self._cache = {}

    def capacity(self):
        """New HM moves that still fit; known HM moves cannot be replaced."""
        return MOVE_SLOTS - len(self.known_hms)

    def values(self, moves):
        return tuple(best_duel(m, moves)[2] if m else 0.0 for m in self.matchups)

    def with_hms(self, wanted):
        """Best moveset holding every HM in *wanted*: (values, dropped), None if full."""
        wanted = frozenset(wanted) - set(self.moves)
        if wanted not in self._cache:
            self._cache[wanted] = self._fit(sorted(wanted))
        return self._cache[wanted]

    def _fit(self, new):
        overflow = max(0, len(self.moves) + len(new) - MOVE_SLOTS)
        free = [m for m in self.moves if m not in HM_MOVES]
        if overflow > len(free):
            return None
        best = None
        for dropped in combinations(free, overflow):
            values = self.values([m for m in self.moves if m not in dropped] + new)
            # On a tie give up weak attacks first: status moves are not scored.
            power = [(MOVE_DATA.get(m) or (None, 0))[1] or 0 for m in dropped]
            rank = (round(sum(values), 6), -sum(p == 0 for p in power), -sum(power))
            if best is None or rank > best[0]:
                best = (rank, values, list(dropped))
        return best[1], best[2]


def _team_value(vectors):
    return sum(max(column) for column in zip(*vectors)) if vectors else 0.0


def _cost(before, vectors, base_vectors, new_moves):
    """Sort key: combat loss, then fewer moves to teach, then who gains most from them.

    A mon's own loss weighs little next to what the whole team loses.
    """
    own = [sum(base) - sum(now) for base, now in zip(base_vectors, vectors)]
    loss = max(0.0, before - _team_value(vectors)) + 0.05 * sum(max(0.0, x) for x in own)
    return round(loss, 4), new_moves, sum(own)


def assign_hms(party, hms):
    """Cheapest carriers: ({hm: mon index}, unfilled hms, loss)."""
    base = [mon.with_hms(()) for mon in party]
    base_vectors = [fit[0] for fit in base]
    before = _team_value(base_vectors)
    plans = [({}, [])]
    # Hardest to place first, so that flexible mons are kept for them.
    for hm in sorted(hms, key=lambda h: (sum(h in m.usable for m in party), h)):
        found = []
        for plan, unfilled in plans:
            for index, mon in enumerate(party):
                if hm not in mon.usable:
                    continue
                held = [h for h, i in plan.items() if i == index] + [hm]
                if mon.with_hms(held) is not None:
                    found.append(({**plan, hm: index}, unfilled))
            found.append((plan, unfilled + [hm]))

        def rank(candidate):
            plan, unfilled = candidate
            vectors = [
                mon.with_hms([h for h, i in plan.items() if i == index])[0]
                for index, mon in enumerate(party)]
            teach = sum(h not in party[i].moves for h, i in plan.items())
            return len(unfilled), _cost(before, vectors, base_vectors, teach)
        plans = sorted(found, key=rank)[:BEAM_WIDTH]
    plan, unfilled = plans[0]
    vectors = [mon.with_hms([h for h, i in plan.items() if i == index])[0]
               for index, mon in enumerate(party)]
    return plan, unfilled, max(0.0, before - _team_value(vectors))


def _load_matchups(mons, entries, bosses, starter, hms):
    for boss_name in bosses:
        boss = BOSSES[boss_name]
        payloads = []
        for mon, entry in zip(mons, entries):
            payload = build_payload(entry, boss["level_cap"], [h for h in hms if h in mon.usable])
            if payload:
                payload["species"] = calc_species_name(payload["species"])
                payloads.append(payload)
        team, matchups = fetch_matchups(payloads, boss, starter)
        for foe in team:
            for mon in mons:
                mon.matchups.append(matchups.get(mon.key, {}).get(boss_key(foe)))


def _percent(loss, total):
    return round(100 * loss / total, 1) if total else 0.0


def _carriers(party, plan, total):
    before = [mon.with_hms(())[0] for mon in party]
    rows = []
    for index, mon in enumerate(party):
        held = sorted(h for h, i in plan.items() if i == index)
        if not held:
            continue
        values, dropped = mon.with_hms(held)
        after = [values if i == index else v for i, v in enumerate(before)]
        rows.append({
            "mon": mon.key, "species": mon.species, "hms": held,
            "already_knows": [h for h in held if h in mon.moves],
            "teach": [h for h in held if h not in mon.moves], "drop": dropped,
            "cost_pct": _percent(max(0.0, _team_value(before) - _team_value(after)), total),
        })
    return rows


def _box_options(party, box, hms, total):
    """Box mons that could take HMs, and what giving them a team slot costs."""
    options = []
    vectors = [mon.with_hms(())[0] for mon in party]
    if len(party) < PARTY_SIZE:
        bench, slot_loss = None, 0.0
    else:
        losses = [_team_value(vectors) - _team_value(vectors[:i] + vectors[i + 1:])
                  for i in range(len(party))]
        bench = min(range(len(party)), key=lambda i: (losses[i], sum(vectors[i])))
        slot_loss = losses[bench]
    for mon in box:
        known = [h for h in hms if h in mon.moves]
        new = sorted((h for h in hms if h in mon.usable and h not in known),
                     key=lambda h: (sum(h in p.usable for p in party), h))
        covers = known + new[:mon.capacity()]
        if not covers:
            continue
        rest = [p for i, p in enumerate(party) if i != bench]
        left = [h for h in hms if h not in covers]
        plan, unfilled, loss = assign_hms(rest, left) if rest else ({}, left, 0.0)
        options.append({
            "mon": mon.key, "species": mon.species, "covers": covers,
            "replaces": party[bench].key if bench is not None else None,
            "rest": _carriers(rest, plan, total), "missing": unfilled,
            "cost_pct": _percent(slot_loss + loss, total),
        })
    options.sort(key=lambda o: (len(o["missing"]), o["cost_pct"], -len(o["covers"]), o["mon"]))
    return options[:MAX_BOX_OPTIONS]


def _catch_options(boss_name, wanted):
    """Species available before *boss_name* that learn the wanted HMs."""
    routes, items = access_before(boss_name)
    found = {}
    for route in routes:
        grass, water, _methods = get_accessible_encounters(route, items)
        for species, method in [(s, "land") for s in grass] + list(water):
            learns = sorted(set(TM_COMPAT.get(resolve_species(species), [])) & set(wanted))
            if learns:
                entry = found.setdefault(species, {"species": species, "learns": learns, "where": []})
                spot = {"route": route, "method": method}
                if spot not in entry["where"]:
                    entry["where"].append(spot)
    ranked = sorted(found.values(), key=lambda e: (-len(e["learns"]), e["species"]))
    return [{**e, "where": e["where"][:3]} for e in ranked[:MAX_CATCH_OPTIONS]]


# ── Entry point ──────────────────────────────────────────────────────────────

def build_hm_plan(party, pc, boss_name, starter="", bag=None, ahead=3):
    """HM plan from now to the *ahead* next bosses, starting with *boss_name*."""
    order = [boss for boss, _ in ROUTE_PROGRESSION]
    if boss_name not in order:
        raise ValueError(f"No route data for {boss_name}")
    start = order.index(boss_name)
    end = min(len(order), start + max(1, ahead)) - 1
    bosses = [b for b in order[start:end + 1] if b in BOSSES]

    table, uses, stages = hm_table(), hm_uses(start, end), key_item_stages()
    required = sorted(m for m, u in uses.items() if u["required"])
    owned = {name.split(" ")[0] for name, qty in bag_counts(bag).items() if qty > 0}

    entries = roster_entries(party, pc)
    mons = [_Mon(entry, table) for entry in entries]
    team = [m for m in mons if m.in_party]
    box = [m for m in mons if not m.in_party]
    active = [(m, e) for m, e in zip(mons, entries) if m.in_party]
    if required and active:
        _load_matchups([m for m, _ in active], [e for _, e in active], bosses, starter, required)
    total = _team_value([m.with_hms(())[0] for m in team])

    plan, missing, loss = assign_hms(team, required)
    team_plan = {"carriers": _carriers(team, plan, total), "missing": missing,
                 "cost_pct": _percent(loss, total)}
    options = _box_options(team, box, required, total) if required else []
    use_box = bool(options) and (
        (len(options[0]["missing"]), options[0]["cost_pct"])
        < (len(missing), team_plan["cost_pct"]))
    uncovered = options[0]["missing"] if use_box else missing

    hms = []
    for move, info in sorted(table.items(), key=lambda kv: kv[1]["code"]):
        use = uses.get(move, {"required": [], "optional": [], "later": []})
        stage = stages.get(info["item"])
        hms.append({
            "move": move, "code": info["code"], "owned": info["code"] in owned,
            "where": info["where"],
            "usable_before": order[stage] if stage is not None else None,
            "usable_now": stage is not None and stage <= start,
            **use,
            "knows": [m.key for m in mons if move in m.moves],
            "can_learn": [m.key for m in mons if move in m.usable and move not in m.moves],
        })

    deleter = (registry._game_data.get("game") or {}).get("move_deleter")
    stuck = [{"mon": m.key, "in_party": m.in_party, "moves": m.known_hms,
              "not_needed": [h for h in m.known_hms if h not in required]}
             for m in mons if m.known_hms]
    unknown = []
    if not deleter:
        unknown.append("Move Deleter location")
    if any(h["where"] is None for h in hms):
        unknown.append("Where to get: " + ", ".join(h["move"] for h in hms if h["where"] is None))
    if any(h["usable_before"] is None for h in hms):
        unknown.append("When usable: "
                       + ", ".join(h["move"] for h in hms if h["usable_before"] is None))
    return {
        "boss": boss_name, "bosses": bosses, "required": required, "hms": hms,
        "not_owned": [h["move"] for h in hms if h["move"] in required and not h["owned"]],
        "recommendation": "none" if not required else "box" if use_box else "party",
        "party_plan": team_plan, "box_options": options, "missing": uncovered,
        "catch_options": _catch_options(boss_name, uncovered) if uncovered else [],
        "stuck": stuck, "move_deleter": deleter, "unknown": unknown,
        "notes": [
            "HM moves cannot be forgotten until you reach the Move Deleter.",
            "Need is read from the route access list; HMs used only for shortcuts, items or "
            "gym puzzles may be missing from it.",
            "Cost compares damage races against the listed bosses. Status moves are not scored.",
        ],
    }
