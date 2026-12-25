"""Grinding optimizer: EXP to the cap, where to get it, how safe it is.

EXP needs the active game's base EXP table, and wild spots need encounter
levels. When either is missing the result says so instead of estimating.
"""
from __future__ import annotations

import math

from analysis.boss_queue import bag_counts, level_up_moves
from analysis.encounter_tracker import (
    _name_id, access_before, calc_species_name, resolve_species,
)
from analysis.hm_planner import match_route
from analysis.matchup_eval import (
    best_duel, boss_key, build_payload, clean_moves, crit_can_ko, fetch_matchups,
    roster_entries,
)
from core.data_loader import load_game_file
from core.game_logic import (
    BASE_EXP, ENCOUNTERS, GYM_LEADERS, HELD_ITEMS, LEARNSETS, ROUTE_ACCESS_REQUIREMENTS,
    ROUTE_PROGRESSION, get_accessible_encounters,
)
from core.game_registry import registry
from core.gen_mechanics import GEN
from core.pokemon_data import SPECIES_DATA, exp_for_level
from core.trainers import GAUNTLETS

MAX_LEVEL = 100
SPOTS_PER_MON = 5
AREAS_PER_BATCH = 8   # areas sent to the damage calculator at once
MAX_SECTIONS = 8      # trainer sections checked per mon
LEVEL_MARGIN = 5      # opponents further above the mon are not considered
RATING_ORDER = {"safe": 0, "risky": 1, "avoid": 2, "unknown": 3}


# ── EXP formula ──────────────────────────────────────────────────────────────

def _boost(exp):
    return exp * 3 // 2


def _boosted(exp, *active):
    for _ in filter(None, active):
        exp = _boost(exp)
    return exp


def exp_gain(base, level, trainer=False, traded=False, lucky_egg=False, split=1, own_level=None):
    """EXP one mon gets for one KO in Gen 2-5; None if the data or formula is missing.

    In Gen 5 it also depends on *own_level*, the level of the mon that gets it.

    *split* 2 is half the EXP: two participants, or one side of an Exp. Share.
    """
    if not base or not 2 <= GEN.generation <= 5:
        return None
    if GEN.generation == 5:
        exp = base * level // 5 * (3 if trainer else 2) // 2 // split
        gap = (2 * level + 10) / (level + (own_level or level) + 10)
        exp, trainer = int(exp * gap ** 2.5) + 1, False
        return _boosted(exp, lucky_egg, traded)
    if GEN.generation == 2:  # the game divides the base yield, not the result
        exp = base // split * level // 7
    else:
        exp = max(1, base * level // 7 // split)
    return _boosted(exp, lucky_egg, trainer, traded)


def _base_exp_index():
    return {_name_id(name): value for name, value in BASE_EXP.items()}


# ── Opponents ────────────────────────────────────────────────────────────────

def _opponent(species, level):
    """Boss-shaped entry using the moves the species knows at that level."""
    name = resolve_species(species)
    data = SPECIES_DATA.get(name)
    if not data:
        return None
    learned = [move for at, move in LEARNSETS.get(name, []) if at <= level]
    moves = list(dict.fromkeys(reversed(learned)))[:4]
    return {"name": calc_species_name(name), "level": level, "types": data[0], "moves": moves}


def _opponent_key(species, level):
    return f"{calc_species_name(resolve_species(species))}_Lv{level}"


# ── Spots ────────────────────────────────────────────────────────────────────

def _levels(text):
    try:
        low, high = (int(part) for part in str(text).split("-"))
    except ValueError:
        return None
    return low, high


def wild_spots(boss_name):
    """(spots, unknown route names, locked areas) for land encounters before a boss."""
    routes, items = access_before(boss_name)
    areas = load_game_file(registry._data_dir, registry.game_id, "raw/pret_encounters.json") or {}
    spots, locked, covered = [], [], set()
    for area, info in areas.items():
        route = match_route(area, ENCOUNTERS)
        if route not in routes or "Unused" in area or "Safari Zone" in area:
            continue
        levels = _levels(info.get("levels"))
        if not levels:
            continue
        covered.add(route)
        needs = set(ROUTE_ACCESS_REQUIREMENTS.get(route, [])) | set(
            ROUTE_ACCESS_REQUIREMENTS.get(area, []))
        if needs - items:
            locked.append({"area": area, "needs": sorted(needs - items)})
            continue
        pool = {_name_id(s) for s in get_accessible_encounters(route, items)[0]}
        species = [s for s in info.get("pokemon", []) if _name_id(s) in pool]
        if not species:
            continue
        rates = {}
        if area == route:
            rates = {_name_id(s): r for s, r in
                     (ENCOUNTERS[route].get("encounter_rates") or {}).items()}
        weights = [rates.get(_name_id(s)) for s in species]
        known = all(weights)
        spots.append({"name": area, "route": route, "levels": levels, "species": species,
                      "weights": weights if known else [1] * len(species),
                      "rates_known": known})
    unknown = [r for r in routes if r not in covered and "Safari Zone" not in r
               and r != "Starter" and ENCOUNTERS.get(r, {}).get("pokemon")]
    return spots, list(dict.fromkeys(unknown)), locked


def trainer_spots(boss_name, defeated=()):
    """Trainer sections open before a boss, without trainers marked as defeated."""
    order = [boss for boss, _ in ROUTE_PROGRESSION]
    before = set(order[:order.index(boss_name)]) if boss_name in order else set()
    badges = sum(1 for leader in GYM_LEADERS if leader in before)
    spots = []
    for section in GAUNTLETS.values():
        if section.get("badge_req", 99) > badges:
            continue
        trainers = [(name, [(m[0], m[1]) for m in team])
                    for name, team in section["trainers"] if name not in defeated]
        if trainers:
            spots.append({"name": section["name"], "badge_req": section["badge_req"],
                          "trainers": trainers})
    return spots


# ── Safety ───────────────────────────────────────────────────────────────────

def _fight(matchup, moves, hp):
    """(rating, hp left) for one opponent, starting at *hp*."""
    if not matchup:
        return "unknown", hp
    _move, result, _value = best_duel(matchup, moves, hp)
    if result["status"] == "loses":
        return "avoid", 0
    if result["status"] == "risky" or crit_can_ko(matchup, hp):
        return "risky", result["hp_left"]
    return "safe", result["hp_left"]


def _worst(ratings):
    return max(ratings, key=RATING_ORDER.get, default="unknown")


def _rate_wild(spot, matchups, moves):
    """Worst case over every species at the top level, from full HP."""
    ratings, fights, threat = [], [], None
    for species in spot["species"]:
        matchup = matchups.get(_opponent_key(species, spot["levels"][1]))
        hp = matchup["player_hp"] if matchup else 0
        rating, left = _fight(matchup, moves, hp)
        ratings.append(rating)
        if threat is None or RATING_ORDER[rating] > RATING_ORDER[threat[0]]:
            threat = (rating, species)
        if left and hp > left:
            fights.append((hp - 1) // (hp - left))
    rating = _worst(ratings)
    return rating, threat[1] if rating != "safe" else None, min(fights, default=None)


def _rate_trainers(spot, matchups, moves):
    """Each trainer is fought from full HP and beaten without healing."""
    ratings, threat = [], None
    for name, team in spot["trainers"]:
        hp, chain = None, []
        for species, level in team:
            matchup = matchups.get(_opponent_key(species, level))
            if hp is None:
                hp = matchup["player_hp"] if matchup else 0
            rating, hp = _fight(matchup, moves, hp)
            chain.append(rating)
        ratings.append(_worst(chain))
        if threat is None or RATING_ORDER[ratings[-1]] > RATING_ORDER[threat[0]]:
            threat = (ratings[-1], name)
    rating = _worst(ratings)
    return rating, threat[1] if rating != "safe" else None


# ── EXP per spot ─────────────────────────────────────────────────────────────

def _wild_exp(spot, base_exp, bonus):
    """(low, average, high) EXP per battle, or None if any species is unknown."""
    lows, highs = [], []
    for species in spot["species"]:
        base = base_exp.get(_name_id(species))
        low, high = (exp_gain(base, lvl, **bonus) for lvl in spot["levels"])
        if low is None:
            return None
        lows.append(low)
        highs.append(high)
    total = sum(spot["weights"])
    average = sum((lo + hi) / 2 * w for lo, hi, w in zip(lows, highs, spot["weights"])) / total
    return min(lows), average, max(highs)


def _trainer_exp(spot, base_exp, bonus):
    """(section total, biggest single KO), or None if any species is unknown."""
    gains = [exp_gain(base_exp.get(_name_id(species)), level, trainer=True, **bonus)
             for _name, team in spot["trainers"] for species, level in team]
    return None if None in gains else (sum(gains), max(gains))


def _battles(need, exp):
    return math.ceil(need / exp) if exp else None


def _spot_rows(mon, wild_ratings, sections, matchups, moves, bonus, base_exp):
    """Rows for the areas already rated and for the given trainer sections."""
    wild, trainers = [], []
    margin = mon["exp_limit"] - mon["exp_at_cap"]
    for spot, (rating, threat, fights) in wild_ratings:
        gain = _wild_exp(spot, base_exp, bonus)
        low, average, high = gain or (None, None, None)
        wild.append({
            "name": spot["name"], "route": spot["route"], "levels": list(spot["levels"]),
            "species": spot["species"], "rates_known": spot["rates_known"],
            "rating": rating, "threat": threat, "fights_per_heal": fights,
            "exp_low": low, "exp_avg": round(average) if gain else None, "exp_high": high,
            "battles": _battles(mon["exp_needed"], average),
            "battles_range": [_battles(mon["exp_needed"], high), _battles(mon["exp_needed"], low)],
            "cap_risk": bool(gain) and high > margin,
        })
    for spot in sections:
        gain = _trainer_exp(spot, base_exp, bonus)
        rating, threat = _rate_trainers(spot, matchups, moves)
        total, biggest = gain or (None, None)
        trainers.append({
            "name": spot["name"], "badge_req": spot["badge_req"], "battles": len(spot["trainers"]),
            "rating": rating, "threat": threat, "exp_total": total,
            "covers_pct": min(100, round(100 * total / mon["exp_needed"])) if gain else None,
            "passes_cap": bool(gain) and mon["exp"] + total > mon["exp_limit"],
            "cap_risk": bool(gain) and biggest > margin,
        })
    wild.sort(key=lambda s: (RATING_ORDER[s["rating"]], -(s["exp_avg"] or 0), s["name"]))
    trainers.sort(key=lambda s: (RATING_ORDER[s["rating"]], -(s["exp_total"] or 0), s["name"]))
    return wild, trainers


# ── Items ────────────────────────────────────────────────────────────────────

def candy_plan(mons, count):
    """Spend candies on the most expensive last levels before the cap.

    A candy replaces a whole level, so each mon is ground first and then fed.
    """
    spent = {m["mon"]: 0 for m in mons}
    for _ in range(count):
        steps = []
        for m in mons:
            top = m["cap"] - spent[m["mon"]]
            if top > m["level"]:
                floor = max(m["exp"], exp_for_level(m["species"], top - 1))
                steps.append((exp_for_level(m["species"], top) - floor, m["mon"]))
        if not steps:
            break
        spent[max(steps, key=lambda s: s[0])[1]] += 1
    rows = []
    for m in mons:
        if spent[m["mon"]]:
            grind_to = m["cap"] - spent[m["mon"]]
            left = max(0, exp_for_level(m["species"], grind_to) - m["exp"])
            rows.append({"mon": m["mon"], "candies": spent[m["mon"]], "grind_to": grind_to,
                         "exp_left": left, "exp_saved": m["exp_needed"] - left})
    return rows


def _held_item_info(entries, bag, wanted):
    counts = {_name_id(name): qty for name, qty in bag_counts(bag).items()}
    holders = [e["key"] for e in entries if _name_id(e["mon"].get("item")) == wanted]
    info = next((i for name, i in HELD_ITEMS.items() if _name_id(name) == wanted), None) or {}
    return {"in_bag": counts.get(wanted, 0), "holders": holders,
            "owned": bool(holders or counts.get(wanted)), "where": info.get("location")}


# ── Entry point ──────────────────────────────────────────────────────────────

def _boss_gains(entries, needs, cap, boss_data, starter):
    """{key: how much its boss matchups improve between now and the cap}."""
    payloads, moves = [], {}
    for entry in entries:
        mon = entry["mon"]
        learned = [mv for _lvl, mv, _sp in level_up_moves(mon["species"], mon["level"], cap)]
        for label, level, extra in (("now", mon["level"], []), ("cap", cap, learned)):
            payload = build_payload(entry, level, extra, evolve=label == "cap")
            if payload:
                payload["key"] = f"{entry['key']}|{label}"
                payload["species"] = calc_species_name(payload["species"])
                moves[payload["key"]] = payload["moves"]
                payloads.append(payload)
    team, matchups = fetch_matchups(payloads, boss_data, starter)

    def value(key):
        rows = matchups.get(key, {})
        return sum(best_duel(rows[boss_key(foe)], moves[key])[2]
                   for foe in team if boss_key(foe) in rows)
    return {key: round(value(f"{key}|cap") - value(f"{key}|now"), 2) for key in needs}


def _need(entry, cap):
    mon, species = entry["mon"], entry["mon"]["species"]
    level = mon["level"]
    exp = max(mon.get("exp") or 0, exp_for_level(species, level))
    at_cap = exp_for_level(species, cap)
    limit = exp_for_level(species, cap + 1) - 1 if cap < MAX_LEVEL else at_cap
    return {
        "mon": entry["key"], "species": species, "in_party": entry["in_party"],
        "level": level, "cap": cap, "exp": exp, "exp_at_cap": at_cap, "exp_limit": limit,
        "exp_needed": max(0, at_cap - exp),
        "status": "over" if level > cap else "at_cap" if level == cap else "below",
        "milestones": [{"level": lvl, "move": move, "species": sp,
                        "exp": max(0, exp_for_level(species, lvl) - exp)}
                       for lvl, move, sp in level_up_moves(species, level, cap)],
    }


def _spot_matchups(entries, wild, trainers, starter):
    """Bridge matchups at current level against everything in the given spots."""
    wanted = {(s, spot["levels"][1]) for spot in wild for s in spot["species"]}
    wanted |= {m for spot in trainers for _name, team in spot["trainers"] for m in team}
    found = {_opponent_key(s, lvl): _opponent(s, lvl) for s, lvl in sorted(wanted)}
    payloads = [p for p in (build_payload(e, e["mon"]["level"], evolve=False)
                            for e in entries) if p]
    for payload in payloads:
        payload["species"] = calc_species_name(payload["species"])
    foes = [foe for foe in found.values() if foe]
    return fetch_matchups(payloads, {"pokemon": foes}, starter)[1]


def _scan_wild(entries, areas, starter):
    """Rate areas, best EXP first, until each mon has enough safe ones.

    Returns {key: [(area, (rating, threat, fights))]}.
    """
    rated = {e["key"]: [] for e in entries}
    queue = {e["key"]: [a for a in areas if a["levels"][1] <= e["mon"]["level"] + LEVEL_MARGIN]
             for e in entries}
    pending = [e for e in entries if queue[e["key"]]]
    while pending:
        batch = {e["key"]: queue[e["key"]][:AREAS_PER_BATCH] for e in pending}
        wanted = {a["name"]: a for group in batch.values() for a in group}
        matchups = _spot_matchups(pending, wanted.values(), [], starter)
        for entry in pending:
            key, moves = entry["key"], clean_moves(entry["mon"].get("moves"))
            rated[key] += [(a, _rate_wild(a, matchups.get(key, {}), moves)) for a in batch[key]]
            queue[key] = queue[key][AREAS_PER_BATCH:]
        pending = [e for e in pending if queue[e["key"]] and
                   sum(r[0] == "safe" for _a, r in rated[e["key"]]) < SPOTS_PER_MON]
    return rated


def _sections_for(level, sections, base_exp):
    """Most rewarding trainer sections whose opponents are not far above *level*."""
    fair = [s for s in sections
            if max(lvl for _n, team in s["trainers"] for _s, lvl in team) <= level + LEVEL_MARGIN]
    return sorted(fair, key=lambda s: (_trainer_exp(s, base_exp, {}) or (0,))[0],
                  reverse=True)[:MAX_SECTIONS]


def _carry(row, ratings, base_exp, bonus):
    """Best wild spot where a teammate is safe and this mon takes half the EXP."""
    found = []
    for helper, rated in ratings.items():
        for spot, (rating, _threat, _fights) in rated:
            if helper != row["mon"] and rating == "safe":
                gain = _wild_exp(spot, base_exp, {**bonus, "split": 2})
                found.append((gain[1] if gain else 0, spot["levels"][1], spot["name"], helper))
    if not found:
        return None
    average, _level, name, helper = max(found)
    return {"spot": name, "fighter": helper, "exp_avg": round(average) or None,
            "battles": _battles(row["exp_needed"], average)}


def build_grinding_plan(party, pc, boss_name, boss_data, starter="", bag=None,
                        defeated=(), player_otid=None, include_pc=False):
    """EXP budget, order, spots and item use to reach the cap of *boss_name*."""
    cap = boss_data["level_cap"]
    entries = roster_entries(party, pc)
    chosen = [e for e in entries if e["in_party"] or include_pc]
    by_key = {e["key"]: e for e in chosen}
    rows = [_need(e, cap) for e in chosen]
    below = [r for r in rows if r["status"] == "below"]
    lucky, share = (_held_item_info(entries, bag, item) for item in ("luckyegg", "expshare"))

    wild, unknown_routes, locked = wild_spots(boss_name)
    base_exp = _base_exp_index()
    wild.sort(key=lambda a: ((_wild_exp(a, base_exp, {}) or (0, 0))[1], a["levels"][1], a["name"]),
              reverse=True)
    trainers = trainer_spots(boss_name, defeated)

    ratings, sections, duels, gains = {}, {}, {}, {}
    if below:
        growing = [by_key[r["mon"]] for r in below]
        ratings = _scan_wild(growing, wild, starter)
        sections = {r["mon"]: _sections_for(r["level"], trainers, base_exp) for r in below}
        checked = {s["name"]: s for group in sections.values() for s in group}
        duels = _spot_matchups(growing, [], checked.values(), starter)
        gains = _boss_gains(growing, [r["mon"] for r in below], cap, boss_data, starter)
        if any(all(r[0] != "safe" for _a, r in rated) for rated in ratings.values()):
            # Someone needs help: see where the mons already at the cap can fight.
            ready = [e for e in chosen if e["in_party"] and e["key"] not in ratings]
            ratings.update(_scan_wild(ready, wild, starter))
    for row in below:
        mon = by_key[row["mon"]]["mon"]
        # The save marks a traded mon by its trainer id.
        row["traded"] = (player_otid is not None and mon.get("otid") is not None
                         and mon["otid"] != player_otid)
        bonus = {"traded": row["traded"], "lucky_egg": row["mon"] in lucky["holders"],
                 "own_level": row["level"]}
        ranked_wild, ranked_trainers = _spot_rows(
            row, ratings[row["mon"]], sections[row["mon"]], duels.get(row["mon"], {}),
            clean_moves(mon.get("moves")), bonus, base_exp)
        usable = [s for s in ranked_wild if s["rating"] in ("safe", "risky")]
        row["boss_gain"] = gains.get(row["mon"], 0)
        row["wild"] = usable[:SPOTS_PER_MON]
        row["trainers"] = [s for s in ranked_trainers
                           if s["rating"] in ("safe", "risky")][:SPOTS_PER_MON]
        row["avoid"] = [s["name"] for s in ranked_wild if s["rating"] == "avoid"]
        row["carry"] = None
        if not any(s["rating"] == "safe" for s in usable):
            row["carry"] = _carry(row, ratings, base_exp, bonus)
    below.sort(key=lambda r: (-r["boss_gain"], r["exp_needed"]))
    for index, row in enumerate(below, 1):
        row["priority"] = index

    counts = {_name_id(name): qty for name, qty in bag_counts(bag).items()}
    candies = counts.get("rarecandy", 0)
    unknown = []
    if not 2 <= GEN.generation <= 5:
        unknown.append(f"EXP formula for generation {GEN.generation}")
    if not base_exp:
        unknown.append("Base EXP yields for this game, so EXP per battle cannot be computed")
    if unknown_routes:
        unknown.append("Wild levels: " + ", ".join(unknown_routes))
    unknown += [f"Where to get {name}" for name, item in
                (("Lucky Egg", lucky), ("Exp. Share", share)) if not item["where"]]
    return {
        "boss": boss_name, "level_cap": cap,
        "total_exp": sum(r["exp_needed"] for r in below),
        "mons": below + [r for r in rows if r["status"] != "below"],
        "rare_candy": {"count": candies, "plan": candy_plan(below, candies)},
        "lucky_egg": lucky, "exp_share": share, "locked": locked, "unknown": unknown,
        "notes": [
            "Safety is the worst case from full HP: top encounter level, perfect IVs, level-up "
            "moves. Status, trapping and healing are not modelled.",
            f"Areas with opponents more than {LEVEL_MARGIN} levels above a mon are left out.",
            "Trainers fight once. Those you already beat stay listed unless marked as defeated.",
            "Average EXP treats every level in the range as equally likely, and every species too "
            "where rates are unknown.",
            "Water encounters are not listed: the data has no levels for them.",
        ],
    }
