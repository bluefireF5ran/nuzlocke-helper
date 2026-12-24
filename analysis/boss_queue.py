"""Pre-boss action queue: what is missing for a boss, and in what order to fix it.

Every party and box mon is evaluated 1v1 against each boss mon, first exactly
as it is now and then with the moves and levels it can still get. The actions
that improve the plan the most are picked greedily, one resource at a time.
"""
from __future__ import annotations

from analysis.matchup_eval import (
    best_duel, boss_key, build_payload, clean_moves, crit_can_ko, fetch_matchups,
    roster_entries,
)
from core.game_logic import HELD_ITEMS, HM_MOVES, LEARNSETS, MOVE_TUTORS, TM_COMPAT, TMS
from core.mechanics import (
    exp_for_level, get_ability_immunity, get_effectiveness, project_evolution,
)
from core.pokemon_data import MOVE_DATA, MOVE_EFFECTS, SPECIES_DATA

MAX_CHANGES = 6
MIN_GAIN = 0.08          # ignore changes that barely move the plan
EDGE_LEVELS = 2          # "about to learn" window
CAP_WARNING = 0.25       # warn when <25% of the level is left before passing the cap
# Power or type depends on friendship or IVs that the calc does not receive
UNPREDICTABLE = {"Return", "Frustration", "Hidden Power"}
SOURCE_ORDER = {"levelup": 0, "bag": 1, "tutor": 2, "obtain": 3}


# ── What each mon can still learn ────────────────────────────────────────────

def level_up_moves(species, level, target):
    """Moves learned while levelling from *level* to *target*: [(level, move, species)]."""
    learned, current = [], species
    for lvl in range(level + 1, target + 1):
        current = project_evolution(current, lvl)
        learned += [(lvl, mv, current) for at, mv in LEARNSETS.get(current, []) if at == lvl]
    return learned


def bag_counts(bag):
    counts = {}
    for pocket in (bag or {}).values():
        for entry in pocket:
            name, qty = (entry[0], entry[1]) if isinstance(entry, (list, tuple)) else (entry, 1)
            counts[name] = counts.get(name, 0) + (qty or 0)
    return counts


def machine_sources(bag, badge_count, used_tms):
    """{move: {source, label, where, uses}} for TMs, HMs and tutors within reach."""
    counts = bag_counts(bag)
    owned = {name.split(" ")[0]: qty for name, qty in counts.items() if qty > 0}
    used = {key.split(" ")[0] for key in (used_tms or {})}
    sources = {}
    for key, info in TMS.items():
        code, move = key.split(" ")[0], info["move"]
        if owned.get(code):
            endless = code.startswith("HM") or info.get("renewable")
            sources[move] = {"source": "bag", "label": code, "where": "in your bag",
                             "uses": 99 if endless else owned[code]}
        elif code.startswith("HM") or info.get("badge_req", 99) > badge_count:
            continue
        elif info.get("renewable") or code not in used:
            sources[move] = {"source": "obtain", "label": code,
                             "where": info.get("location") or "unknown location",
                             "uses": 99 if info.get("renewable") else 1}
    for tutor in MOVE_TUTORS:
        if tutor.get("badge_req", 99) <= badge_count:
            sources.setdefault(tutor["move"], {
                "source": "tutor", "label": "Tutor", "where": tutor.get("location", ""),
                "uses": 1 if tutor.get("one_time") else 99})
    return sources


def _candidates(entry, level_cap, machines):
    """{move: source info} the mon does not know yet but could have by the fight."""
    mon = entry["mon"]
    known, found = set(clean_moves(mon.get("moves"))), {}
    final = project_evolution(mon["species"], level_cap)
    compat = set(TM_COMPAT.get(mon["species"], [])) | set(TM_COMPAT.get(final, []))
    for move, info in machines.items():
        if move in compat and move not in known:
            found[move] = info
    for lvl, move, _species in level_up_moves(mon["species"], mon["level"], level_cap):
        if move not in known:
            found[move] = {"source": "levelup", "label": f"Lv {lvl}", "where": "level up",
                           "uses": 99, "level": lvl}
    return {m: i for m, i in found.items()
            if (MOVE_DATA.get(m) or (0, 0))[1] and m not in UNPREDICTABLE}


# ── Plan state ───────────────────────────────────────────────────────────────

class _Plan:
    """Party, movesets and their value against every boss mon."""

    def __init__(self, entries, boss_team, matchups, movesets, party):
        self.entries = {e["key"]: e for e in entries}
        self.bosses = [boss_key(b) for b in boss_team]
        self.matchups = matchups
        self.movesets = movesets
        self.party = party
        self._memo = {}

    def value(self, key, boss, moves=None):
        moves = tuple(self.movesets[key] if moves is None else moves)
        memo = (key, boss, moves)
        if memo not in self._memo:
            matchup = self.matchups.get(key, {}).get(boss)
            self._memo[memo] = best_duel(matchup, moves) if matchup else (None, None, 0.0)
        return self._memo[memo]

    def total(self, party=None, override=None):
        """Sum over boss mons of the best answer, plus a little for backups."""
        party, override = party or self.party, override or {}
        total = 0.0
        for boss in self.bosses:
            values = sorted((self.value(k, boss, override.get(k))[2] for k in party), reverse=True)
            total += values[0] if values else 0
            total += 0.15 * values[1] if len(values) > 1 else 0
        return total

    def answers(self):
        out = []
        for boss in self.bosses:
            ranked = sorted(((self.value(k, boss), k) for k in self.party),
                            key=lambda x: -x[0][2])
            (move, result, value), key = ranked[0] if ranked else ((None, None, 0), None)
            status = result["status"] if value else "none"
            out.append({"boss": boss, "answer": key if value else None, "move": move,
                        "status": status, "value": value,
                        "backup": ranked[1][1] if len(ranked) > 1 and ranked[1][0][2] else None})
        return out


def _best_change(plan, candidates, uses):
    """Single most valuable (gain, kind, payload), or None."""
    base, best = plan.total(), None

    def offer(gain, order, change):
        nonlocal best
        if gain >= MIN_GAIN and (best is None or (round(gain, 3), -order) > best[0]):
            best = ((round(gain, 3), -order), change)

    for key in plan.party:
        moves = plan.movesets[key]
        for move, info in candidates[key].items():
            spent = info["source"] != "levelup" and uses.get(move, 99) <= 0
            if move in moves or spent:
                continue
            if len(moves) < 4:
                options = [(None, moves + [move])]
            else:
                options = [(old, [move if m == old else m for m in moves])
                           for old in moves if old not in HM_MOVES]
            for old, new in options:
                gain = plan.total(override={key: new}) - base
                offer(gain, SOURCE_ORDER[info["source"]],
                      {"kind": "teach", "key": key, "move": move, "forget": old,
                       "moves": new, "info": info})
    for key in plan.entries:
        if key in plan.party:
            continue
        outs = [None] if len(plan.party) < 6 else plan.party
        for out in outs:
            party = [k for k in plan.party if k != out] + [key]
            offer(plan.total(party=party) - base, 1,
                  {"kind": "swap", "key": key, "out": out, "party": party})
    return best and {**best[1], "gain": best[0][0]}


# ── Checks that need no damage calc ──────────────────────────────────────────

_STATUS_IMMUNE_TYPES = {"poison": {"Poison", "Steel"}, "burn": {"Fire"}}
_STATUS_ABILITIES = {
    "sleep": {"Insomnia", "Vital Spirit"}, "poison": {"Immunity"},
    "paralysis": {"Limber"}, "burn": {"Water Veil"}, "confusion": {"Own Tempo"},
    "infatuation": {"Oblivious"},
}


def _shrugs_off(entry, move, effect):
    mon = entry["mon"]
    types = (SPECIES_DATA.get(mon["species"]) or ([],))[0]
    ability = mon.get("ability", "")
    if ability in _STATUS_ABILITIES.get(effect, ()) or set(types) & _STATUS_IMMUNE_TYPES.get(effect, set()):
        return True
    move_type = (MOVE_DATA.get(move) or ("",))[0]
    # Only Thunder Wave checks the type chart among pure status moves
    if move == "Thunder Wave" and get_effectiveness(move_type, types) == 0:
        return True
    if get_ability_immunity(ability, move_type):
        return True
    held = HELD_ITEMS.get(mon.get("item") or "", {}).get("hold_effect", {})
    return held.get("category") == "status_cure" and held.get("status") in ("any", effect)


def status_answers(entries, boss_team):
    rows = []
    for boss in boss_team:
        for move in boss.get("moves", []):
            info = MOVE_EFFECTS.get(move, {})
            if info.get("category") != "status":
                continue
            safe = [e["key"] for e in entries if _shrugs_off(e, move, info["effect"])]
            rows.append({"boss": boss["species"], "move": move, "effect": info["effect"],
                         "answers": safe})
    return rows


def exp_alerts(entries, level_cap):
    """Mons one or two levels from a new move, or about to pass the cap."""
    alerts = []
    for entry in entries:
        mon = entry["mon"]
        species, level, exp = mon["species"], mon["level"], mon.get("exp") or 0
        if exp < exp_for_level(species, level):
            continue  # parser gave no usable EXP
        if level < level_cap:
            horizon = min(level_cap, level + EDGE_LEVELS)
            known = set(clean_moves(mon.get("moves")))
            for lvl, move, _sp in level_up_moves(species, level, horizon):
                if move not in known:
                    alerts.append({"kind": "learns_soon", "mon": entry["key"], "level": lvl,
                                   "move": move, "exp": max(0, exp_for_level(species, lvl) - exp)})
        elif level == level_cap and level < 100:
            left = exp_for_level(species, level + 1) - exp
            span = exp_for_level(species, level + 1) - exp_for_level(species, level)
            if 0 < left <= span * CAP_WARNING:
                alerts.append({"kind": "near_cap", "mon": entry["key"], "level": level, "exp": left})
    return alerts


def _item_actions(plan, answers, bag):
    """Give idle mons a bag item that boosts the move they are going to use."""
    counts, actions, given = bag_counts(bag), [], set()
    for row in answers:
        key = row["answer"]
        if not key or key in given or plan.entries[key]["mon"].get("item"):
            continue
        move_type = (MOVE_DATA.get(row["move"]) or ("",))[0]
        species = plan.entries[key]["mon"]["species"]
        for name, info in HELD_ITEMS.items():
            effect = info.get("hold_effect") or {}
            fits = effect.get("category") == "type_boost" and effect.get("boost_type") == move_type
            if fits and counts.get(name, 0) > 0:
                counts[name] -= 1
                given.add(key)
                actions.append({"kind": "equip", "mon": key, "item": name,
                                "text": f"Give {name} to {key}",
                                "why": f"{info.get('effect', '')} — boosts {species}'s {row['move']}"})
                break
    return actions


# ── Score ────────────────────────────────────────────────────────────────────

def _score(answers, speed_ok, statuses):
    """0-100 with its parts, so the UI can show where the points are lost."""
    n = max(1, len(answers))
    parts = {
        "matchups": round(70 * sum(a["value"] for a in answers) / n),
        "backups": round(10 * sum(1 for a in answers if a["backup"]) / n),
        "speed": round(10 * speed_ok / n),
        "status": round(10 * (sum(1 for s in statuses if s["answers"]) / len(statuses)
                              if statuses else 1)),
    }
    return {"total": min(100, sum(parts.values())), "parts": parts}


def _speed_count(plan):
    return sum(1 for boss in plan.bosses
               if any(plan.matchups.get(k, {}).get(boss, {}).get("player_faster")
                      and plan.value(k, boss)[2] for k in plan.party))


def _label(boss_id):
    species, _, level = boss_id.rpartition("_Lv")
    return f"{species} Lv{level}"


def _why(before, after):
    """Describe which boss mons a change improves."""
    order = {"none": 0, "loses": 0, "risky": 1, "safe": 2}
    better = [f"{_label(a['boss'])}: {b['status']} → {a['status']}"
              for b, a in zip(before, after) if order[a["status"]] > order[b["status"]]]
    return "; ".join(better) or "More HP left or a second answer"


def build_boss_queue(party, pc, boss_name, boss_data, starter, badge_count,
                     bag=None, used_tms=None):
    """Full pre-boss report. Raises RuntimeError if the damage calc fails."""
    cap = boss_data["level_cap"]
    entries = roster_entries(party, pc)
    over_cap = [e for e in entries if e["mon"]["level"] > cap]
    usable = [e for e in entries if e["mon"]["level"] <= cap and e["mon"]["species"] in SPECIES_DATA]
    party_keys = [e["key"] for e in usable if e["in_party"]]

    # 1. The fight as things stand: current levels, current moves
    now_payload = [p for e in usable if (p := build_payload(e, e["mon"]["level"], evolve=False))]
    boss_team, now_matchups = fetch_matchups(now_payload, boss_data, starter)
    current = {e["key"]: clean_moves(e["mon"].get("moves"))[:4] for e in usable}
    now = _Plan(usable, boss_team, now_matchups, dict(current), party_keys)

    # 2. The same mons at the cap, with every move they could still get
    machines = machine_sources(bag, badge_count, used_tms)
    candidates = {e["key"]: _candidates(e, cap, machines) for e in usable}
    cap_payload = [p for e in usable if (p := build_payload(e, cap, candidates[e["key"]]))]
    _, cap_matchups = fetch_matchups(cap_payload, boss_data, starter)
    plan = _Plan(usable, boss_team, cap_matchups, dict(current), list(party_keys))

    uses = {move: info["uses"] for move, info in machines.items()}
    changes = []
    for _ in range(MAX_CHANGES):
        before = plan.answers()
        change = _best_change(plan, candidates, uses)
        if not change:
            break
        if change["kind"] == "teach":
            plan.movesets[change["key"]] = change["moves"]
            if change["move"] in uses and change["info"]["source"] != "levelup":
                uses[change["move"]] -= 1
        else:
            plan.party = change["party"]
        changes.append((change, _why(before, plan.answers())))

    answers = plan.answers()
    fighters = {a["answer"] for a in answers} | {a["backup"] for a in answers}
    party_entries = [plan.entries[k] for k in plan.party]

    # 3. Order: legality, box swaps, levels, moves, items, lead
    actions = [{"kind": "box", "mon": e["key"], "text": f"Box {e['key']} (Lv {e['mon']['level']})",
                "why": f"Over the level cap of {cap}"} for e in over_cap if e["in_party"]]
    for change, why in changes:
        if change["kind"] == "swap":
            out = f", box {change['out']}" if change["out"] else ""
            actions.append({"kind": "swap", "mon": change["key"], "out": change["out"],
                            "text": f"Take {change['key']} from the PC{out}", "why": why})
    for entry in party_entries:
        mon, key = entry["mon"], entry["key"]
        if mon["level"] >= cap or key not in fighters:
            continue
        target = project_evolution(mon["species"], cap)
        evolves = f", evolving into {target}" if target != mon["species"] else ""
        need = exp_for_level(mon["species"], cap) - (mon.get("exp") or 0)
        actions.append({"kind": "level", "mon": key, "from": mon["level"], "to": cap,
                        "exp": max(0, need), "text": f"Level {key} from {mon['level']} to {cap}",
                        "why": f"{max(0, need):,} EXP{evolves}"})
    for change, why in changes:
        if change["kind"] != "teach" or change["key"] not in plan.party:
            continue
        info = change["info"]
        forget = f" over {change['forget']}" if change["forget"] else ""
        verb = "Let" if info["source"] == "levelup" else "Teach"
        text = (f"Let {change['key']} learn {change['move']} at {info['label']}{forget}"
                if verb == "Let" else
                f"Teach {change['key']} {change['move']} ({info['label']}, {info['where']}){forget}")
        actions.append({"kind": "teach", "mon": change["key"], "move": change["move"],
                        "forget": change["forget"], "source": info["source"], "text": text, "why": why})
    actions += _item_actions(plan, answers, bag)
    if answers and answers[0]["answer"]:
        lead = answers[0]
        actions.append({"kind": "lead", "mon": lead["answer"],
                        "text": f"Lead with {lead['answer']}",
                        "why": f"{lead['move']} into {_label(lead['boss'])} ({lead['status']})"})

    def describe(rows, source):
        out = []
        for row, boss in zip(rows, boss_team):
            matchup = source.matchups.get(row["answer"], {}).get(row["boss"], {})
            out.append({**row, "value": round(row["value"], 3), "species": boss["species"],
                        "level": boss["level"],
                        "crit_risk": bool(matchup) and crit_can_ko(matchup)})
        return out

    now_status = status_answers([now.entries[k] for k in now.party], boss_team)
    end_status = status_answers(party_entries, boss_team)
    now_answers = now.answers()
    return {
        "boss_name": boss_name, "level_cap": cap,
        "score_now": _score(now_answers, _speed_count(now), now_status),
        "score_after": _score(answers, _speed_count(plan), end_status),
        "actions": [{"step": i, **a} for i, a in enumerate(actions, 1)],
        "matchups_now": describe(now_answers, now),
        "matchups_after": describe(answers, plan),
        "unanswered": [_label(a["boss"]) for a in answers if not a["value"]],
        "status_threats": end_status,
        "alerts": exp_alerts([e for e in usable if e["in_party"]], cap),
        "party_after": plan.party,
        "notes": ["Each boss mon is judged 1v1 at full HP. Critical hits, misses and "
                  "damage carried over between fights are not included."],
    }
