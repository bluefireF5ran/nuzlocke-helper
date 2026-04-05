#!/usr/bin/env python3
"""
Extract detailed game data from pret/pokecrystal decompile (RGBDS Assembly).

Parses the pokecrystal ASM source files to produce JSON data files:
  - species.json      (base stats, types, catch rates, growth rates)
  - moves.json        (power, type, accuracy, PP)
  - learnsets.json    (level-up moves from evos_attacks.asm)
  - evolutions.json   (evolution methods/levels)
  - tms.json          (TM/HM/tutor move assignments + compatibility)
  - encounters.json   (wild grass/water/fishing with time-of-day)

Usage:
    python scripts/extract_pret_crystal.py
"""

import json
import re
import sys
from pathlib import Path
from collections import OrderedDict

# ── Paths ────────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
HELPER = SCRIPT_DIR.parent
WORKSPACE = HELPER.parent  # Pokemon/
PRET = WORKSPACE / "repos" / "pret" / "pokecrystal"
DATA_OUT = HELPER / "data" / "crystal"

# ── ASM Constants Parsers ────────────────────────────────────────────────────

def parse_const_def(filepath):
    """Parse a const_def / const file → {CONSTANT_NAME: int_value}."""
    consts = {}
    value = 0
    with open(filepath, encoding="utf-8") as f:
        for line in f:
            line = line.split(";")[0].strip()  # strip comments
            if not line:
                continue
            # const_def [start]
            m = re.match(r"const_def\s*(\d+)?", line)
            if m:
                value = int(m.group(1)) if m.group(1) else 0
                continue
            # const_next N
            m = re.match(r"const_next\s+(\d+)", line)
            if m:
                value = int(m.group(1))
                continue
            # const NAME
            m = re.match(r"const\s+(\w+)", line)
            if m:
                consts[m.group(1)] = value
                value += 1
                continue
    return consts


def _const_name_to_display(name):
    """NIDORAN_F → Nidoran♀, MR_MIME → Mr. Mime, HO_OH → Ho-Oh, etc."""
    special = {
        "NIDORAN_F": "Nidoran♀", "NIDORAN_M": "Nidoran♂",
        "MR_MIME": "Mr. Mime", "HO_OH": "Ho-Oh",
        "FARFETCH_D": "Farfetch'd",
    }
    if name in special:
        return special[name]
    # Standard: TITLE_CASE → Title Case, but single words stay capitalized
    return name.replace("_", " ").title().replace(" ", "")


def pokemon_const_to_name(name):
    """Convert POKEMON_CONSTANT to display name."""
    special = {
        "NIDORAN_F": "Nidoran♀", "NIDORAN_M": "Nidoran♂",
        "MR_MIME": "Mr. Mime", "HO_OH": "Ho-Oh",
        "FARFETCH_D": "Farfetch'd",
    }
    if name in special:
        return special[name]
    # CHIKORITA → Chikorita, IRON_TAIL → ... 
    # For pokemon: capitalize first letter only
    return name.replace("_", " ").title().replace(" ", "")


def move_const_to_name(name):
    """Convert MOVE_CONSTANT to display name."""
    special = {
        "PSYCHIC_M": "Psychic",
        "DYNAMICPUNCH": "DynamicPunch",
        "SOLARBEAM": "Solar Beam",
        "POISONPOWDER": "Poison Powder",
        "THUNDERPUNCH": "Thunder Punch",
        "THUNDERSHOCK": "Thunder Shock",
        "SONICBOOM": "Sonic Boom",
        "DOUBLESLAP": "Double Slap",
        "DOUBLE_EDGE": "Double-Edge",
        "SELF_DESTRUCT": "Self-Destruct",
        "SOFTBOILED": "Soft-Boiled",
        "DRAGONBREATH": "DragonBreath",
        "ANCIENTPOWER": "AncientPower",
        "EXTREMESPEED": "ExtremeSpeed",
        "MUD_SLAP": "Mud-Slap",
        "FAINT_ATTACK": "Faint Attack",
        "RAPID_SPIN": "Rapid Spin",
        "NO_MOVE": None,
    }
    if name in special:
        return special[name]
    # VINE_WHIP → Vine Whip
    return name.replace("_", " ").title()


def type_const_to_name(name):
    """Convert TYPE_CONSTANT to display name."""
    mapping = {
        "NORMAL": "Normal", "FIGHTING": "Fighting", "FLYING": "Flying",
        "POISON": "Poison", "GROUND": "Ground", "ROCK": "Rock",
        "BUG": "Bug", "GHOST": "Ghost", "STEEL": "Steel",
        "FIRE": "Fire", "WATER": "Water", "GRASS": "Grass",
        "ELECTRIC": "Electric", "PSYCHIC_TYPE": "Psychic", "ICE": "Ice",
        "DRAGON": "Dragon", "DARK": "Dark",
        "BIRD": "Flying",  # unused leftover, map to Flying
        "CURSE_TYPE": "Curse",
    }
    return mapping.get(name, name.title())


def growth_const_to_name(name):
    """Convert GROWTH_* to our growth rate name."""
    mapping = {
        "GROWTH_MEDIUM_FAST": "medium_fast",
        "GROWTH_MEDIUM_SLOW": "medium_slow",
        "GROWTH_FAST": "fast",
        "GROWTH_SLOW": "slow",
        "GROWTH_SLIGHTLY_FAST": "medium_fast",  # Crystal alias
        "GROWTH_SLIGHTLY_SLOW": "medium_slow",  # Crystal alias
    }
    return mapping.get(name, "medium_fast")


# ── Species Extraction (from base_stats/*.asm) ──────────────────────────────

def extract_species():
    """Parse all 251 base_stats/*.asm files into species dict."""
    print("  Extracting species from base_stats/*.asm...")
    
    stats_dir = PRET / "data" / "pokemon" / "base_stats"
    species = OrderedDict()
    
    for asm_file in sorted(stats_dir.glob("*.asm")):
        data = _parse_base_stats_file(asm_file)
        if data:
            species[data["name"]] = {
                "types": data["types"],
                "base_stats": data["base_stats"],
                "abilities": [],  # Gen 2 has no abilities
            }
    
    print(f"    {len(species)} species extracted")
    return species


def _parse_base_stats_file(filepath):
    """Parse a single base_stats/*.asm file."""
    lines = filepath.read_text(encoding="utf-8").splitlines()
    
    pokemon_name = None
    types = []
    base_stats = {}
    catch_rate = None
    growth_rate = None
    tm_compat = []
    
    for line in lines:
        text = line.split(";")[0].strip()
        if not text:
            continue
        
        # db POKEMON_NAME ; ###
        if text.startswith("db ") and pokemon_name is None and "," not in text.split(";")[0].split(",")[0].strip():
            # First db line is the pokemon constant
            token = text[3:].strip().split()[0]
            if token.isupper() or "_" in token:
                pokemon_name = pokemon_const_to_name(token)
                continue
        
        # db hp, atk, def, spd, sat, sdf
        if base_stats == {} and re.match(r"db\s+\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+", text):
            nums = [int(x.strip()) for x in text[3:].split(",")]
            if len(nums) >= 6:
                base_stats = {
                    "hp": nums[0], "atk": nums[1], "def": nums[2],
                    "spe": nums[3], "spa": nums[4], "spd": nums[5],
                }
            continue
        
        # db TYPE1, TYPE2
        if not types and text.startswith("db ") and any(t in text.upper() for t in ["NORMAL", "FIRE", "WATER", "GRASS", "ELECTRIC", "PSYCHIC", "ICE", "DRAGON", "DARK", "FIGHTING", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL"]):
            # Verify this is the type line (two type constants)
            parts = text[3:].split(";")[0].strip().split(",")
            if len(parts) == 2:
                t1 = parts[0].strip()
                t2 = parts[1].strip()
                t1_name = type_const_to_name(t1)
                t2_name = type_const_to_name(t2)
                types = [t1_name]
                if t2_name != t1_name:
                    types.append(t2_name)
            continue
        
        # db N ; catch rate  
        m = re.match(r"db\s+(\d+)", text)
        if m and catch_rate is None and types and base_stats:
            catch_rate = int(m.group(1))
            continue
        
        # db GROWTH_*
        if "GROWTH_" in text:
            gm = re.search(r"(GROWTH_\w+)", text)
            if gm:
                growth_rate = growth_const_to_name(gm.group(1))
            continue
        
        # tmhm MOVE1, MOVE2, ...
        if text.startswith("tmhm "):
            moves_str = text[5:].strip()
            tm_compat = [m.strip() for m in moves_str.split(",") if m.strip()]
            continue
    
    if not pokemon_name or not base_stats:
        return None
    
    return {
        "name": pokemon_name,
        "types": types or ["Normal"],
        "base_stats": base_stats,
        "catch_rate": catch_rate or 45,
        "growth_rate": growth_rate or "medium_fast",
        "tm_compat": tm_compat,
    }


# ── Move Extraction (from moves/moves.asm) ──────────────────────────────────

def extract_moves():
    """Parse moves.asm → {move_name: {type, power, accuracy, pp}}."""
    print("  Extracting moves from moves.asm...")
    
    filepath = PRET / "data" / "moves" / "moves.asm"
    text = filepath.read_text(encoding="utf-8")
    
    moves = OrderedDict()
    # Pattern: move CONSTANT, EFFECT, power, TYPE, accuracy, pp, effect_chance
    pattern = re.compile(
        r"move\s+(\w+)\s*,\s*\w+\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)"
    )
    
    for m in pattern.finditer(text):
        const_name = m.group(1)
        power = int(m.group(2))
        type_const = m.group(3)
        accuracy = int(m.group(4))
        pp = int(m.group(5))
        
        name = move_const_to_name(const_name)
        if name is None:
            continue
        
        entry = {
            "type": type_const_to_name(type_const),
            "power": power,
            "accuracy": accuracy,
        }
        if pp > 0:
            entry["pp"] = pp
        
        moves[name] = entry
    
    print(f"    {len(moves)} moves extracted")
    return moves


# ── Learnset + Evolution Extraction (from evos_attacks.asm) ──────────────────

def extract_evolutions_and_learnsets(species_names):
    """Parse evos_attacks.asm → (evolutions, learnsets) dicts."""
    print("  Extracting evolutions + learnsets from evos_attacks.asm...")
    
    filepath = PRET / "data" / "pokemon" / "evos_attacks.asm"
    text = filepath.read_text(encoding="utf-8")
    
    evolutions = {}
    learnsets = {}
    
    # Split into per-pokemon blocks
    # Pattern: PokemonNameEvosAttacks:
    blocks = re.split(r"\n(\w+)EvosAttacks:", text)
    
    for i in range(1, len(blocks), 2):
        label = blocks[i]  # e.g. "Bulbasaur"
        body = blocks[i + 1]
        
        # Convert label to our name format
        name = _label_to_species_name(label, species_names)
        if not name:
            continue
        
        lines = body.splitlines()
        
        # Parse evolution section (before first db 0)
        evos = []
        learnset_lines = []
        past_evos = False
        
        for line in lines:
            stripped = line.split(";")[0].strip()
            if not stripped:
                continue
            
            if stripped == "db 0" and not past_evos:
                past_evos = True
                continue
            
            if stripped == "db 0" and past_evos:
                break  # end of learnset
            
            if not past_evos:
                # Evolution line
                evo = _parse_evo_line(stripped, species_names)
                if evo:
                    evos.append(evo)
            else:
                # Learnset line: db level, MOVE
                lm = re.match(r"db\s+(\d+)\s*,\s*(\w+)", stripped)
                if lm:
                    level = int(lm.group(1))
                    move_name = move_const_to_name(lm.group(2))
                    if move_name and level > 0:
                        learnset_lines.append([level, move_name])
        
        if evos:
            if len(evos) == 1:
                evolutions[name] = evos[0]
            else:
                evolutions[name] = evos
        
        if learnset_lines:
            learnsets[name] = learnset_lines
    
    print(f"    {len(evolutions)} evolutions, {len(learnsets)} learnsets extracted")
    return evolutions, learnsets


def _label_to_species_name(label, species_names):
    """Convert ASM label like 'Bulbasaur' or 'MrMime' to our species name."""
    # Direct match
    if label in species_names:
        return label
    # Special cases
    special = {
        "MrMime": "Mr. Mime", "HoOh": "Ho-Oh",
        "NidoranF": "Nidoran♀", "NidoranM": "Nidoran♂",
        "FarfetchD": "Farfetch'd",
    }
    if label in special:
        return special[label]
    # Fallback: the label IS the name for most pokemon
    return label if label in species_names else None


def _parse_evo_line(line, species_names):
    """Parse a single evolution line from evos_attacks.asm."""
    # EVOLVE_LEVEL, level, SPECIES
    m = re.match(r"db\s+EVOLVE_LEVEL\s*,\s*(\d+)\s*,\s*(\w+)", line)
    if m:
        target = pokemon_const_to_name(m.group(2))
        return {"evolves_to": target, "level": int(m.group(1))}
    
    # EVOLVE_ITEM, ITEM, SPECIES
    m = re.match(r"db\s+EVOLVE_ITEM\s*,\s*(\w+)\s*,\s*(\w+)", line)
    if m:
        target = pokemon_const_to_name(m.group(2))
        item = m.group(1).replace("_", " ").title()
        return {"evolves_to": target, "method": "useItem", "item": item}
    
    # EVOLVE_TRADE, ITEM/-1, SPECIES
    m = re.match(r"db\s+EVOLVE_TRADE\s*,\s*(\S+)\s*,\s*(\w+)", line)
    if m:
        target = pokemon_const_to_name(m.group(2))
        held = m.group(1)
        entry = {"evolves_to": target, "method": "trade"}
        if held != "-1" and held != "NO_ITEM":
            entry["item"] = held.replace("_", " ").title()
        return entry
    
    # EVOLVE_HAPPINESS, TR_*, SPECIES
    m = re.match(r"db\s+EVOLVE_HAPPINESS\s*,\s*(\w+)\s*,\s*(\w+)", line)
    if m:
        target = pokemon_const_to_name(m.group(2))
        condition_map = {
            "TR_ANYTIME": "Happiness",
            "TR_MORNDAY": "Happiness (Morning/Day)",
            "TR_NITE": "Happiness (Night)",
        }
        cond = condition_map.get(m.group(1), "Happiness")
        return {"evolves_to": target, "method": "levelFriendship", "condition": cond}
    
    # EVOLVE_STAT, level, ATK_*_DEF, SPECIES
    m = re.match(r"db\s+EVOLVE_STAT\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\w+)", line)
    if m:
        target = pokemon_const_to_name(m.group(3))
        stat_map = {"ATK_LT_DEF": "Atk < Def", "ATK_GT_DEF": "Atk > Def", "ATK_EQ_DEF": "Atk = Def"}
        cond = stat_map.get(m.group(2), m.group(2))
        return {"evolves_to": target, "level": int(m.group(1)), "condition": cond}
    
    return None


# ── TM/HM Data Extraction ───────────────────────────────────────────────────

def extract_tms():
    """Parse item_constants.asm to get TM/HM/tutor → move mappings."""
    print("  Extracting TM/HM/tutor data from item_constants.asm...")
    
    filepath = PRET / "constants" / "item_constants.asm"
    text = filepath.read_text(encoding="utf-8")
    
    tms = OrderedDict()
    hms = OrderedDict()
    tutors = OrderedDict()
    
    tm_num = 1
    hm_num = 1
    tutor_num = 1
    
    for line in text.splitlines():
        stripped = line.split(";")[0].strip()
        
        # add_tm MOVE_CONST
        m = re.match(r"add_tm\s+(\w+)", stripped)
        if m:
            move_name = move_const_to_name(m.group(1))
            if move_name:
                tms[f"TM{tm_num:02d}"] = move_name
            tm_num += 1
            continue
        
        # add_hm MOVE_CONST
        m = re.match(r"add_hm\s+(\w+)", stripped)
        if m:
            move_name = move_const_to_name(m.group(1))
            if move_name:
                hms[f"HM{hm_num:02d}"] = move_name
            hm_num += 1
            continue
        
        # add_mt MOVE_CONST
        m = re.match(r"add_mt\s+(\w+)", stripped)
        if m:
            move_name = move_const_to_name(m.group(1))
            if move_name:
                tutors[f"Tutor{tutor_num}"] = move_name
            tutor_num += 1
            continue
    
    print(f"    {len(tms)} TMs, {len(hms)} HMs, {len(tutors)} tutors extracted")
    return tms, hms, tutors


def extract_tm_compat(species_data, tms, hms, tutors):
    """Extract TM/HM/tutor compatibility from base_stats/*.asm tmhm lines.
    
    Returns {species_name: [move_name, ...]} for all teachable TM/HM/tutor moves.
    """
    print("  Extracting TM compatibility from base_stats/*.asm...")
    
    # Build ordered list of TM/HM/tutor move constants (as used in tmhm macro)
    # The tmhm macro in base_stats just lists the move constants the pokemon can learn
    
    # Build move_const → move_name lookup
    all_tm_hm_moves = {}
    for label, name in {**tms, **hms, **tutors}.items():
        all_tm_hm_moves[name] = label
    
    stats_dir = PRET / "data" / "pokemon" / "base_stats"
    tm_compat = {}
    
    for asm_file in sorted(stats_dir.glob("*.asm")):
        lines = asm_file.read_text(encoding="utf-8").splitlines()
        pokemon_name = None
        compat_moves = []
        
        for line in lines:
            text = line.split(";")[0].strip()
            if not text:
                continue
            
            # First db line = pokemon constant
            if pokemon_name is None and text.startswith("db "):
                token = text[3:].strip().split()[0]
                if token.isupper() or "_" in token:
                    pokemon_name = pokemon_const_to_name(token)
                    continue
            
            # tmhm MOVE1, MOVE2, ...
            if text.startswith("tmhm "):
                moves_str = text[5:].strip()
                for mc in moves_str.split(","):
                    mc = mc.strip()
                    move_name = move_const_to_name(mc)
                    if move_name:
                        compat_moves.append(move_name)
        
        if pokemon_name and compat_moves:
            tm_compat[pokemon_name] = sorted(compat_moves)
    
    print(f"    {len(tm_compat)} species with TM compatibility")
    return tm_compat


# ── Wild Encounter Extraction ────────────────────────────────────────────────

def _location_display_name(const_name):
    """SPROUT_TOWER_2F → Sprout Tower 2F, ROUTE_29 → Route 29, etc."""
    name = const_name.replace("_", " ")
    # Preserve floor numbers (1F, 2F, B1F, etc.)
    name = re.sub(r"\b(\d+)\s*F\b", r"\1F", name)
    name = re.sub(r"\bB\s*(\d+)\s*F\b", r"B\1F", name)
    # Title case but keep floor suffixes
    parts = name.split()
    result = []
    for p in parts:
        if re.match(r"^B?\d+F$", p):
            result.append(p)
        elif re.match(r"^\d+$", p):
            result.append(p)
        else:
            result.append(p.title())
    return " ".join(result)


def extract_grass_encounters():
    """Parse johto_grass.asm + kanto_grass.asm → encounter data."""
    print("  Extracting grass encounters...")
    
    encounters = OrderedDict()
    
    for region_file in ["johto_grass.asm", "kanto_grass.asm"]:
        filepath = PRET / "data" / "wild" / region_file
        if not filepath.exists():
            print(f"    WARNING: {region_file} not found")
            continue
        
        text = filepath.read_text(encoding="utf-8")
        blocks = re.split(r"def_grass_wildmons\s+(\w+)", text)
        
        for i in range(1, len(blocks), 2):
            location = blocks[i]
            body = blocks[i + 1]
            
            # Parse 3 time slots × 7 entries each
            entries = re.findall(r"db\s+(\d+)\s*,\s*(\w+)", body)
            
            if len(entries) < 21:
                continue  # Incomplete data
            
            # Collect unique species across all time slots
            all_pokemon = []
            for _, poke_const in entries[:21]:
                name = pokemon_const_to_name(poke_const)
                if name and name not in all_pokemon:
                    all_pokemon.append(name)
            
            display = _location_display_name(location)
            encounters[display] = {"pokemon": all_pokemon}
    
    print(f"    {len(encounters)} grass locations extracted")
    return encounters


def extract_water_encounters():
    """Parse johto_water.asm + kanto_water.asm → encounter data."""
    print("  Extracting water encounters...")
    
    encounters = OrderedDict()
    
    for region_file in ["johto_water.asm", "kanto_water.asm"]:
        filepath = PRET / "data" / "wild" / region_file
        if not filepath.exists():
            continue
        
        text = filepath.read_text(encoding="utf-8")
        blocks = re.split(r"def_water_wildmons\s+(\w+)", text)
        
        for i in range(1, len(blocks), 2):
            location = blocks[i]
            body = blocks[i + 1]
            
            # Water has 3 entries: db level, POKEMON
            entries = re.findall(r"db\s+(\d+)\s*,\s*(\w+)", body)
            
            pokemon = []
            for _, poke_const in entries[:3]:
                name = pokemon_const_to_name(poke_const)
                if name and name not in pokemon:
                    pokemon.append(name)
            
            display = _location_display_name(location)
            
            # Merge with existing grass entry if present
            if display in encounters:
                for p in pokemon:
                    if p not in encounters[display].get("surf", []):
                        encounters[display].setdefault("surf", []).append(p)
            else:
                encounters[display] = {"surf": pokemon}
    
    print(f"    water encounters added")
    return encounters


def merge_encounters(grass, water):
    """Merge grass + water encounters into unified structure."""
    merged = OrderedDict()
    
    # Add all grass encounters 
    for loc, data in grass.items():
        merged[loc] = dict(data)
    
    # Merge water encounters
    for loc, data in water.items():
        if loc in merged:
            # Location already has grass data — add surf
            if "surf" in data:
                merged[loc]["surf"] = data["surf"]
        else:
            # Water-only location — put surf pokemon as main
            if "surf" in data:
                merged[loc] = {"pokemon": data["surf"]}
    
    return merged


# ── Catch Rate + Growth Rate Extraction ──────────────────────────────────────

def extract_catch_rates_and_growth(species_names):
    """Extract catch_rates and growth_rates from base_stats/*.asm."""
    print("  Extracting catch rates + growth rates...")
    
    stats_dir = PRET / "data" / "pokemon" / "base_stats"
    catch_rates = {}
    growth_groups = {}
    
    for asm_file in sorted(stats_dir.glob("*.asm")):
        data = _parse_base_stats_file(asm_file)
        if data and data["name"] in species_names:
            catch_rates[data["name"]] = data["catch_rate"]
            gr = data["growth_rate"]
            growth_groups.setdefault(gr, []).append(data["name"])
    
    # Format growth rates: medium_fast as default
    growth_rates = {}
    for gr_name, pokemon_list in sorted(growth_groups.items()):
        if gr_name == "medium_fast":
            growth_rates[gr_name] = "default"
        else:
            growth_rates[gr_name] = sorted(pokemon_list)
    
    print(f"    {len(catch_rates)} catch rates, {len(growth_rates)} growth groups")
    return catch_rates, growth_rates


# ── Mart Extraction ──────────────────────────────────────────────────────────

def extract_marts():
    """Parse marts.asm → list of shop inventories."""
    print("  Extracting shops from marts.asm...")
    
    filepath = PRET / "data" / "items" / "marts.asm"
    text = filepath.read_text(encoding="utf-8")
    
    shops = OrderedDict()
    current_name = None
    current_items = []
    
    for line in text.splitlines():
        stripped = line.split(";")[0].strip()
        if not stripped:
            continue
        
        # Mart label: MartName:
        m = re.match(r"(Mart\w+):", stripped)
        if m:
            if current_name and current_items:
                display = re.sub(r"([A-Z])", r" \1", current_name).strip()
                display = display.replace("Mart ", "").strip()
                shops[display] = current_items
            current_name = m.group(1)
            current_items = []
            continue
        
        # Item line: db ITEM_NAME
        if stripped.startswith("db ") and ";" not in stripped:
            token = stripped[3:].strip()
            if token == "-1":
                continue
            if re.match(r"\d+", token):
                continue  # Skip count line
            item_name = token.replace("_", " ").title()
            current_items.append(item_name)
    
    # Save last
    if current_name and current_items:
        display = re.sub(r"([A-Z])", r" \1", current_name).strip()
        display = display.replace("Mart ", "").strip()
        shops[display] = current_items
    
    print(f"    {len(shops)} shops extracted")
    return shops


# ── Main Pipeline ────────────────────────────────────────────────────────────

def _write_json(path, data):
    """Write dict to JSON."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    name = path.name
    count = len(data) if isinstance(data, dict) else len(data)
    print(f"    Wrote {name} ({count} entries)")


def main():
    print("=" * 60)
    print("  Pokemon Crystal — pret/pokecrystal Data Extraction")
    print("=" * 60)
    
    if not PRET.exists():
        print(f"ERROR: pokecrystal not found at {PRET}")
        sys.exit(1)
    
    DATA_OUT.mkdir(parents=True, exist_ok=True)
    raw_dir = DATA_OUT / "raw"
    raw_dir.mkdir(exist_ok=True)
    
    # 1. Species (base stats, types)
    species = extract_species()
    _write_json(DATA_OUT / "species.json", species)
    
    # 2. Moves
    moves = extract_moves()
    _write_json(DATA_OUT / "moves.json", moves)
    
    # 3. Evolutions + Learnsets
    evolutions, learnsets = extract_evolutions_and_learnsets(set(species.keys()))
    _write_json(DATA_OUT / "evolutions.json", evolutions)
    _write_json(DATA_OUT / "learnsets.json", learnsets)
    
    # 4. TM/HM data
    tms, hms, tutors = extract_tms()
    tm_data = OrderedDict()
    for label, move_name in tms.items():
        move_info = moves.get(move_name, {})
        tm_data[label] = {
            "move": move_name,
            "type": move_info.get("type", "Normal"),
        }
    for label, move_name in hms.items():
        move_info = moves.get(move_name, {})
        tm_data[label] = {
            "move": move_name,
            "type": move_info.get("type", "Normal"),
        }
    _write_json(DATA_OUT / "tms.json", tm_data)
    
    # Save raw TM/tutor data
    _write_json(raw_dir / "pret_tm_hm_tutors.json", {
        "tms": dict(tms), "hms": dict(hms), "tutors": dict(tutors),
    })
    
    # 5. TM Compatibility
    tm_compat = extract_tm_compat(species, tms, hms, tutors)
    _write_json(DATA_OUT / "tm_compat.json", tm_compat)
    
    # 6. Encounters (grass + water)
    grass = extract_grass_encounters()
    water = extract_water_encounters()
    encounters = merge_encounters(grass, water)
    _write_json(raw_dir / "pret_encounters.json", encounters)
    
    # 7. Catch rates + Growth rates
    catch_rates, growth_rates = extract_catch_rates_and_growth(set(species.keys()))
    _write_json(DATA_OUT / "catch_rates.json", catch_rates)
    _write_json(DATA_OUT / "growth_rates.json", growth_rates)
    
    # 8. Shops
    shops = extract_marts()
    _write_json(raw_dir / "pret_shops.json", shops)
    
    print(f"\n{'='*60}")
    print(f"  Crystal extraction complete!")
    print(f"  Output: {DATA_OUT}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
