"""
Extract encounter data from PKHeX binary resources (.pkl files).
Decodes FireRed wild encounter tables and outputs structured Python data.
"""
import struct
import os
import json

PKHEX_ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "repos", "PKHeX-source", "PKHeX.Core", "Resources")

# --- Location names (line index = location ID) ---
LOCATION_FILE = os.path.join(PKHEX_ROOT, "text", "locations", "gen3", "text_rsefrlg_00000_en.txt")

# --- Binary encounter data ---
ENCOUNTER_FR = os.path.join(PKHEX_ROOT, "legality", "wild", "Gen3", "encounter_fr.pkl")
ENCOUNTER_LG = os.path.join(PKHEX_ROOT, "legality", "wild", "Gen3", "encounter_lg.pkl")

# --- Personal (stats/types) ---
PERSONAL_FR = os.path.join(PKHEX_ROOT, "byte", "personal", "personal_fr")

# --- Learnsets ---
LEARNSET_FR = os.path.join(PKHEX_ROOT, "byte", "levelup", "lvlmove_fr.pkl")

# SlotType3 enum mapping
SLOT_TYPES = {
    0: "Grass",
    1: "Surf",
    2: "Old_Rod",
    3: "Good_Rod",
    4: "Super_Rod",
    5: "Rock_Smash",
    6: "SwarmGrass50",
    7: "SwarmFish50",
}

# Gen 3 type IDs
TYPE_NAMES = {
    0: "Normal", 1: "Fighting", 2: "Flying", 3: "Poison",
    4: "Ground", 5: "Rock", 6: "Bug", 7: "Ghost",
    8: "Steel", 9: "???", 10: "Fire", 11: "Water",
    12: "Grass", 13: "Electric", 14: "Psychic", 15: "Ice",
    16: "Dragon", 17: "Dark",
}

# Species names (Gen 1-3, IDs 1-386)
SPECIES_NAMES = [
    "None",
    "Bulbasaur","Ivysaur","Venusaur","Charmander","Charmeleon","Charizard",
    "Squirtle","Wartortle","Blastoise","Caterpie","Metapod","Butterfree",
    "Weedle","Kakuna","Beedrill","Pidgey","Pidgeotto","Pidgeot",
    "Rattata","Raticate","Spearow","Fearow","Ekans","Arbok",
    "Pikachu","Raichu","Sandshrew","Sandslash","Nidoran♀","Nidorina",
    "Nidoqueen","Nidoran♂","Nidorino","Nidoking","Clefairy","Clefable",
    "Vulpix","Ninetales","Jigglypuff","Wigglytuff","Zubat","Golbat",
    "Oddish","Gloom","Vileplume","Paras","Parasect","Venonat","Venomoth",
    "Diglett","Dugtrio","Meowth","Persian","Psyduck","Golduck",
    "Mankey","Primeape","Growlithe","Arcanine","Poliwag","Poliwhirl",
    "Poliwrath","Abra","Kadabra","Alakazam","Machop","Machoke","Machamp",
    "Bellsprout","Weepinbell","Victreebel","Tentacool","Tentacruel",
    "Geodude","Graveler","Golem","Ponyta","Rapidash","Slowpoke","Slowbro",
    "Magnemite","Magneton","Farfetch'd","Doduo","Dodrio","Seel","Dewgong",
    "Grimer","Muk","Shellder","Cloyster","Gastly","Haunter","Gengar",
    "Onix","Drowzee","Hypno","Krabby","Kingler","Voltorb","Electrode",
    "Exeggcute","Exeggutor","Cubone","Marowak","Hitmonlee","Hitmonchan",
    "Lickitung","Koffing","Weezing","Rhyhorn","Rhydon","Chansey",
    "Tangela","Kangaskhan","Horsea","Seadra","Goldeen","Seaking",
    "Staryu","Starmie","Mr. Mime","Scyther","Jynx","Electabuzz","Magmar",
    "Pinsir","Tauros","Magikarp","Gyarados","Lapras","Ditto",
    "Eevee","Vaporeon","Jolteon","Flareon","Porygon","Omanyte","Omastar",
    "Kabuto","Kabutops","Aerodactyl","Snorlax","Articuno","Zapdos",
    "Moltres","Dratini","Dragonair","Dragonite","Mewtwo","Mew",
    # Gen 2 (152-251)
    "Chikorita","Bayleef","Meganium","Cyndaquil","Quilava","Typhlosion",
    "Totodile","Croconaw","Feraligatr","Sentret","Furret","Hoothoot",
    "Noctowl","Ledyba","Ledian","Spinarak","Ariados","Crobat",
    "Chinchou","Lanturn","Pichu","Cleffa","Igglybuff","Togepi","Togetic",
    "Natu","Xatu","Mareep","Flaaffy","Ampharos","Bellossom",
    "Marill","Azumarill","Sudowoodo","Politoed","Hoppip","Skiploom",
    "Jumpluff","Aipom","Sunkern","Sunflora","Yanma","Wooper","Quagsire",
    "Espeon","Umbreon","Murkrow","Slowking","Misdreavus","Unown",
    "Wobbuffet","Girafarig","Pineco","Forretress","Dunsparce","Gligar",
    "Steelix","Snubbull","Granbull","Qwilfish","Scizor","Shuckle",
    "Heracross","Sneasel","Teddiursa","Ursaring","Slugma","Magcargo",
    "Swinub","Piloswine","Corsola","Remoraid","Octillery","Delibird",
    "Mantine","Skarmory","Houndour","Houndoom","Kingdra","Phanpy",
    "Donphan","Porygon2","Stantler","Smeargle","Tyrogue","Hitmontop",
    "Smoochum","Elekid","Magby","Miltank","Blissey","Raikou","Entei",
    "Suicune","Larvitar","Pupitar","Tyranitar","Lugia","Ho-Oh","Celebi",
    # Gen 3 (252-386)
    "Treecko","Grovyle","Sceptile","Torchic","Combusken","Blaziken",
    "Mudkip","Marshtomp","Swampert","Poochyena","Mightyena","Zigzagoon",
    "Linoone","Wurmple","Silcoon","Beautifly","Cascoon","Dustox",
    "Lotad","Lombre","Ludicolo","Seedot","Nuzleaf","Shiftry",
    "Taillow","Swellow","Wingull","Pelipper","Ralts","Kirlia","Gardevoir",
    "Surskit","Masquerain","Shroomish","Breloom","Slakoth","Vigoroth",
    "Slaking","Nincada","Ninjask","Shedinja","Whismur","Loudred",
    "Exploud","Makuhita","Hariyama","Azurill","Nosepass","Skitty",
    "Delcatty","Sableye","Mawile","Aron","Lairon","Aggron",
    "Meditite","Medicham","Electrike","Manectric","Plusle","Minun",
    "Volbeat","Illumise","Roselia","Gulpin","Swalot","Carvanha",
    "Sharpedo","Wailmer","Wailord","Numel","Camerupt","Torkoal",
    "Spoink","Grumpig","Spinda","Trapinch","Vibrava","Flygon",
    "Cacnea","Cacturne","Swablu","Altaria","Zangoose","Seviper",
    "Lunatone","Solrock","Barboach","Whiscash","Corphish","Crawdaunt",
    "Baltoy","Claydol","Lileep","Cradily","Anorith","Armaldo",
    "Feebas","Milotic","Castform","Kecleon","Shuppet","Banette",
    "Duskull","Dusclops","Tropius","Chimecho","Absol","Wynaut",
    "Snorunt","Glalie","Spheal","Sealeo","Walrein","Clamperl",
    "Huntail","Gorebyss","Relicanth","Luvdisc","Bagon","Shelgon",
    "Salamence","Beldum","Metang","Metagross","Regirock","Regice",
    "Registeel","Latias","Latios","Kyogre","Groudon","Rayquaza",
    "Jirachi","Deoxys",
]


def load_location_names():
    """Load location ID -> name mapping from PKHeX text file."""
    with open(LOCATION_FILE, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    return {i: name for i, name in enumerate(lines) if name}


def parse_binlinker(data):
    """Parse BinLinkerAccessor format: 2-byte ident + u16 count + u32 offsets."""
    ident = data[0:2].decode("ascii", errors="replace")
    count = struct.unpack_from("<H", data, 2)[0]
    entries = []
    for i in range(count):
        offset_pos = 4 + i * 4
        start = struct.unpack_from("<I", data, offset_pos)[0]
        end = struct.unpack_from("<I", data, offset_pos + 4)[0]
        entries.append(data[start:end])
    return ident, entries


def parse_encounter_area(entry_data):
    """Parse one encounter area from binary data."""
    if len(entry_data) < 4:
        return None
    location = entry_data[0]
    slot_type = entry_data[2]
    rate = entry_data[3]

    slot_data = entry_data[4:]
    slot_size = 10
    slot_count = len(slot_data) // slot_size

    slots = []
    for i in range(slot_count):
        off = i * slot_size
        species = struct.unpack_from("<H", slot_data, off)[0]
        form = slot_data[off + 2]
        slot_num = slot_data[off + 3]
        min_lv = slot_data[off + 4]
        max_lv = slot_data[off + 5]
        if species > 0 and species < len(SPECIES_NAMES):
            slots.append({
                "species_id": species,
                "species": SPECIES_NAMES[species],
                "slot": slot_num,
                "min_level": min_lv,
                "max_level": max_lv,
            })

    return {
        "location_id": location,
        "slot_type": SLOT_TYPES.get(slot_type, f"Unknown({slot_type})"),
        "rate": rate,
        "slots": slots,
    }


def extract_encounters(pkl_path):
    """Extract all encounter areas from a .pkl file."""
    with open(pkl_path, "rb") as f:
        data = f.read()
    ident, entries = parse_binlinker(data)
    areas = []
    for entry in entries:
        area = parse_encounter_area(entry)
        if area and area["slots"]:
            areas.append(area)
    return areas


def parse_personal_info(data, species_id):
    """Parse 28-byte PersonalInfo3 entry."""
    off = species_id * 28
    if off + 28 > len(data):
        return None
    hp, atk, dfn, spe, spa, spd = struct.unpack_from("BBBBBB", data, off)
    type1, type2 = data[off + 6], data[off + 7]
    catch_rate = data[off + 8]
    ability1, ability2 = data[off + 22], data[off + 23]
    return {
        "hp": hp, "atk": atk, "dfn": dfn, "spa": spa, "spd": spd, "spe": spe,
        "type1": TYPE_NAMES.get(type1, f"?{type1}"),
        "type2": TYPE_NAMES.get(type2, f"?{type2}"),
        "catch_rate": catch_rate,
        "ability1": ability1,
        "ability2": ability2,
    }


def parse_binlinker16(data):
    """Parse BinLinkerAccessor16 format: 2-byte ident + u16 count + u16 offsets."""
    ident = data[0:2].decode("ascii", errors="replace")
    count = struct.unpack_from("<H", data, 2)[0]
    entries = []
    for i in range(count):
        offset_pos = 4 + i * 2
        start = struct.unpack_from("<H", data, offset_pos)[0]
        if i + 1 < count:
            end = struct.unpack_from("<H", data, offset_pos + 2)[0]
        else:
            end = len(data)
        entries.append(data[start:end])
    return ident, entries


def parse_learnset(entry_data):
    """Parse a learnset entry: pairs of (move_id:u16, level:u16), terminated by 0xFFFF."""
    moves = []
    i = 0
    while i + 3 < len(entry_data):
        move_id = struct.unpack_from("<H", entry_data, i)[0]
        level = struct.unpack_from("<H", entry_data, i + 2)[0]
        if move_id == 0xFFFF:
            break
        moves.append({"move_id": move_id, "level": level})
        i += 4
    return moves


def main():
    print("=" * 70)
    print("PKHeX Data Extraction for FireRed/LeafGreen")
    print("=" * 70)

    # Load location names
    loc_names = load_location_names()
    frlg_locs = {k: v for k, v in loc_names.items() if 88 <= k <= 196}
    print(f"\n--- FRLG Location Names (IDs 88-196) ---")
    for loc_id, name in sorted(frlg_locs.items()):
        print(f"  {loc_id:3d}: {name}")

    # Extract FR encounters
    print(f"\n--- FireRed Wild Encounters ---")
    fr_areas = extract_encounters(ENCOUNTER_FR)
    print(f"  Total encounter areas: {len(fr_areas)}")

    # Group by location
    by_location = {}
    for area in fr_areas:
        loc = area["location_id"]
        loc_name = loc_names.get(loc, f"Unknown({loc})")
        key = (loc, loc_name)
        if key not in by_location:
            by_location[key] = {}
        method = area["slot_type"]
        if method not in by_location[key]:
            by_location[key][method] = []
        for slot in area["slots"]:
            by_location[key][method].append(slot)

    # Print encounters grouped by location and method
    for (loc_id, loc_name), methods in sorted(by_location.items()):
        # Only show FRLG locations
        if loc_id < 88 or loc_id > 196:
            continue
        print(f"\n  [{loc_id}] {loc_name}:")
        for method, slots in sorted(methods.items()):
            # Deduplicate species per method
            seen = set()
            unique = []
            for s in slots:
                if s["species"] not in seen:
                    seen.add(s["species"])
                    unique.append(s)
            print(f"    {method}:")
            for s in unique:
                lv = f"Lv{s['min_level']}-{s['max_level']}" if s['min_level'] != s['max_level'] else f"Lv{s['min_level']}"
                print(f"      {s['species']:15s}  {lv}")

    # Extract LG encounters for comparison
    print(f"\n--- LeafGreen Exclusive Differences ---")
    lg_areas = extract_encounters(ENCOUNTER_LG)
    # Compare FR vs LG by location+method
    lg_by_loc = {}
    for area in lg_areas:
        loc = area["location_id"]
        key = (loc, area["slot_type"])
        if key not in lg_by_loc:
            lg_by_loc[key] = set()
        for slot in area["slots"]:
            lg_by_loc[key].add(slot["species"])

    fr_by_loc = {}
    for area in fr_areas:
        loc = area["location_id"]
        key = (loc, area["slot_type"])
        if key not in fr_by_loc:
            fr_by_loc[key] = set()
        for slot in area["slots"]:
            fr_by_loc[key].add(slot["species"])

    for key in sorted(set(list(lg_by_loc.keys()) + list(fr_by_loc.keys()))):
        loc_id, method = key
        if loc_id < 88 or loc_id > 196:
            continue
        fr_set = fr_by_loc.get(key, set())
        lg_set = lg_by_loc.get(key, set())
        fr_only = fr_set - lg_set
        lg_only = lg_set - fr_set
        if fr_only or lg_only:
            loc_name = loc_names.get(loc_id, f"Unknown({loc_id})")
            print(f"  [{loc_id}] {loc_name} - {method}:")
            if fr_only:
                print(f"    FR only: {', '.join(sorted(fr_only))}")
            if lg_only:
                print(f"    LG only: {', '.join(sorted(lg_only))}")

    # Summary of methods per location
    print(f"\n--- Encounter Methods Summary (FRLG Locations) ---")
    for (loc_id, loc_name), methods in sorted(by_location.items()):
        if loc_id < 88 or loc_id > 196:
            continue
        method_list = sorted(methods.keys())
        surf_fish = [m for m in method_list if m in ("Surf", "Old_Rod", "Good_Rod", "Super_Rod")]
        if surf_fish:
            print(f"  [{loc_id:3d}] {loc_name:30s}: {', '.join(method_list)}")
            print(f"         ^ Needs: {', '.join(surf_fish)}")


if __name__ == "__main__":
    main()
