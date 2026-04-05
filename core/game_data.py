"""Game data facade for Nuzlocke Helper.
Re-exports all symbols from pokemon_data (generic Gen 3), game_logic
(game-specific data + logic), and trainers (gauntlet data).

Backed by JSON data via the game registry.
"""
from core.pokemon_data import *  # noqa: F401,F403
from core.game_logic import *    # noqa: F401,F403
from core.trainers import *      # noqa: F401,F403

# Explicit imports used by utility functions below
from core.pokemon_data import SPECIES_DATA, get_move_info, get_move_category

# ─── Enrichment helpers ──────────────────────────────────────────────────────

def enrich_party_display(party):
    """Add base stats, types, and ability info to the party display."""
    enriched = []
    for mon in party:
        sp = mon["species"]
        sp_data = SPECIES_DATA.get(sp)
        if sp_data:
            types, base, abilities = sp_data
            ability_name = abilities[min(mon.get("ability_slot", 0), len(abilities) - 1)]
            mon["type_str"] = "/".join(types)
            mon["base_stats"] = f"HP:{base[0]} Atk:{base[1]} Def:{base[2]} SpA:{base[3]} SpD:{base[4]} Spe:{base[5]}"
            mon["ability"] = ability_name
        else:
            mon["type_str"] = "?"
            mon["base_stats"] = "?"
            mon["ability"] = "?"
        enriched.append(mon)
    return enriched


def annotate_moves(moves_list):
    """Add type and power annotations to a moves list."""
    annotated = []
    for move_str in moves_list:
        parts = move_str.split(" (")
        move_name = parts[0]
        pp_str = parts[1].rstrip(")") if len(parts) > 1 else ""
        mdata = get_move_info(move_name)
        if mdata:
            mtype, power, acc = mdata
            cat = get_move_category(mtype, move_name)
            if power > 0:
                annotated.append(f"{move_name} ({mtype}/{power}bp/{cat}, {pp_str})")
            else:
                annotated.append(f"{move_name} ({mtype}/Status, {pp_str})")
        else:
            annotated.append(move_str)
    return annotated
