"""Capture analysis and terminal formatting."""

from analysis.types import CaptureResult
from core.game_data import SPECIES_DATA, CATCH_RATES, calc_stat
from bridge.smogon_bridge_client import call_smogon_bridge

STATUS_CATCH_MOD = {
    "sleep": 2.0, "freeze": 2.0,
    "paralyze": 1.5, "burn": 1.5, "poison": 1.5,
}

# Gen 3 crit multiplier (used for crit-kill safety analysis)
GEN3_CRIT_MULT = 2.0

# False Swipe and similar "can't kill" moves
FALSE_SWIPE_MOVES = {"False Swipe", "Hold Back", "Nature's Madness"}

BALL_DATA = {
    "Poke Ball": 1.0,
    "Great Ball": 1.5,
    "Ultra Ball": 2.0,
    "Net Ball": 3.0,
    "Nest Ball": 3.0,
    "Repeat Ball": 3.0,
    "Timer Ball": 1.0,   # Base; actual modifier scales with turns (see timer_ball_mod)
    "Dive Ball": 3.5,    # 3.5x when surfing/diving (Gen 3)
    "Luxury Ball": 1.0,  # No catch bonus, only friendship
    "Premier Ball": 1.0, # Same as Poke Ball
    "Master Ball": 255,  # Guaranteed
}


def timer_ball_mod(turns):
    """Gen 3 Timer Ball: +1x per 10 turns, caps at 4x after 40 turns."""
    return min(4.0, 1.0 + (turns // 10))

CATCH_STATUS_MOVES = {
    "Spore": ("sleep", 100, "Best sleep move - 100% acc"),
    "Sleep Powder": ("sleep", 75, "75% accuracy sleep"),
    "Hypnosis": ("sleep", 60, "60% accuracy sleep"),
    "Sing": ("sleep", 55, "55% accuracy sleep"),
    "Lovely Kiss": ("sleep", 75, "75% accuracy sleep"),
    "Grass Whistle": ("sleep", 55, "55% accuracy sleep"),
    "Yawn": ("sleep", 999, "Causes sleep next turn - target may attack/flee"),
    "Thunder Wave": ("paralyze", 100, "100% accuracy paralysis"),
    "Stun Spore": ("paralyze", 75, "75% accuracy paralysis"),
    "Glare": ("paralyze", 75, "75% accuracy paralysis"),
    "Will-O-Wisp": ("burn", 75, "75% accuracy burn"),
    "Toxic": ("poison", 85, "Badly poisons - but any poison works for catch rate"),
    "Poison Powder": ("poison", 75, "75% accuracy poison"),
    "Poison Gas": ("poison", 55, "55% accuracy poison"),
}


def gen3_catch_probability(max_hp, current_hp, catch_rate, ball_mod=1.0, status_mod=1.0):
    """Compute Gen 3 catch probability."""
    import math
    if current_hp < 1:
        current_hp = 1

    a = ((3 * max_hp - 2 * current_hp) * catch_rate * ball_mod) / (3 * max_hp)
    a *= status_mod
    a = min(a, 255)

    if a >= 255:
        return 1.0, True

    if a <= 0:
        return 0.0, False

    b = 1048560 / math.sqrt(math.sqrt(16711680 / a))
    p = (b / 65536) ** 4
    return min(p, 1.0), False


def compute_wild_hp(species, level):
    """Compute max HP for a wild mon."""
    sp = SPECIES_DATA.get(species)
    if not sp:
        return None
    base_hp = sp[1][0]
    hp_max = calc_stat(base_hp, 31, 0, level, is_hp=True)
    hp_min = calc_stat(base_hp, 0, 0, level, is_hp=True)
    hp_avg = calc_stat(base_hp, 15, 0, level, is_hp=True)
    return {"min": hp_min, "max": hp_max, "avg": hp_avg}


def analyze_capture(party, target_species, target_level, balls=None, turns=0) -> CaptureResult:
    """Analyze how to safely catch a wild Pokemon.

    Parameters
    ----------
    turns : int
        Approximate turn count for Timer Ball calculation (default 0).
    """
    sp = SPECIES_DATA.get(target_species)
    if not sp:
        return {"error": f"Unknown species: {target_species}"}

    catch_rate = CATCH_RATES.get(target_species, 100)
    types = sp[0]
    hp_data = compute_wild_hp(target_species, target_level)
    if not hp_data:
        return {"error": f"Cannot compute HP for {target_species}"}

    if balls is None:
        balls = {"Poke Ball": 5}

    target_smogon = {
        "species": target_species,
        "level": target_level,
        "nature": "Hardy",
        "ability": sp[2][0] if sp[2] else "",
        "item": "",
        "ivs": {"HP": 31, "Atk": 31, "Def": 31, "SpA": 31, "SpD": 31, "Spd": 31},
        "evs": {"HP": 0, "Atk": 0, "Def": 0, "SpA": 0, "SpD": 0, "Spd": 0},
        "moves": [],
    }

    smogon_party = []
    for mon in party:
        if mon.get("is_egg"):
            continue
        raw_moves = mon.get("moves", [])
        moves = []
        for m in raw_moves:
            if isinstance(m, str):
                name = m.split("(")[0].strip()
                if name and name != "(none)" and name != "---":
                    moves.append(name)
        smogon_party.append({
            "species": mon["species"],
            "level": mon["level"],
            "nature": mon.get("nature", "Hardy"),
            "ability": mon.get("ability", ""),
            "item": mon.get("item", ""),
            "ivs": mon.get("ivs", {}),
            "evs": mon.get("evs", {}),
            "moves": moves,
        })

    if not smogon_party:
        return {"error": "No valid party Pokemon"}

    bridge_result = call_smogon_bridge({
        "mode": "batch",
        "party": smogon_party,
        "boss_team": [target_smogon],
    })

    if "error" in bridge_result:
        return bridge_result

    matchups = bridge_result["matchups"]
    target_key = f"{target_species}_Lv{target_level}"

    weaken_options = []
    status_options = []
    false_swipe_users = []  # Track who has False Swipe

    for p_mon in smogon_party:
        p_species = p_mon["species"]
        m_data = matchups.get(p_species, {}).get(target_key)
        if not m_data:
            continue

        for out in m_data.get("outgoing", []):
            move_name = out["move"]
            dmg_min = out["damage_range"][0]
            dmg_max = out["damage_range"][1]
            pct_min = out["pct_range"][0]
            pct_max = out["pct_range"][1]
            if dmg_max == 0:
                continue

            is_false_swipe = move_name in FALSE_SWIPE_MOVES

            # Standard kill checks (normal damage)
            can_kill = pct_max >= 100.0 and not is_false_swipe
            always_kills = pct_min >= 100.0 and not is_false_swipe

            # Crit-aware kill check: a crit multiplies damage by GEN3_CRIT_MULT (2.0)
            # Crit damage = base * 2, so pct_crit_max = pct_max * 2
            pct_crit_max = pct_max * GEN3_CRIT_MULT
            crit_can_kill = pct_crit_max >= 100.0 and not is_false_swipe

            # HP after for both IV scenarios (max HP=31 vs min HP=0)
            # dmg is absolute, so hp_after depends on which HP estimate we use
            hp_after_max_iv = max(0, hp_data["max"] - dmg_min)  # best case: high HP, low roll
            hp_after_min_iv = max(0, hp_data["min"] - dmg_max)  # worst case: low HP, high roll

            weaken_options.append({
                "player": p_species,
                "move": move_name,
                "damage": [dmg_min, dmg_max],
                "pct": [pct_min, pct_max],
                "desc": out["desc"],
                "hp_after": [hp_after_min_iv, hp_after_max_iv],
                "hp_after_max_iv": [max(0, hp_data["max"] - dmg_max), max(0, hp_data["max"] - dmg_min)],
                "hp_after_min_iv": [max(0, hp_data["min"] - dmg_max), max(0, hp_data["min"] - dmg_min)],
                "kills": always_kills,
                "can_kill": can_kill,
                "crit_can_kill": crit_can_kill and not can_kill,  # only flag if non-crit is safe
                "safe": not can_kill and not crit_can_kill,
                "false_swipe": is_false_swipe,
            })

            if is_false_swipe:
                false_swipe_users.append({
                    "player": p_species,
                    "move": move_name,
                    "damage": [dmg_min, dmg_max],
                    "pct": [pct_min, pct_max],
                })

        for move_name in p_mon["moves"]:
            if move_name in CATCH_STATUS_MOVES:
                status, acc, desc = CATCH_STATUS_MOVES[move_name]
                status_options.append({
                    "player": p_species,
                    "move": move_name,
                    "status": status,
                    "accuracy": acc,
                    "desc": desc,
                    "catch_mod": STATUS_CATCH_MOD[status],
                })

    # Sort: False Swipe first, then safe moves, then crit-unsafe, then killers
    def _weaken_sort_key(w):
        if w["false_swipe"]:
            return (0, -w["pct"][1])   # False Swipe first, higher damage better
        if w["kills"]:
            return (3, 0)              # Always kills last
        if w["can_kill"]:
            return (2, 0)              # Can kill second-to-last
        if w["crit_can_kill"]:
            return (1, 0)              # Crit can kill after safe
        return (0, -w["pct"][1])       # Safe moves, prefer higher damage

    weaken_options.sort(key=_weaken_sort_key)

    status_priority = {"sleep": 0, "freeze": 0, "paralyze": 1, "burn": 2, "poison": 2}
    status_options.sort(key=lambda s: (status_priority.get(s["status"], 3), -s["accuracy"]))

    catch_table = []
    hp_thresholds = [1.0, 0.5, 0.25, 0.1, 0.04]
    labels = ["Full HP", "50% HP", "25% HP", "10% HP", "1 HP"]

    for frac, label in zip(hp_thresholds, labels):
        current_hp = max(1, int(hp_data["max"] * frac))
        if label == "1 HP":
            current_hp = 1

        row = {"label": label, "hp": current_hp, "balls": {}}
        for ball_name, count in balls.items():
            ball_mod = BALL_DATA.get(ball_name, 1.0)
            if ball_name == "Net Ball":
                ball_mod = 3.0 if ("Water" in types or "Bug" in types) else 1.0
            elif ball_name == "Nest Ball":
                ball_mod = max(1.0, (40 - target_level) / 10)
            elif ball_name == "Timer Ball":
                ball_mod = timer_ball_mod(turns)

            p_none, g_none = gen3_catch_probability(hp_data["max"], current_hp, catch_rate, ball_mod, 1.0)
            p_sleep, g_sleep = gen3_catch_probability(hp_data["max"], current_hp, catch_rate, ball_mod, 2.0)
            p_para, g_para = gen3_catch_probability(hp_data["max"], current_hp, catch_rate, ball_mod, 1.5)

            def prob_within(p1, n):
                if p1 >= 1.0:
                    return 1.0
                return 1.0 - (1.0 - p1) ** n

            ball_info = {
                "per_throw": {"none": p_none, "sleep": p_sleep, "para": p_para},
                "guaranteed": {"none": g_none, "sleep": g_sleep, "para": g_para},
                "within_n": {
                    "none": prob_within(p_none, count),
                    "sleep": prob_within(p_sleep, count),
                    "para": prob_within(p_para, count),
                },
                "count": count,
            }
            if ball_name == "Timer Ball":
                ball_info["timer_ball_mod"] = ball_mod
            row["balls"][ball_name] = ball_info
        catch_table.append(row)

    # Also compute catch table for average-IV HP (more realistic for wild mons)
    catch_table_avg = []
    for frac, label in zip(hp_thresholds, labels):
        current_hp = max(1, int(hp_data["avg"] * frac))
        if label == "1 HP":
            current_hp = 1

        row = {"label": label, "hp": current_hp, "balls": {}}
        for ball_name, count in balls.items():
            ball_mod = BALL_DATA.get(ball_name, 1.0)
            if ball_name == "Net Ball":
                ball_mod = 3.0 if ("Water" in types or "Bug" in types) else 1.0
            elif ball_name == "Nest Ball":
                ball_mod = max(1.0, (40 - target_level) / 10)
            elif ball_name == "Timer Ball":
                ball_mod = timer_ball_mod(turns)

            p_none, g_none = gen3_catch_probability(hp_data["avg"], current_hp, catch_rate, ball_mod, 1.0)
            p_sleep, g_sleep = gen3_catch_probability(hp_data["avg"], current_hp, catch_rate, ball_mod, 2.0)
            p_para, g_para = gen3_catch_probability(hp_data["avg"], current_hp, catch_rate, ball_mod, 1.5)

            def prob_within_avg(p1, n):
                if p1 >= 1.0:
                    return 1.0
                return 1.0 - (1.0 - p1) ** n

            ball_info = {
                "per_throw": {"none": p_none, "sleep": p_sleep, "para": p_para},
                "guaranteed": {"none": g_none, "sleep": g_sleep, "para": g_para},
                "within_n": {
                    "none": prob_within_avg(p_none, count),
                    "sleep": prob_within_avg(p_sleep, count),
                    "para": prob_within_avg(p_para, count),
                },
                "count": count,
            }
            if ball_name == "Timer Ball":
                ball_info["timer_ball_mod"] = ball_mod
            row["balls"][ball_name] = ball_info
        catch_table_avg.append(row)

    timer_ball_multiplier = timer_ball_mod(turns)
    return {
        "target": target_species,
        "target_level": target_level,
        "target_types": types,
        "catch_rate": catch_rate,
        "hp_range": hp_data,
        "balls": balls,
        "turns": turns,
        "timer_ball_multiplier": timer_ball_multiplier,
        "weaken_options": weaken_options,
        "status_options": status_options,
        "catch_table": catch_table,
        "catch_table_avg": catch_table_avg,
        "false_swipe_users": false_swipe_users,
        "speed_tiers": bridge_result.get("speed_tiers", []),
    }


def format_capture(analysis):
    """Format capture analysis for terminal display."""
    if "error" in analysis:
        return f"\n  Error: {analysis['error']}\n"

    lines = []
    target = analysis["target"]
    level = analysis["target_level"]
    types = "/".join(analysis["target_types"])
    cr = analysis["catch_rate"]
    hp = analysis["hp_range"]

    lines.append("")
    lines.append(f"{'=' * 64}")
    lines.append(f"  CAPTURE HELPER: {target} Lv.{level}")
    lines.append(f"  Type: {types} | Catch Rate: {cr}/255 | HP: {hp['min']}-{hp['max']}")
    lines.append(f"  Balls: {', '.join(f'{v}x {k}' for k, v in analysis['balls'].items())}")
    lines.append(f"{'=' * 64}")

    # False Swipe alert
    false_swipe = analysis.get("false_swipe_users", [])
    if false_swipe:
        lines.append("")
        lines.append("*** FALSE SWIPE AVAILABLE ***")
        for fs in false_swipe:
            lines.append(f"  {fs['player']} knows {fs['move']} ({fs['pct'][0]:.1f}-{fs['pct'][1]:.1f}% damage)")
            lines.append(f"     CANNOT kill - ideal for weakening!")

    speed_data = analysis.get("speed_tiers", [])
    if speed_data:
        lines.append("")
        lines.append("--- SPEED ---")
        for t in speed_data:
            tag = "YOU " if t["side"] == "player" else "WILD"
            lines.append(f"  {t['speed']:>3} Spe - {t['name']} Lv.{t['level']} [{tag}]")

    status = analysis["status_options"]
    if status:
        lines.append("")
        lines.append("--- STATUS MOVES (for catching) ---")
        seen = set()
        for s in status:
            key = (s["player"], s["move"])
            if key in seen:
                continue
            seen.add(key)
            mod_str = f"x{s['catch_mod']:.1f} catch rate"
            acc = f"{s['accuracy']}%" if s['accuracy'] < 999 else "-"
            lines.append(f"  {s['player']}: {s['move']} ({s['status']}) - {acc} acc - {mod_str}")
            lines.append(f"     {s['desc']}")
    else:
        lines.append("")
        lines.append("--- STATUS MOVES ---")
        lines.append("  No status moves in your team.")

    weaken = analysis["weaken_options"]
    if weaken:
        lines.append("")
        lines.append("--- WEAKENING MOVES (damage to target) ---")
        lines.append("  [HP range accounts for wild IV variance: min HP(IV=0) to max HP(IV=31)]")
        shown = 0
        for w in weaken:
            if shown >= 10:
                break
            if w.get("false_swipe"):
                tag = f"FALSE SWIPE -> leaves 1 HP (CANNOT KILL)"
            elif w["kills"]:
                tag = "ALWAYS KILLS"
            elif w["can_kill"]:
                tag = "CAN KILL on high roll"
            elif w.get("crit_can_kill"):
                crit_pct = w["pct"][1] * GEN3_CRIT_MULT
                tag = f"CRIT CAN KILL ({crit_pct:.0f}% on crit) -> otherwise leaves {w['hp_after'][0]}-{w['hp_after'][1]} HP"
            else:
                tag = f"SAFE (even crits won't kill) -> leaves {w['hp_after'][0]}-{w['hp_after'][1]} HP"
            lines.append(f"  {w['player']}: {w['move']} - {w['pct'][0]:.1f}-{w['pct'][1]:.1f}% - {tag}")
            lines.append(f"     {w['desc']}")
            shown += 1

    lines.append("")
    lines.append("--- CATCH PROBABILITY TABLE ---")

    ball_names = list(analysis["balls"].keys())
    for ball_name in ball_names:
        count = analysis["balls"][ball_name]
        lines.append("")
        lines.append(f"  {ball_name} (x{count}):")
        lines.append(f"  {'HP Level':<12} {'No Status':>12} {'Paralyzed':>12} {'Asleep':>12}")
        lines.append(f"  {'-' * 50}")

        for row in analysis["catch_table"]:
            bd = row["balls"].get(ball_name)
            if not bd:
                continue

            def fmt_pct(p, guaranteed):
                if guaranteed:
                    return "GUARANTEED"
                return f"{p * 100:.1f}%"

            p_none = fmt_pct(bd["per_throw"]["none"], bd["guaranteed"]["none"])
            p_para = fmt_pct(bd["per_throw"]["para"], bd["guaranteed"]["para"])
            p_sleep = fmt_pct(bd["per_throw"]["sleep"], bd["guaranteed"]["sleep"])

            lines.append(f"  {row['label']:<12} {p_none:>12} {p_para:>12} {p_sleep:>12}")

    lines.append("")
    lines.append(f"{'=' * 64}")
    return "\n".join(lines)
