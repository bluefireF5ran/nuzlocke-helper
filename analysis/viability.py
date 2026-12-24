"""Run viability: how the living roster fares against every boss that is left.

Each boss is fought on paper at its own level cap with the best six mons
available, using moves they already have, learn by level-up, or can get from
TMs in the bag and TMs that never run out. Future encounters are only counted,
never assumed, so the late game reads as a floor and not as a forecast.
"""
from __future__ import annotations

from analysis.boss_queue import _candidates, machine_sources
from analysis.death_recovery import _open_stage, _split_dead, _used_routes
from analysis.matchup_eval import (
    best_duel, boss_key, build_payload, clean_moves, fetch_matchups, roster_entries,
)
from analysis.moveset_utils import _hit_chance
from core.game_logic import BOSSES, GYM_LEADERS
from core.game_registry import registry
from core.mechanics import get_move_category
from core.pokemon_data import MOVE_DATA, SPECIES_DATA

UPCOMING = 3
TEAM_SIZE = 6
FULL_ROSTER = 9      # six fighters plus three replacements earns full depth
FULL_ENCOUNTERS = 6  # a whole team still to be caught earns full encounters
POINTS = {"safe": 1.0, "risky": 0.55, "worn": 0.3, "none": 0.0}


# ── One boss ─────────────────────────────────────────────────────────────────

def _four_moves(row, pool, foes):
    """{foe: (value, status, move, share of HP lost)} with a greedy four-move set."""
    single = {mv: {f: best_duel(row[f], [mv]) for f in foes if f in row} for mv in pool}
    chosen, best = [], {f: (0.0, "none", None, 1.0) for f in foes}
    while len(chosen) < 4:
        def gain(mv):
            return sum(max(0.0, r[2] - best[f][0]) for f, r in single[mv].items())
        move = max((m for m in pool if m not in chosen), key=gain, default=None)
        if move is None or gain(move) <= 0:
            break
        chosen.append(move)
        for foe, (name, result, value) in single[move].items():
            if value > best[foe][0]:
                # A risky win is only good for one foe
                lost = (1 - result["hp_left"] / max(1, row[foe]["player_hp"])
                        if result["status"] == "safe" else 1.0)
                best[foe] = (value, result["status"], name, lost)
    return best


def _pick_team(table, foes):
    """Up to six mons that together answer the most, greedily."""
    team = []
    while len(team) < TEAM_SIZE:
        covered = {f: max((table[k][f][0] for k in team), default=0.0) for f in foes}

        def gain(key):
            values = [table[key][f][0] for f in foes]
            new = sum(max(0.0, v - covered[f]) for f, v in zip(foes, values))
            return new, sum(values)
        key = max((k for k in table if k not in team), key=gain, default=None)
        if key is None or gain(key)[1] <= 0:
            break
        team.append(key)
    return team


def _assign(table, team, foes):
    """[(key, status, move)] per foe: who fights whom, carrying damage over.

    Foes with fewer safe answers choose first. "worn" means someone beats that
    foe from full HP, but everyone who does is already spent on the others.
    """
    left = dict.fromkeys(team, 1.0)
    out = [(None, "none", None)] * len(foes)

    def options(foe):
        return sum(table[k][foe][1] == "safe" for k in team)
    for at, foe in sorted(enumerate(foes), key=lambda x: options(x[1])):
        able = [k for k in team if table[k][foe][0]]
        fresh = [k for k in able if table[k][foe][3] < left[k]
                 or (table[k][foe][1] == "risky" and left[k] == 1.0)]
        # Safe wins first, then the mon that keeps most HP
        key = max(fresh, key=lambda k: (table[k][foe][1] == "safe",
                                        left[k] - table[k][foe][3]), default=None)
        if key:
            left[key] -= table[key][foe][3]
            out[at] = (key, table[key][foe][1], table[key][foe][2])
        elif able:
            key = max(able, key=lambda k: table[k][foe][0])
            out[at] = (key, "worn", table[key][foe][2])
    return out


def _rate(table, foes):
    """Score, label and answers for one boss with the mons in *table*."""
    team = _pick_team(table, foes)
    plan = _assign(table, team, foes)
    answers = []
    for foe, (key, status, move) in zip(foes, plan):
        species, _, level = foe.rpartition("_Lv")
        answers.append({"foe": species, "level": int(level), "status": status,
                        "answer": key, "move": move})
    n = max(1, len(foes))
    share = {s: sum(a["status"] == s for a in answers) / n for s in POINTS}
    if share["none"] > 1 / 3 or share["none"] + share["worn"] > 1 / 2:
        label = "deadly"
    elif share["none"] or share["worn"] or share["risky"] > 1 / 2:
        label = "hard"
    else:
        label = "medium" if share["risky"] else "easy"

    def named(status):
        return [f"{a['foe']} Lv{a['level']}" for a in answers if a["status"] == status]
    return {"score": round(100 * sum(POINTS[a["status"]] for a in answers) / n),
            "difficulty": label, "team": team, "answers": answers,
            "unanswered": named("none"), "worn": named("worn")}


def _strongest(moves):
    """Drop moves clearly beaten by two others of the same type and category."""
    groups = {}
    for move in moves:
        mtype, power, accuracy = MOVE_DATA.get(move) or (None, 0, 0)
        if not power:
            continue  # status moves never win a 1v1
        # Power 1 marks fixed or variable damage: not comparable, always kept
        key = (mtype, get_move_category(mtype, move)) if power > 1 else move
        groups.setdefault(key, []).append((power * _hit_chance(accuracy), move))
    return [m for group in groups.values() for _p, m in sorted(group, reverse=True)[:2]]


def _boss_table(entries, boss_name, starter, bag, badges, used_tms):
    """({mon key: {foe: answer}}, foes) with every usable mon at the boss's cap."""
    data = BOSSES[boss_name]
    cap = data["level_cap"]
    usable = [e for e in entries
              if e["mon"]["level"] <= cap and e["mon"]["species"] in SPECIES_DATA]
    machines = {m: i for m, i in machine_sources(bag, badges, used_tms).items()
                if i["source"] == "bag" or i["uses"] == 99}
    pools, payloads = {}, []
    for entry in usable:
        extra = _candidates(entry, cap, machines)
        payload = build_payload(entry, cap)
        if payload:
            pool = _strongest(dict.fromkeys(clean_moves(entry["mon"].get("moves")) + list(extra)))
            payload["moves"] = pools[entry["key"]] = pool
            payloads.append(payload)
    boss_team, matchups = fetch_matchups(payloads, data, starter)
    foes = [boss_key(b) for b in boss_team]  # repeated species stay repeated
    return {k: _four_moves(matchups.get(k, {}), pool, foes) for k, pool in pools.items()}, foes


# ── Whole run ────────────────────────────────────────────────────────────────

def remaining_bosses(next_boss, defeated=()):
    names = list(BOSSES)
    if next_boss not in names:
        return []
    return [n for n in names[names.index(next_boss):] if n not in set(defeated)]


def _badges_before(boss_name, current):
    names = list(BOSSES)
    at = names.index(boss_name)
    return max(current, sum(1 for g in GYM_LEADERS if g in names and names.index(g) < at))


def _encounters_left(state, run_state):
    """Areas of the whole game whose first encounter is not spent."""
    routes, _items = _open_stage(len(BOSSES) - 1)
    used = _used_routes(state, run_state)
    known = {**registry.encounters(), **(registry.water_encounters() or {})}
    return [r for r in routes if r in known and r not in used
            and (known[r].get("pokemon") if isinstance(known[r], dict) else known[r])]


def _health(rated, roster_size, encounters):
    scores = [r["score"] for r in rated]
    parts = {
        "average fight": round(50 * sum(scores) / len(scores) / 100),
        "hardest fight": round(20 * min(scores) / 100),
        "roster depth": round(15 * min(1, roster_size / FULL_ROSTER)),
        "encounters left": round(15 * min(1, encounters / FULL_ENCOUNTERS)),
    }
    return {"total": sum(parts.values()), "parts": parts}


def _worst_case(names, tables, rated):
    """Lose the most important mon at the hardest upcoming boss, then go on."""
    near = range(min(UPCOMING, len(names)))
    at = min(near, key=lambda i: (rated[i]["score"], i))
    team = rated[at]["team"]
    if not team:
        return None

    def without(index, key):
        table, foes = tables[index]
        return _rate({k: v for k, v in table.items() if k != key}, foes)
    # Ties are common on easy fights: break them by what the rest of the run loses
    def cost(key):
        return (without(at, key)["score"], sum(without(i, key)["score"]
                                               for i in range(at + 1, len(names))))
    lost = min(team, key=cost)
    after = []
    for i in range(at + 1, len(names)):
        new, old = without(i, lost), rated[i]
        after.append({"boss": names[i], "before": old["difficulty"], "after": new["difficulty"],
                      "score_before": old["score"], "score_after": new["score"],
                      "new_unanswered": [u for u in new["unanswered"]
                                         if u not in old["unanswered"]]})
    return {"boss": names[at], "lost": lost,
            "harder": [a for a in after if a["score_after"] < a["score_before"]],
            "final": after[-1] if after else None,
            "holds": all(a["after"] != "deadly" or a["before"] == "deadly" for a in after)}


def _verdict(health, rated):
    near = rated[:UPCOMING]
    if any(r["difficulty"] == "deadly" for r in near):
        return "danger", "One of the next fights has no plan yet. Prepare it before moving on."
    if health["total"] >= 70:
        return "healthy", "The current roster can carry this run."
    if any(r["difficulty"] == "hard" for r in near):
        return "caution", "Winnable, but one of the next fights needs preparation."
    return "caution", "The next fights are fine; the late game still needs new team members."


def build_viability(state, run_state, next_boss, starter):
    """Full report, or None when no boss is left. Raises RuntimeError on calc failure."""
    names = remaining_bosses(next_boss, run_state.get("defeated_trainers", ()))
    if not names:
        return None
    _mons, dead, _graves = _split_dead(state, run_state)
    party = [m for m in state.get("party", []) if id(m) not in dead]
    box = [m for m in state.get("pc") or [] if id(m) not in dead]
    entries = roster_entries(party, box)
    badges = state.get("badges", 0)

    tables = [_boss_table(entries, n, starter, state.get("bag"), _badges_before(n, badges),
                          run_state.get("used_tms")) for n in names]
    # Rival teams depend on the starter; without it their team is unknown
    unknown = [n for n, (_t, foes) in zip(names, tables) if not foes]
    names, tables = ([x for x, (_t, foes) in zip(items, tables) if foes]
                     for items in (names, tables))
    if not names:
        return None
    rated = [_rate(table, foes) for table, foes in tables]
    encounters = _encounters_left(state, run_state)
    health = _health(rated, len(tables[0][0]), len(encounters))
    status, summary = _verdict(health, rated)
    deaths = len(run_state.get("graveyard", []))
    bosses = [{"boss": n, "level_cap": BOSSES[n]["level_cap"], **r} for n, r in zip(names, rated)]
    skipped = [f"Team unknown, not rated: {', '.join(unknown)}."] if unknown else []
    return {
        "health": health, "status": status, "summary": summary,
        "bosses": bosses,
        "spikes": [b["boss"] for b in bosses[:UPCOMING] if b["difficulty"] in ("hard", "deadly")],
        "worst_case": _worst_case(names, tables, rated),
        "stats": {"deaths": deaths, "badges": badges, "alive": len(entries),
                  "usable_now": len(tables[0][0]), "encounters_left": len(encounters),
                  "bosses_left": len(names)},
        "notes": ["Fights are judged 1v1 at the level cap. Damage carries over within a fight, "
                  "without healing items; critical hits and misses are not included.",
                  "Future encounters are not assumed, so late bosses look harder than they will be.",
                  "There is no data on average deaths per game, so deaths do not change the score."]
        + skipped,
    }
