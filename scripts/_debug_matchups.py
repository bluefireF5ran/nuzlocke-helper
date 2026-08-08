"""Debug specific boss matchups to understand death count differences."""
import os, config
config.SAV_PATH = os.path.normpath(os.path.join(config.PROJECT_ROOT, '..', 'Emulator', 'ROMs', 'save_tests', 'fr', '04_fr_squirtle_post_brock_actual_save.sav'))

from web.helpers import load_state_full
from core.game_data import BOSSES, STARTER_FAMILIES
from core.pokemon_data import SPECIES_DATA, MOVE_DATA, get_effectiveness
from core.mechanics import project_mon_to_cap, get_move_category, calc_damage, calc_stat

state, *_ = load_state_full()
starter = ""
for m in state["party"]:
    for s, fam in STARTER_FAMILIES.items():
        if m["species"] in fam:
            starter = s
            break
    if starter:
        break

party = state["party"]
pc = state.get("pc", [])
all_mons = [m for m in party + pc if m.get("species") and not m.get("is_egg")]

DEBUG_BOSSES = ["Misty", "Rival - Pokemon Tower", "Rival - Route 22 Rematch"]

for boss_name in DEBUG_BOSSES:
    boss_data = BOSSES[boss_name]
    level_cap = boss_data["level_cap"]
    print(f"\n{'='*60}")
    print(f"BOSS: {boss_name}  (level_cap={level_cap})")
    print(f"{'='*60}")

    # Project team
    team = []
    for m in all_mons:
        proj = project_mon_to_cap(m, level_cap)
        if not proj:
            continue
        st = proj["stats"]
        team.append({
            "species": proj["species"], "types": proj["types"],
            "hp": st["HP"], "atk": st["Atk"], "def_": st["Def"],
            "spa": st["SpA"], "spd": st["SpD"],
            "moves": m.get("moves", []), "level": proj["level"],
        })

    # Boss team (simplified, skip starter filtering for debug)
    from core.game_registry import registry
    families = registry.starter_families() or {}
    all_starters = set(families.keys())
    rival_map = {}
    for s in families:
        for s2 in families:
            if s2 != s:
                rival_map[s] = s2
                break
    rival_starter = rival_map.get(starter, "")

    boss_team = []
    for bmon in boss_data["pokemon"]:
        note = bmon.get("notes", "")
        if note and all_starters:
            skip = False
            for st in all_starters:
                if (f"If player chose {st}" in note or f"If you picked {st}" in note
                        or f"Ace if you picked {st}" in note):
                    if starter and starter != st:
                        skip = True
                    break
            for st in all_starters:
                if f"Rival starter: {st}" in note:
                    if rival_starter and rival_starter != st:
                        skip = True
                    break
            if skip:
                continue
        b_data = SPECIES_DATA.get(bmon["name"])
        if not b_data:
            continue
        b_types, b_stats, _ = b_data
        b_level = bmon["level"]
        iv_raw = bmon.get("iv") or bmon.get("iv_scale")
        iv = (iv_raw * 31 // 255) if iv_raw is not None else 31
        boss_team.append({
            "species": bmon["name"], "types": b_types, "level": b_level,
            "hp": calc_stat(b_stats[0], iv, 0, b_level, is_hp=True),
            "atk": calc_stat(b_stats[1], iv, 0, b_level),
            "def_": calc_stat(b_stats[2], iv, 0, b_level),
            "spa": calc_stat(b_stats[3], iv, 0, b_level),
            "spd": calc_stat(b_stats[4], iv, 0, b_level),
            "moves": bmon.get("moves", []),
        })

    print(f"\nTeam ({len(team)} mons):")
    for p in team:
        print(f"  {p['species']} HP={p['hp']} Atk={p['atk']} Def={p['def_']} SpA={p['spa']} SpD={p['spd']}")
        print(f"    Moves: {p['moves']}")

    print(f"\nBoss team ({len(boss_team)} mons):")
    for b in boss_team:
        print(f"  {b['species']} Lv{b['level']} HP={b['hp']} Atk={b['atk']} Def={b['def_']} SpA={b['spa']} SpD={b['spd']}")
        print(f"    Moves: {b['moves']}")

    # Detailed matchup matrix
    print(f"\nMatchup matrix (our_dmg / boss_dmg per turn):")
    for pi, pmon in enumerate(team):
        for bi, bmon in enumerate(boss_team):
            best_our = 0
            best_our_move = ""
            for move_name in pmon["moves"]:
                md = MOVE_DATA.get(move_name)
                if not md or md[1] is None or md[1] <= 0:
                    continue
                mv_type, mv_power = md[0], md[1]
                eff = get_effectiveness(mv_type, bmon["types"])
                is_stab = mv_type in pmon["types"]
                cat = get_move_category(mv_type, move_name)
                if cat == "Physical":
                    a, d = pmon["atk"], bmon["def_"]
                else:
                    a, d = pmon["spa"], bmon["spd"]
                _, dmg = calc_damage(pmon["level"], mv_power, a, d, stab=is_stab, effectiveness=eff)
                if dmg > best_our:
                    best_our = dmg
                    best_our_move = move_name

            best_boss = 0
            best_boss_move = ""
            for move_name in bmon.get("moves", []):
                md = MOVE_DATA.get(move_name)
                if not md or md[1] is None or md[1] <= 0:
                    continue
                mv_type, mv_power = md[0], md[1]
                eff = get_effectiveness(mv_type, pmon["types"])
                is_stab = mv_type in bmon["types"]
                cat = get_move_category(mv_type, move_name)
                if cat == "Physical":
                    a, d = bmon["atk"], pmon["def_"]
                else:
                    a, d = bmon["spa"], pmon["spd"]
                _, dmg = calc_damage(bmon["level"], mv_power, a, d, stab=is_stab, effectiveness=eff)
                if dmg > best_boss:
                    best_boss = dmg
                    best_boss_move = move_name

            ttk = max(1, -(-bmon["hp"] // best_our)) if best_our > 0 else 99
            ttd = max(1, -(-pmon["hp"] // best_boss)) if best_boss > 0 else 99
            survives = "✓" if ttk < ttd else "✗"
            print(f"  {pmon['species']:>12} vs {bmon['species']:<12}: "
                  f"our={best_our:3d}({best_our_move}) boss={best_boss:3d}({best_boss_move}) "
                  f"TTK={ttk} TTD={ttd} {survives}")
