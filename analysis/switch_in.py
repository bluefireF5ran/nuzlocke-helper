"""Who to send in: switch-in cost and follow-up duel for every boss mon."""
from __future__ import annotations

from analysis.matchup_eval import (
    best_duel, boss_key, build_payload, clean_moves, crit_can_ko,
    fetch_matchups, roster_entries, worst_hit,
)
from core.pokemon_data import SPECIES_DATA

BAIT_MAX_SHARE = 0.25   # a bait target must cost at most this share of its HP


def _row(entry, matchup, moves):
    hp, entry_dmg = matchup["player_hp"], worst_hit(matchup)
    left = hp - entry_dmg
    move, result, value = best_duel(matchup, moves, left)
    worst = matchup.get("worst_incoming") or {}
    low = worst.get("damage_range", [0, 0])[0]
    if left <= 0:
        verdict = "dies"
    elif result["status"] == "safe":
        verdict = "safe"
    elif result["status"] == "risky":
        verdict = "risky"
    else:
        verdict = "pivot"  # survives the switch but cannot win from there
    return {
        "mon": entry["key"], "species": entry["mon"]["species"], "in_party": entry["in_party"],
        "verdict": verdict, "hp": hp,
        "entry_damage": [low, entry_dmg],
        "entry_pct": [round(100 * low / hp), round(100 * entry_dmg / hp)],
        "worst_move": worst.get("move"), "move": move,
        "hp_left": max(0, result["hp_left"]), "faster": matchup["player_faster"],
        "crit_risk": crit_can_ko(matchup), "value": round(value, 3),
    }


def _baits(boss, entries, matchups):
    """Pairs (stay-in, switch-to) where the move aimed at one barely hurts the other.

    The boss is assumed to click its strongest move against the active mon.
    """
    key, pairs = boss_key(boss), []
    for active in entries:
        aimed = (matchups.get(active["key"], {}).get(key) or {}).get("worst_incoming")
        if not aimed:
            continue
        for target in entries:
            matchup = matchups.get(target["key"], {}).get(key)
            if target is active or not matchup:
                continue
            hit = next((i for i in matchup["incoming"] if i.get("move") == aimed["move"]), None)
            if not hit or hit.get("error") or hit.get("skip"):
                continue
            share = hit["damage_range"][1] / max(1, matchup["player_hp"])
            if share > BAIT_MAX_SHARE:
                continue
            _, result, value = best_duel(matchup, clean_moves(target["mon"].get("moves")),
                                         matchup["player_hp"] - hit["damage_range"][1])
            if result["status"] == "safe":
                pairs.append({"active": active["key"], "bait_move": aimed["move"],
                              "switch_to": target["key"], "entry_pct": round(100 * share),
                              "immune": share == 0, "value": round(value, 3)})
    pairs.sort(key=lambda p: (-p["value"], p["entry_pct"]))
    best = {}
    for pair in pairs:  # one suggestion per active mon is enough
        best.setdefault(pair["active"], pair)
    return list(best.values())


def build_switch_table(party, pc, boss_name, boss_data, starter, at_cap=True):
    """Ranked switch-ins per boss mon, at the level cap or at current levels."""
    cap = boss_data["level_cap"]
    entries = [e for e in roster_entries(party, pc)
               if e["mon"]["level"] <= cap and e["mon"]["species"] in SPECIES_DATA]
    payloads = [p for e in entries
                if (p := build_payload(e, cap if at_cap else e["mon"]["level"], evolve=at_cap))]
    boss_team, matchups = fetch_matchups(payloads, boss_data, starter)
    table = []
    for boss in boss_team:
        key = boss_key(boss)
        rows = [_row(e, matchups[e["key"]][key], clean_moves(e["mon"].get("moves")))
                for e in entries if key in matchups.get(e["key"], {})]
        order = {"safe": 0, "risky": 1, "pivot": 2, "dies": 3}
        rows.sort(key=lambda r: (order[r["verdict"]], -r["value"], r["entry_pct"][1]))
        in_party = [r for r in rows if r["in_party"]]
        table.append({
            "species": boss["species"], "level": boss["level"], "types": boss["types"],
            "rows": rows,
            "never_switch": [r["mon"] for r in in_party if r["verdict"] == "dies"],
            "no_safe_switch": not any(r["verdict"] == "safe" for r in in_party),
            "baits": _baits(boss, [e for e in entries if e["in_party"]], matchups),
        })
    return {"boss_name": boss_name, "level_cap": cap, "at_cap": at_cap, "bosses": table}
