"""Formatting helpers for battle analysis output."""

import re

from core.game_data import MOVE_EFFECTS


def _shorten_calc(desc):
    """Shorten a Smogon calc description to concise format.

    Input:  'Lvl 43 0 SpA 23 IVs Mr. Mime Psychic vs. Lvl 37 0 HP / 0 SpD Koffing: 180-212 (204.5 - 240.9%) -- guaranteed OHKO'
    Output: 'Mr. Mime Psychic -> Koffing: OHKO! (204-240%)'
    """
    if not desc:
        return ""
    # Step 1: Strip stat/EV/IV annotations from both sides
    text = re.sub(r'Lvl\s+\d+\s+', '', desc)
    # Remove stat+IV blocks: "0 SpA 23 IVs " or "0+ Atk " or "21+ Def 16 IVs "
    text = re.sub(r'\d+[+-]?\s+(?:HP|Atk|Def|SpA|SpD|Spe)(?:\s+\d+\s*IVs?)?\s*', '', text)
    # Remove stray slashes from "HP / Def" style blocks
    text = re.sub(r'\s*/\s*', ' ', text)
    # Collapse multiple spaces
    text = re.sub(r'\s+', ' ', text).strip()

    # Step 2: Parse "Attacker Move vs. Defender: min-max (pct%) [-- verdict]"
    m = re.match(
        r'(.+?)\s+vs\.\s+(.+?):\s+(\d+)-(\d+)\s+'
        r'\((\d+\.?\d*)\s*-\s*(\d+\.?\d*)%\)'
        r'(?:\s*--\s*(.+))?',
        text
    )
    if m:
        atk_move = m.group(1).strip()
        defender = m.group(2).strip()
        pct_lo = float(m.group(5))
        pct_hi = float(m.group(6))
        verdict_raw = (m.group(7) or "").strip()

        # Compact verdict
        if verdict_raw:
            vl = verdict_raw.lower()
            if 'guaranteed' in vl:
                for tag in ('ohko', '2hko', '3hko', '4hko'):
                    if tag in vl:
                        vk = f"{tag.upper()}!"
                        break
                else:
                    vk = verdict_raw
            elif 'chance to' in vl:
                m2 = re.match(r'([\d.]+)%\s+chance to\s+(\w+)', vl)
                vk = f"{m2.group(1)}% {m2.group(2).upper()}" if m2 else verdict_raw
            else:
                vk = verdict_raw
            return f"{atk_move} -> {defender}: {vk} ({pct_lo:.0f}-{pct_hi:.0f}%)"
        else:
            return f"{atk_move} -> {defender}: ({pct_lo:.0f}-{pct_hi:.0f}%)"

    return text  # fallback: stat-stripped text


def _ai_matchup_notes(m):
    """Generate concise AI behavior notes for a matchup."""
    notes = []
    incoming = m.get("incoming", [])
    if not incoming:
        return notes
    for entry in incoming:
        if entry.get("error") or entry["damage_range"][1] > 0:
            continue
        mname = entry["move"]
        effect = MOVE_EFFECTS.get(mname)
        if not effect:
            continue
        cat = effect.get("category")
        if cat == "status" and effect.get("effect") == "sleep":
            notes.append(f"SLEEP: {mname} - FRLG AI highly encourages sleep")
        elif cat == "status" and effect.get("effect") == "paralysis" and m.get("player_faster"):
            notes.append(f"PARA: {mname} - FRLG AI encourages (you are faster)")
        elif cat == "setup":
            boosts = effect.get("boosts", {})
            off = {k: v for k, v in boosts.items() if k in ("atk", "spa") and v > 0}
            if off:
                parts = [f"+{v}{k.upper()}" for k, v in boosts.items() if v > 0]
                notes.append(f"SETUP: {mname} ({'/'.join(parts)}) if it cannot KO")
        elif cat == "healing":
            notes.append(f"HEAL: {mname} - extends fight when low")
        elif cat == "screen":
            halves = effect.get("halves", "?")
            notes.append(f"SCREEN: {mname} (halves {halves})")
    return notes


def _annotate_move(move_name):
    """Return a short annotation for a boss move, or None if plain damaging."""
    effect = MOVE_EFFECTS.get(move_name)
    if not effect:
        return None
    cat = effect.get("category")
    if cat == "setup":
        boosts = effect.get("boosts", {})
        parts = [f"+{v}{k.upper()}" for k, v in boosts.items() if v > 0]
        return f"setup: {'/'.join(parts)}" if parts else "setup"
    if cat == "status":
        return effect.get("effect", "status")
    if cat == "healing":
        return "heal"
    if cat == "screen":
        return f"screen:{effect.get('halves', '?')}"
    if cat == "evasion":
        return "evasion"
    if cat == "debuff":
        tgt = effect.get("target_boosts", {})
        parts = [f"{v}{k.upper()}" for k, v in tgt.items()]
        return f"debuff: {'/'.join(parts)}" if parts else "debuff"
    if cat == "phazing":
        return "phazing"
    return cat


def format_analysis(analysis: dict, show_matchups: bool = False,
                    show_team: bool = False, show_speed: bool = False,
                    coverage_warnings: list = None, tm_suggestions: list = None) -> str:
    """Format the full analysis for terminal display."""
    if "error" in analysis:
        return f"\n  Error: {analysis['error']}\n"

    lines = []
    boss = analysis["boss_name"]
    cap = analysis["level_cap"]

    lines.append("")
    lines.append(f"{'=' * 64}")
    doubles_tag = " [DOUBLES]" if analysis.get("doubles") else ""
    lines.append(f"  NUZLOCKE BATTLE ANALYZER: vs {boss}{doubles_tag}")
    lines.append(f"  Level Cap: {cap}")
    lines.append(f"{'=' * 64}")

    # ── Battle Summary (verdict + key warnings + plan overview) ──
    plans = analysis.get("plan", [])
    threats = analysis.get("status_threats", [])
    if plans:
        best = plans[0]
        deaths = best["deaths"]
        risk = best["max_death_risk"]
        crit_risk = best.get("has_crit_risk", False)
        if deaths == 0 and risk == 0 and not crit_risk:
            verdict = "DEATHLESS -- all plans are safe"
        elif deaths == 0 and risk == 0 and crit_risk:
            verdict = "DEATHLESS -- safe (crit risk exists)"
        elif deaths == 0 and risk > 0:
            verdict = f"WINNABLE -- best plan has {risk:.0f}% death risk"
        else:
            verdict = f"DANGEROUS -- best plan expects {deaths} death(s)"
        lines.append(f"\n  VERDICT: {verdict}")

        # Key warnings
        high_threats = [t for t in threats if t["priority"] == "HIGH"]
        if high_threats:
            warn_parts = [f"{t['boss']} {t['move']}" for t in high_threats[:3]]
            lines.append(f"  WATCH OUT: {', '.join(warn_parts)}")

        # Quick plan summary
        lines.append(f"\n  QUICK PLAN: Lead {best['lead']}")
        for step in best["steps"]:
            if step["action"] in ("switch", "pivot_bait", "pivot_switch"):
                continue
            marker = ""
            if "RISKY" in step.get("action", ""):
                marker = " [RISKY]"
            elif "DEATH" in step.get("action", ""):
                marker = " [DEATH]"
            elif step.get("crit_kills"):
                marker = " [CRIT KO]"
            elif "tag_chip" in step.get("action", ""):
                marker = " [TAG]"
            elif "tag_finish" in step.get("action", ""):
                continue
            p = step["player"]
            b = step["boss"]
            hp = step.get("hp_after", ["?", "?"])
            if step["action"] == "tag_chip":
                lines.append(f"    {p} chips {b}{marker}")
            else:
                lines.append(f"    {p} -> {b}: HP {hp[0]}-{hp[1]}{marker}")

    # ── YOUR TEAM (optional, hidden by default) ──
    if not show_team:
        lines.append("")
        lines.append("--- YOUR TEAM hidden (use -team to show) ---")
    else:
        lines.append("")
        lines.append("--- YOUR TEAM (projected to cap) ---")
        for p in analysis["party"]:
            evo = f" (<- {p['original']})" if p["evolved"] else ""
            pc_tag = " [PC]" if p.get("from_pc") else ""
            types = "/".join(p["types"])
            lines.append(f"  {p['species']}{evo} Lv.{p['level']} [{types}]{pc_tag}")
            moves_str = ", ".join(p["moves"]) if p["moves"] else "(no moves)"
            lines.append(f"    Moves: {moves_str}")
            if p.get("nature") and p["nature"] != "Hardy":
                lines.append(f"    Nature: {p['nature']} | Ability: {p.get('ability', '?')}")

    lines.append("")
    lines.append(f"--- {boss.upper()}'S TEAM ---")
    for b in analysis["boss_team"]:
        types = "/".join(b["types"]) if b["types"] else "?"
        lines.append(f"  {b['species']} Lv.{b['level']} [{types}]")
        moves = b.get("moves", [])
        annotated = []
        for mv in moves:
            ann = _annotate_move(mv)
            annotated.append(f"{mv} [{ann}]" if ann else mv)
        lines.append(f"    Moves: {', '.join(annotated)}")

    # ── Roster (compact: 6 picks + up to 2 extras) ──
    roster = analysis.get("roster", [])
    bench = analysis.get("bench", [])
    matchups = analysis["matchups"]
    if roster:
        lines.append("")
        lines.append("--- ROSTER (bring these) ---")
        for p in roster:
            evo = f" (<- {p['original']})" if p["evolved"] else ""
            pc_tag = " [PC] SWAP IN" if p.get("from_pc") else ""
            # Compute role summary
            safes = 0
            riskys = 0
            pivot_for = []
            for b_mon in analysis["boss_team"]:
                bk = f"{b_mon['species']}_Lv{b_mon['level']}"
                m = matchups.get(p["species"], {}).get(bk)
                if m:
                    if m.get("can_solo_safely"):
                        safes += 1
                    elif m.get("can_solo_risky"):
                        riskys += 1
                    elif m.get("switch_in_damage", [0, 0])[1] < m.get("player_hp", 999) * 0.4:
                        pivot_for.append(b_mon["species"])
            tags = []
            if safes:
                tags.append(f"{safes} safe")
            if riskys:
                tags.append(f"{riskys} risky")
            if not safes and not riskys and pivot_for:
                tags.append(f"pivot vs {'/'.join(pivot_for[:2])}")
            summary = f" ({', '.join(tags)})" if tags else ""
            lines.append(f"  {p['species']}{evo}{summary}{pc_tag}")

        # Show up to 2 useful extras from bench
        if bench:
            extras = []
            for p in bench:
                safe_count = 0
                for b_mon in analysis["boss_team"]:
                    bk = f"{b_mon['species']}_Lv{b_mon['level']}"
                    m = matchups.get(p["species"], {}).get(bk)
                    if m and m.get("can_solo_safely"):
                        safe_count += 1
                if safe_count > 0:
                    extras.append((p, safe_count))
            extras.sort(key=lambda x: -x[1])
            for p, sc in extras[:2]:
                evo = f" (<- {p['original']})" if p["evolved"] else ""
                pc_tag = " [PC]" if p.get("from_pc") else ""
                lines.append(f"  ALT: {p['species']}{evo} ({sc} safe){pc_tag}")

    # ── Speed Tiers (optional, hidden by default) ──
    if not show_speed:
        lines.append("")
        lines.append("--- SPEED TIERS hidden (use -st to show) ---")
    else:
        roster_names = {p["species"] for p in roster} if roster else {p["species"] for p in analysis["party"]}
        boss_names = {b["species"] for b in analysis["boss_team"]}
        lines.append("")
        lines.append("--- SPEED TIERS (roster + boss) ---")
        for t in analysis["speed_tiers"]:
            if t["side"] == "player" and t["name"] not in roster_names:
                continue
            tag = "YOU " if t["side"] == "player" else "BOSS"
            lines.append(f"  {t['speed']:>3} Spe - {t['name']} Lv.{t['level']} [{tag}]")

    # ── Matchup Matrix (optional) ──
    if not show_matchups:
        lines.append("")
        lines.append("--- MATCHUP MATRIX hidden (use -mu to show) ---")
    else:
        lines.append("")
        lines.append("--- MATCHUP MATRIX ---")

    if show_matchups:
        for b in analysis["boss_team"]:
            b_key = f"{b['species']}_Lv{b['level']}"
            b_types = "/".join(b["types"]) if b["types"] else "?"
            lines.append(f"\n  vs {b['species']} Lv.{b['level']} [{b_types}]:")

            results = []
            for p in analysis["party"]:
                m = matchups.get(p["species"], {}).get(b_key)
                if m:
                    results.append((p["species"], m))

            results.sort(key=lambda x: (
                0 if x[1]["can_solo_safely"] else 1 if x[1]["can_solo_risky"] else 2,
                -x[1]["hp_remaining"][0],
            ))

            for p_name, m in results:
                if m["can_solo_safely"]:
                    tag = "SAFE"
                elif m["can_solo_risky"]:
                    tag = "RISKY"
                else:
                    tag = "LOSE"

                faster = "you first" if m["player_faster"] else "boss first"
                lines.append(f"    {tag} {p_name} ({faster})")

                best_out = m.get("best_outgoing")
                worst_in = m.get("worst_incoming")
                if best_out:
                    lines.append(f"         -> {_shorten_calc(best_out['desc'])}")
                    lines.append(f"         KO in {m['turns_to_ko_boss'][0]}-{m['turns_to_ko_boss'][1]} turns")
                if worst_in:
                    lines.append(f"         <- {_shorten_calc(worst_in['desc'])}")
                    lines.append(f"         Boss KOs you in {m['boss_turns_to_ko_player'][0]}-{m['boss_turns_to_ko_player'][1]} turns")
                lines.append(f"         HP remaining: {m['hp_remaining'][0]}-{m['hp_remaining'][1]}")
                sw = m.get("switch_in_damage", [0, 0])
                if sw[1] > 0:
                    hp_after_switch_worst = max(0, m['hp_remaining'][0] - sw[1])
                    hp_after_switch_best = max(0, m['hp_remaining'][1] - sw[0])
                    lines.append(f"         Switch cost: -{sw[0]} to -{sw[1]} HP -> {hp_after_switch_worst}-{hp_after_switch_best} after")
                ai_notes = _ai_matchup_notes(m)
                for note in ai_notes:
                    lines.append(f"         {note}")

    # ── Status Threats ──
    if threats:
        lines.append("")
        lines.append("--- STATUS THREATS ---")
        for t in threats:
            lines.append(f"  [{t['priority']}] {t['boss']}: {t['move']} - {t['desc']}")

    # ── Battle Plans (concise format) ──
    if plans:
        lines.append("")
        lines.append("--- BATTLE PLANS ---")
        for i, plan in enumerate(plans[:3]):
            deaths = plan["deaths"]
            risk = plan["max_death_risk"]
            hp_lost = plan["total_hp_lost"]

            crit_flag = plan.get("has_crit_risk", False)
            if deaths == 0 and risk == 0 and not crit_flag:
                safety = "ZERO RISK"
            elif deaths == 0 and risk == 0 and crit_flag:
                safety = "CRIT RISK"
            elif deaths == 0 and risk > 0:
                safety = f"{risk:.0f}% death risk"
            else:
                safety = f"{deaths} DEATH(S)"

            lines.append(f"\n  Plan #{i+1}: Lead {plan['lead']} -- {safety} (HP lost: {hp_lost})")

            for step in plan["steps"]:
                if step["action"] == "switch":
                    dmg = step.get("switch_damage", [0, 0])
                    immune = step.get("immune_pivot", False)
                    if immune:
                        lines.append(f"    -> Switch {step['player']} (IMMUNE - free pivot)")
                    elif dmg[1] > 0:
                        lines.append(f"    -> Switch {step['player']} (takes {dmg[0]}-{dmg[1]} on entry)")
                    else:
                        lines.append(f"    -> Switch {step['player']}")
                elif step["action"] == "pivot_bait":
                    move = step.get("takes_move", "?")
                    dmg = step.get("takes_dmg", [0, 0])
                    lines.append(f"    PIVOT: {step['player']} baits {move} ({dmg[0]}-{dmg[1]} dmg)")
                elif step["action"] == "pivot_switch":
                    saved = step.get("hp_saved", 0)
                    lines.append(f"    -> {step['player']} enters (saved {saved} HP via pivot)")
                elif step["action"] == "tag_chip":
                    chip = step.get("chip_damage", [0, 0])
                    brem = step.get("boss_remaining", [0, 0])
                    lines.append(f"    TAG: {step['player']} chips {step['boss']} ({chip[0]}-{chip[1]} dmg, boss left: {brem[0]}-{brem[1]})")
                elif step["action"] == "tag_finish":
                    hp = step.get("hp_after", ["?", "?"])
                    lines.append(f"    -> {step['player']} finishes (HP after: {hp[0]}-{hp[1]})")
                elif "doubles" in step.get("action", ""):
                    marker = ""
                    if "DEATH" in step["action"]:
                        marker = " [DEATH]"
                    turn = step.get("turn", "?")
                    hp_str = f"HP {step['hp_after']}" if step.get("hp_after") else ""
                    action_label = "KO!" if step["action"] == "doubles_ko" else ""
                    out_desc = _shorten_calc(step.get("desc", ""))
                    lines.append(f"    T{turn}: {step['player']} vs {step['boss']}{marker} {action_label}{hp_str}")
                    if out_desc:
                        lines.append(f"      -> {out_desc}")
                elif "fight" in step["action"]:
                    marker = ""
                    if "RISKY" in step["action"]:
                        marker = " [RISKY]"
                    elif "DEATH" in step["action"]:
                        marker = " [DEATH]"
                    elif step.get("crit_kills"):
                        marker = " [CRIT KO]"
                    hp = step.get("hp_after", ["?", "?"])
                    out_desc = _shorten_calc(step.get("desc", ""))
                    in_desc = _shorten_calc(step.get("boss_move_desc", ""))
                    lines.append(f"    {step['player']} vs {step['boss']}{marker}: HP {hp[0]}-{hp[1]}")
                    if out_desc:
                        lines.append(f"      -> {out_desc}")
                    if in_desc:
                        lines.append(f"      <- {in_desc}")

    if coverage_warnings:
        lines.append("")
        lines.append("--- TEAM COVERAGE WARNINGS ---")
        for w in coverage_warnings:
            lines.append(f"  {w}")

    if tm_suggestions:
        lines.extend(tm_suggestions)

    lines.append("")
    lines.append(f"{'=' * 64}")
    return "\n".join(lines)
