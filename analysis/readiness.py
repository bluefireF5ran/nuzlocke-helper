"""Pre-boss readiness checklist — lightweight team assessment."""

from core.pokemon_data import SPECIES_DATA, MOVE_DATA, get_effectiveness
from core.game_data import BOSSES


def compute_readiness(party, boss_name, boss_data, boss_cache=None):
    """Return a list of checklist items assessing team readiness for a boss.

    Each item is a dict with:
        category: "levels" | "coverage" | "team"
        status:   "ok" | "warn" | "crit"
        label:    Short description
        detail:   Extra info (e.g. which mons are underleveled)
    """
    if not boss_data or not party:
        return []

    level_cap = boss_data["level_cap"]
    boss_team = boss_data.get("pokemon", [])
    checks = []

    # ── 1. Level cap enforcement (Hardcore rule) ────────────────────────────
    # pChal rule 3.1: Pokémon may not exceed next gym leader's ace level
    overleveled = []
    underleveled = []
    for m in party:
        if m.get("is_egg"):
            continue
        lvl = m.get("level", 0)
        if lvl > level_cap:
            overleveled.append((m["species"], lvl))
        else:
            gap = level_cap - lvl
            if gap >= 5:
                underleveled.append((m["species"], lvl, "crit"))
            elif gap >= 3:
                underleveled.append((m["species"], lvl, "warn"))

    # Over-level violations first (more critical than under-level)
    if overleveled:
        names = ", ".join(f"{sp} Lv{lv} (cap {level_cap})" for sp, lv in overleveled)
        checks.append({
            "category": "levels",
            "status": "crit",
            "label": f"⚠️ {len(overleveled)} mon{'s' if len(overleveled) != 1 else ''} OVER LEVEL CAP",
            "detail": f"{names} — Hardcore Rule: box until gym is beaten (pChal §3.2)",
        })

    if underleveled:
        worst = "crit" if any(s == "crit" for _, _, s in underleveled) else "warn"
        names = ", ".join(f"{sp} Lv{lv}" for sp, lv, _ in underleveled)
        checks.append({
            "category": "levels",
            "status": worst,
            "label": f"{len(underleveled)} mon{'s' if len(underleveled) != 1 else ''} underleveled",
            "detail": names,
        })
    elif not overleveled:
        checks.append({
            "category": "levels",
            "status": "ok",
            "label": "All mons within level cap",
            "detail": f"Cap: {level_cap}",
        })

    # ── 2. Team size ────────────────────────────────────────────────────────
    active = [m for m in party if not m.get("is_egg")]
    if len(active) < 6:
        checks.append({
            "category": "team",
            "status": "warn" if len(active) >= 4 else "crit",
            "label": f"Only {len(active)} party mon{'s' if len(active) != 1 else ''}",
            "detail": "Consider adding mons from PC for safer coverage",
        })

    # ── 3. Boss STAB types → defensive gaps ─────────────────────────────────
    # Collect the boss team's attacking types (from their STAB + move types)
    boss_atk_types = set()
    for bp in boss_team:
        for t in bp.get("types", []):
            boss_atk_types.add(t)
        for mv_name in bp.get("moves", []):
            md = MOVE_DATA.get(mv_name)
            if md and md[1] and md[1] > 0:  # damaging move
                boss_atk_types.add(md[0])

    # Check which boss attack types the party has no resist/immunity for
    party_mons = []
    for m in active:
        sp = SPECIES_DATA.get(m["species"])
        if sp:
            party_mons.append({"species": m["species"], "types": sp[0]})

    unresisted = []
    for atk_type in sorted(boss_atk_types):
        has_resist = False
        for pm in party_mons:
            eff = get_effectiveness(atk_type, pm["types"])
            if eff < 1:  # resists or immune
                has_resist = True
                break
        if not has_resist:
            unresisted.append(atk_type)

    if unresisted:
        checks.append({
            "category": "coverage",
            "status": "warn" if len(unresisted) <= 2 else "crit",
            "label": f"No resist for {', '.join(unresisted)}",
            "detail": f"{boss_name} uses these types and nobody resists them",
        })
    else:
        checks.append({
            "category": "coverage",
            "status": "ok",
            "label": "All boss attack types resisted",
            "detail": "",
        })

    # ── 4. Offensive coverage vs boss types ─────────────────────────────────
    boss_def_types = set()
    for bp in boss_team:
        for t in bp.get("types", []):
            boss_def_types.add(t)

    # Collect party move types
    party_move_types = set()
    for m in active:
        sp = SPECIES_DATA.get(m["species"])
        if sp:
            for t in sp[0]:
                party_move_types.add(t)
        for mv_name in m.get("moves", []):
            if not mv_name or mv_name == "(none)":
                continue
            md = MOVE_DATA.get(mv_name)
            if md and md[1] and md[1] > 0:
                party_move_types.add(md[0])

    uncovered = []
    for def_type in sorted(boss_def_types):
        can_hit_se = False
        for atk_type in party_move_types:
            if get_effectiveness(atk_type, [def_type]) > 1:
                can_hit_se = True
                break
        if not can_hit_se:
            uncovered.append(def_type)

    if uncovered:
        checks.append({
            "category": "coverage",
            "status": "warn",
            "label": f"Can't hit {', '.join(uncovered)} super-effectively",
            "detail": "Consider teaching coverage moves via TM/tutor",
        })

    # ── 5. Party mons with 4x weakness to boss attack types ────────────────
    vulnerable = []
    for pm in party_mons:
        for atk_type in boss_atk_types:
            eff = get_effectiveness(atk_type, pm["types"])
            if eff >= 4:
                vulnerable.append((pm["species"], atk_type))

    if vulnerable:
        details = ", ".join(f"{sp} (4x {t})" for sp, t in vulnerable)
        checks.append({
            "category": "team",
            "status": "crit",
            "label": f"{len(vulnerable)} mon{'s' if len(vulnerable) != 1 else ''} with 4x weakness",
            "detail": details,
        })

    # ── 6. Setup sweep detection (Knowledge Base §9, §15) ──────────────────
    # Detect if any team mon has a setup move + SE coverage after boosting
    _BIG_SETUP = {
        "Dragon Dance", "Quiver Dance", "Shell Smash",
        "Swords Dance", "Nasty Plot", "Calm Mind", "Curse",
    }
    _PIVOT_MOVES = {"U-turn", "Volt Switch", "Flip Turn", "Parting Shot"}
    _STALL_MOVES = {"Toxic", "Leech Seed", "Will-O-Wisp", "Substitute", "Protect"}
    _FACADE_USERS = set()  # filled below

    setup_candidates = []
    stall_candidates = []
    pivot_candidates = []
    for m in active:
        moves = set(mv for mv in m.get("moves", []) if mv and mv != "(none)")
        sp_data = SPECIES_DATA.get(m["species"])
        if not sp_data:
            continue
        mon_types = sp_data[0]

        # Setup sweep: has setup move + SE STAB vs any boss type
        setup_moves = moves & _BIG_SETUP
        if setup_moves:
            for stype in mon_types:
                for bt in boss_def_types:
                    if get_effectiveness(stype, [bt]) > 1:
                        setup_candidates.append(
                            (m["species"], next(iter(setup_moves)), stype, bt)
                        )
                        break

        # Stall: Toxic + (Leech Seed or Substitute or Protect)
        has_toxic = "Toxic" in moves
        has_stall_tool = moves & (_STALL_MOVES - {"Toxic"})
        if has_toxic and has_stall_tool:
            stall_candidates.append((m["species"], sorted(moves & _STALL_MOVES)))

        # Pivot: U-turn / Volt Switch / Flip Turn
        if moves & _PIVOT_MOVES:
            pivot_candidates.append((m["species"], next(iter(moves & _PIVOT_MOVES))))

        # Facade + self-status combo
        if "Facade" in moves:
            _FACADE_USERS.add(m["species"])

    if setup_candidates:
        descs = []
        for sp, smv, stype, bt in setup_candidates[:3]:
            descs.append(f"{sp}: {smv} → {stype} vs {bt}")
        checks.append({
            "category": "team",
            "status": "ok",
            "label": f"SETUP SWEEP detected ({len(setup_candidates)} candidate{'s' if len(setup_candidates) != 1 else ''})",
            "detail": "; ".join(descs),
        })

    if stall_candidates:
        names = ", ".join(f"{sp} ({', '.join(mvs)})" for sp, mvs in stall_candidates)
        checks.append({
            "category": "team",
            "status": "ok",
            "label": f"STALL available ({len(stall_candidates)} mon{'s' if len(stall_candidates) != 1 else ''})",
            "detail": names,
        })

    if pivot_candidates:
        names = ", ".join(f"{sp} ({mv})" for sp, mv in pivot_candidates)
        checks.append({
            "category": "team",
            "status": "ok",
            "label": f"PIVOT moves available ({len(pivot_candidates)} user{'s' if len(pivot_candidates) != 1 else ''})",
            "detail": names,
        })

    # ── 7. Pre-computed tier check ──────────────────────────────────────────
    if boss_cache:
        rankings = boss_cache.get("rankings", [])
        tier_lookup = {e["species"]: e["tier"] for e in rankings}
        bad_tier = []
        for m in active:
            tier = tier_lookup.get(m["species"])
            if tier in ("F",):
                bad_tier.append((m["species"], tier))
        if bad_tier:
            names = ", ".join(f"{sp} ({t}-tier)" for sp, t in bad_tier)
            checks.append({
                "category": "team",
                "status": "warn",
                "label": f"{len(bad_tier)} party mon{'s' if len(bad_tier) != 1 else ''} F-tier vs {boss_name}",
                "detail": names,
            })

    return checks
