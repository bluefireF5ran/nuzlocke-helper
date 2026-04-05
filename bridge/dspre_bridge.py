"""
DSPRE Bridge - Reads unpacked DSPRE project data for Gen 4 Pokemon games.
Works with DSPRE project folders (Diamond, Pearl, Platinum, HeartGold, SoulSilver).
No .NET dependency required - reads binary files directly.
"""
import struct
import os
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any


# ─── Gen 4 Game Constants ────────────────────────────────────────────────────

GAME_VERSIONS = {
    "ADA": "diamond",   "APA": "pearl",    "CPUE": "platinum",
    "IPKE": "hgss",     "IPGE": "hgss",
}

TYPE_NAMES = [
    "Normal", "Fighting", "Flying", "Poison", "Ground", "Rock",
    "Bug", "Ghost", "Steel", "Fire", "Water", "Grass",
    "Electric", "Psychic", "Ice", "Dragon", "Dark", "???",
]

GROWTH_RATES = ["Medium-Fast", "Erratic", "Fluctuating", "Medium-Slow", "Fast", "Slow"]

EVO_METHODS = {
    0: "none", 1: "level_up", 2: "level_up", 3: "level_up", 4: "level_up",
    5: "level_up", 6: "level_up", 7: "level_up", 8: "use_item", 9: "use_item",
    10: "trade", 11: "trade_with_item", 12: "trade_with_item",
    13: "level_up", 14: "level_up", 15: "level_up", 16: "level_up",
    17: "level_up", 18: "level_up", 19: "level_up", 20: "level_up",
}

# NARC directory names used by DSPRE projects
NARC_DIRS = {
    "personal": "personal_",
    "moves": "moves_",
    "learnsets": "learnsets_",
    "evolutions": "evolutions_",
    "encounters": "encounters_",
    "trainer_prop": "trainer_prop_",
    "trainer_party": "trainer_party_",
    "items": "items_",
    "text": "text_",
}


def find_dir(project_folder: Path, prefix: str) -> Optional[Path]:
    """Find a directory in the project folder that starts with prefix."""
    for d in project_folder.iterdir():
        if d.is_dir() and d.name.startswith(prefix):
            return d
    return None


def read_file_bytes(dir_path: Path, index: int) -> Optional[bytes]:
    """Read binary file by index from an unpacked NARC directory."""
    if dir_path is None:
        return None
    # Try padded index format
    for fmt in [f"{index:04d}", f"{index:03d}", f"{index}", f"file_{index:04d}"]:
        p = dir_path / fmt
        if p.exists():
            return p.read_bytes()
        p = dir_path / f"{fmt}.bin"
        if p.exists():
            return p.read_bytes()
    return None


def list_files_in_dir(dir_path: Path) -> List[Path]:
    """List all files in a directory, sorted."""
    if dir_path is None or not dir_path.exists():
        return []
    return sorted([f for f in dir_path.iterdir() if f.is_file()], key=lambda x: x.name)


# ─── Game Header Reader ──────────────────────────────────────────────────────

def read_game_code(project_folder: Path) -> Optional[str]:
    """Read game code from header.yaml or binary header."""
    # Try YAML header
    yaml_path = project_folder / "header.yaml"
    if yaml_path.exists():
        import re
        content = yaml_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"gamecode:\s*['\"]?(\w+)['\"]?", content, re.IGNORECASE)
        if m:
            return m.group(1)
    
    # Try header.bin (raw NDS header)
    bin_path = project_folder / "header.bin"
    if bin_path.exists():
        data = bin_path.read_bytes()
        if len(data) > 0x10:
            return data[0x0C:0x10].decode("ascii", errors="ignore").strip()
    
    return None


def detect_game(project_folder: Path) -> Tuple[str, str]:
    """Detect game from project folder. Returns (game_id, game_code)."""
    game_code = read_game_code(project_folder)
    if not game_code:
        return "unknown", ""
    game_id = GAME_VERSIONS.get(game_code, "unknown")
    return game_id, game_code


# ─── Text Archive Reader ─────────────────────────────────────────────────────

def read_text_archive(data: bytes) -> List[str]:
    """Read a Gen 4 text archive (text bank)."""
    if len(data) < 8:
        return []
    
    num_entries = struct.unpack_from("<H", data, 0)[0]
    texts = []
    
    for i in range(num_entries):
        offset_pos = 4 + i * 4
        if offset_pos + 4 > len(data):
            break
        text_offset = struct.unpack_from("<I", data, offset_pos)[0]
        
        if text_offset + 2 > len(data):
            texts.append("")
            continue
        
        char_count = struct.unpack_from("<H", data, text_offset)[0]
        chars = []
        for j in range(char_count):
            char_pos = text_offset + 2 + j * 2
            if char_pos + 2 > len(data):
                break
            c = struct.unpack_from("<H", data, char_pos)[0]
            if c == 0xFFFF:
                break
            elif c < 0x100:
                chars.append(chr(c))
            else:
                chars.append(f"\\x{c:04X}")
        
        texts.append("".join(chars))
    
    return texts


def read_all_text_names(project_folder: Path) -> Dict[str, List[str]]:
    """Read all text archives and return named arrays."""
    result = {}
    text_dir = find_dir(project_folder, "text_")
    if not text_dir:
        return result
    
    files = list_files_in_dir(text_dir)
    all_texts = []
    for f in files:
        data = f.read_bytes()
        if len(data) > 4:
            texts = read_text_archive(data)
            all_texts.extend(texts)
    
    result["all_texts"] = all_texts
    return result


# ─── Species (Personal Data) Reader ──────────────────────────────────────────

def read_personal_data(data: bytes) -> Optional[Dict]:
    """Read a single Pokemon personal data entry (Gen 4 format)."""
    # Gen 4 personal data: 56 bytes per entry
    if len(data) < 56:
        return None
    
    hp, atk, def_, spd, spatk, spdef = struct.unpack_from("<6B", data, 0)
    type1, type2 = struct.unpack_from("<2B", data, 6)
    catch_rate, base_exp = struct.unpack_from("<2B", data, 8)
    # evs at offset 10 (2 bytes)
    # items at offset 12 (4 bytes)
    gender_ratio = struct.unpack_from("<B", data, 16)[0]
    growth_rate = struct.unpack_from("<B", data, 17)[0]
    # egg groups at 18-19
    ability1, ability2 = struct.unpack_from("<2B", data, 20)
    flee_rate = struct.unpack_from("<B", data, 22)
    # color at 23
    # tm compat: 13 bytes at offset 24 (bits)
    tm_data = data[24:24+13] if len(data) >= 37 else b""
    
    # Parse TM/HM compatibility bits
    machines = []
    for byte_idx in range(len(tm_data)):
        byte_val = tm_data[byte_idx]
        for bit in range(8):
            if byte_idx * 8 + bit < 100:  # max 92 TMs + 8 HMs = 100
                machines.append(1 if (byte_val >> bit) & 1 else 0)
    
    return {
        "hp": hp, "atk": atk, "def": def_, "spa": spatk, "spd": spdef, "spe": spd,
        "type1": TYPE_NAMES[type1] if type1 < len(TYPE_NAMES) else f"Type_{type1}",
        "type2": TYPE_NAMES[type2] if type2 < len(TYPE_NAMES) else f"Type_{type2}",
        "catch_rate": catch_rate,
        "base_exp": base_exp,
        "growth_rate": GROWTH_RATES[growth_rate] if growth_rate < len(GROWTH_RATES) else f"Rate_{growth_rate}",
        "ability1": ability1,
        "ability2": ability2,
        "gender_ratio": gender_ratio,
        "machines": machines[:100],
    }


def extract_species(project_folder: Path, names: List[str], ability_names: List[str]) -> List[Dict]:
    """Extract all Pokemon base stats."""
    pers_dir = find_dir(project_folder, "personal_")
    if not pers_dir:
        return []
    
    files = list_files_in_dir(pers_dir)
    result = []
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        stats = read_personal_data(data)
        if stats is None:
            continue
        
        abilities = []
        if stats["ability1"] > 0 and stats["ability1"] < len(ability_names):
            abilities.append(ability_names[stats["ability1"]])
        if stats["ability2"] > 0 and stats["ability2"] < len(ability_names) and stats["ability2"] != stats["ability1"]:
            abilities.append(ability_names[stats["ability2"]])
        
        entry = {
            "id": i,
            "name": names[i] if i < len(names) else f"Pokemon_{i}",
            "hp": stats["hp"], "atk": stats["atk"], "def": stats["def"],
            "spa": stats["spa"], "spd": stats["spd"], "spe": stats["spe"],
            "type1": stats["type1"], "type2": stats["type2"],
            "catch_rate": stats["catch_rate"],
            "base_exp": stats["base_exp"],
            "growth_rate": stats["growth_rate"],
            "abilities": abilities,
            "tm_compat": stats["machines"],
        }
        result.append(entry)
    
    return result


# ─── Move Data Reader ────────────────────────────────────────────────────────

MOVE_CATEGORIES = {0: "Status", 1: "Physical", 2: "Special"}
MOVE_TARGETS = {
    0: "Specific", 1: "Random", 2: "AllEnemies", 4: "All",
    8: "User", 16: "UserSide", 32: "OpponentSide", 64: "Specific"
}

def read_move_data(data: bytes) -> Optional[Dict]:
    """Read a single move data entry (Gen 4 format = 44 bytes)."""
    if len(data) < 44:
        return None
    
    effect = struct.unpack_from("<B", data, 0)[0]
    category = struct.unpack_from("<B", data, 1)[0]
    power = struct.unpack_from("<B", data, 2)[0]
    move_type = struct.unpack_from("<B", data, 3)[0]
    accuracy = struct.unpack_from("<B", data, 4)[0]
    pp = struct.unpack_from("<B", data, 5)[0]
    effect_chance = struct.unpack_from("<B", data, 6)[0]
    target = struct.unpack_from("<B", data, 7)[0]
    priority = struct.unpack_from("<b", data, 8)[0]
    # flags at offset 10 (4 bytes)
    # contest data after that
    
    return {
        "effect": effect,
        "category": MOVE_CATEGORIES.get(category, f"Cat_{category}"),
        "power": power,
        "type": TYPE_NAMES[move_type] if move_type < len(TYPE_NAMES) else f"Type_{move_type}",
        "accuracy": accuracy,
        "pp": pp,
        "effect_chance": effect_chance,
        "target": MOVE_TARGETS.get(target, target),
        "priority": priority,
    }


def extract_moves(project_folder: Path, names: List[str]) -> List[Dict]:
    """Extract all move data."""
    move_dir = find_dir(project_folder, "moves_")
    if not move_dir:
        return []
    
    files = list_files_in_dir(move_dir)
    result = []
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        md = read_move_data(data)
        if md is None:
            continue
        
        entry = {
            "id": i,
            "name": names[i] if i < len(names) else f"Move_{i}",
            "type": md["type"],
            "power": md["power"],
            "accuracy": md["accuracy"],
            "pp": md["pp"],
            "category": md["category"],
            "effect": md["effect"],
            "effect_chance": md["effect_chance"],
            "priority": md["priority"],
            "target": md["target"],
        }
        result.append(entry)
    
    return result


# ─── Learnset Reader ─────────────────────────────────────────────────────────

def read_learnset(data: bytes) -> List[Dict]:
    """Read a Pokemon learnset (level-up moves)."""
    if len(data) < 2:
        return []
    
    # Gen 4: pairs of (move_id: u16, level: u16)
    count = len(data) // 4
    moves = []
    for i in range(count):
        move_id, level = struct.unpack_from("<HH", data, i * 4)
        if move_id == 0xFFFF or level == 0xFFFF:
            break
        moves.append({"move_id": move_id, "level": level})
    
    return moves


def extract_learnsets(project_folder: Path, species_names: List[str], move_names: List[str]) -> Dict:
    """Extract all learnsets."""
    ls_dir = find_dir(project_folder, "learnsets_")
    if not ls_dir:
        return {}
    
    files = list_files_in_dir(ls_dir)
    result = {}
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        moves_raw = read_learnset(data)
        
        name = species_names[i] if i < len(species_names) else f"Species_{i}"
        level_up = []
        for m in moves_raw:
            mid = m["move_id"]
            level_up.append({
                "move": move_names[mid] if mid < len(move_names) else f"Move_{mid}",
                "move_id": mid,
                "level": m["level"],
            })
        
        result[name] = {"level_up": level_up, "species_id": i}
    
    return result


# ─── Evolution Reader ────────────────────────────────────────────────────────

def read_evolutions(data: bytes, species_names: List[str]) -> List[Dict]:
    """Read evolution data for a Pokemon (7 evolution slots, 6 bytes each)."""
    if len(data) < 42:
        return []
    
    evolutions = []
    for i in range(7):
        offset = i * 6
        method, param, target = struct.unpack_from("<BHH", data, offset)
        if method == 0:
            continue
        evolutions.append({
            "method": EVO_METHODS.get(method, f"Method_{method}"),
            "method_id": method,
            "param": param,
            "target_species": target,
            "target_name": species_names[target] if target < len(species_names) else f"Species_{target}",
        })
    
    return evolutions


def extract_evolutions(project_folder: Path, species_names: List[str]) -> List[Dict]:
    """Extract all evolution data."""
    evo_dir = find_dir(project_folder, "evolutions_")
    if not evo_dir:
        return []
    
    files = list_files_in_dir(evo_dir)
    result = []
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        evos = read_evolutions(data, species_names)
        if evos:
            name = species_names[i] if i < len(species_names) else f"Species_{i}"
            result.append({
                "species": name,
                "species_id": i,
                "evolutions": evos,
            })
    
    return result


# ─── Encounter Reader ────────────────────────────────────────────────────────

def read_encounter_slots(data: bytes, offset: int, count: int, species_names: List[str]) -> List[Dict]:
    """Read encounter slots from encounter data."""
    slots = []
    for i in range(count):
        pos = offset + i * 4
        if pos + 4 > len(data):
            break
        species_id, min_lv, max_lv = struct.unpack_from("<HBB", data, pos)
        if species_id == 0 or species_id == 0xFFFF:
            continue
        slots.append({
            "species_id": species_id,
            "species": species_names[species_id] if species_id < len(species_names) else f"Species_{species_id}",
            "min_level": min_lv,
            "max_level": max_lv,
        })
    return slots


def extract_encounters(project_folder: Path, species_names: List[str], location_names: List[str]) -> List[Dict]:
    """Extract wild encounter data."""
    enc_dir = find_dir(project_folder, "encounters_")
    if not enc_dir:
        return []
    
    files = list_files_in_dir(enc_dir)
    result = []
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        if len(data) < 20:
            continue
        
        location = location_names[i] if i < len(location_names) else f"Location_{i}"
        entry = {"map_id": i, "location": location}
        
        # Gen 4 encounter format (Platinum):
        # Land: 12 slots (morning/day/night each 12)
        # Water: 5 slots
        # Rock smash: 2 slots (or similar)
        
        # Try land encounters (morning 12 slots at offset 8)
        if len(data) > 8 + 12 * 4:
            land_morning = read_encounter_slots(data, 8, 12, species_names)
            land_day = read_encounter_slots(data, 8 + 12*4, 12, species_names) if len(data) > 8 + 24*4 else []
            land_night = read_encounter_slots(data, 8 + 24*4, 12, species_names) if len(data) > 8 + 36*4 else []
            
            if land_morning:
                entry["land"] = {
                    "morning": land_morning,
                    "day": land_day,
                    "night": land_night,
                }
        
        # Try water encounters (5 slots after land)
        water_offset = 8 + 36 * 4  # after land morning+day+night
        if len(data) > water_offset + 5 * 4:
            water = read_encounter_slots(data, water_offset, 5, species_names)
            if water:
                entry["water"] = water
        
        result.append(entry)
    
    return result


# ─── Trainer Reader ──────────────────────────────────────────────────────────

def extract_trainers(project_folder: Path, trainer_names: List[str], 
                     trainer_classes: List[str], species_names: List[str],
                     move_names: List[str], item_names: List[str]) -> List[Dict]:
    """Extract trainer data."""
    prop_dir = find_dir(project_folder, "trainer_prop_")
    party_dir = find_dir(project_folder, "trainer_party_")
    if not prop_dir:
        return []
    
    prop_files = list_files_in_dir(prop_dir)
    result = []
    
    for i, f in enumerate(prop_files):
        data = f.read_bytes()
        if len(data) < 16:
            continue
        
        # Gen 4 trainer property: variable size
        # Basic structure: battle_type, num_mons, items[4], ai_flags, class
        entry = {
            "id": i,
            "name": trainer_names[i] if i < len(trainer_names) else f"Trainer_{i}",
            "raw_data_length": len(data),
        }
        
        # Read trainer class
        if len(data) > 0:
            entry["class_id"] = struct.unpack_from("<B", data, 0)[0]
            entry["class"] = (trainer_classes[entry["class_id"]] 
                            if entry["class_id"] < len(trainer_classes) 
                            else f"Class_{entry['class_id']}")
        
        # Read battle type and pokemon count
        if len(data) > 1:
            entry["battle_type"] = struct.unpack_from("<B", data, 1)[0]
        if len(data) > 2:
            entry["num_mons"] = struct.unpack_from("<B", data, 2)[0]
        
        # Items (4 slots)
        if len(data) > 6:
            items_raw = struct.unpack_from("<4H", data, 3)
            items = []
            for item_id in items_raw:
                if item_id > 0:
                    items.append(item_names[item_id] if item_id < len(item_names) else f"Item_{item_id}")
            entry["items"] = items
        
        # AI flags
        if len(data) > 8:
            entry["ai_flags"] = struct.unpack_from("<I", data, 7)[0]
        
        # Try reading party data
        if party_dir and i < len(list_files_in_dir(party_dir)):
            party_files = list_files_in_dir(party_dir)
            if i < len(party_files):
                party_data = party_files[i].read_bytes()
                team = parse_trainer_party(party_data, entry.get("num_mons", 1),
                                          species_names, move_names, item_names,
                                          entry.get("battle_type", 0))
                if team:
                    entry["team"] = team
        
        result.append(entry)
    
    return result


def parse_trainer_party(data: bytes, num_mons: int, species_names: List[str],
                        move_names: List[str], item_names: List[str],
                        battle_type: int) -> List[Dict]:
    """Parse trainer party data."""
    if not data:
        return []
    
    team = []
    # Gen 4 party formats:
    # Type 0: species (u16) + level (u16) = 4 bytes each
    # Type 1: + moves[4] = 12 bytes
    # Type 2: + held_item + moves[4] = 14 bytes
    # Type 3: full (ability, IVs, etc.)
    
    entry_sizes = {0: 4, 1: 12, 2: 14, 3: 24}
    entry_size = entry_sizes.get(battle_type, 4)
    
    for i in range(min(num_mons, len(data) // max(entry_size, 1))):
        offset = i * entry_size
        if offset + entry_size > len(data):
            break
        
        mon = {}
        species_id = struct.unpack_from("<H", data, offset)[0]
        level = struct.unpack_from("<H", data, offset + 2)[0]
        
        mon["species_id"] = species_id
        mon["species"] = species_names[species_id] if species_id < len(species_names) else f"Species_{species_id}"
        mon["level"] = level
        
        if battle_type >= 1 and offset + 12 <= len(data):
            moves_raw = struct.unpack_from("<4H", data, offset + 4)
            mon["moves"] = [move_names[m] if m < len(move_names) else f"Move_{m}" for m in moves_raw if m > 0]
            mon["moves_raw"] = list(moves_raw)
        
        if battle_type >= 2 and offset + 14 <= len(data):
            held_item = struct.unpack_from("<H", data, offset + 12)[0]
            mon["held_item_id"] = held_item
            mon["held_item"] = item_names[held_item] if held_item < len(item_names) and held_item > 0 else None
        
        team.append(mon)
    
    return team


# ─── Item Reader ─────────────────────────────────────────────────────────────

def extract_items(project_folder: Path, item_names: List[str]) -> List[Dict]:
    """Extract item data."""
    item_dir = find_dir(project_folder, "items_")
    if not item_dir:
        return []
    
    files = list_files_in_dir(item_dir)
    result = []
    
    for i, f in enumerate(files):
        data = f.read_bytes()
        if len(data) < 8:
            continue
        
        # Gen 4 item data format (variable, typically 40+ bytes)
        entry = {
            "id": i,
            "name": item_names[i] if i < len(item_names) else f"Item_{i}",
            "data_size": len(data),
        }
        
        if len(data) >= 8:
            entry["price"] = struct.unpack_from("<H", data, 4)[0] * 10
            entry["holdable"] = struct.unpack_from("<B", data, 6)[0]
            entry["pocket"] = struct.unpack_from("<B", data, 7)[0]
        
        if len(data) >= 12:
            entry["battle_usage"] = struct.unpack_from("<H", data, 8)[0]
            entry["parameter"] = struct.unpack_from("<H", data, 10)[0]
        
        result.append(entry)
    
    return result


# ─── Main Extraction ─────────────────────────────────────────────────────────

def extract_all(project_folder: str, flags: List[str] = None) -> Dict[str, Any]:
    """Extract all data from a DSPRE project folder."""
    if flags is None:
        flags = ["--all"]
    
    pf = Path(project_folder)
    if not pf.exists():
        raise FileNotFoundError(f"Project folder not found: {project_folder}")
    
    game_id, game_code = detect_game(pf)
    all_flag = "--all" in flags
    
    result = {
        "game_id": game_id,
        "game_code": game_code,
        "project_folder": str(pf),
    }
    
    # Read text archives for names
    text_dir = find_dir(pf, "text_")
    species_names = []
    move_names = []
    ability_names = []
    item_names = []
    type_names = list(TYPE_NAMES)
    location_names = []
    trainer_names = []
    trainer_classes = []
    
    if text_dir:
        files = list_files_in_dir(text_dir)
        all_texts = []
        for f in files:
            data = f.read_bytes()
            if len(data) > 4:
                texts = read_text_archive(data)
                all_texts.append(texts)
        
        # Typical text bank layout for Gen 4:
        # Bank 0: species names (after player/rival name slots)
        # Bank 1: move names
        # Bank 2: ability names
        # Bank 3: item names
        # Bank 4: location names (sometimes split)
        # Bank 5: trainer classes + names
        
        if len(all_texts) > 0:
            # Species names are usually in bank 0 or 1
            for bank in all_texts:
                if len(bank) > 100 and len(species_names) == 0:
                    # Look for a bank with ~500+ entries that starts near index 0
                    species_names = bank
                    break
        
        if len(all_texts) > 1:
            move_names = all_texts[1] if len(all_texts[1]) > 50 else []
        if len(all_texts) > 2:
            ability_names = all_texts[2] if len(all_texts[2]) > 10 else []
        if len(all_texts) > 3:
            item_names = all_texts[3] if len(all_texts[3]) > 50 else []
        if len(all_texts) > 4:
            location_names = all_texts[4] if len(all_texts[4]) > 10 else []
        if len(all_texts) > 5:
            # Trainer names/classes might be combined
            trainer_classes = all_texts[5] if len(all_texts[5]) > 5 else []
        if len(all_texts) > 6:
            trainer_names = all_texts[6] if len(all_texts[6]) > 5 else []
        
        result["text_banks_count"] = len(all_texts)
        result["species_names_count"] = len(species_names)
        result["move_names_count"] = len(move_names)
    
    # Extract requested data
    if all_flag or "--species" in flags:
        result["species"] = extract_species(pf, species_names, ability_names)
    if all_flag or "--moves" in flags:
        result["moves"] = extract_moves(pf, move_names)
    if all_flag or "--learnsets" in flags:
        result["learnsets"] = extract_learnsets(pf, species_names, move_names)
    if all_flag or "--evolutions" in flags:
        result["evolutions"] = extract_evolutions(pf, species_names)
    if all_flag or "--encounters" in flags:
        result["encounters"] = extract_encounters(pf, species_names, location_names)
    if all_flag or "--trainers" in flags:
        result["trainers"] = extract_trainers(pf, trainer_names, trainer_classes,
                                              species_names, move_names, item_names)
    if all_flag or "--items" in flags:
        result["items"] = extract_items(pf, item_names)
    
    return result


def main():
    if len(sys.argv) < 2:
        print("Usage: python dspre_bridge.py <project_folder> [--species] [--moves] [--learnsets] [--evolutions] [--encounters] [--trainers] [--items] [--all]", 
              file=sys.stderr)
        sys.exit(1)
    
    project_folder = sys.argv[1]
    flags = sys.argv[2:]
    
    try:
        result = extract_all(project_folder, flags)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception as ex:
        print(f"FATAL: {ex}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()