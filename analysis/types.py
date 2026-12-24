"""Type definitions for analysis module outputs.

Provides TypedDict definitions for the return values of all public
analysis functions.  These are type-hints only — no runtime overhead.
"""

from __future__ import annotations

from typing import NotRequired, TypedDict


# ── battle/roster.py ─────────────────────────────────────────────

class BossFightResult(TypedDict):
    boss_name: str
    level_cap: int
    doubles: bool
    party: list[dict]
    roster: list[dict]
    bench: list[dict]
    boss_team: list[dict]
    matchups: dict
    speed_tiers: dict
    plan: dict | None
    status_threats: list
    monte_carlo: dict


# ── encounter_tracker.py ─────────────────────────────────────────

class EncounterTrackerResult(TypedDict):
    route_status: dict[str, dict]
    trade_mons: list[dict]
    gift_mons: list[dict]
    unmatched: list[dict]


# ── encounter_evaluator.py ───────────────────────────────────────

class DeepEncounterResult(TypedDict):
    strategic_picks: list[dict]
    near_term: list[dict]
    long_term: list[dict]
    team_gaps: list[dict]
    status: str


# ── coverage.py ──────────────────────────────────────────────────

class CoverageResult(TypedDict):
    defensive: dict[str, dict]
    offensive: dict[str, list[str]]
    gaps_defensive: list[str]
    double_weaknesses: list[tuple]
    uncovered_offensive: list[str]
    mons: list[dict]
    team_size: int


# ── e4_prep.py ───────────────────────────────────────────────────

class E4PrepSummary(TypedDict):
    total_deaths: int
    hardest_fight: str
    team_changes: int
    move_changes: int
    item_changes: int
    level_cap: int
    gauntlet_win_rate: float | None
    gauntlet_expected_deaths: float | None


class E4PrepResult(TypedDict):
    team: list[dict]
    fights: list[dict]
    checklist: dict[str, list[str]]
    monte_carlo_summary: dict | None
    summary: E4PrepSummary


# ── exp_advisor.py ───────────────────────────────────────────────

class ExpEntry(TypedDict):
    species: str
    level: int
    exp: int
    exp_next: int
    exp_to_next: int
    exp_to_cap: int
    pct_to_next: float
    at_cap: bool
    over_cap: bool
    headroom: int


# ── pivot_sack.py ────────────────────────────────────────────────

class FutureValueEntry(TypedDict):
    total: float
    bosses: dict[str, float]


# ── gauntlet.py ──────────────────────────────────────────────────

class GauntletResult(TypedDict):
    section: dict
    total_trainers: int
    total_pokemon: int
    level_range: tuple[int, int]
    type_counts: dict[str, int]
    threats: list[dict]
    team_scores: list[tuple]
    pc_scores: NotRequired[list[tuple]]


# ── recommender.py ───────────────────────────────────────────────

class ItemRecommendation(TypedDict):
    held_items: list[dict]
    evolution_stones: list[dict]
    badge_count: int


# ── capture_helper.py ────────────────────────────────────────────

class CaptureResult(TypedDict):
    target: str
    target_level: int
    target_types: list[str]
    catch_rate: int
    hp_range: dict
    balls: dict[str, int]
    weaken_options: list[dict]
    status_options: list[dict]
    catch_table: list[dict]
    speed_tiers: list[dict]


# ── context.py (cross-section enrichment) ────────────────────────

class BossRelevanceTag(TypedDict):
    boss: str
    relevance: str          # "counter" | "resist" | "neutral"
    fills_coverage_gap: bool


class RouteEnrichment(TypedDict):
    boss_tags: list[BossRelevanceTag]
    best_boss: NotRequired[str]
    best_relevance: str
    fills_gaps: list[str]
    gap_filling_species: list[dict]
