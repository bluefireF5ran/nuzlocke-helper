"""Evolution timing: evolve now, or hold for a pre-evolution move?

Entry point: analyze_evolutions().

Level bookkeeping: a level-up first teaches the current form's move and then
evolves it, and the evolved form can learn its own move for that same level.
So a mon evolving at level R keeps every pre-evolution move up to R and can
learn the evolution's moves from R onwards.
"""
from __future__ import annotations

import re

from bridge.smogon_bridge_client import build_smogon_boss_team
from core.game_logic import (
    BOSSES, EVOLUTION_STONES, HELD_ITEMS, LEARNSETS, MOVE_TUTORS, TMS, TM_COMPAT,
    get_remaining_bosses,
)
from core.game_registry import registry
from core.mechanics import calc_stat, get_effectiveness, get_nature_mod
from analysis.moveset_utils import (
    STATUS_SCORES, UNUSABLE_MOVES, _secondary_effect_bonus, _two_turn_penalty,
)

# (output label, key used by the save parser's IV/EV dicts)
_STATS = (("HP", "HP"), ("Atk", "Atk"), ("Def", "Def"),
          ("SpA", "SpA"), ("SpD", "SpD"), ("Spe", "Spd"))

_KEY_DAMAGE = 70      # effective power from which losing an attack matters
_KEY_STATUS = 75      # STATUS_SCORES value from which losing a status move matters
_SUBSTITUTE_RATIO = 0.85  # a same-type TM this close in power replaces the move
_ALERT_LEVELS = 3     # "about to be missed" window
_NEVER_BADGE = 99     # badge_req used in the data for "not during the run"

# Power depends on friendship, so never suggested as a stand-in for another move
_UNRELIABLE_POWER = {"frustration", "return", "hiddenpower"}
# Listed power is only reached with a setup turn, or costs the user its life
_SITUATIONAL = {re.sub(r"[^a-z0-9]", "", m.lower()) for m in UNUSABLE_MOVES} | {"spitup"}

_ITEM_METHODS = {"item", "useItem"}
_FRIENDSHIP_METHODS = {"friendship", "levelFriendship"}
_SPECIAL_METHODS = {"levelMove", "levelHold", "levelExtra"}

# Conditions the data only names by method
_METHOD_NOTES = {
    "method_14": "Appears next to Ninjask only if the party has a free slot",
    "def_gt_atk": "Needs Defense > Attack",
    "atk_gt_def": "Needs Attack > Defense",
    "atk_eq_def": "Needs Attack = Defense",
    "personality_high": "Decided by the hidden personality value",
    "personality_low": "Decided by the hidden personality value",
}
# Crystal states the Tyrogue rule as a condition instead of a method
_CONDITION_METHODS = {
    "Atk < Def": "def_gt_atk", "Atk > Def": "atk_gt_def", "Atk = Def": "atk_eq_def",
}


# ── Name handling ────────────────────────────────────────────────────────────

def _norm(name):
    """Compare names across data sources: "Thunderstone" == "Thunder Stone"."""
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _species_key(species):
    """Map a save's species name to the active game's data key (or None).

    Only Nidoran differs: "Nidoran♀" in saves, but "Nidoran F", "Nidoran-F" or
    "Nidoran\\sf" depending on the data set.
    """
    if species in registry.species():
        return species
    match = re.fullmatch(r"nidoran\W*s?([♀♂fm])", str(species or "").lower())
    if match:
        female = match.group(1) in "♀f"
        for name in registry.species():
            if name.startswith("Nidoran") and (name[-1] in "♀fF") == female:
                return name
    return None


def _clean_moves(mon):
    return [m.split("(")[0].strip() for m in mon.get("moves", [])
            if isinstance(m, str) and m.split("(")[0].strip() not in ("", "---")]


# ── Bag, TMs and tutors ──────────────────────────────────────────────────────

def _item_counts(state):
    """Normalized item name -> quantity, over the whole bag."""
    counts = {}
    for pocket in (state.get("bag") or {}).values():
        for entry in pocket:
            if isinstance(entry, (list, tuple)) and entry:
                name, qty = entry[0], entry[1] if len(entry) > 1 else 1
            else:
                name, qty = entry, 1
            counts[_norm(name)] = counts.get(_norm(name), 0) + int(qty or 0)
    return counts


def _teachable_moves(state, run_state, badge_count):
    """Moves a TM/HM or tutor can teach now: norm name -> {move, source, one_time}."""
    bag = _item_counts(state)
    used = {key.split(" ")[0] for key in (run_state or {}).get("used_tms", {})}
    result = {}
    for key, info in TMS.items():
        number = key.split(" ")[0]
        in_bag = bag.get(_norm(number), 0) > 0 or bag.get(_norm(key), 0) > 0
        is_hm = number.startswith("HM")
        renewable = bool(info.get("renewable")) or is_hm
        if not in_bag:
            if is_hm:
                continue  # key items: having one always shows in the bag
            if number in used and not renewable:
                continue
            if info.get("badge_req", _NEVER_BADGE) > badge_count:
                continue
        source = f"{number} (in bag)" if in_bag else f"{number} ({info.get('location', '?')})"
        result[_norm(info["move"])] = {
            "move": info["move"], "source": source, "one_time": not renewable}
    for tutor in MOVE_TUTORS:
        if (tutor.get("badge_req", _NEVER_BADGE) <= badge_count
                and _norm(tutor["move"]) not in result):
            result[_norm(tutor["move"])] = {
                "move": tutor["move"], "source": f"Tutor ({tutor.get('location', '?')})",
                "one_time": bool(tutor.get("one_time"))}
    return result


# ── Move value ───────────────────────────────────────────────────────────────

def _move_tuple(move):
    info = registry.move_tuple(move)
    if info:
        return info
    target = _norm(move)
    return next((registry.move_tuple(m) for m in registry.moves() if _norm(m) == target), None)


_STATUS_BY_NORM = {_norm(name): score for name, score in STATUS_SCORES.items()}


def _move_info(move, species, boss_team):
    """Rate *move* on *species*, with a bonus for super-effective boss targets."""
    info = _move_tuple(move)
    result = {"move": move, "type": None, "power": 0, "value": 0, "key": False, "hits": []}
    if not info:
        return result
    mtype, power, accuracy = info
    result.update(type=mtype, power=power or 0)
    if (power or 0) <= 1:  # status moves, and fixed-damage/OHKO moves stored as 1
        score = _STATUS_BY_NORM.get(_norm(move), 0)
        result.update(value=score, key=score >= _KEY_STATUS)
        return result

    types, base, _ = registry.species_tuple(species)
    offence = base[1] if registry.move_category(move) == "Physical" else base[3]
    value = power * (min(accuracy, 100) / 100 if accuracy else 1.0)
    value *= offence / max(base[1], base[3], 1)
    value *= 1.5 if mtype in types else 1.0
    value *= _two_turn_penalty(move) * (1 + _secondary_effect_bonus(move))
    result["hits"] = [b["species"] for b in boss_team
                      if get_effectiveness(mtype, b["types"]) > 1]
    if boss_team:
        value *= 1 + 0.5 * len(result["hits"]) / len(boss_team)
    result.update(value=round(value), key=value >= _KEY_DAMAGE and _norm(move) not in _SITUATIONAL)
    return result


def _alternatives(info, species, teachable, boss_team):
    """TM/tutor ways for *species* to replace a move: the same one, or a close match."""
    compat = {_norm(m) for m in TM_COMPAT.get(species, [])}
    exact, similar = [], []
    for norm, source in teachable.items():
        if norm not in compat:
            continue
        if norm == _norm(info["move"]):
            exact.append({**source, "exact": True})
        elif (info["power"] > 1 and norm not in _UNRELIABLE_POWER
              and norm not in _SITUATIONAL):
            other = _move_info(source["move"], species, boss_team)
            if (other["type"] == info["type"]
                    and other["value"] >= info["value"] * _SUBSTITUTE_RATIO):
                similar.append({**source, "exact": False, "value": other["value"]})
    similar.sort(key=lambda s: -s["value"])
    return exact + similar[:2]


# ── Learnset comparison ──────────────────────────────────────────────────────

def _levels(species):
    """norm move -> (display name, sorted levels)."""
    result = {}
    for level, move in LEARNSETS.get(species, []):
        name, levels = result.setdefault(_norm(move), (move, []))
        levels.append(level)
    return {k: (name, sorted(set(lv))) for k, (name, lv) in result.items()}


def compare_learnsets(pre, evo, evolve_level):
    """Compare what each form still learns when evolving at *evolve_level*.

    Row kinds: "lost" (only by not evolving yet), "later", "earlier", "same",
    and "evo_only".
    """
    pre_moves, evo_moves = _levels(pre), _levels(evo)
    rows = []
    for key in {**pre_moves, **evo_moves}:
        name = (pre_moves.get(key) or evo_moves.get(key))[0]
        pre_levels = pre_moves.get(key, ("", []))[1]
        evo_levels = evo_moves.get(key, ("", []))[1]
        pre_next = next((lv for lv in pre_levels if lv > evolve_level), None)
        evo_next = next((lv for lv in evo_levels if lv >= evolve_level), None)
        already = any(lv <= evolve_level for lv in pre_levels)
        if pre_next is None and evo_next is None:
            continue
        if already:
            continue  # the pre-evolution has had its chance to learn it
        if evo_next is None:
            kind = "lost"
        elif pre_next is None:
            kind = "evo_only"
        else:
            kind = ("later" if evo_next > pre_next
                    else "earlier" if evo_next < pre_next else "same")
        rows.append({"move": name, "pre_level": pre_next, "evo_level": evo_next,
                     "kind": kind,
                     # Listed for the evolution, but at a level already passed
                     "passed_level": evo_levels[-1] if kind == "lost" and evo_levels else None})
    rows.sort(key=lambda r: (min(lv for lv in (r["pre_level"], r["evo_level"]) if lv), r["move"]))
    return rows


# ── Evolution options ────────────────────────────────────────────────────────

def _stone_entry(item):
    return next(((name, data) for name, data in EVOLUTION_STONES.items()
                 if _norm(name) == _norm(item)), (item, {}))


def _sources(item, badge_count):
    """Known places to get an evolution item, split by whether they are open yet."""
    _, stone = _stone_entry(item)
    places = list(stone.get("locations", []))
    if not places:
        for name, info in HELD_ITEMS.items():
            if _norm(name) == _norm(item):
                loc = info.get("location")
                places = [{"source": s, "badge_req": info.get("badge_req", _NEVER_BADGE)}
                          for s in (loc if isinstance(loc, list) else [loc]) if s]
    now = [p for p in places if p["badge_req"] <= badge_count]
    later = sorted((p for p in places if badge_count < p["badge_req"] < _NEVER_BADGE),
                   key=lambda p: p["badge_req"])
    return now, later


def _is_purchase(place):
    return "(buy" in place["source"].lower()


def _wurmple_target(pid):
    """Gen 3-5: the upper half of the PID modulo 10 picks the branch."""
    return "Silcoon" if ((pid >> 16) & 0xFFFF) % 10 < 5 else "Cascoon"


def _mon_stats(mon, species, level):
    _, base, _ = registry.species_tuple(species)
    ivs, evs = mon.get("ivs") or {}, mon.get("evs") or {}
    nature = mon.get("nature", "Hardy")
    return {label: calc_stat(base[i], ivs.get(key, 0), evs.get(key, 0), level,
                             is_hp=label == "HP",
                             nature_mod=1.0 if label == "HP" else get_nature_mod(nature, label))
            for i, (label, key) in enumerate(_STATS)}


def _special_level_up(mon, entry, method, ctx):
    """How to evolve on a level-up that needs a move, a held item or a place."""
    condition = f" {entry['condition']}" if entry.get("condition") else ""
    if method == "levelMove":
        move = entry.get("move")
        knows = move and _norm(move) in {_norm(m) for m in mon.get("moves") or []}
        return f"Level up knowing {move or 'a move the data does not name'}" + (" (it does)" if knows else "")
    if method == "levelHold":
        item = _stone_entry(entry["item"])[0]
        now, later = _sources(item, ctx["badges"])
        place = f" ({(now or later)[0]['source']})" if now or later else ""
        have = ctx["items"].get(_norm(item)) or _norm(mon.get("item")) == _norm(item)
        return f"Level up holding {item}{condition}" + ("" if have else place)
    return f"Level up{condition}"


def _branch_excluded(mon, method, target, level):
    """Reason this mon can never/currently not take a stat- or PID-based branch."""
    if method in ("personality_high", "personality_low") and mon.get("pid"):
        actual = _wurmple_target(mon["pid"])
        if actual != target:
            return f"This one will become {actual}"
    if method in ("def_gt_atk", "atk_gt_def", "atk_eq_def"):
        stats = _mon_stats(mon, _species_key(mon["species"]), level)
        atk, dfn = stats["Atk"], stats["Def"]
        actual = "atk_gt_def" if atk > dfn else "def_gt_atk" if dfn > atk else "atk_eq_def"
        if actual != method:
            return f"{_METHOD_NOTES[method]} (now {atk} Atk / {dfn} Def)"
    return None


def _outside_regional_dex(species):
    limit = registry.regional_dex_size
    return bool(limit) and species not in list(registry.species())[:limit]


def _describe_option(mon, entry, ctx):
    """Work out how and when *mon* can take this evolution.

    status: ready | soon | obtainable | conditional | locked | unknown
    """
    level, cap = mon["level"], ctx["cap"]
    method, target = entry.get("method"), entry["evolves_to"]
    method = method or _CONDITION_METHODS.get(entry.get("condition"), "level")
    opt = {"target": target, "method": method, "item": None, "evolve_level": level,
           "requires_level_up": False, "sources": [], "note": _METHOD_NOTES.get(method, "")}

    if method in _ITEM_METHODS:
        opt["method"] = "stone"
        if not entry.get("item"):
            opt.update(status="unknown", how="Evolution item missing from the game data")
            return opt
        opt["item"] = _stone_entry(entry["item"])[0]
        now, later = _sources(opt["item"], ctx["badges"])
        opt["sources"] = now or later[:1]
        if ctx["items"].get(_norm(opt["item"])) or _norm(mon.get("item")) == _norm(opt["item"]):
            opt.update(status="ready", how=f"Use {opt['item']} (you have one)")
        elif now:
            opt.update(status="obtainable", how=f"Get {opt['item']}: {now[0]['source']}")
        elif later:
            opt.update(status="locked", how=f"{opt['item']} from {later[0]['badge_req']} "
                                            f"badges: {later[0]['source']}")
        else:
            opt.update(status="locked", how=f"No known source of {opt['item']} during the run")
    elif method == "trade":
        opt.update(status="conditional", how="Needs a trade")
        if entry.get("item"):
            opt["item"] = entry["item"]
            now, later = _sources(opt["item"], ctx["badges"])
            opt["sources"] = now or later[:1]
            have = (ctx["items"].get(_norm(opt["item"]))
                    or _norm(mon.get("item")) == _norm(opt["item"]))
            opt["how"] = f"Needs a trade holding {opt['item']}"
            if not have:
                opt["how"] += (f" ({opt['sources'][0]['source']})" if opt["sources"]
                               else " (source unknown)")
    elif "level" in entry:
        opt["evolve_level"] = max(entry["level"], level + 1)
        opt["requires_level_up"] = True
        opt["how"] = (f"Next level-up (evolves from Lv{entry['level']})"
                      if level >= entry["level"] else f"Level up to {entry['level']}")
        opt["status"] = "ready" if level + 1 >= entry["level"] else "soon"
        if opt["evolve_level"] > cap:
            opt["status"] = "locked"
            opt["how"] = (f"Evolves at Lv{opt['evolve_level']}, above the cap of {cap}"
                          if cap < 100 else "Already at the maximum level")
    else:
        opt["evolve_level"] = min(level + 1, 100)
        opt["requires_level_up"] = True
        opt["status"] = "conditional"
        if method in _FRIENDSHIP_METHODS:
            opt["method"] = "friendship"
            opt["how"] = "Level up with high friendship"
            if entry.get("condition"):
                opt["how"] += f" ({entry['condition']})"
        elif method == "beauty":
            opt["how"] = f"Level up with Beauty {entry.get('threshold', '?')}+"
        elif method in _SPECIAL_METHODS:
            opt["how"] = _special_level_up(mon, entry, method, ctx)
        else:
            opt.update(status="unknown", how=f"Unrecognised method: {method}")
            return opt
        if level + 1 > cap:
            opt["status"] = "locked"
            opt["how"] += f"; needs a level-up but the cap is {cap}"

    blocked = _branch_excluded(mon, method, target, opt["evolve_level"])
    if entry.get("gender") and mon.get("gender") in ("M", "F") and mon["gender"] != entry["gender"]:
        blocked = f"Only {'females' if entry['gender'] == 'F' else 'males'} evolve into {target}"
    if entry.get("unavailable"):
        blocked = f"Not possible in this game: {opt['how'][0].lower()}{opt['how'][1:]}"
    if blocked:
        opt.update(status="locked", how=blocked)
    elif _outside_regional_dex(target) and opt["status"] != "locked":
        opt.update(status="conditional" if ctx["boss_name"] is None else "locked",
                   how=opt["how"] + "; needs the National Dex")
    return opt


# ── Stats and typing ─────────────────────────────────────────────────────────

def _stat_change(mon, pre, evo, level):
    before, after = _mon_stats(mon, pre, level), _mon_stats(mon, evo, level)
    bst = [sum(registry.species_tuple(s)[1]) for s in (pre, evo)]
    return {"level": level, "before": before, "after": after,
            "delta": {k: after[k] - before[k] for k in before},
            "bst": bst, "bst_gain": bst[1] - bst[0]}


def _type_change(pre, evo, boss_team):
    """Boss attacking types whose effectiveness changes with the evolution."""
    old, new = registry.species_tuple(pre)[0], registry.species_tuple(evo)[0]
    if list(old) == list(new):
        return None
    attacks = set()
    for mon in boss_team:
        for move in mon.get("moves", []):
            info = _move_tuple(move)
            if info and (info[1] or 0) > 0:
                attacks.add(info[0])
    worse, better = [], []
    for atk in sorted(attacks):
        a, b = get_effectiveness(atk, old), get_effectiveness(atk, new)
        if b != a:
            (worse if b > a else better).append({"type": atk, "from": a, "to": b})
    return {"from": list(old), "to": list(new), "worse": worse, "better": better}


# ── Recommendation ───────────────────────────────────────────────────────────

def _boss_note(info, ctx):
    if info["hits"] and ctx["boss_name"]:
        return f" (hits {len(info['hits'])} of {len(ctx['boss_team'])} of {ctx['boss_name']}'s team)"
    return ""


def _recommend(opt, rows, ctx):
    """Pick evolve-now or the level to wait for.

    Every reachable level is scored as (key moves only the pre-evolution gives in
    time) minus (key evolution moves skipped by waiting). Waiting past the next
    boss's cap is never recommended: it would mean fighting it unevolved.
    """
    start, cap = opt["evolve_level"], ctx["cap"]
    held, skipped, beyond = [], [], []
    for row in rows:
        info = row["info"]
        if not info["key"] or row["alternatives"] or row["redundant"]:
            continue
        if row["kind"] == "lost" or (row["kind"] == "later" and row["evo_level"] > cap):
            (held if row["pre_level"] <= cap else beyond).append(row)
        elif row["kind"] == "evo_only":
            skipped.append(row)

    best_level, best_score = None, 0
    for level in sorted({r["pre_level"] for r in held}):
        score = (sum(r["info"]["value"] for r in held if r["pre_level"] <= level)
                 - sum(r["info"]["value"] for r in skipped if r["evo_level"] < level))
        if score > best_score:
            best_level, best_score = level, score

    reasons = []
    if best_level:
        verdict = "wait"
        gained = [r for r in held if r["pre_level"] <= best_level]
        for r in gained:
            why = ("never learns it by level-up" if r["passed_level"] is None and r["kind"] == "lost"
                   else f"only had it at Lv{r['passed_level']}" if r["kind"] == "lost"
                   else f"waits until Lv{r['evo_level']}")
            reasons.append(f"{r['move']} at Lv{r['pre_level']}{_boss_note(r['info'], ctx)}: "
                           f"{opt['target']} {why}")
        reasons += [f"Waiting skips {opt['target']}'s {r['move']} (Lv{r['evo_level']})"
                    for r in skipped if r["evo_level"] < best_level]
        names = " and ".join(r["move"] for r in gained)
        summary = f"Wait until Lv{best_level} for {names}, then evolve into {opt['target']}"
        if opt["requires_level_up"]:
            reasons.append("Cancel the evolution (hold B) until then")
    else:
        verdict = "evolve_now" if opt["status"] in ("ready", "obtainable", "conditional") else "level_up"
        summary = (f"Evolve into {opt['target']} as soon as you can" if verdict == "evolve_now"
                   else f"Let it evolve into {opt['target']} at Lv{start}")
        replaced = [r for r in rows if r["info"]["key"] and r["alternatives"]
                    and r["kind"] in ("lost", "later")]
        for r in replaced[:3]:
            alt = r["alternatives"][0]
            reasons.append(f"{r['move']} is replaceable: {alt['move']} via {alt['source']}")
        for r in held:
            reasons.append(f"Gives up {r['move']} (Lv{r['pre_level']}), but waiting would skip "
                           "better moves of the evolution")
        for r in beyond[:3]:
            reasons.append(f"Gives up {r['move']} (Lv{r['pre_level']}), above the cap of {cap}: "
                           f"waiting means facing {ctx['boss_name'] or 'the next boss'} unevolved")
        if not reasons:
            reasons.append("No important move is lost")
        soon = [r for r in skipped if r["evo_level"] <= cap]
        for r in soon[:3]:
            reasons.append(f"{opt['target']} learns {r['move']} at Lv{r['evo_level']}"
                           f"{_boss_note(r['info'], ctx)}")

    if opt["status"] in ("locked", "unknown"):
        # The cap will have moved by then, so only state what is lost for good
        verdict = opt["status"]
        summary = f"{opt['target']}: {opt['how']}"
        reasons = [f"When it can evolve: {r['move']} (Lv{r['pre_level']}) is only learnable "
                   f"before becoming {opt['target']}"
                   for r in held + beyond if r["kind"] == "lost"][:3]
    elif opt["status"] == "conditional":
        summary += f". Condition: {opt['how']}"
    return {"verdict": verdict, "wait_until": best_level if verdict == "wait" else None,
            "summary": summary, "reasons": reasons}


def _alerts(mon, opt, rows, rec):
    """Pre-evolution moves that this evolution would make impossible to learn."""
    if opt["status"] in ("locked", "unknown"):
        return []
    level, start = mon["level"], opt["evolve_level"]
    alerts = []
    for row in rows:
        if row["kind"] != "lost" or not row["info"]["key"] or row["redundant"]:
            continue
        imminent = (row["pre_level"] - level <= _ALERT_LEVELS
                    or (opt["requires_level_up"] and opt["status"] in ("ready", "soon")
                        and start - level <= _ALERT_LEVELS)
                    or opt["status"] == "ready")
        text = (f"{mon['species']} learns {row['move']} at Lv{row['pre_level']}; "
                f"{opt['target']} can't learn it by level-up afterwards.")
        if row["alternatives"]:
            alt = row["alternatives"][0]
            text += f" Alternative: {alt['move']} via {alt['source']}."
        alerts.append({
            "species": mon["species"], "target": opt["target"], "move": row["move"],
            "level": row["pre_level"], "text": text,
            "severity": ("info" if row["alternatives"]
                         else "high" if imminent and rec["verdict"] == "wait" else "medium"),
        })
    return alerts


def _future_value(evo, bst_gain, in_party, verdict, remaining_teams):
    """Priority for a scarce stone: raw stats, reach over the remaining bosses, urgency."""
    types = registry.species_tuple(evo)[0]
    foes = [m["types"] for team in remaining_teams for m in team]
    reach = (sum(any(get_effectiveness(t, f) > 1 for t in types) for f in foes) / len(foes)
             if foes else 0)
    score = bst_gain + 100 * reach + (30 if in_party else 0) + (10 if verdict == "evolve_now" else 0)
    return round(score), round(reach * 100)


def allocate_stones(mons, state, run_state, badge_count):
    """Share out evolution stones between the mons that want them.

    Greedy by priority; each mon gets one stone. Shop stones are unlimited.
    Field pickups are listed, but the save does not show whether they have been
    taken, so they never count as supply.
    """
    items = _item_counts(state)
    collected = {_norm(i) for i in (run_state or {}).get("collected_items", [])}
    claims = {}
    for mon in mons:
        for opt in mon["options"]:
            if opt["method"] == "stone" and opt["item"] and opt["priority"] is not None:
                claims.setdefault(opt["item"], []).append((mon, opt))

    stones = {}
    for name, wanted in claims.items():
        now, later = _sources(name, badge_count)
        held = sum(1 for m in mons if _norm(m["held_item"]) == _norm(name))
        stones[name] = {
            "stone": name, "owned": items.get(_norm(name), 0) + held,
            "buyable": next((p["source"] for p in now if _is_purchase(p)), None),
            "pickups": [p["source"] for p in now if not _is_purchase(p)],
            "later": [{"source": p["source"], "badge_req": p["badge_req"]} for p in later],
            "maybe_collected": _norm(name) in collected,
            "demand": len(wanted), "claims": [],
        }

    left = {name: s["owned"] for name, s in stones.items()}
    served = {}
    ranked = sorted(((o["priority"], name, m, o) for name, wanted in claims.items()
                     for m, o in wanted), key=lambda c: (-c[0], c[1], c[2]["id"]))
    for priority, name, mon, opt in ranked:
        if mon["id"] in served:
            decision = "other_stone"
        elif left[name] > 0:
            left[name] -= 1
            decision = "use_owned"
        elif stones[name]["buyable"]:
            decision = "buy"
        else:
            decision = "short"
        if decision in ("use_owned", "buy"):
            served[mon["id"]] = name
        stones[name]["claims"].append({
            "id": mon["id"], "species": mon["species"], "nickname": mon["nickname"],
            "in_pc": mon["in_pc"], "target": opt["target"], "priority": priority,
            "label": "HIGH" if priority >= 200 else "MEDIUM" if priority >= 140 else "LOW",
            "verdict": opt["recommendation"]["verdict"], "decision": decision,
            "assigned_stone": served.get(mon["id"]),
        })
    for stone in stones.values():
        first_come = [c for c in stone["claims"] if c["decision"] != "other_stone"]
        stone["contested"] = not stone["buyable"] and len(first_come) > max(stone["owned"], 1)
        if stone["owned"] and stone["contested"]:
            winners = ", ".join(f"{c['species']} ({c['label']})" for c in first_come
                                if c["decision"] == "use_owned")
            losers = ", ".join(f"{c['species']} ({c['label']})" for c in first_come
                               if c["decision"] == "short")
            stone["summary"] = f"You have {stone['owned']}: use on {winners}; without: {losers}"
        elif stone["owned"]:
            stone["summary"] = f"You have {stone['owned']}: enough for everyone who needs it"
        elif stone["buyable"]:
            stone["summary"] = f"Unlimited: {stone['buyable']}"
        elif first_come:
            stone["summary"] = f"None in the bag; the first one should go to {first_come[0]['species']}"
        else:
            stone["summary"] = "Not needed: its candidates are better off with another stone"
    return sorted(stones.values(), key=lambda s: (not s["contested"], s["stone"]))


# ── Entry point ──────────────────────────────────────────────────────────────

def _analyze_option(mon, species, entry, ctx):
    opt = _describe_option(mon, entry, ctx)
    target = opt["target"]
    if not registry.species_tuple(target):
        opt.update(status="unknown", how=f"No data for {target}", stat_change=None,
                   type_change=None, moves=[], alerts=[], priority=None, boss_reach=None,
                   recommendation={"verdict": "unknown", "wait_until": None,
                                   "summary": f"No data for {target}", "reasons": []})
        return opt

    known = [_move_info(m, target, ctx["boss_team"]) for m in _clean_moves(mon)]
    rows = []
    for row in compare_learnsets(species, target, opt["evolve_level"]):
        if _norm(row["move"]) in {_norm(k["move"]) for k in known}:
            continue
        info = _move_info(row["move"], target, ctx["boss_team"])
        row["info"] = info
        # Not worth waiting for if it already has something as good of that type
        row["redundant"] = info["power"] > 1 and any(
            k["type"] == info["type"] and k["value"] >= info["value"] for k in known)
        row["alternatives"] = (_alternatives(info, target, ctx["teachable"], ctx["boss_team"])
                               if row["kind"] in ("lost", "later") else [])
        rows.append(row)

    rec = _recommend(opt, rows, ctx)
    opt["stat_change"] = _stat_change(mon, species, target, min(opt["evolve_level"], 100))
    opt["type_change"] = _type_change(species, target, ctx["boss_team"])
    if opt["type_change"] and rec["verdict"] not in ("locked", "unknown"):
        for w in opt["type_change"]["worse"]:
            if w["to"] > 1:
                rec["reasons"].append(f"Careful: {target} takes {w['to']:g}x from {w['type']}, "
                                      f"which {ctx['boss_name']} uses")
    opt["recommendation"] = rec
    opt["alerts"] = _alerts(mon, opt, rows, rec)
    opt["priority"], opt["boss_reach"] = _future_value(
        target, opt["stat_change"]["bst_gain"], not mon.get("_in_pc"), rec["verdict"],
        ctx["remaining_teams"])
    for row in rows:
        info = row.pop("info")
        row.update({k: info[k] for k in ("type", "power", "value", "key")})
    opt["moves"] = rows
    return opt


_STATUS_ORDER = {"ready": 0, "obtainable": 0, "soon": 1, "conditional": 2, "locked": 3, "unknown": 4}


def analyze_evolutions(state, run_state=None, boss_name=None, boss_data=None,
                       player_starter=None, include_pc=True):
    """Evolution advice for every party (and PC) mon that can still evolve.

    Returns {boss_name, level_cap, badges, mons, stones, alerts, fully_evolved,
    unknown_species}.
    """
    badge_count = state.get("badges", 0)
    remaining = (get_remaining_bosses(boss_name) or [boss_name]) if boss_name else []
    ctx = {
        "boss_name": boss_name,
        "cap": boss_data["level_cap"] if boss_data else 100,
        "boss_team": build_smogon_boss_team(boss_data, player_starter or "") if boss_data else [],
        "badges": badge_count,
        "items": _item_counts(state),
        "teachable": _teachable_moves(state, run_state, badge_count),
        "remaining_teams": [build_smogon_boss_team(BOSSES[b], player_starter or "")
                            for b in remaining if b in BOSSES],
    }
    evolutions = registry.evolutions()
    mons, alerts, done, unknown = [], [], [], []
    owned = [(m, False) for m in state.get("party", [])]
    if include_pc:
        owned += [(m, True) for m in state.get("pc", [])]
    for index, (raw, in_pc) in enumerate(owned):
        if raw.get("is_egg"):
            continue
        species = _species_key(raw.get("species"))
        if not species:
            unknown.append(raw.get("species") or "?")
            continue
        entries = evolutions.get(species)
        if not entries:
            done.append(species)
            continue
        mon = {**raw, "level": raw.get("level") or 1, "_in_pc": in_pc}
        options = [_analyze_option(mon, species, e, ctx)
                   for e in (entries if isinstance(entries, list) else [entries])]
        options.sort(key=lambda o: (_STATUS_ORDER[o["status"]], -(o["priority"] or 0)))
        for opt in options:
            alerts += [{**a, "in_pc": in_pc} for a in opt.pop("alerts")]
        mons.append({
            "id": index, "species": raw["species"], "nickname": raw.get("nickname") or "",
            "level": mon["level"], "in_pc": in_pc, "types": registry.species_tuple(species)[0],
            "held_item": raw.get("item") or raw.get("held_item") or "",
            "best": options[0]["target"], "options": options,
        })
    alerts.sort(key=lambda a: ({"high": 0, "medium": 1, "info": 2}[a["severity"]],
                               a["in_pc"], a["level"]))
    return {
        "boss_name": boss_name, "level_cap": ctx["cap"] if boss_data else None,
        "badges": badge_count, "mons": mons,
        "stones": allocate_stones(mons, state, run_state, badge_count),
        "alerts": alerts, "fully_evolved": done, "unknown_species": unknown,
    }
