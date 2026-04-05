"""Unified BattleSimulator — single entry point for all battle analysis.

Provides three evaluation modes:

* **greedy** — fast type-chart + damage-calc heuristic.  Good for
  encounter ranking, future-value scoring, and initial move selection.
* **monte_carlo** — stochastic multi-trial simulation with AI prediction,
  status effects, stat stages, and trainer items.  Delegates to the
  existing ``monte_carlo.simulate_battle`` engine.
* **deep** — deterministic AI-exploitation analysis (placeholder for
  future implementation).  Will model exploitable setup windows,
  forced switches, and optimal play sequences.
"""

from __future__ import annotations

from typing import Optional

from core.pokemon_data import SPECIES_DATA, MOVE_DATA
from core.mechanics import (
    get_effectiveness,
    calc_damage,
    calc_stat,
    project_evolution,
    get_move_category,
)
from core.gen_mechanics import GEN
from analysis.battle.monte_carlo import simulate_battle, BattleResults


# ── Quick-eval helpers ────────────────────────────────────────────────────────

def _stat_match_factor(base_stats: list | tuple, move_type: str,
                       move_name: str | None = None) -> float:
    """Multiplier [0.5, 1.0] — how well *move_type* matches the mon's stats."""
    base_atk = base_stats[1]
    base_spa = base_stats[3]
    cat = GEN.get_move_category(move_type,
                                MOVE_DATA.get(move_name) if move_name else None)
    if cat == "Physical":
        return base_atk / max(base_atk, base_spa)
    return base_spa / max(base_atk, base_spa)


# ── BattleSimulator ──────────────────────────────────────────────────────────

class BattleSimulator:
    """Unified battle analysis with three evaluation modes.

    Stateless — all data passed per call.  Create one instance and reuse.
    """

    # ── greedy mode ──────────────────────────────────────────────────────

    @staticmethod
    def greedy(
        species: str,
        boss_team: list[dict],
        *,
        level_cap: int = 100,
        owned_types: set[str] | None = None,
    ) -> dict:
        """Fast damage-calc heuristic scoring.

        Uses actual stat calculations and STAB damage estimates rather than
        pure type-chart effectiveness, producing scores that correlate
        better with full Monte Carlo results.

        Parameters
        ----------
        species : str
            Species name (pre- or post-evolution).
        boss_team : list[dict]
            Boss Pokemon dicts (``types``, ``species``, ``level`` keys).
        level_cap : int
            Used for evolution projection.
        owned_types : set[str] | None
            Types already on the team — new-type bonus applied if not covered.

        Returns
        -------
        dict with keys:
            score       float  — aggregate score
            projected   str    — species name after evolution
            reasons     list[str]
            per_boss    list[dict]  — per-enemy breakdown
            best_types  set[str]   — super-effective STAB types
        """
        projected = project_evolution(species, level_cap)
        sp_info = SPECIES_DATA.get(projected) or SPECIES_DATA.get(species)
        if not sp_info:
            return {"score": 0, "projected": species, "reasons": [],
                    "per_boss": [], "best_types": set()}

        sp_types, sp_stats, _ = sp_info
        sp_bst = sum(sp_stats)
        score = 0.0
        reasons: list[str] = []
        per_boss: list[dict] = []
        best_types: set[str] = set()

        # Pre-compute attacker stats at level_cap (assume 15 IVs, 0 EVs)
        atk_phys = calc_stat(sp_stats[1], 15, 0, level_cap)
        atk_spec = calc_stat(sp_stats[3], 15, 0, level_cap)
        player_hp = calc_stat(sp_stats[0], 15, 0, level_cap, is_hp=True)

        # Estimate best STAB power per type (~80 BP reasonable STAB move)
        _STAB_BP = 80

        for bmon in boss_team:
            btypes = bmon.get("types", [])
            b_species = bmon.get("species") or bmon.get("name", "?")
            b_level = bmon.get("level", level_cap)
            b_info = SPECIES_DATA.get(b_species)
            if not b_info:
                per_boss.append({
                    "boss_species": b_species, "effectiveness": 1.0,
                    "best_type": None, "se_bonus": 0,
                })
                continue

            b_stats = b_info[1]
            b_def_phys = calc_stat(b_stats[2], 15, 0, b_level)
            b_def_spec = calc_stat(b_stats[4], 15, 0, b_level)
            b_hp = calc_stat(b_stats[0], 15, 0, b_level, is_hp=True)

            best_eff = 0.0
            best_type = None
            best_pct = 0.0  # best damage as % of boss HP

            for atk_type in sp_types:
                eff = get_effectiveness(atk_type, btypes)
                cat = get_move_category(atk_type)
                if cat == "Physical":
                    atk_val, def_val = atk_phys, b_def_phys
                else:
                    atk_val, def_val = atk_spec, b_def_spec

                _, dmg_max = calc_damage(
                    level_cap, _STAB_BP, atk_val, def_val,
                    stab=True, effectiveness=eff,
                )
                pct = dmg_max / b_hp if b_hp > 0 else 0

                if pct > best_pct:
                    best_pct = pct
                    best_eff = eff
                    best_type = atk_type

            # Score based on damage output: OHKO=5, 2HKO=3, 3HKO=2, chip=1
            if best_pct >= 1.0:
                dmg_score = 5.0
            elif best_pct >= 0.5:
                dmg_score = 3.0
            elif best_pct >= 0.33:
                dmg_score = 2.0
            elif best_pct >= 0.15:
                dmg_score = 1.0
            else:
                dmg_score = 0.0

            if best_eff >= 2.0:
                best_types.add(best_type)

            per_boss.append({
                "boss_species": b_species,
                "effectiveness": best_eff,
                "best_type": best_type,
                "se_bonus": dmg_score,
                "dmg_pct": round(best_pct, 3),
            })
            score += dmg_score

        # New type coverage bonus
        if owned_types is not None:
            for st in sp_types:
                if st not in owned_types:
                    score += 2
                    reasons.append(f"new {st} coverage")

        # BST bonus
        if sp_bst >= 500:
            score += 2
            reasons.append(f"very strong ({sp_bst} BST)")
        elif sp_bst >= 450:
            score += 1
            reasons.append(f"strong ({sp_bst} BST)")

        # SE reasons
        for pb in per_boss:
            pct = pb.get("dmg_pct", 0)
            if pct >= 1.0:
                reasons.append(f"{pb['best_type']} OHKOs {pb['boss_species']}")
            elif pct >= 0.5:
                reasons.append(f"{pb['best_type']} 2HKOs {pb['boss_species']}")
            elif pb.get("effectiveness", 1.0) >= 2.0:
                reasons.append(f"{pb['best_type']} hits {pb['boss_species']} SE")

        return {
            "score": score,
            "projected": projected,
            "reasons": reasons,
            "per_boss": per_boss,
            "best_types": best_types,
        }

    # ── monte carlo mode ─────────────────────────────────────────────────

    @staticmethod
    def monte_carlo(
        player_mons: list[dict],
        boss_mons: list[dict],
        matchups: dict,
        *,
        ai_flags: int = 7,
        trainer_items: list[str] | None = None,
        plan_order: list[str] | None = None,
        n_trials: int = 1000,
        doubles: bool = False,
    ) -> BattleResults:
        """Run stochastic Monte Carlo battle simulation.

        Delegates to ``analysis.battle.monte_carlo.simulate_battle``.

        Parameters
        ----------
        player_mons : list[dict]
            ``{species, types, hp, level, ability, item, moves}``
        boss_mons : list[dict]
            Same format as player_mons.
        matchups : dict
            Bridge matchup data ``matchups[player_species][boss_key]``.
        ai_flags : int
            Trainer AI flag bitmap (default 7 = CBM|CV|TTF).
        trainer_items : list[str] | None
            Trainer healing items (e.g. ``["Full Restore"]``).
        plan_order : list[str] | None
            Ordered player species to send in.
        n_trials : int
            Number of simulation trials.
        doubles : bool
            Whether this is a double battle (affects screen damage reduction).

        Returns
        -------
        BattleResults
            Aggregate statistics (win_rate, expected_deaths, turn_timeline, …).
        """
        return simulate_battle(
            player_mons=player_mons,
            boss_mons=boss_mons,
            matchups=matchups,
            ai_flags=ai_flags,
            trainer_items=trainer_items or [],
            plan_order=plan_order,
            n_trials=n_trials,
            doubles=doubles,
        )

    # ── deep mode (future) ───────────────────────────────────────────────

    @staticmethod
    def deep(
        player_mons: list[dict],
        boss_mons: list[dict],
        matchups: dict,
        *,
        ai_flags: int = 7,
        trainer_items: list[str] | None = None,
    ) -> dict:
        """Deterministic AI-exploitation analysis.

        Planned features:
        - Model exploitable AI patterns (setup bait, forced switches)
        - Find optimal play sequences
        - Identify setup windows by AI flag combo

        Currently falls back to monte_carlo with 500 trials and returns
        a summary dict.

        Parameters
        ----------
        player_mons, boss_mons, matchups, ai_flags, trainer_items
            Same as ``monte_carlo()``.

        Returns
        -------
        dict with keys:
            win_rate        float
            expected_deaths float
            exploit_map     list[dict]  — (placeholder: empty list)
            optimal_play    list[dict]  — (placeholder: empty list)
            mc_results      BattleResults  — backing MC run
        """
        mc = simulate_battle(
            player_mons=player_mons,
            boss_mons=boss_mons,
            matchups=matchups,
            ai_flags=ai_flags,
            trainer_items=trainer_items or [],
            n_trials=500,
        )
        return {
            "win_rate": mc.win_rate,
            "expected_deaths": mc.expected_deaths,
            "exploit_map": [],       # TODO: AI exploitation analysis
            "optimal_play": [],      # TODO: optimal play sequence
            "mc_results": mc,
        }
