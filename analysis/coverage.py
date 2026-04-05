"""Team type coverage analysis for Nuzlocke planning."""

from analysis.types import CoverageResult
from core.pokemon_data import TYPE_CHART, SPECIES_DATA, MOVE_DATA, get_effectiveness

ALL_TYPES = list(TYPE_CHART.keys())


def _get_defensive_chart(def_types):
    """Return {atk_type: multiplier} for a defender with the given types."""
    chart = {}
    for atk_type in ALL_TYPES:
        chart[atk_type] = get_effectiveness(atk_type, def_types)
    return chart


def analyze_team_coverage(party) -> CoverageResult:
    """Analyze combined defensive and offensive type coverage for the team.

    Args:
        party: list of mon dicts from save state (species, moves, level, etc.)

    Returns dict with:
        - defensive: per-type, which mons resist/are immune/are weak
        - offensive: per-type, which mons have super-effective STAB or moves
        - gaps_defensive: types nobody resists or is immune to
        - double_weaknesses: types that 50%+ of team is weak to
        - uncovered_offensive: types no team member can hit super-effectively
        - mons: per-mon summary of weaknesses/resistances
    """
    mons = []
    for mon in party:
        if mon.get("is_egg"):
            continue
        sp = SPECIES_DATA.get(mon["species"])
        if not sp:
            continue
        types = sp[0]
        moves = [m.split("(")[0].strip() for m in mon.get("moves", []) if m]
        move_types = set()
        for mv in moves:
            md = MOVE_DATA.get(mv)
            if md and md[1] and md[1] > 0:  # has power (damaging move)
                move_types.add(md[0])
        # STAB types always count for offensive coverage
        for t in types:
            move_types.add(t)

        mons.append({
            "species": mon["species"],
            "types": types,
            "move_types": move_types,
            "level": mon.get("level", 0),
        })

    if not mons:
        return {"error": "No valid team members"}

    team_size = len(mons)

    # --- Defensive analysis: for each attacking type, who resists/is weak? ---
    defensive = {}
    for atk_type in ALL_TYPES:
        resists = []
        immunes = []
        weak = []
        for m in mons:
            eff = get_effectiveness(atk_type, m["types"])
            if eff == 0:
                immunes.append(m["species"])
            elif eff < 1:
                resists.append(m["species"])
            elif eff > 1:
                weak.append(m["species"])
        defensive[atk_type] = {
            "resists": resists,
            "immunes": immunes,
            "weak": weak,
        }

    # --- Offensive analysis: for each defending type, who can hit SE? ---
    offensive = {}
    for def_type in ALL_TYPES:
        hitters = []
        for m in mons:
            for mt in m["move_types"]:
                eff = get_effectiveness(mt, [def_type])
                if eff > 1:
                    hitters.append(m["species"])
                    break
        offensive[def_type] = hitters

    # --- Flag gaps ---
    gaps_defensive = []
    for atk_type in ALL_TYPES:
        d = defensive[atk_type]
        if not d["resists"] and not d["immunes"]:
            gaps_defensive.append(atk_type)

    double_weaknesses = []
    for atk_type in ALL_TYPES:
        weak_count = len(defensive[atk_type]["weak"])
        if weak_count >= max(2, team_size // 2):
            double_weaknesses.append((atk_type, weak_count, defensive[atk_type]["weak"]))

    uncovered_offensive = []
    for def_type in ALL_TYPES:
        if not offensive[def_type]:
            uncovered_offensive.append(def_type)

    # --- Per-mon weakness/resistance summary ---
    mon_summaries = []
    for m in mons:
        weaknesses = []
        resistances = []
        immunities = []
        for atk_type in ALL_TYPES:
            eff = get_effectiveness(atk_type, m["types"])
            if eff == 0:
                immunities.append(atk_type)
            elif eff >= 2:
                weaknesses.append((atk_type, eff))
            elif eff > 1:
                weaknesses.append((atk_type, eff))
            elif eff < 1:
                resistances.append(atk_type)
        mon_summaries.append({
            "species": m["species"],
            "types": m["types"],
            "weaknesses": weaknesses,
            "resistances": resistances,
            "immunities": immunities,
        })

    return {
        "defensive": defensive,
        "offensive": offensive,
        "gaps_defensive": gaps_defensive,
        "double_weaknesses": double_weaknesses,
        "uncovered_offensive": uncovered_offensive,
        "mons": mon_summaries,
        "team_size": team_size,
    }


def format_coverage(coverage):
    """Format coverage analysis for terminal display."""
    if "error" in coverage:
        return f"\n  Error: {coverage['error']}\n"

    lines = []
    lines.append("")
    lines.append(f"{'=' * 64}")
    lines.append("  TEAM TYPE COVERAGE ANALYSIS")
    lines.append(f"{'=' * 64}")

    # Per-mon summary
    lines.append("")
    lines.append("--- INDIVIDUAL PROFILES ---")
    for m in coverage["mons"]:
        types_str = "/".join(m["types"])
        lines.append(f"  {m['species']} [{types_str}]")
        if m["weaknesses"]:
            weak_str = ", ".join(
                f"{t} ({eff:.0f}x)" if eff >= 4 else t
                for t, eff in m["weaknesses"]
            )
            lines.append(f"    Weak to: {weak_str}")
        if m["immunities"]:
            lines.append(f"    Immune to: {', '.join(m['immunities'])}")
        if m["resistances"]:
            lines.append(f"    Resists: {', '.join(m['resistances'])}")

    # Defensive gaps
    gaps = coverage["gaps_defensive"]
    if gaps:
        lines.append("")
        lines.append("--- DEFENSIVE GAPS (nobody resists) ---")
        for t in gaps:
            weak_mons = coverage["defensive"][t]["weak"]
            if weak_mons:
                lines.append(f"  {t} — weak: {', '.join(weak_mons)}")
            else:
                lines.append(f"  {t} — neutral across team (no resist)")

    # Double weaknesses
    dw = coverage["double_weaknesses"]
    if dw:
        lines.append("")
        lines.append("--- TEAM WEAKNESSES (50%+ of team weak) ---")
        for atk_type, count, weak_mons in dw:
            lines.append(f"  {atk_type}: {count}/{coverage['team_size']} weak — {', '.join(weak_mons)}")

    # Offensive gaps
    unc = coverage["uncovered_offensive"]
    if unc:
        lines.append("")
        lines.append("--- OFFENSIVE GAPS (no SE coverage) ---")
        for t in unc:
            lines.append(f"  Cannot hit {t} super-effectively")

    if not gaps and not dw and not unc:
        lines.append("")
        lines.append("  No major coverage issues detected.")

    lines.append("")
    lines.append(f"{'=' * 64}")
    return "\n".join(lines)


def get_coverage_warnings(party):
    """Return a short list of warning strings for boss analysis integration."""
    cov = analyze_team_coverage(party)
    if "error" in cov:
        return []
    warnings = []
    for t in cov["gaps_defensive"]:
        weak = cov["defensive"][t]["weak"]
        if weak:
            warnings.append(f"No {t} resist ({', '.join(weak)} weak)")
    for atk_type, count, weak_mons in cov["double_weaknesses"]:
        warnings.append(f"{count}/{cov['team_size']} weak to {atk_type}")
    return warnings
