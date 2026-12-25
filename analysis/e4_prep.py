"""E4 Prep — Optimal team builder for the Elite Four gauntlet.

Selects the best 6 Pokemon from party + PC, optimizes their movesets and
held items for the full E4 gauntlet (Lorelei -> Champion), and generates
per-boss battle plans.  All six are projected to Champion's level cap.
"""

from __future__ import annotations

import logging
from itertools import islice
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from analysis.types import E4PrepResult

from core.game_logic import (
    BOSSES, TMS, TM_COMPAT,
    MOVE_TUTORS, LEARNSETS, HM_MOVES,
)
from core.pokemon_data import SPECIES_DATA, MOVE_DATA
from core.run_state import get_used_tm_moves
from core.game_registry import registry
from core.mechanics import get_effectiveness, project_mon_to_cap
from core.boss_team import mon_key
from core.gen_mechanics import GEN
from bridge.smogon_bridge_client import (
    call_smogon_bridge, build_smogon_boss_team,
)
from analysis.battle.planner import find_best_plan
from analysis.battle.monte_carlo import simulate_battles
from analysis.moveset_utils import (
    STATUS_WHITELIST as _STATUS_WHITELIST,
    STATUS_SCORES as _STATUS_SCORES,
    TWO_TURN_MOVES as _TWO_TURN_MOVES,
    UNUSABLE_MOVES as _UNUSABLE_MOVES,
    RECOIL_MOVES as _RECOIL_MOVES,
    ALL_TYPES as _ALL_TYPES,
    _hit_chance,
    stat_match_factor as _stat_match_factor,
    evo_chain as _evo_chain,
    boss_weakness_map as _boss_weakness_map,
    candidate_moves as _candidate_moves,
    optimize_moveset as _optimize_moveset,
    moveset_score as _moveset_score,
    generate_moveset_candidates as _generate_moveset_candidates,
)

_log = logging.getLogger(__name__)

# — helpers ———————————————————————————————————————————————————————————————————


def _load_gauntlet_cache():
    """Load the E4 Gauntlet tier lookup from the precomputed boss matchup cache.

    Returns a dict mapping species name → cache entry (tier, score, moveset, etc.).
    Returns empty dict if the cache is unavailable.
    """
    try:
        from core.game_logic import BOSS_MATCHUP_CACHE
        gauntlet = BOSS_MATCHUP_CACHE.get("bosses", {}).get("E4 Gauntlet", {})
        if not gauntlet:
            return {}
        return {
            e["species"]: e
            for e in gauntlet.get("rankings", [])
        }
    except Exception:
        return {}


def _clean_moves(raw):
    """Extract clean move names from a save-parser move list."""
    out = []
    for m in (raw or []):
        if isinstance(m, str):
            name = m.split("(")[0].strip()
            if name and name not in ("(none)", "---"):
                out.append(name)
    return out


# — TM / tutor conflict resolution ———————————————————————————————————————————


def _classify_source(mv, species, current_set, level_cap, renewable, single, tutors):
    """'free' if the mon learns *mv* without consuming a shared resource."""
    if mv in current_set:
        return "free"
    for sp in _evo_chain(species, level_cap):
        for lvl, m in LEARNSETS.get(sp, []):
            if m == mv and lvl <= level_cap:
                return "free"
    if mv in renewable:
        return "free"
    if mv in HM_MOVES:
        return "free"
    compat = set(TM_COMPAT.get(species, []))
    if mv in compat and (mv in single or mv in tutors):
        return "shared"
    return "free"


def _resolve_conflicts(pool, boss_list, renewable, single, tutors, level_cap):
    """Iteratively resolve single-use TM / tutor conflicts.

    Process ONE conflict per pass and track accumulated exclusions per mon
    so that a loser can't re-acquire a move it lost in a previous pass
    (prevents infinite oscillation, e.g. Snorlax trading Rock Slide ↔ EQ).
    """
    shared_moves = set(single.keys()) | {
        t["move"] for t in MOVE_TUTORS if t.get("one_time")
    }
    shared_moves -= set(renewable.keys())

    # Accumulated per-mon exclusions: moves a mon has lost and can't reclaim
    excluded_per: dict[int, set] = {}

    for _ in range(30):
        users: dict[str, list[int]] = {}
        for i, e in enumerate(pool):
            cur_set = set(_clean_moves(e["mon"].get("moves", [])))
            sp = e["projected"]["species"]
            for mv in e["optimized_moves"]:
                if mv in shared_moves:
                    if _classify_source(mv, sp, cur_set, level_cap,
                                        renewable, single, tutors) == "shared":
                        users.setdefault(mv, []).append(i)
        conflicts = {mv: idxs for mv, idxs in users.items() if len(idxs) > 1}
        if not conflicts:
            break

        # Resolve ONE conflict per pass to avoid cross-conflict interference
        mv, idxs = next(iter(conflicts.items()))
        losses = []
        for idx in idxs:
            e = pool[idx]
            sp = e["projected"]["species"]
            cur = _moveset_score(e["optimized_moves"], sp, boss_list)
            excl = excluded_per.get(idx, set()) | {mv}
            alt = _optimize_moveset(
                sp, _clean_moves(e["mon"].get("moves", [])),
                level_cap, boss_list, renewable, single, tutors,
                excluded=excl,
            )
            losses.append((idx, cur - _moveset_score(alt, sp, boss_list), alt))
        losses.sort(key=lambda x: -x[1])
        # keeper = losses[0]; losers recompute without this move
        for idx, _, alt_moves in losses[1:]:
            excluded_per.setdefault(idx, set()).add(mv)
            pool[idx]["optimized_moves"] = alt_moves


# — smogon entry builder —————————————————————————————————————————————————————


def _smogon_entry(entry, item_override=None):
    """Build a Smogon-bridge dict from a pool entry."""
    proj = entry["projected"]
    mon = entry["mon"]
    return {
        "species": proj["species"],
        "original": mon["species"],
        "level": proj["level"],
        "nature": mon.get("nature", "Hardy") if GEN.has_natures else "Hardy",
        "ability": mon.get("ability", "") if GEN.has_abilities else "",
        "item": (item_override
                 or entry.get("assigned_item", "")
                 or mon.get("item", "")),
        "ivs": mon.get("ivs", {}),
        "evs": mon.get("evs", {}),
        "moves": entry["optimized_moves"],
        "types": proj["types"],
        "evolved": proj.get("evolved", False),
    }


# — team selection ————————————————————————————————————————————————————————————


def _select_team(pool, matchups_by_boss, e4_bosses):
    """Pick the best 6 from *pool* by total effectiveness score.

    Each mon is scored on how many E4 boss pokemon it can handle safely/risky,
    with extra weight for aces.  A small gauntlet cache bonus is blended in
    as a tiebreaker — it rewards species that are strong across all 5 bosses
    in the precomputed worst-case analysis.
    """
    # Find max gauntlet score for normalization
    max_gs = max((e.get("gauntlet_score", 0) for e in pool), default=1) or 1

    scores: list[tuple[int, float]] = []
    for i, e in enumerate(pool):
        sp = e["projected"]["species"]
        total = 0.0
        for boss_name, _ in e4_bosses:
            bm = matchups_by_boss[boss_name]
            boss_team = bm["boss_team"]
            mx = bm["matchups"]
            ace_lv = max(b["level"] for b in boss_team)
            aces = {b["species"] for b in boss_team if b["level"] == ace_lv}
            for b in boss_team:
                key = mon_key(b)
                m = mx.get(sp, {}).get(key)
                if not m:
                    continue
                if m.get("can_solo_safely"):
                    total += 3.0
                    if b["species"] in aces:
                        total += 5.0
                elif m.get("can_solo_risky"):
                    total += 1.0
                    if b["species"] in aces:
                        total += 3.0

        # Blend in gauntlet cache score as a tiebreaker (up to ~5% of max bridge score)
        gs = e.get("gauntlet_score", 0)
        if gs > 0 and total > 0:
            total += (gs / max_gs) * total * 0.05

        scores.append((i, total))

    scores.sort(key=lambda x: -x[1])
    seen: set[str] = set()
    chosen: list[int] = []
    for i, _ in scores:
        sp = pool[i]["projected"]["species"]
        if sp in seen:
            continue
        chosen.append(i)
        seen.add(sp)
        if len(chosen) >= 6:
            break
    return chosen


# — item assignment ———————————————————————————————————————————————————————————


def _assign_items(team, matchups_by_boss, e4_bosses, items_data):
    """Heuristic held-item assignment.  Mutates *team* entries in place."""
    type_boosters: dict[str, str] = {}   # attack_type -> item_name
    utility: list[tuple[int, str, str]] = []  # (priority, kind, item_name)
    for name, info in items_data.items():
        if info.get("badge_req", 0) > 8:
            continue
        eff = info.get("effect", "")
        matched = False
        for t in _ALL_TYPES:
            if f"1.1x {t}" in eff:
                type_boosters[t] = name
                matched = True
                break
        if matched:
            continue
        if "1/16 HP" in eff:
            utility.append((0, "leftovers", name))
        elif "1/8" in eff and "damage" in eff.lower():
            utility.append((1, "shell_bell", name))
        elif "critical" in eff.lower():
            utility.append((2, "scope_lens", name))
    utility.sort()

    used: set[str] = set()

    # pass 0 — Leftovers to highest-HP mon (always worthwhile for a gauntlet)
    for _, kind, item in utility:
        if kind == "leftovers":
            pick = max(team,
                       key=lambda e: e["projected"].get("stats", {}).get("HP", 0))
            pick["assigned_item"] = item
            used.add(item)
            break

    # pass 1 — type boosters to strongest STAB attackers (STAB first)
    for entry in team:
        sp_data = SPECIES_DATA.get(entry["projected"]["species"])
        if not sp_data:
            continue
        stab = set(sp_data[0])
        tp: dict[str, float] = {}
        for mv in entry["optimized_moves"]:
            md = MOVE_DATA.get(mv)
            if md and md[1] > 0:
                tp[md[0]] = tp.get(md[0], 0) + md[1] * (1.5 if md[0] in stab else 1.0)
        # Prefer STAB types, then fall back to any type
        for t in sorted(tp, key=tp.get, reverse=True):
            if t in stab and t in type_boosters and type_boosters[t] not in used:
                entry["assigned_item"] = type_boosters[t]
                used.add(type_boosters[t])
                break
        if "assigned_item" in entry:
            continue
        for t in sorted(tp, key=tp.get, reverse=True):
            if t in type_boosters and type_boosters[t] not in used:
                entry["assigned_item"] = type_boosters[t]
                used.add(type_boosters[t])
                break

    # pass 2 — utility items for unassigned members
    unassigned = [e for e in team if "assigned_item" not in e]
    for _, kind, item in utility:
        if not unassigned or item in used:
            continue
        if kind == "leftovers":
            pick = max(unassigned,
                       key=lambda e: e["projected"].get("stats", {}).get("HP", 0))
        elif kind == "shell_bell":
            pick = max(unassigned,
                       key=lambda e: max(
                           e["projected"].get("stats", {}).get("SpA", 0),
                           e["projected"].get("stats", {}).get("Atk", 0)))
        else:
            pick = unassigned[0]
        pick["assigned_item"] = item
        used.add(item)
        unassigned.remove(pick)


# — move-source lookup ————————————————————————————————————————————————————————


def _find_move_source(species, mv, renewable, single):
    """Return a human-readable source string (e.g. 'TM26')."""
    if mv in renewable:
        return renewable[mv]
    if mv in single:
        return single[mv]
    if mv in HM_MOVES:
        return "HM"
    for tutor in MOVE_TUTORS:
        if tutor["move"] == mv:
            return "Tutor"
    return "Move Reminder"


# — Monte Carlo stress-test ———————————————————————————————————————————————————


def _get_hp_from_matchups(matchups, species, boss_team, is_player=True,
                          boss_key=None):
    """Extract HP from bridge matchup data."""
    if is_player:
        pm = matchups.get(species, {})
        for _bk, mu in pm.items():
            hp = mu.get("player_hp")
            if hp:
                return hp
    else:
        for _ps, pm in matchups.items():
            mu = pm.get(boss_key)
            if mu:
                hp = mu.get("boss_hp")
                if hp:
                    return hp
    return 100  # fallback


def _e4_fight(smogon_party, boss_team, matchups, boss_data, plans, n_trials):
    """Arguments of the simulation of a single boss fight."""
    ai_flags = boss_data.get("ai_layers") or boss_data.get("ai_flags", 7)
    trainer_items = boss_data.get("trainer_items", [])

    player_mons = []
    for pm in smogon_party:
        hp = _get_hp_from_matchups(matchups, pm["species"], boss_team,
                                   is_player=True)
        player_mons.append({
            "species": pm["species"],
            "types": pm.get("types", []),
            "hp": hp,
            "level": pm["level"],
            "ability": pm.get("ability", ""),
            "item": pm.get("item", ""),
        })

    boss_mons = []
    for bm in boss_team:
        bk = mon_key(bm)
        hp = _get_hp_from_matchups(matchups, bm["species"], boss_team,
                                   is_player=False, boss_key=bk)
        boss_mons.append({
            "species": bm["species"],
            "types": bm.get("types", []),
            "hp": hp,
            "level": bm["level"],
            "ability": bm.get("ability", ""),
            "item": bm.get("item", ""),
            "moves": bm.get("moves", []),
        })

    plan_order = None
    if plans:
        best = plans[0]
        order = []
        for step in best.get("steps", []):
            sp = step.get("player")
            if sp and sp not in order:
                order.append(sp)
        if order:
            plan_order = order

    return dict(player_mons=player_mons, boss_mons=boss_mons, matchups=matchups, ai_flags=ai_flags,
                trainer_items=trainer_items, plan_order=plan_order, n_trials=n_trials)


def _simulate(fights):
    """Results of several fights, with None for each one that fails."""
    try:
        return [r.to_dict() for r in simulate_battles(fights)]
    except Exception:
        if len(fights) == 1:
            _log.exception("The simulation of the fight failed")
            return [None]
        return [result for fight in fights for result in _simulate([fight])]


# — MC moveset optimisation ——————————————————————————————————————————————————


SCREENING_TRIALS = 40
SCORING_TRIALS = 200
MIN_FINALISTS = 4
FULL_TRIALS_BOSSES = 5  # an Elite Four; longer lists share the same total of trials


def _trials(per_boss, n_bosses, floor):
    """Trials per boss, so that a long list of bosses costs the same as a short one."""
    return max(floor, min(per_boss, per_boss * FULL_TRIALS_BOSSES // max(1, n_bosses)))


def _mc_optimize_movesets(team, e4_bosses, starter, boss_list,
                          renewable, single, tutors, level_cap, cb):
    """Coordinate descent: for each team member, MC-test moveset candidates.

    Every candidate gets a short screening run; only the best ones are compared
    again with SCORING_TRIALS per boss.
    """
    def set_up(entry, moves, fights):
        """Damage of every fight of the team with *moves*, remembered in *fights*."""
        entry["optimized_moves"] = moves
        key = tuple(moves)
        if key not in fights:
            fights[key] = []
            for _bname, bdata in e4_bosses:
                smogon = [_smogon_entry(e) for e in team]
                boss_team = build_smogon_boss_team(bdata, starter)
                res = call_smogon_bridge({
                    "mode": "batch", "party": smogon, "boss_team": boss_team,
                })
                fights[key].append((smogon, boss_team, res.get("matchups", {}), bdata))
        return fights[key]

    def rank(entry, options, fights, trials):
        """*options* by 5 * wins - deaths over the bosses: wins first, deaths as tiebreaker."""
        played = iter(_simulate([_e4_fight(*fight, [], trials)
                                 for moves in options for fight in set_up(entry, moves, fights)]))
        scores = [sum(mc["win_rate"] * 5.0 - mc["expected_deaths"] for mc in islice(played, len(e4_bosses)) if mc)
                  for _ in options]
        return [options[i] for i in sorted(range(len(options)), key=lambda i: -scores[i])]

    shared_moves = set(single.keys()) | {
        t["move"] for t in MOVE_TUTORS if t.get("one_time")
    }
    shared_moves -= set(renewable.keys())

    for ti, entry in enumerate(team):
        sp = entry["projected"]["species"]
        cur = _clean_moves(entry["mon"].get("moves", []))

        # Exclude shared moves committed to other team members
        other_shared: set[str] = set()
        for j, other in enumerate(team):
            if j == ti:
                continue
            cur_set = set(_clean_moves(other["mon"].get("moves", [])))
            for mv in other["optimized_moves"]:
                if mv in shared_moves:
                    if _classify_source(mv, other["projected"]["species"],
                                        cur_set, level_cap,
                                        renewable, single, tutors) == "shared":
                        other_shared.add(mv)

        candidates = _generate_moveset_candidates(
            sp, cur, level_cap, boss_list,
            renewable, single, tutors,
            excluded=other_shared,
        )

        if len(candidates) <= 1:
            continue

        cb(f"MC testing {len(candidates)} movesets for {sp}...")

        fights = {}
        finalists = max(MIN_FINALISTS, len(candidates) // 3)
        if len(candidates) > finalists:
            candidates = rank(entry, candidates, fights,
                              _trials(SCREENING_TRIALS, len(e4_bosses), 10))[:finalists]
        entry["optimized_moves"] = list(rank(entry, candidates, fights,
                                             _trials(SCORING_TRIALS, len(e4_bosses), 40))[0])


def _upgrade_inferior_moves(team, renewable, single, tutors, level_cap):
    """Replace strictly inferior same-type moves with available upgrades.

    E.g. Psybeam (Psychic 65bp 100acc) → Psychic (Psychic 90bp 100acc)
    when the mon can learn it and the resource is available.
    A move B is strictly better than A if: same type, power >= A, acc >= A,
    and at least one of power/acc is strictly greater.
    """
    shared_moves = set(single.keys()) | {
        t["move"] for t in MOVE_TUTORS if t.get("one_time")
    }
    shared_moves -= set(renewable.keys())

    # Track which shared resources each team member consumes
    shared_used: dict[str, str] = {}  # move -> species that "owns" it
    for entry in team:
        sp = entry["projected"]["species"]
        cur_set = set(_clean_moves(entry["mon"].get("moves", [])))
        for mv in entry["optimized_moves"]:
            if mv in shared_moves:
                if _classify_source(mv, sp, cur_set, level_cap,
                                    renewable, single, tutors) == "shared":
                    shared_used[mv] = sp

    for entry in team:
        sp = entry["projected"]["species"]
        cur_set = set(_clean_moves(entry["mon"].get("moves", [])))
        pool = _candidate_moves(sp, list(cur_set), level_cap,
                                renewable, single, tutors)
        moves = list(entry["optimized_moves"])
        changed = False

        # --- Pass A: strictly-better same-type upgrade ---
        for i, mv in enumerate(moves):
            md = MOVE_DATA.get(mv)
            if not md or md[1] == 0:
                continue
            mtype, mpwr, macc = md
            eff_macc = _hit_chance(macc) * 100

            best_replacement = None
            best_pwr = mpwr
            best_acc = eff_macc

            for cand in pool:
                if cand == mv or cand in moves:
                    continue
                cd = MOVE_DATA.get(cand)
                if not cd:
                    continue
                ctype, cpwr, cacc = cd
                if ctype != mtype or cpwr == 0:
                    continue
                if cand in _UNUSABLE_MOVES:
                    continue
                eff_cacc = _hit_chance(cacc) * 100
                if cpwr >= mpwr and eff_cacc >= eff_macc and (cpwr > mpwr or eff_cacc > eff_macc):
                    if cand in shared_moves and cand in shared_used:
                        if shared_used[cand] != sp:
                            continue
                    if cpwr > best_pwr or (cpwr == best_pwr and eff_cacc > best_acc):
                        best_replacement = cand
                        best_pwr = cpwr
                        best_acc = eff_cacc

            if best_replacement:
                if mv in shared_used and shared_used[mv] == sp:
                    del shared_used[mv]
                if best_replacement in shared_moves:
                    shared_used[best_replacement] = sp
                moves[i] = best_replacement
                changed = True

        # --- Pass B: replace redundant same-type moves ---
        # If a move is outclassed by ANOTHER move already in the set
        # (same type, >= power, >= acc), replace it with the best available
        # uncovered-type move or status move.
        stab = set(SPECIES_DATA.get(sp, ([], {}))[0])
        for i, mv in enumerate(moves):
            md = MOVE_DATA.get(mv)
            if not md or md[1] == 0:
                continue
            mtype, mpwr, macc = md
            eff_macc = _hit_chance(macc) * 100
            # Is another move in the set strictly better and same type?
            dominated = False
            for j, other in enumerate(moves):
                if i == j:
                    continue
                od = MOVE_DATA.get(other)
                if not od or od[1] == 0:
                    continue
                if od[0] != mtype:
                    continue
                op, oa = od[1], min(od[2], 100)
                if op >= mpwr and oa >= eff_macc and (op > mpwr or oa > eff_macc):
                    dominated = True
                    break
            if not dominated:
                continue
            # Find best replacement: prefer uncovered types, then status
            covered = set()
            for k, m in enumerate(moves):
                if k == i:
                    continue
                d = MOVE_DATA.get(m)
                if d and d[1] > 0:
                    covered.add(d[0])
            best_rep, best_sc = None, 0.0
            for cand in pool:
                if cand in moves:
                    continue
                cd = MOVE_DATA.get(cand)
                if not cd:
                    continue
                ct, cp, ca = cd
                if cand in _UNUSABLE_MOVES:
                    continue
                if cand in shared_moves and cand in shared_used:
                    if shared_used[cand] != sp:
                        continue
                if cp == 0:  # status
                    if cand in _STATUS_WHITELIST:
                        sc = float(_STATUS_SCORES.get(cand, 50))
                        if sc > best_sc:
                            best_rep, best_sc = cand, sc
                    continue
                if ct in covered:
                    continue  # prefer uncovered types
                sc = cp * (1.5 if ct in stab else 1.0) * _stat_match_factor(sp, ct, cand)
                sc *= (min(ca, 100) / 100.0) ** 1.5
                if sc > best_sc:
                    best_rep, best_sc = cand, sc
            if best_rep:
                if mv in shared_used and shared_used[mv] == sp:
                    del shared_used[mv]
                if best_rep in shared_moves:
                    shared_used[best_rep] = sp
                moves[i] = best_rep
                changed = True

        if changed:
            entry["optimized_moves"] = moves


# — main entry point —————————————————————————————————————————————————————————


def compute_boss_prep(party, pc, starter, run_state, boss_names,
                      progress_cb=None) -> E4PrepResult:
    """Build optimal team for a sequence of bosses.

    Parameters
    ----------
    party : list       — party Pokemon dicts from save parser
    pc    : list       — PC Pokemon dicts
    starter : str      — player's starter species
    run_state : dict   — persistent run tracking (used_tms, etc.)
    boss_names : list  — ordered list of boss name strings
    progress_cb        — optional ``callable(str)`` for status updates

    Returns
    -------
    dict with keys: team, fights, checklist, monte_carlo_summary, summary
    """
    cb = progress_cb or (lambda _: None)

    # — resolve bosses & level cap —
    target_bosses = [(n, BOSSES[n]) for n in boss_names if n in BOSSES]
    if not target_bosses:
        return {"error": "Boss data not found"}
    level_cap = max(bd["level_cap"] for _, bd in target_bosses)
    boss_list = [bd for _, bd in target_bosses]

    # — pool assembly —
    cb("Projecting team...")
    party_ids = {id(m) for m in party}
    pool: list[dict] = []
    for mon in list(party) + list(pc or []):
        if mon.get("is_egg"):
            continue
        proj = project_mon_to_cap(mon, level_cap)
        if not proj:
            continue
        pool.append({
            "mon": mon,
            "projected": proj,
            "from_pc": id(mon) not in party_ids,
        })
    if not pool:
        return {"error": "No valid Pokemon"}

    # — annotate pool with precomputed gauntlet tiers (if available) —
    _gauntlet_cache = _load_gauntlet_cache()
    for e in pool:
        sp = e["projected"]["species"]
        gc = _gauntlet_cache.get(sp)
        if gc:
            e["gauntlet_tier"] = gc["tier"]
            e["gauntlet_score"] = gc["score"]
            e["gauntlet_moveset"] = gc.get("best_moveset", [])
            e["gauntlet_per_boss"] = gc.get("per_boss", {})
            e["gauntlet_coverage"] = gc.get("coverage", 0)
        else:
            e["gauntlet_tier"] = None
            e["gauntlet_score"] = 0.0

    # Pre-sort pool so higher-tier species are evaluated first by the bridge.
    _TIER_ORDER = {"S": 0, "A": 1, "B": 2, "C": 3, "F": 4, None: 5}
    pool.sort(key=lambda e: (_TIER_ORDER.get(e["gauntlet_tier"], 5),
                             -e["gauntlet_score"]))

    # — TM / tutor pools —
    used_tm_moves = get_used_tm_moves(run_state)

    # Auto-detect consumed single-use TMs from party/PC current moves.
    known_moves: set[str] = set()
    for mon in list(party) + list(pc or []):
        for mv in _clean_moves(mon.get("moves", [])):
            known_moves.add(mv)

    renewable: dict[str, str] = {}   # move -> tm_key
    single: dict[str, str] = {}      # move -> tm_key
    for tk, ti in TMS.items():
        if ti.get("badge_req", 0) > 8:
            continue
        mv = ti["move"]
        if ti.get("renewable"):
            renewable[mv] = tk
        elif mv not in used_tm_moves:
            if mv in known_moves:
                continue
            single[mv] = tk
    tutors: dict[str, dict] = {}
    for t in MOVE_TUTORS:
        if t.get("badge_req", 0) <= 8:
            mv = t["move"]
            if t.get("one_time") and mv in known_moves:
                continue
            tutors[mv] = t

    # — moveset optimisation —
    cb("Optimizing movesets...")
    for e in pool:
        sp = e["projected"]["species"]
        cur = _clean_moves(e["mon"].get("moves", []))
        e["optimized_moves"] = _optimize_moveset(
            sp, cur, level_cap, boss_list, renewable, single, tutors)

    # — conflict resolution —
    cb("Resolving TM conflicts...")
    _resolve_conflicts(pool, boss_list, renewable, single, tutors, level_cap)

    # — bridge evaluation (all candidates x N bosses) —
    matchups_by_boss: dict[str, dict] = {}
    for i, (bname, bdata) in enumerate(target_bosses):
        cb(f"Evaluating vs {bname}... ({i + 1}/{len(target_bosses)})")
        smogon = [_smogon_entry(e) for e in pool]
        boss_team = build_smogon_boss_team(bdata, starter)
        res = call_smogon_bridge({
            "mode": "batch", "party": smogon, "boss_team": boss_team,
        })
        matchups_by_boss[bname] = {
            "matchups": res.get("matchups", {}),
            "speed_tiers": res.get("speed_tiers", {}),
            "boss_team": boss_team,
        }

    # — team selection —
    cb("Selecting optimal team...")
    idxs = _select_team(pool, matchups_by_boss, target_bosses)
    team = [pool[i] for i in idxs]

    # — item assignment —
    cb("Assigning held items...")
    _assign_items(team, matchups_by_boss, target_bosses, registry.items())

    # — MC moveset optimisation (coordinate descent) —
    cb("MC-testing moveset candidates...")
    _mc_optimize_movesets(team, target_bosses, starter, boss_list,
                          renewable, single, tutors, level_cap, cb)

    # — strictly-better move upgrades —
    cb("Upgrading inferior moves...")
    _upgrade_inferior_moves(team, renewable, single, tutors, level_cap)

    # — final evaluation with items —
    cb("Final evaluation with items...")
    final: dict[str, dict] = {}
    for bname, bdata in target_bosses:
        smogon = [_smogon_entry(e) for e in team]
        boss_team = build_smogon_boss_team(bdata, starter)
        res = call_smogon_bridge({
            "mode": "batch", "party": smogon, "boss_team": boss_team,
        })
        final[bname] = {
            "matchups": res.get("matchups", {}),
            "speed_tiers": res.get("speed_tiers", {}),
            "boss_team": boss_team,
            "smogon_party": smogon,
        }

    # — plan generation & Monte Carlo stress-test —
    fights: list[dict] = []
    total_deaths = 0
    gauntlet_mc: list[dict | None] = []
    for bname, bdata in target_bosses:
        cb(f"Planning {bname}...")
        fm = final[bname]
        plans = find_best_plan(fm["smogon_party"], fm["boss_team"], fm)
        best = plans[0] if plans else None
        deaths = best["deaths"] if best else 0
        crit = best.get("has_crit_risk", False) if best else False

        # Monte Carlo stress-test
        trials = _trials(1000, len(target_bosses), 200)
        cb(f"Simulating {bname} ({trials} trials)...")
        mc_result = _simulate([_e4_fight(
            fm["smogon_party"], fm["boss_team"], fm["matchups"], bdata, plans, trials)])[0]
        gauntlet_mc.append(mc_result)

        # Incorporate MC win rate into verdict
        if deaths == 0 and not crit:
            verdict = "DEATHLESS"
        elif deaths == 0:
            verdict = "CRIT RISK"
        elif deaths <= 1:
            verdict = "WINNABLE"
        else:
            verdict = "DANGEROUS"
        total_deaths += deaths
        fights.append({
            "boss_name": bname,
            "level_cap": bdata["level_cap"],
            "boss_team": fm["boss_team"],
            "verdict": verdict,
            "deaths": deaths,
            "has_crit_risk": crit,
            "plans": plans[:3] if plans else [],
            "monte_carlo": mc_result,
        })

    # — build output —
    team_out: list[dict] = []
    checklist: dict[str, list[str]] = {
        "team_swaps": [], "move_changes": [], "item_changes": [],
    }

    for entry in team:
        mon = entry["mon"]
        proj = entry["projected"]
        sp = proj["species"]
        cur_moves = set(_clean_moves(mon.get("moves", [])))
        opt = entry["optimized_moves"]

        # move diffs
        mc: list[dict] = []
        for mv in opt:
            if mv not in cur_moves:
                src = _find_move_source(sp, mv, renewable, single)
                mc.append({"new": mv, "source": src})
        removed = [m for m in cur_moves if m not in opt]
        for i, change in enumerate(mc):
            replaced = removed[i] if i < len(removed) else ""
            src = change["source"]
            mv_name = change["new"]
            if mv_name.lower() in src.lower():
                desc = f"Teach {src} to {mon['species']}"
            else:
                desc = f"Teach {mv_name} to {mon['species']} ({src})"
            if replaced:
                desc += f" (replacing {replaced})"
            checklist["move_changes"].append(desc)

        # item diff
        cur_item = mon.get("item", "") or ""
        assigned = entry.get("assigned_item", "")
        item_change = None
        if assigned and assigned != cur_item and cur_item not in ("(none)", ""):
            item_change = {"old": cur_item, "new": assigned}
            checklist["item_changes"].append(
                f"Give {assigned} to {mon['species']} (remove {cur_item})")
        elif assigned and (not cur_item or cur_item == "(none)"):
            item_change = {"old": "", "new": assigned}
            checklist["item_changes"].append(
                f"Give {assigned} to {mon['species']}")

        # team swap
        if entry["from_pc"]:
            checklist["team_swaps"].append(f"Withdraw {mon['species']} from PC")

        # normalize stat keys for Showdown format
        evs = dict(mon.get("evs", {}))
        ivs = dict(mon.get("ivs", {}))
        if "Spd" in evs:
            evs["Spe"] = evs.pop("Spd")
        if "Spd" in ivs:
            ivs["Spe"] = ivs.pop("Spd")

        team_out.append({
            "species": sp,
            "original": mon["species"],
            "level": proj["level"],
            "nature": mon.get("nature", "Hardy"),
            "ability": mon.get("ability", ""),
            "item": assigned or cur_item,
            "moves": opt,
            "original_moves": list(cur_moves),
            "move_changes": mc,
            "item_change": item_change,
            "from_pc": entry["from_pc"],
            "types": proj["types"],
            "stats": proj.get("stats", {}),
            "ivs": ivs,
            "evs": evs,
            "gauntlet_tier": entry.get("gauntlet_tier"),
            "gauntlet_score": entry.get("gauntlet_score", 0),
            "gauntlet_per_boss": entry.get("gauntlet_per_boss", {}),
            "gauntlet_coverage": entry.get("gauntlet_coverage", 0),
            "gauntlet_moveset": entry.get("gauntlet_moveset", []),
        })

    # deposit mons not on the selected team
    team_species = {e["mon"]["species"] for e in team}
    for mon in party:
        if not mon.get("is_egg") and mon["species"] not in team_species:
            checklist["team_swaps"].append(f"Deposit {mon['species']} in PC")

    hardest = max(fights, key=lambda f: f["deaths"]) if fights else None

    # Aggregate MC stats across the full sequence
    mc_valid = [mc for mc in gauntlet_mc if mc]
    if mc_valid:
        gauntlet_win = 1.0
        for mc in mc_valid:
            gauntlet_win *= mc["win_rate"]
        gauntlet_deaths = sum(mc["expected_deaths"] for mc in mc_valid)
        mc_summary = {
            "gauntlet_win_rate": round(gauntlet_win, 4),
            "gauntlet_expected_deaths": round(gauntlet_deaths, 2),
            "per_boss": {
                fights[i]["boss_name"]: {
                    "win_rate": mc_valid[i]["win_rate"],
                    "expected_deaths": mc_valid[i]["expected_deaths"],
                }
                for i in range(len(mc_valid))
                if i < len(fights)
            },
        }
    else:
        mc_summary = None

    return {
        "team": team_out,
        "fights": fights,
        "checklist": checklist,
        "monte_carlo_summary": mc_summary,
        "summary": {
            "total_deaths": total_deaths,
            "hardest_fight": hardest["boss_name"] if hardest else "",
            "team_changes": sum(1 for e in team if e["from_pc"]),
            "move_changes": len(checklist["move_changes"]),
            "item_changes": len(checklist["item_changes"]),
            "level_cap": level_cap,
            "gauntlet_win_rate": mc_summary["gauntlet_win_rate"] if mc_summary else None,
            "gauntlet_expected_deaths": mc_summary["gauntlet_expected_deaths"] if mc_summary else None,
        },
    }


def compute_e4_prep(party, pc, starter, run_state, progress_cb=None) -> E4PrepResult:
    """Build optimal E4 team — delegates to compute_boss_prep with E4 sequence."""
    e4_sequence = registry.e4_sequence()
    if not e4_sequence:
        return {"error": "E4 boss data not found"}
    return compute_boss_prep(party, pc, starter, run_state, e4_sequence,
                             progress_cb=progress_cb)
