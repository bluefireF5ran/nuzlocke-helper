"""Future value computation, sack/pivot recommendations, and resource economics.

Scores each party/PC mon's strategic value across all remaining bosses
using type-based heuristics. When a boss plan requires a death, recommends
which mon to sacrifice (lowest future value) and warns if a high-value
mon is being sacked instead.

Also integrates TM trade-off analysis: when a single-use TM could save
a mon from death, compares the TM's future value against the mon's future
value to make an optimal resource decision.
"""

from analysis.types import FutureValueEntry
from core.pokemon_data import SPECIES_DATA, get_effectiveness
from core.game_logic import BOSSES


def compute_future_value(party, current_boss, bosses=None) -> dict[str, FutureValueEntry]:
    """Score each party mon's value across all remaining future bosses.

    Uses type matchups: offensive (STAB SE vs boss mons) and defensive
    (resisting boss STAB types). Ace mons weighted 1.5x.

    Returns dict: {species: {"total": float, "bosses": {boss_name: score}}}
    """
    if bosses is None:
        bosses = BOSSES

    boss_list = list(bosses.keys())
    try:
        current_idx = boss_list.index(current_boss)
    except ValueError:
        current_idx = -1

    future_names = boss_list[current_idx + 1:]
    if not future_names:
        return {mon["species"]: {"total": 0, "bosses": {}}
                for mon in party if not mon.get("is_egg")}

    future_bosses = {name: bosses[name] for name in future_names}

    results = {}
    for mon in party:
        if mon.get("is_egg"):
            continue
        sp = mon["species"]
        sp_data = SPECIES_DATA.get(sp)
        if not sp_data:
            results[sp] = {"total": 0, "bosses": {}}
            continue

        mon_types = sp_data[0]
        total = 0
        boss_scores = {}

        for boss_name, boss_data in future_bosses.items():
            boss_score = 0
            ace_level = max(b["level"] for b in boss_data["pokemon"])

            for bmon in boss_data["pokemon"]:
                is_ace = bmon["level"] == ace_level
                weight = 1.5 if is_ace else 1.0
                b_types = bmon.get("types", [])

                # Offensive: best STAB effectiveness against this boss mon
                effs = [get_effectiveness(mt, b_types) for mt in mon_types]
                best_eff = max(effs) if effs else 1.0
                if best_eff >= 2.0:
                    off_score = 3
                elif best_eff == 0:
                    off_score = -2
                elif best_eff < 1.0:
                    off_score = -1
                else:
                    off_score = 0
                boss_score += off_score * weight

                # Defensive: can we take their STAB hits?
                best_def = 0
                for bt in b_types:
                    eff = get_effectiveness(bt, mon_types)
                    if eff >= 2.0:
                        best_def += -2 * weight
                    elif eff == 0:
                        best_def += 3 * weight
                    elif eff < 1.0:
                        best_def += 1 * weight
                boss_score += best_def

            boss_scores[boss_name] = round(boss_score, 1)
            total += boss_score

        results[sp] = {"total": round(total, 1), "bosses": boss_scores}

    return results


def recommend_sack(future_values):
    """Return (species, score) with the lowest future value best sack candidate."""
    if not future_values:
        return None, 0
    candidates = [(sp, fv["total"]) for sp, fv in future_values.items()]
    candidates.sort(key=lambda x: x[1])
    return candidates[0] if candidates else (None, 0)


def analyze_sack_plans(plans, future_values):
    """Analyze plans with deaths and annotate sack quality.

    Returns list of annotations per plan that has deaths.
    """
    if not plans or not future_values:
        return []

    best_sack, best_sack_fv = recommend_sack(future_values)
    annotations = []

    for i, plan in enumerate(plans[:3]):
        if plan["deaths"] == 0:
            continue

        dead_mons = []
        for step in plan["steps"]:
            action = step.get("action", "")
            if "DEATH" in action:
                dead_mons.append(step["player"])
            elif action == "tag_chip":
                dead_mons.append(step["player"])

        if not dead_mons:
            continue

        plan_notes = []
        for dead_sp in dead_mons:
            fv = future_values.get(dead_sp, {}).get("total", 0)
            note = {
                "plan_idx": i,
                "dead_species": dead_sp,
                "dead_fv": fv,
                "better_sack": None,
                "better_fv": None,
                "warning": False,
            }
            # Warn if there's a significantly lower-value alternative
            if best_sack and best_sack != dead_sp and fv > best_sack_fv + 3:
                note["better_sack"] = best_sack
                note["better_fv"] = best_sack_fv
                note["warning"] = True
            plan_notes.append(note)

        annotations.append({"plan_idx": i, "deaths": plan_notes})

    return annotations


def format_future_value(future_values, current_boss=None, show_breakdown=False):
    """Format future value display for terminal."""
    if not future_values:
        return "\n  No future bosses remaining."

    lines = []
    lines.append("")
    lines.append(f"{'=' * 55}")
    if current_boss:
        lines.append(f"  FUTURE VALUE FV” after {current_boss}")
    else:
        lines.append("  FUTURE VALUE FV” Upcoming Boss Matchup Scores")
    lines.append(f"{'=' * 55}")

    sorted_mons = sorted(future_values.items(), key=lambda x: -x[1]["total"])
    if not sorted_mons:
        lines.append("  (No mons to evaluate)")
        lines.append(f"{'=' * 55}")
        return "\n".join(lines)

    max_score = max(abs(fv["total"]) for _, fv in sorted_mons) or 1
    bar_width = 20

    for sp, fv in sorted_mons:
        score = fv["total"]
        if max_score > 0:
            bar_len = int(abs(score) / max_score * bar_width)
        else:
            bar_len = 0

        if score > 0:
            bar = "+" * bar_len
            sign = "+"
        elif score < 0:
            bar = "-" * bar_len
            sign = ""
        else:
            bar = ""
            sign = " "

        bosses_data = fv["bosses"]
        strong = sum(1 for v in bosses_data.values() if v > 0)
        weak = sum(1 for v in bosses_data.values() if v < 0)

        lines.append(
            f"  {sp:<12} {sign}{score:>6.1f}  [{bar:<{bar_width}}] "
            f"({strong} good, {weak} bad)"
        )

    lines.append("")
    lines.append("  Higher = more valuable for upcoming fights")
    sack_sp, sack_fv = recommend_sack(future_values)
    if sack_sp:
        lines.append(f"  Best sack candidate: {sack_sp} (FV: {sack_fv:+.1f})")

    if show_breakdown:
        lines.append("")
        lines.append("--- BREAKDOWN BY BOSS ---")
        for sp, fv in sorted_mons:
            nonzero = {bn: s for bn, s in fv["bosses"].items() if s != 0}
            if not nonzero:
                continue
            lines.append(f"\n  {sp} (total: {fv['total']:+.1f}):")
            for boss_name, score in nonzero.items():
                marker = "+" if score > 0 else ""
                lines.append(f"    {boss_name}: {marker}{score:.1f}")

    lines.append(f"{'=' * 55}")
    return "\n".join(lines)


def analyze_resource_tradeoffs(plans, future_values, tm_recommendations,
                               current_boss, all_mons, used_tms=None,
                               badge_count=0):
    """Analyze all plans with deaths and check if any TM could avoid the sack.

    For each plan that has deaths:
    1. Identify the sacked mon(s)
    2. Check if any recommended TM could have enabled a deathless plan
    3. Compare TM future value vs sacked mon future value
    4. Produce actionable trade-off advice

    Returns list of {
        plan_idx: int,
        sack_species: str,
        sack_fv: float,
        tm_options: [{
            tm_key, tm_move, tm_target_mon, renewable,
            tm_future_value, verdict, reasoning
        }],
        best_advice: str   # summary of the optimal decision
    }
    """
    from analysis.recommender import evaluate_tm_vs_sack

    if not plans or not future_values or not tm_recommendations:
        return []

    results = []

    for i, plan in enumerate(plans[:3]):
        if plan["deaths"] == 0:
            continue

        # Identify dead mons
        dead_mons = set()
        for step in plan["steps"]:
            action = step.get("action", "")
            if "DEATH" in action.upper() or action == "tag_chip":
                dead_mons.add(step["player"])

        if not dead_mons:
            continue

        for dead_sp in dead_mons:
            sack_fv = future_values.get(dead_sp, {}).get("total", 0)
            tm_options = []

            # Check each TM rec FV” could any of them help this mon survive?
            for rec in tm_recommendations:
                tm_source = rec.get("source", "")
                if not tm_source.startswith("TM"):
                    continue  # skip tutors for this analysis

                target_mon = rec.get("mon", "?")
                tradeoff = evaluate_tm_vs_sack(
                    tm_key=tm_source,
                    tm_move=rec["move"],
                    tm_target_mon=target_mon,
                    sack_species=dead_sp,
                    current_boss=current_boss,
                    all_mons=all_mons,
                    future_values=future_values,
                    used_tms=used_tms,
                    badge_count=badge_count,
                )
                tradeoff["tm_target_mon"] = target_mon
                tm_options.append(tradeoff)

            # Determine best advice
            if not tm_options:
                best_advice = (f"No TM can save {dead_sp} (FV {sack_fv:.0f}). "
                               f"Accept the sacrifice.")
            else:
                # Sort: renewable "USE_TM" first, then non-renewable USE_TM, etc.
                use_tms = [t for t in tm_options if t["verdict"] == "USE_TM"]
                renewable_tms = [t for t in tm_options if t.get("renewable")]
                if renewable_tms:
                    t = renewable_tms[0]
                    best_advice = (f"Use {t['tm_key']} ({t['tm_move']}) on "
                                   f"{t['tm_target_mon']} FV” it's renewable, free to spend.")
                elif use_tms:
                    t = use_tms[0]
                    best_advice = (f"Use {t['tm_key']} ({t['tm_move']}) to save "
                                   f"{dead_sp} FV” {t['reasoning']}")
                else:
                    saves = [t for t in tm_options if t["verdict"] == "ACCEPT_SACK"]
                    if saves:
                        t = saves[0]
                        best_advice = (f"Save {t['tm_key']} ({t['tm_move']}) for later "
                                       f"(peak at {t['peak_boss']}). "
                                       f"Sack {dead_sp} (FV {sack_fv:.0f}).")
                    else:
                        t = tm_options[0]
                        best_advice = f"Close call FV” {t['reasoning']}"

            results.append({
                "plan_idx": i,
                "sack_species": dead_sp,
                "sack_fv": round(sack_fv, 1),
                "tm_options": tm_options,
                "best_advice": best_advice,
            })

    return results


def format_sack_analysis(annotations, future_values):
    """Format sack warnings to append to boss analysis output."""
    if not annotations:
        return ""

    lines = []
    lines.append("")
    lines.append("--- SACK ANALYSIS ---")

    for ann in annotations:
        plan_num = ann["plan_idx"] + 1
        for death in ann["deaths"]:
            sp = death["dead_species"]
            fv = death["dead_fv"]
            lines.append(f"  Plan #{plan_num}: {sp} dies (future value: {fv:+.1f})")

            if death["warning"] and death["better_sack"]:
                better = death["better_sack"]
                bfv = death["better_fv"]
                lines.append(
                    f"    âš  {better} has lower future value ({bfv:+.1f})"
                )
                lines.append(
                    f"    Consider sacrificing {better} instead to preserve {sp}"
                )

    sack_sp, sack_fv = recommend_sack(future_values)
    if sack_sp:
        lines.append(f"\n  Best sack candidate: {sack_sp} (FV: {sack_fv:+.1f})")

    return "\n".join(lines)
