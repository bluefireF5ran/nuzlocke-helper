"""EXP advisor — level cap awareness and grinding guidance."""

from analysis.types import ExpEntry
from core.pokemon_data import SPECIES_DATA, exp_for_level


def analyze_exp(party, level_cap) -> list[ExpEntry]:
    """Analyze EXP status of each party mon relative to the level cap.

    Returns list of dicts sorted by urgency (most underleveled first):
      {species, level, exp, exp_next, exp_to_next, exp_to_cap,
       pct_to_next, at_cap, over_cap, headroom}
    """
    results = []
    for mon in party:
        if mon.get("is_egg"):
            continue
        sp = mon["species"]
        level = mon["level"]
        exp = mon.get("exp", 0)

        exp_current_level = exp_for_level(sp, level)
        exp_next_level = exp_for_level(sp, level + 1) if level < 100 else exp
        exp_to_next = max(0, exp_next_level - exp)
        exp_total_next = max(1, exp_next_level - exp_current_level)
        pct = min(100.0, (exp - exp_current_level) / exp_total_next * 100) if exp_total_next > 0 else 100.0

        exp_at_cap = exp_for_level(sp, level_cap)
        exp_to_cap = max(0, exp_at_cap - exp)

        at_cap = level >= level_cap
        over_cap = level > level_cap

        # Headroom: how many levels until cap
        headroom = max(0, level_cap - level)

        results.append({
            "species": sp,
            "level": level,
            "exp": exp,
            "exp_next": exp_next_level,
            "exp_to_next": exp_to_next,
            "exp_to_cap": exp_to_cap,
            "pct_to_next": round(pct, 1),
            "at_cap": at_cap,
            "over_cap": over_cap,
            "headroom": headroom,
        })

    results.sort(key=lambda r: (-r["headroom"], r["pct_to_next"]))
    return results


def format_exp_advisor(analysis, level_cap):
    """Format EXP advisor for terminal display."""
    lines = []
    lines.append("")
    lines.append(f"{'=' * 58}")
    lines.append(f"  EXP ADVISOR — Level Cap: {level_cap}")
    lines.append(f"{'=' * 58}")

    if not analysis:
        lines.append("  (No Pokemon to analyze)")
        lines.append(f"{'=' * 58}")
        return "\n".join(lines)

    bar_width = 15

    for mon in analysis:
        sp = mon["species"]
        lv = mon["level"]
        headroom = mon["headroom"]
        pct = mon["pct_to_next"]

        if mon["over_cap"]:
            tag = " OVER CAP!"
        elif mon["at_cap"]:
            tag = " AT CAP"
        elif headroom <= 1:
            tag = " CLOSE"
        else:
            tag = ""

        # Progress bar for current level
        filled = int(pct / 100 * bar_width)
        bar = "#" * filled + "." * (bar_width - filled)

        lines.append(f"\n  {sp} Lv.{lv}{tag}")
        lines.append(f"    EXP to next level: {mon['exp_to_next']:,}  [{bar}] {pct:.0f}%")

        if not mon["at_cap"]:
            lines.append(f"    EXP to cap (Lv.{level_cap}): {mon['exp_to_cap']:,}  ({headroom} levels)")
        else:
            lines.append(f"    At or above level cap — do not grind")

    # Summary
    underleveled = [m for m in analysis if m["headroom"] >= 2]
    close = [m for m in analysis if m["headroom"] == 1]
    capped = [m for m in analysis if m["at_cap"]]

    lines.append("")
    if underleveled:
        names = ", ".join(f"{m['species']} ({m['headroom']})" for m in underleveled)
        lines.append(f"  Need grinding: {names}")
    if close:
        names = ", ".join(m["species"] for m in close)
        lines.append(f"  Almost capped: {names}")
    if capped:
        names = ", ".join(m["species"] for m in capped)
        lines.append(f"  At/over cap: {names}")

    lines.append(f"{'=' * 58}")
    return "\n".join(lines)
