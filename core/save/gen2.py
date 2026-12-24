"""Gen 2 save file parser (Crystal/Gold/Silver).

Crystal save files are 32KB (32768 bytes) with optional RTC footer
(mGBA adds 48 bytes). The format uses SRAM banks with a specific
layout for player data, pokemon, boxes, and items.

Key differences from Gen 3:
- DVs (0-15) instead of IVs (0-31), no natures, no abilities
- Gen 2 character encoding (different from ASCII)
- PokeList2 format for party/box pokemon
- BCD-encoded money
- Species IDs are National Dex numbers
"""
import struct
import json
from pathlib import Path
from core.save.base import SaveParser


# ─── Gen 2 Character Map (International) ────────────────────────────────────
# From pokecrystal/constants/charmap.asm
_CHAR_MAP = {
    0x50: '',  # string terminator
    0x7F: ' ',
    0x80: 'A', 0x81: 'B', 0x82: 'C', 0x83: 'D', 0x84: 'E',
    0x85: 'F', 0x86: 'G', 0x87: 'H', 0x88: 'I', 0x89: 'J',
    0x8A: 'K', 0x8B: 'L', 0x8C: 'M', 0x8D: 'N', 0x8E: 'O',
    0x8F: 'P', 0x90: 'Q', 0x91: 'R', 0x92: 'S', 0x93: 'T',
    0x94: 'U', 0x95: 'V', 0x96: 'W', 0x97: 'X', 0x98: 'Y',
    0x99: 'Z',
    0xA0: 'a', 0xA1: 'b', 0xA2: 'c', 0xA3: 'd', 0xA4: 'e',
    0xA5: 'f', 0xA6: 'g', 0xA7: 'h', 0xA8: 'i', 0xA9: 'j',
    0xAA: 'k', 0xAB: 'l', 0xAC: 'm', 0xAD: 'n', 0xAE: 'o',
    0xAF: 'p', 0xB0: 'q', 0xB1: 'r', 0xB2: 's', 0xB3: 't',
    0xB4: 'u', 0xB5: 'v', 0xB6: 'w', 0xB7: 'x', 0xB8: 'y',
    0xB9: 'z',
    0xF6: '0', 0xF7: '1', 0xF8: '2', 0xF9: '3', 0xFA: '4',
    0xFB: '5', 0xFC: '6', 0xFD: '7', 0xFE: '8', 0xFF: '9',
    # Special characters
    0xE8: '-', 0xE3: '?', 0xE6: '!', 0xE4: '.', 0xE9: ',',
    0xE0: '(', 0xE1: ')', 0xE7: ':', 0xE2: ';', 0xED: "'",
    0xEA: 'é', 0xEB: '♂', 0xEC: '♀', 0xEE: '/', 0xEF: '-',
    0x9A: '(', 0x9B: ')', 0x9C: ':', 0x9D: ';', 0x9E: '[',
    0x9F: ']',
    0xC0: 'Ä', 0xC1: 'Ö', 0xC2: 'Ü',
    0xC3: 'ä', 0xC4: 'ö', 0xC5: 'ü',
    0x75: '…',
}


def _decode_str(data, max_len=11):
    """Decode Gen 2 character encoding to Python string."""
    result = []
    for b in data[:max_len]:
        if b == 0x50:  # terminator
            break
        ch = _CHAR_MAP.get(b, '?')
        if ch:
            result.append(ch)
    return ''.join(result)


# ─── Species name lookup ─────────────────────────────────────────────────────
# Build National Dex → species name mapping
_ndex_to_name = None


def _get_ndex_to_name():
    """Load National Dex → species name mapping from ndex_to_name.json."""
    global _ndex_to_name
    if _ndex_to_name is not None:
        return _ndex_to_name
    _ndex_to_name = {}
    ndex_path = Path(__file__).resolve().parent.parent.parent / "data" / "crystal" / "ndex_to_name.json"
    if ndex_path.exists():
        with open(ndex_path) as f:
            data = json.load(f)
        # Keys are string ndex, values are species names
        _ndex_to_name = {int(k): v for k, v in data.items()}
    return _ndex_to_name


def _species_id_to_name(species_id):
    """Species name of a Gen 2 species ID, which is its National Dex number."""
    if species_id in (0, 0xFF):
        return ""
    if species_id == 0xFD:  # Egg marker
        return "Egg"
    return _get_ndex_to_name().get(species_id, f"Species_{species_id}")


# ─── Move ID → Name ─────────────────────────────────────────────────────────
_move_names = None


def _load_move_names():
    """Load Crystal move data for name lookups.

    moves.json keys are in move ID order (Pound=1, Karate Chop=2, ...).
    We enumerate keys to build the ID→name mapping.
    """
    global _move_names
    if _move_names is not None:
        return _move_names
    moves_path = Path(__file__).resolve().parent.parent.parent / "data" / "crystal" / "moves.json"
    if moves_path.exists():
        with open(moves_path) as f:
            data = json.load(f)
        _move_names = {}
        for i, name in enumerate(data.keys(), start=1):
            _move_names[i] = name
    else:
        _move_names = {}
    return _move_names


def _move_id_to_name(move_id):
    """Convert Gen 2 move ID to move name."""
    if move_id == 0:
        return ""
    names = _load_move_names()
    return names.get(move_id, f"Move_{move_id}")


# ─── Item ID → Name ─────────────────────────────────────────────────────────
# From pokecrystal/constants/item_constants.asm (0 = no item). TMs start at 0xBF
# and HMs at 0xF3; 0xC3 and 0xDC are unused gaps inside the TM range.
_GEN2_ITEMS = {
    0x01: "Master Ball", 0x02: "Ultra Ball", 0x03: "Bright Powder", 0x04: "Great Ball",
    0x05: "Poké Ball", 0x06: "Town Map", 0x07: "Bicycle", 0x08: "Moon Stone", 0x09: "Antidote",
    0x0A: "Burn Heal", 0x0B: "Ice Heal", 0x0C: "Awakening", 0x0D: "Parlyz Heal",
    0x0E: "Full Restore", 0x0F: "Max Potion", 0x10: "Hyper Potion", 0x11: "Super Potion",
    0x12: "Potion", 0x13: "Escape Rope", 0x14: "Repel", 0x15: "Max Elixer", 0x16: "Fire Stone",
    0x17: "Thunder Stone", 0x18: "Water Stone", 0x1A: "HP Up", 0x1B: "Protein", 0x1C: "Iron",
    0x1D: "Carbos", 0x1E: "Lucky Punch", 0x1F: "Calcium", 0x20: "Rare Candy", 0x21: "X Accuracy",
    0x22: "Leaf Stone", 0x23: "Metal Powder", 0x24: "Nugget", 0x25: "Poké Doll", 0x26: "Full Heal",
    0x27: "Revive", 0x28: "Max Revive", 0x29: "Guard Spec.", 0x2A: "Super Repel", 0x2B: "Max Repel",
    0x2C: "Dire Hit", 0x2E: "Fresh Water", 0x2F: "Soda Pop", 0x30: "Lemonade", 0x31: "X Attack",
    0x33: "X Defend", 0x34: "X Speed", 0x35: "X Special", 0x36: "Coin Case", 0x37: "Itemfinder",
    0x38: "Poké Flute", 0x39: "Exp. Share", 0x3A: "Old Rod", 0x3B: "Good Rod", 0x3C: "Silver Leaf",
    0x3D: "Super Rod", 0x3E: "PP Up", 0x3F: "Ether", 0x40: "Max Ether", 0x41: "Elixer",
    0x42: "Red Scale", 0x43: "Secret Potion", 0x44: "S.S. Ticket", 0x45: "Mystery Egg",
    0x46: "Clear Bell", 0x47: "Silver Wing", 0x48: "Moomoo Milk", 0x49: "Quick Claw",
    0x4A: "PsnCureBerry", 0x4B: "Gold Leaf", 0x4C: "Soft Sand", 0x4D: "Sharp Beak",
    0x4E: "PrzCureBerry", 0x4F: "Burnt Berry", 0x50: "Ice Berry", 0x51: "Poison Barb",
    0x52: "King's Rock", 0x53: "Bitter Berry", 0x54: "Mint Berry", 0x55: "Red Apricorn",
    0x56: "TinyMushroom", 0x57: "Big Mushroom", 0x58: "SilverPowder", 0x59: "Blu Apricorn",
    0x5B: "Amulet Coin", 0x5C: "Ylw Apricorn", 0x5D: "Grn Apricorn", 0x5E: "Cleanse Tag",
    0x5F: "Mystic Water", 0x60: "TwistedSpoon", 0x61: "Wht Apricorn", 0x62: "Black Belt",
    0x63: "Blk Apricorn", 0x65: "Pnk Apricorn", 0x66: "BlackGlasses", 0x67: "SlowpokeTail",
    0x68: "Pink Bow", 0x69: "Stick", 0x6A: "Smoke Ball", 0x6B: "NeverMeltIce", 0x6C: "Magnet",
    0x6D: "MiracleBerry", 0x6E: "Pearl", 0x6F: "Big Pearl", 0x70: "Everstone", 0x71: "Spell Tag",
    0x72: "Rage Candy Bar", 0x73: "GS Ball", 0x74: "Blue Card", 0x75: "Miracle Seed",
    0x76: "Thick Club", 0x77: "Focus Band", 0x79: "Energypowder", 0x7A: "Energy Root",
    0x7B: "Heal Powder", 0x7C: "Revival Herb", 0x7D: "Hard Stone", 0x7E: "Lucky Egg",
    0x7F: "Card Key", 0x80: "Machine Part", 0x81: "Egg Ticket", 0x82: "Lost Item", 0x83: "Stardust",
    0x84: "Star Piece", 0x85: "Basement Key", 0x86: "Pass", 0x8A: "Charcoal", 0x8B: "Berry Juice",
    0x8C: "Scope Lens", 0x8F: "Metal Coat", 0x90: "Dragon Fang", 0x92: "Leftovers",
    0x96: "Mysteryberry", 0x97: "Dragon Scale", 0x98: "Berserk Gene", 0x9C: "Sacred Ash",
    0x9D: "Heavy Ball", 0x9E: "Flower Mail", 0x9F: "Level Ball", 0xA0: "Lure Ball",
    0xA1: "Fast Ball", 0xA3: "Light Ball", 0xA4: "Friend Ball", 0xA5: "Moon Ball",
    0xA6: "Love Ball", 0xA7: "Normal Box", 0xA8: "Gorgeous Box", 0xA9: "Sun Stone",
    0xAA: "Polkadot Bow", 0xAC: "Up-Grade", 0xAD: "Berry", 0xAE: "Gold Berry",
    0xAF: "Squirt Bottle", 0xB1: "Park Ball", 0xB2: "Rainbow Wing", 0xB4: "Brick Piece",
    0xB5: "Surf Mail", 0xB6: "Light Blue Mail", 0xB7: "Portrait Mail", 0xB8: "Lovely Mail",
    0xB9: "Eon Mail", 0xBA: "Morph Mail", 0xBB: "Blue Sky Mail", 0xBC: "Music Mail",
    0xBD: "Mirage Mail",
}
_TM_IDS = [i for i in range(0xBF, 0xF3) if i not in (0xC3, 0xDC)]
_GEN2_ITEMS.update({item: f"TM{n:02d}" for n, item in enumerate(_TM_IDS, 1)})
_GEN2_ITEMS.update({0xF2 + n: f"HM{n:02d}" for n in range(1, 8)})


def _item_id_to_name(item_id):
    """Convert Gen 2 item ID to item name."""
    if item_id == 0 or item_id == 0xFF:
        return ""
    name = _GEN2_ITEMS.get(item_id)
    if name:
        return name
    # Fallback: try loading from item_names.json if it exists
    return f"Item_{item_id}"


# ─── Crystal Offsets (International) ────────────────────────────────────────
class CrystalOffsets:
    """Save file offsets for International Crystal."""
    OPTIONS = 0x2000
    TRAINER1 = 0x2009
    RIVAL = 0x2021
    DAYLIGHT_SAVINGS = 0x2042
    TIME_PLAYED = 0x2052
    PALETTE = 0x206A
    MONEY = 0x23DC
    JOHTO_BADGES = 0x23E5
    POUCH_TMHM = 0x23E7
    POUCH_ITEM = 0x2420
    POUCH_KEY = 0x244A
    POUCH_BALL = 0x2465
    POUCH_PC = 0x247F
    CURRENT_BOX_INDEX = 0x2700
    BOX_NAMES = 0x2703
    BLUE_CARD_POINTS = 0x27D9
    PARTY = 0x2865
    POKEDEX_CAUGHT = 0x2A27
    POKEDEX_SEEN = 0x2A47
    CURRENT_BOX = 0x2D10
    GENDER = 0x3E3D

    # PokeList constants (International)
    STRING_LENGTH = 11  # 1 byte per char, max 11 chars for OT/Nick
    BOX_SLOTS = 20      # Non-Japanese boxes have 20 slots
    NUM_BOXES = 14

    # Pokemon sizes
    SIZE_2STORED = 32   # Box pokemon data size
    SIZE_2PARTY = 48    # Party pokemon data size (32 + 16 extra)

    # Box data offsets in save
    # Boxes 0-6 at 0x4000, boxes 7-13 at 0x6000
    BOX_REGION1_START = 0x4000
    BOX_REGION2_START = 0x6000


# ─── Level from EXP ─────────────────────────────────────────────────────────
def _exp_to_level(exp, growth_rate):
    """Convert EXP total to level using growth rate.

    growth_rate: index 0-5
      0 = Medium Fast (n^3)
      1 = Slightly Fast
      2 = Slightly Slow
      3 = Medium Slow (6n^3/5 - 15n^2 + 100n - 140)
      4 = Fast (4n^3/5)
      5 = Slow (5n^3/4)
    """
    for lv in range(100, 0, -1):
        if growth_rate == 0:
            needed = lv ** 3
        elif growth_rate == 3:
            needed = (6 * lv ** 3 // 5) - 15 * lv * lv + 100 * lv - 140
        elif growth_rate == 4:
            needed = 4 * lv ** 3 // 5
        elif growth_rate == 5:
            needed = 5 * lv ** 3 // 4
        else:
            # Slightly Fast/Slow are unused in Gen 2
            needed = lv ** 3
        if exp >= needed:
            return lv
    return 1


# ─── Growth rates from species data ─────────────────────────────────────────
_growth_rates = None


def _load_growth_rates():
    """Load growth rate data for Crystal species."""
    global _growth_rates
    if _growth_rates is not None:
        return _growth_rates
    gr_path = Path(__file__).resolve().parent.parent.parent / "data" / "crystal" / "growth_rates.json"
    if gr_path.exists():
        with open(gr_path) as f:
            _growth_rates = json.load(f)
    else:
        _growth_rates = {}
    return _growth_rates


def _get_growth_rate(species_name):
    """Get growth rate index for a species (0-5)."""
    rates = _load_growth_rates()
    # growth_rates.json maps rate_name → [species_list]
    rate_map = {
        "medium_fast": 0, "slightly_fast": 1, "slightly_slow": 2,
        "medium_slow": 3, "fast": 4, "slow": 5,
    }
    for rate_name, species_list in rates.items():
        if species_name in species_list:
            return rate_map.get(rate_name, 0)
    return 0  # Default: Medium Fast


# ─── PK2 Pokemon Structure ──────────────────────────────────────────────────
# Stored (box) pokemon: 32 bytes
#  +0:  u8 species (National Dex number, 0 = empty)
#  +1:  u8 held_item
#  +2:  u8[4] moves
#  +6:  u16 ot_id (big-endian)
#  +8:  u8[3] exp (3 bytes, big-endian 24-bit)
#  +11: u16[5] stat_exp (hp, atk, def, spd, spc)
#  +21: u16 dvs (4 bits each: atk, def, speed, special)
#  +23: u8[4] pp (with PP Ups in upper 2 bits)
#  +27: u8 happiness
#  +28: u8 pokerus
#  +29: u8 caught time (2 bits) + level (6), u8 OT gender (1) + location (7)
#  +31: u8 level (box only?)

# Party pokemon: stored (32 bytes) + 16 extra:
#  +32: u8 status
#  +33: u8 unused
#  +34: u16 hp (current, big-endian)
#  +36: u16 max_hp
#  +38: u16 atk
#  +40: u16 def
#  +42: u16 spd
#  +44: u16 sat (sp_atk)
#  +46: u16 sdf (sp_def)


def _parse_pokemon_stored(data, offset=0):
    """Parse a box (stored) PK2 pokemon from raw bytes.

    Returns dict with pokemon data, or None if species is 0.
    """
    if offset + 32 > len(data):
        return None

    species_id = data[offset]
    if species_id == 0 or species_id == 0xFF:
        return None

    held_item = data[offset + 1]
    moves_raw = [data[offset + 2 + i] for i in range(4)]
    ot_id = (data[offset + 6] << 8) | data[offset + 7]
    exp = (data[offset + 8] << 16) | (data[offset + 9] << 8) | data[offset + 10]

    # Stat EXP: 5 × u16 big-endian (HP, ATK, DEF, SPD, SPC)
    stat_exp = []
    for i in range(5):
        se = (data[offset + 11 + i * 2] << 8) | data[offset + 12 + i * 2]
        stat_exp.append(se)

    dvs = (data[offset + 21] << 8) | data[offset + 22]
    pp = [data[offset + 23 + i] for i in range(4)]
    happiness = data[offset + 27]
    pokerus = data[offset + 28]
    caught_data = (data[offset + 29] << 8) | data[offset + 30]
    level = data[offset + 31] if offset + 31 < len(data) else 0

    # Convert species ID
    species_name = _species_id_to_name(species_id)

    # Convert moves
    moves = [_move_id_to_name(m) for m in moves_raw if m != 0]

    return {
        "species": species_name,
        "species_id": species_id,
        "held_item": _item_id_to_name(held_item) if held_item else "",
        "moves": moves,
        "ot_id": ot_id,
        "exp": exp,
        "stat_exp": tuple(stat_exp),  # hp, atk, def, spd, spc
        "dvs": dvs,
        "pp": pp,
        "happiness": happiness,
        "pokerus": pokerus,
        "caught_data": caught_data,
        "level": level,
        "is_egg": species_id == 0xFD,
    }


def _parse_pokemon_party(data, offset=0):
    """Parse a party PK2 pokemon (48 bytes = 32 stored + 16 party stats).

    Returns dict with pokemon data including current stats, or None if empty.
    """
    if offset + 48 > len(data):
        return None

    mon = _parse_pokemon_stored(data, offset)
    if mon is None:
        return None

    # Party stats (big-endian u16)
    status = data[offset + 32]
    hp = (data[offset + 34] << 8) | data[offset + 35]
    max_hp = (data[offset + 36] << 8) | data[offset + 37]
    atk = (data[offset + 38] << 8) | data[offset + 39]
    def_ = (data[offset + 40] << 8) | data[offset + 41]
    spd = (data[offset + 42] << 8) | data[offset + 43]
    sat = (data[offset + 44] << 8) | data[offset + 45]
    sdf = (data[offset + 46] << 8) | data[offset + 47]

    mon["status"] = status
    mon["hp"] = hp
    mon["max_hp"] = max_hp
    mon["attack"] = atk
    mon["defense"] = def_
    mon["sp_attack"] = sat
    mon["sp_defense"] = sdf
    mon["speed"] = spd

    return mon


# ─── PokeList2 Parser ───────────────────────────────────────────────────────
def _parse_pokelist_party(data, offset=0, capacity=6):
    """Parse a PokeList2 party format.

    Format:
      u8 count
      s8[capacity+1] species markers (0xFF=empty, 0xFD=egg, else=species)
      body[capacity]  (48 bytes each for party)
      ot_str[capacity] (STRING_LENGTH bytes each)
      nick_str[capacity] (STRING_LENGTH bytes each)

    Returns list of parsed pokemon dicts.
    """
    O = CrystalOffsets
    count = data[offset]
    if count > capacity:
        count = capacity

    header_size = 1 + (capacity + 1)  # count + species markers + end marker
    body_start = offset + header_size
    body_size = O.SIZE_2PARTY  # 48 bytes per party pokemon
    ot_start = body_start + (capacity * body_size)
    nick_start = ot_start + (capacity * O.STRING_LENGTH)

    pokemon = []
    for i in range(count):
        marker = data[offset + 1 + i]
        if marker == 0 or marker == 0xFF:
            continue

        body_off = body_start + (i * body_size)
        mon = _parse_pokemon_party(data, body_off)
        if mon is None:
            continue

        # Read OT name
        ot_off = ot_start + (i * O.STRING_LENGTH)
        ot_name = _decode_str(data[ot_off:ot_off + O.STRING_LENGTH], O.STRING_LENGTH)
        mon["ot"] = ot_name
        mon["otid"] = mon["ot_id"]

        # Read nickname
        nick_off = nick_start + (i * O.STRING_LENGTH)
        nickname = _decode_str(data[nick_off:nick_off + O.STRING_LENGTH], O.STRING_LENGTH)
        mon["nickname"] = nickname

        if marker == 0xFD:
            mon["is_egg"] = True
            mon["species"] = "Egg"

        pokemon.append(mon)

    return pokemon


def _parse_pokelist_box(data, offset=0, capacity=20):
    """Parse a PokeList2 box format.

    Format:
      u8 count
      s8[capacity+1] species markers
      body[capacity]  (32 bytes each for box)
      ot_str[capacity] (STRING_LENGTH bytes each)
      nick_str[capacity] (STRING_LENGTH bytes each)

    Returns list of parsed pokemon dicts.
    """
    O = CrystalOffsets
    count = data[offset]
    if count > capacity:
        count = capacity

    header_size = 1 + (capacity + 1)
    body_start = offset + header_size
    body_size = O.SIZE_2STORED  # 32 bytes per box pokemon
    ot_start = body_start + (capacity * body_size)
    nick_start = ot_start + (capacity * O.STRING_LENGTH)

    pokemon = []
    for i in range(count):
        marker = data[offset + 1 + i]
        if marker == 0 or marker == 0xFF:
            continue

        body_off = body_start + (i * body_size)
        mon = _parse_pokemon_stored(data, body_off)
        if mon is None:
            continue

        # Read OT name
        ot_off = ot_start + (i * O.STRING_LENGTH)
        ot_name = _decode_str(data[ot_off:ot_off + O.STRING_LENGTH], O.STRING_LENGTH)
        mon["ot"] = ot_name
        mon["otid"] = mon["ot_id"]

        # Read nickname
        nick_off = nick_start + (i * O.STRING_LENGTH)
        nickname = _decode_str(data[nick_off:nick_off + O.STRING_LENGTH], O.STRING_LENGTH)
        mon["nickname"] = nickname

        if marker == 0xFD:
            mon["is_egg"] = True
            mon["species"] = "Egg"

        pokemon.append(mon)

    return pokemon


# ─── Bag Parsing ─────────────────────────────────────────────────────────────
def _parse_bag_pocket(data, offset, max_items, pocket_type="normal"):
    """Parse a Gen 2 bag pocket.

    Format from PKHeX InventoryPouchGB:
    - Normal pockets (items, balls, pc):
        [num_stored] [id1, qty1, id2, qty2, ...] [0xFF terminator]
    - Key items:
        [num_stored] [id1, id2, ...] [0xFF terminator]  (count always 1)
    - TM/HM:
        [qty_tm01, qty_tm02, ..., qty_hm07]  (positional, 57 slots; 0 = not owned)
    """
    items = []

    if pocket_type == "tmhm":
        # One count per machine: TM01-TM50, then HM01-HM07
        for i in range(max_items):
            if data[offset + i]:
                name = f"TM{i + 1:02d}" if i < 50 else f"HM{i - 49:02d}"
                items.append((name, data[offset + i]))
        return items

    # Read the count byte (first byte at offset)
    num_stored = data[offset]
    if num_stored > max_items:  # sanity: uninitialized save may have 0xFF
        num_stored = 0

    if pocket_type == "key":
        # Key items: [count] [id1, id2, ...] [0xFF] — count is always 1
        for i in range(num_stored):
            item_id = data[offset + 1 + i]
            if item_id == 0 or item_id == 0xFF:
                break
            name = _item_id_to_name(item_id)
            items.append((name, 1))
        return items

    # Normal pockets: [count] [id1, qty1, id2, qty2, ...] [0xFF]
    for i in range(num_stored):
        item_id = data[offset + 1 + (i * 2)]
        count = data[offset + 1 + (i * 2) + 1]
        if item_id == 0 or item_id == 0xFF:
            break
        name = _item_id_to_name(item_id)
        items.append((name, count))
    return items


# ─── Main Parser ─────────────────────────────────────────────────────────────
class Gen2SaveParser(SaveParser):
    """Parse Gen 2 (Crystal) .sav files (32KB + optional RTC footer)."""

    def read_save(self, sav_path):
        with open(sav_path, "rb") as f:
            data = f.read()

        # Strip mGBA RTC footer (48 bytes) if present
        if len(data) > 0x8000:
            data = data[:0x8000]

        if len(data) < 0x8000:
            raise ValueError(f"Save file too small: {len(data)} bytes (expected 32768)")

        O = CrystalOffsets

        # ── Trainer Info ─────────────────────────────────────────────
        # Trainer name starts at Trainer1 + 2 (after TID bytes)
        trainer_name = _decode_str(data[O.TRAINER1 + 2:O.TRAINER1 + 2 + 11])
        # TID is big-endian at Trainer1
        tid = (data[O.TRAINER1] << 8) | data[O.TRAINER1 + 1]

        # Gender (Crystal only)
        gender_byte = data[O.GENDER]
        gender = "Girl" if gender_byte == 1 else "Boy"

        # Rival name
        rival_name = _decode_str(data[O.RIVAL:O.RIVAL + 11])

        # Play time (big-endian: hours u16, mins u8, secs u8)
        hours = (data[O.TIME_PLAYED] << 8) | data[O.TIME_PLAYED + 1]
        mins = data[O.TIME_PLAYED + 2]
        secs = data[O.TIME_PLAYED + 3]

        # Money (3-byte big-endian BCD, shifted right by 8 from 4 bytes)
        money_raw = (data[O.MONEY] << 16) | (data[O.MONEY + 1] << 8) | data[O.MONEY + 2]
        # Convert BCD to decimal
        money = _bcd_to_int(money_raw, 3)

        # Coins (2-byte big-endian at Money+7)
        coins_raw = (data[O.MONEY + 7] << 8) | data[O.MONEY + 8]
        coins = _bcd_to_int(coins_raw, 2)

        # Johto Badges (2 bytes, bitfield, 16 badges)
        badge_word = (data[O.JOHTO_BADGES]) | (data[O.JOHTO_BADGES + 1] << 8)
        badge_count = bin(badge_word).count("1")
        badge_names = [
            "Zephyr", "Hive", "Plain", "Fog",
            "Storm", "Mineral", "Glacier", "Rising",
            "Boulder", "Cascade", "Thunder", "Rainbow",
            "Soul", "Marsh", "Volcano", "Earth",
        ]
        badge_list = [badge_names[i] for i in range(16) if badge_word & (1 << i)]

        # ── Party ────────────────────────────────────────────────────
        party = _parse_pokelist_party(data, O.PARTY, capacity=6)

        # Normalize party pokemon to match expected format
        for mon in party:
            _normalize_pokemon(mon)

        # ── PC Boxes ─────────────────────────────────────────────────
        pc_pokemon = []
        for box_idx in range(O.NUM_BOXES):
            box_offset = _get_box_offset(box_idx)
            box_mons = _parse_pokelist_box(data, box_offset, capacity=O.BOX_SLOTS)
            for mon in box_mons:
                mon["from_pc"] = True
                mon["box"] = box_idx + 1
                # Calculate level from EXP for box pokemon
                _normalize_pokemon(mon)
                pc_pokemon.append(mon)

        # ── Bag ──────────────────────────────────────────────────────
        # Item pocket sizes from PKHeX ItemStorage2
        bag = {
            "items": _parse_bag_pocket(data, O.POUCH_ITEM, 20, pocket_type="normal"),
            "key": _parse_bag_pocket(data, O.POUCH_KEY, 26, pocket_type="key"),
            "balls": _parse_bag_pocket(data, O.POUCH_BALL, 12, pocket_type="normal"),
            "tmhm": _parse_bag_pocket(data, O.POUCH_TMHM, 57, pocket_type="tmhm"),
            "pc": _parse_bag_pocket(data, O.POUCH_PC, 50, pocket_type="normal"),
        }

        return {
            "trainer": trainer_name,
            "gender": gender,
            "tid": tid,
            "player_otid": tid,
            "playtime": f"{hours}:{mins:02d}:{secs:02d}",
            "money": money,
            "coins": coins,
            "badges": badge_count,
            "badge_list": badge_list,
            "bag": bag,
            "party": party,
            "pc": pc_pokemon,
        }


def _bcd_to_int(bcd, num_bytes):
    """Convert BCD-encoded value to integer."""
    result = 0
    shift = 0
    val = bcd
    for _ in range(num_bytes * 2):
        digit = val & 0x0F
        result += digit * (10 ** shift)
        val >>= 4
        shift += 1
    return result


def _get_box_offset(box_idx):
    """Get save file offset for a PC box.

    Boxes 0-6 are in SRAM bank at 0x4000.
    Boxes 7-13 are in SRAM bank at 0x6000.
    Each box list is SIZE_BOX_LIST + 2 bytes apart.
    """
    O = CrystalOffsets
    # SIZE_BOX_LIST = ((STRING_LENGTH*2 + SIZE_2STORED + 1) * BOX_SLOTS) + 2
    # = ((11*2 + 32 + 1) * 20) + 2 = (55 * 20) + 2 = 1102
    size_box_list = (((O.STRING_LENGTH * 2) + O.SIZE_2STORED + 1) * O.BOX_SLOTS) + 2

    if box_idx < 7:
        return O.BOX_REGION1_START + (box_idx * (size_box_list + 2))
    else:
        return O.BOX_REGION2_START + ((box_idx - 7) * (size_box_list + 2))


def _normalize_pokemon(mon):
    """Normalize a parsed pokemon to match the app's expected format.

    Adds IVs (converted from DVs), EVs, nature placeholder, etc.
    """
    dvs = mon.get("dvs", 0)
    dv_atk = (dvs >> 12) & 0xF
    dv_def = (dvs >> 8) & 0xF
    dv_spe = (dvs >> 4) & 0xF
    dv_spc = dvs & 0xF  # one DV for both special stats
    dv_hp = (dv_atk & 1) << 3 | (dv_def & 1) << 2 | (dv_spe & 1) << 1 | dv_spc & 1

    # DVs (0-15) on the IV scale (0-31) the rest of the app uses
    mon["ivs"] = {
        "HP": dv_hp * 2,
        "Atk": dv_atk * 2,
        "Def": dv_def * 2,
        "SpA": dv_spc * 2,
        "SpD": dv_spc * 2,
        "Spd": dv_spe * 2,
    }

    # Stat experience as it is (0-65535); GEN.calc_stat turns it into points
    hp_exp, atk_exp, def_exp, spe_exp, spc_exp = mon.get("stat_exp") or (0,) * 5
    mon["evs"] = {"HP": hp_exp, "Atk": atk_exp, "Def": def_exp,
                  "SpA": spc_exp, "SpD": spc_exp, "Spd": spe_exp}

    # Only Crystal stores where and at which level a Pokemon was caught
    caught = mon.get("caught_data", 0)
    mon["met_level"] = (caught >> 8) & 0x3F
    mon["met_location"] = caught & 0x7F

    # Gen 2 has no natures
    mon["nature"] = "Hardy"
    mon["nature_mod"] = ""

    # Gen 2 has no abilities (placeholder)
    mon["ability"] = ""

    # Stats dict (for compatibility)
    if "hp" in mon and "max_hp" in mon:
        mon["stats"] = {
            "HP": f'{mon["hp"]}/{mon["max_hp"]}',
            "Atk": mon.get("attack", 0),
            "Def": mon.get("defense", 0),
            "SpA": mon.get("sp_attack", 0),
            "SpD": mon.get("sp_defense", 0),
            "Spd": mon.get("speed", 0),
        }
