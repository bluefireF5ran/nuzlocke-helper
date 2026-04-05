"""Gauntlet planner — route section threat analysis between healing points.

Analyzes mandatory trainer battles per route section, scoring your party's
fitness for the section and flagging type-based threats.
"""

from analysis.types import GauntletResult
from core.pokemon_data import SPECIES_DATA, get_effectiveness


def _get_types(species):
    """Look up types for a species from SPECIES_DATA."""
    sp = SPECIES_DATA.get(species)
    return sp[0] if sp else []


def analyze_gauntlet(party, section_key, gauntlets, pc=None) -> GauntletResult:
    """Analyze a gauntlet section against the current party.

    Returns dict with section overview, threat assessment, and team fitness.
    If *pc* is provided, also scores PC mons as potential swap options.
    """
    section = gauntlets.get(section_key)
    if not section:
        return None

    # Gather party types
    party_info = []
    for mon in party:
        sp = mon.get("species", "")
        party_info.append({"species": sp, "level": mon.get("level", 0),
                           "types": _get_types(sp)})

    total_pokemon = 0
    type_counts = {}
    max_level = 0
    min_level = 999
    threats = []

    for trainer_name, team in section["trainers"]:
        for species, level in team:
            total_pokemon += 1
            max_level = max(max_level, level)
            min_level = min(min_level, level)

            enemy_types = _get_types(species)
            for t in enemy_types:
                type_counts[t] = type_counts.get(t, 0) + 1

            # Check threats: enemy STAB SE against party members
            for pmon in party_info:
                if not pmon["types"]:
                    continue
                for atk_type in enemy_types:
                    eff = get_effectiveness(atk_type, pmon["types"])
                    if eff >= 2.0:
                        threats.append({
                            "trainer": trainer_name,
                            "pokemon": species,
                            "level": level,
                            "target": pmon["species"],
                            "type": atk_type,
                            "effectiveness": eff,
                        })

    # Team fitness: score each party member for this section
    team_scores = _score_mons(party_info, section)
    team_scores.sort(key=lambda x: -x[1])

    # PC fitness: score PC mons as potential swap-ins
    pc_scores = []
    if pc:
        party_species = {p["species"] for p in party_info}
        pc_info = []
        for mon in pc:
            sp = mon.get("species", "")
            if sp and sp not in party_species and not mon.get("is_egg"):
                pc_info.append({"species": sp, "level": mon.get("level", 0),
                                "types": _get_types(sp)})
        pc_scores = _score_mons(pc_info, section)
        pc_scores.sort(key=lambda x: -x[1])

    result = {
        "section": section,
        "total_trainers": len(section["trainers"]),
        "total_pokemon": total_pokemon,
        "level_range": (min_level, max_level) if total_pokemon > 0 else (0, 0),
        "type_counts": type_counts,
        "threats": threats,
        "team_scores": team_scores,
    }
    if pc_scores:
        result["pc_scores"] = pc_scores
    return result


def _score_mons(mon_info_list, section):
    """Score a list of mons against a gauntlet section.

    Returns list of (species, score, counters, weak_to) tuples.
    """
    scores = []
    for pmon in mon_info_list:
        score = 0
        counters = []
        weak_to = []
        for _trainer_name, team in section["trainers"]:
            for species, _level in team:
                enemy_types = _get_types(species)
                if not enemy_types:
                    continue
                mon_off = 0
                mon_def = 0
                for atk_type in pmon["types"]:
                    eff = get_effectiveness(atk_type, enemy_types)
                    if eff >= 2.0:
                        score += 2
                        mon_off += 1
                    elif 0 < eff <= 0.5:
                        score -= 1
                for atk_type in enemy_types:
                    eff = get_effectiveness(atk_type, pmon["types"])
                    if eff >= 2.0:
                        score -= 2
                        mon_def -= 1
                    elif eff == 0:
                        score += 2
                        mon_off += 1
                    elif 0 < eff <= 0.5:
                        score += 1
                if mon_off > 0 and mon_def >= 0:
                    counters.append(f"{species} ({_trainer_name})")
                elif mon_def < 0 and mon_off <= 0:
                    weak_to.append(f"{species} ({_trainer_name})")
        scores.append((pmon["species"], score, counters, weak_to))
    return scores


# ── Formatting ──────────────────────────────────────────────────────────

def format_gauntlet_list(gauntlets, badge_count):
    """Format the list of all gauntlet sections with availability status."""
    lines = ["=" * 60, "  GAUNTLET SECTIONS", "=" * 60]
    prev_req = -1
    for key, section in gauntlets.items():
        if section["badge_req"] != prev_req:
            prev_req = section["badge_req"]
            lines.append(f"  --- {prev_req} badge{'s' if prev_req != 1 else ''} ---")
        available = badge_count >= section["badge_req"]
        lock = " " if available else "X"
        n_trainers = len(section["trainers"])
        lines.append(f"  [{lock}] {section['name']:<32} {n_trainers:>2} trainers")
    lines.append("")
    lines.append("  Usage: /gauntlet <section name>")
    return "\n".join(lines)


def format_gauntlet(analysis):
    """Format gauntlet analysis for terminal display."""
    if not analysis:
        return "Section not found. Use /gauntlet to list available sections."

    s = analysis["section"]
    lr = analysis["level_range"]
    lines = [
        "=" * 60,
        f"  GAUNTLET: {s['name']}",
        f"  {s['from']}  ->  {s['to']}",
        "=" * 60,
        f"  Trainers: {analysis['total_trainers']}   "
        f"Pokemon: {analysis['total_pokemon']}   "
        f"Levels: {lr[0]}-{lr[1]}",
        "",
    ]

    # Type distribution
    tc = analysis["type_counts"]
    sorted_types = sorted(tc.items(), key=lambda x: -x[1])
    type_str = ", ".join(f"{t} x{c}" for t, c in sorted_types[:10])
    lines.append(f"  Types faced: {type_str}")
    lines.append("")

    # Trainer list
    lines.append("  TRAINERS:")
    for name, team in s["trainers"]:
        mons = ", ".join(f"{sp} Lv{lv}" for sp, lv in team)
        lines.append(f"    {name}: {mons}")
    lines.append("")

    # Team fitness
    lines.append("  TEAM FITNESS (type matchup score):")
    for species, score, _counters, _weak_to in analysis["team_scores"]:
        if score >= 0:
            bar = "+" * min(score, 30)
        else:
            bar = "-" * min(-score, 30)
        lines.append(f"    {species:<15} {score:>+4d}  {bar}")
    lines.append("")

    # Threats — deduplicated and grouped
    if analysis["threats"]:
        threat_groups = {}
        for t in analysis["threats"]:
            key = (t["trainer"], t["pokemon"], t["level"], t["type"])
            if key not in threat_groups:
                threat_groups[key] = {**t, "targets": []}
            threat_groups[key]["targets"].append(t["target"])

        lines.append("  THREATS (enemy STAB super-effective vs your team):")
        for _key, t in threat_groups.items():
            targets = ", ".join(dict.fromkeys(t["targets"]))  # unique, ordered
            eff = t["effectiveness"]
            lines.append(
                f"    {t['trainer']}'s {t['pokemon']} Lv{t['level']}: "
                f"{t['type']} ({eff}x) -> {targets}"
            )
        lines.append("")
    else:
        lines.append("  No STAB super-effective threats against your team.")
        lines.append("")

    if s.get("notes"):
        lines.append(f"  Notes: {s['notes']}")
        lines.append("")

    return "\n".join(lines)
