"""Battle plan search: DFS optimal, greedy simulation, and tag-team strategies.

Finds the safest sequence of mons to defeat each boss mon, combining
greedy simulation with exhaustive DFS handler search.

Public API:
    find_best_plan    -- main entry point for plan generation
    try_safe_tag_team -- safe chip-then-finish tag-team
    try_tag_team      -- aggressive tag-team (chip mon may die)
    find_pivot        -- find best pivot mon for damage absorption
"""

# ── Internal imports ──────────────────────────────────────────────────────────
from analysis.battle.planner.tag_team import (  # noqa: F401
    try_safe_tag_team,
    try_tag_team,
    find_pivot,
    _plan_doubles,
)
from analysis.battle.planner.dfs_planner import (  # noqa: F401
    _search_optimal_plan,
)
from analysis.battle.planner.greedy_planner import (  # noqa: F401
    _greedy_switch,
    _simulate_plan,
    _simulate_plan_ordered,
)
from analysis.battle.planner.strategic_plans import (  # noqa: F401
    _generate_strategic_plans,
    _annotate_plans,
    _matchup_from_step,
)

# ── Backward-compatible re-exports for tests ──────────────────────────────────
from analysis.battle.planner.plan_helpers import (  # noqa: F401
    get_non_damage_moves as _get_non_damage_moves,
    has_useful_status as _has_useful_status,
    estimate_setup_benefit as _estimate_setup_benefit,
)


# ── Main entry point ─────────────────────────────────────────────────────────

def find_best_plan(party: list, boss_team: list, matchup_data: dict,
                   all_mons: list = None, doubles: bool = False,
                   badge_count: int = 99, stone_evos: list = None) -> list:
    """Find the safest sequence of mons to fight each boss mon.

    Combines greedy simulation with DFS optimal search.
    all_mons: if provided, DFS searches across all available mons (party+PC),
              each plan limited to 6 mons (standard party size).
    doubles: if True, use doubles planning (lead pair selection).
    badge_count: current badge count, used to gate item availability.
    stone_evos: list of available stone evolutions from plan_helpers, used to
                add preparation suggestions when a plan uses an evolved mon.
    """
    matchups = matchup_data["matchups"]
    pivot_damage = matchup_data.get("pivot_damage", {})

    if doubles and len(boss_team) >= 2:
        plans = _plan_doubles(party, boss_team, matchups, pivot_damage)
        if plans:
            plans.sort(key=lambda p: (p["deaths"], p["max_death_risk"], p["total_hp_lost"]))
            _annotate_plans(plans[:5], matchups)
            return plans[:5]

    plans = []

    for lead_idx in range(len(party)):
        plan = _simulate_plan(party, boss_team, matchups, lead_idx, pivot_damage)
        plans.append(plan)

    if len(party) >= 2:
        for i in range(len(party)):
            for j in range(len(party)):
                if i != j:
                    plan = _simulate_plan_ordered(party, boss_team, matchups, [i, j], pivot_damage)
                    plans.append(plan)

    dfs_plans = _search_optimal_plan(party, boss_team, matchups, pivot_damage)
    plans.extend(dfs_plans)

    # ── Strategic plan variants: status lead, screen lead, setup sweeps ──
    strategic = _generate_strategic_plans(party, boss_team, matchups, pivot_damage,
                                            badge_count=badge_count)
    plans.extend(strategic)

    # Filter out None plans (can happen when simulation is impossible)
    plans = [p for p in plans if p is not None]

    # ── Add preparation suggestions for evolved mons ────────────────────
    if stone_evos:
        evo_map = {evo["evolved_species"]: evo for evo in stone_evos}
        for plan in plans:
            for step in plan.get("steps", []):
                player = step.get("player", "")
                if player in evo_map:
                    evo = evo_map[player]
                    plan.setdefault("preparations", [])
                    # Only add if not already present
                    existing = {(p.get("type"), p.get("to")) for p in plan["preparations"]}
                    key = ("evolve", evo["evolved_species"])
                    if key not in existing:
                        plan["preparations"].append({
                            "type": "evolve",
                            "from": evo["mon_species"],
                            "to": evo["evolved_species"],
                            "stone": evo["stone"],
                        })

    # Score: (deaths, max_death_risk, total_hp_lost, -strategy_bonus)
    # Strategic plans with the same death count get a small bonus
    # Plans with recovery/confusion risk get a penalty
    def _plan_sort_key(p):
        bonus = 0
        penalty = 0
        strat = p.get("strategy", "")
        if strat.startswith("status_lead:"):
            bonus = 5  # Status lead is a meaningful advantage
        elif strat.startswith("debuff_pivot:"):
            bonus = 4  # Debuff-pivot reduces damage on the hardest fight
        elif strat.startswith("chip_lead:"):
            bonus = 4  # Chip-lead softens boss for sweeper
        elif strat.startswith("status_loop:"):
            bonus = 5  # Status loop keeps mon alive through sleep cycles
        elif strat.startswith("levelup_edge:"):
            bonus = 6  # Level-up edge unlocks new moves mid-fight
        elif strat.startswith("screen_lead:"):
            bonus = 3
        elif strat.startswith("berry_aware:"):
            bonus = 3  # Berry protection is a tangible safety advantage
        elif strat.startswith("para_fish:"):
            bonus = 3  # Para fishing reduces boss DPS with secondary effect
        # Penalize plans vulnerable to boss Recover/stalling
        if p.get("has_recovery_risk"):
            penalty += 15
        # Slight penalty for confusion risk
        if p.get("has_confusion_risk"):
            penalty += 5
        return (p["deaths"], p["max_death_risk"], p["total_hp_lost"] - bonus + penalty)

    plans.sort(key=_plan_sort_key)

    seen = set()
    unique = []
    for p in plans:
        strat = p.get("strategy", "")
        key = (strat,) + tuple(
            (s["player"], s["boss"]) for s in p["steps"]
            if "fight" in s.get("action", "") or "tag" in s.get("action", "")
                or "status_lead" in s.get("action", "")
                or "screen_lead" in s.get("action", "")
                or "debuff_pivot" in s.get("action", "")
                or "chip_lead" in s.get("action", "")
                or "status_loop" in s.get("action", "")
                or "level_up" in s.get("action", "")
                or "berry" in s.get("action", ""))
        if key not in seen:
            seen.add(key)
            unique.append(p)

    top = unique[:5]
    _annotate_plans(top, matchups)
    return top


