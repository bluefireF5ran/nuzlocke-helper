"""Cross-section analysis context for shared data between modules.

Provides a lazy-initialized context object that bundles data from multiple
analysis domains (boss, coverage, encounters).  Each property is computed
only when accessed, so endpoints only pay for what they use.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AnalysisContext:
    """Shared context for cross-section analysis enrichment."""

    # Raw inputs (always present)
    state: dict
    run_state: dict
    max_level: int
    boss_name: str | None
    boss_data: dict | None
    player_starter: str | None

    # Pre-computed
    party: list[dict] = field(default_factory=list)
    pc: list[dict] = field(default_factory=list)
    owned_species: list[str] = field(default_factory=list)
    badge_count: int = 0

    # Lazy caches (private)
    _tracker_data: dict | None = field(default=None, repr=False)
    _coverage: dict | None = field(default=None, repr=False)
    _coverage_gap_types: set | None = field(default=None, repr=False)
    _owned_families: set | None = field(default=None, repr=False)
    _family_map: dict | None = field(default=None, repr=False)

    # -- Lazy properties --------------------------------------------------

    @property
    def tracker_data(self) -> dict:
        if self._tracker_data is None:
            from analysis.encounter_tracker import build_encounter_tracker
            self._tracker_data = build_encounter_tracker(self.state)
        return self._tracker_data

    @property
    def coverage(self) -> dict:
        if self._coverage is None:
            from analysis.coverage import analyze_team_coverage
            self._coverage = analyze_team_coverage(self.party)
        return self._coverage

    @property
    def coverage_gap_types(self) -> set[str]:
        if self._coverage_gap_types is None:
            cov = self.coverage
            self._coverage_gap_types = set(cov.get("uncovered_offensive", []))
        return self._coverage_gap_types

    @property
    def family_map(self) -> dict:
        if self._family_map is None:
            from analysis.encounter_tracker import _build_evo_families
            self._family_map = _build_evo_families()
        return self._family_map

    @property
    def owned_families(self) -> set:
        if self._owned_families is None:
            self._owned_families = {
                self.family_map.get(sp, sp) for sp in self.owned_species
            }
        return self._owned_families


def build_context(state=None, run_state=None) -> AnalysisContext:
    """Build an AnalysisContext from the current save state.

    If state/run_state are not provided, loads from disk via
    load_state_full().
    """
    if state is None or run_state is None:
        from web.helpers import load_state_full
        state, run_state, max_level, boss_name, boss_data, player_starter = load_state_full()
    else:
        max_level = max(
            (m["level"] for m in state.get("party", []) if not m.get("is_egg")),
            default=0,
        )
        from core.game_data import get_next_boss, detect_player_starter
        boss_name, boss_data = get_next_boss(
            max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
        player_starter = detect_player_starter(state)

    party = [m for m in state.get("party", []) if not m.get("is_egg")]
    pc = [m for m in state.get("pc", []) if not m.get("is_egg")]
    owned_species = list(dict.fromkeys(m["species"] for m in party + pc))
    badge_count = state.get("badges", 0)

    return AnalysisContext(
        state=state, run_state=run_state, max_level=max_level,
        boss_name=boss_name, boss_data=boss_data,
        player_starter=player_starter, party=party, pc=pc,
        owned_species=owned_species, badge_count=badge_count,
    )
