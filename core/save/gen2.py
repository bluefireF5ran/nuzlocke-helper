"""Gen 2 save file parser (Crystal/Gold/Silver).

Crystal save files are 32KB (32768 bytes) with optional RTC footer
(mGBA adds 48 bytes). The format uses SRAM banks with a specific
layout for player data, pokemon, boxes, and items.

Key differences from Gen 3:
- DVs (0-15) instead of IVs (0-31), no natures, no abilities
- Gen 2 character encoding (different from ASCII)
- PokeList2 format for party/box pokemon
- BCD-encoded money
- Internal species IDs (not National Dex numbers)
"""
import struct
import json
from pathlib import Path
from core.save.base import SaveParser


# ─── Gen 2 Internal Species Index → National Dex Number ──────────────────────
# From pokecrystal/data/pokemon/species_order.asm
_GEN2_SPECIES_TABLE = [
    0,   # 0x00: padding
    152, 153, 154, 155, 156, 157, 158, 159, 160, 161,  # Chikorita..Cyndaquil line + Sentret
    162, 163, 164, 165, 166, 167, 168, 169, 170, 171,  # Furret..Bellossom
    172, 173, 174, 175, 176, 177, 178, 179, 180, 181,  # Pichu..Ampharos
    182, 183, 184, 185, 186, 187, 188, 189, 190, 191,  # Bellossom..Sunkern
    192, 193, 194, 195, 196, 197, 198, 199, 200, 201,  # Sunflora..Unown
    202, 203, 204, 205, 206, 207, 208, 209, 210, 211,  # Wobbuffet..Scizor
    212, 213, 214, 215, 216, 217, 218, 219, 220, 221,  # Heracross..Piloswine
    222, 223, 224, 225, 226, 227, 228, 229, 230, 231,  # Corsola..Smoochum
    232, 233, 234, 235, 236, 237, 238, 239, 240, 241,  # Donphan..Miltank
    242, 243, 244, 245, 246, 247, 248, 249, 250, 251,  # Blissey..Celebi
    # Gen 1 species follow (National Dex 1-151)
    1,   2,   3,   4,   5,   6,   7,   8,   9,   10,  # Bulbasaur..Caterpie
    11,  12,  13,  14,  15,  16,  17,  18,  19,  20,  # Metapod..Raticate
    21,  22,  23,  24,  25,  26,  27,  28,  29,  30,  # Spearow..Nidorina
    31,  32,  33,  34,  35,  36,  37,  38,  39,  40,  # Nidoqueen..Wigglytuff
    41,  42,  43,  44,  45,  46,  47,  48,  49,  50,  # Zubat..Diglett
    51,  52,  53,  54,  55,  56,  57,  58,  59,  60,  # Dugtrio..Poliwag
    61,  62,  63,  64,  65,  66,  67,  68,  69,  70,  # Poliwhirl..Weepinbell
    71,  72,  73,  74,  75,  76,  77,  78,  79,  80,  # Victreebel..Slowbro
    81,  82,  83,  84,  85,  86,  87,  88,  89,  90,  # Magnemite..Shellder
    91,  92,  93,  94,  95,  96,  97,  98,  99,  100, # Cloyster..Voltorb
    101, 102, 103, 104, 105, 106, 107, 108, 109, 110, # Electrode..Weezing
    111, 112, 113, 114, 115, 116, 117, 118, 119, 120, # Rhyhorn..Seaking
    121, 122, 123, 124, 125, 126, 127, 128, 129, 130, # Starmie..Gyarados
    131, 132, 133, 134, 135, 136, 137, 138, 139, 140, # Lapras..Kabuto
    141, 142, 143, 144, 145, 146, 147, 148, 149, 150, # Kabutops..Mewtwo
    151,  # Mew
    # Egg
    253,  # Egg (internal index 0xFD)
]

# Reverse: National Dex → Internal index
_NDEX_TO_INTERNAL = {}
for _i, _ndex in enumerate(_GEN2_SPECIES_TABLE):
    if _ndex not in _NDEX_TO_INTERNAL:
        _NDEX_TO_INTERNAL[_ndex] = _i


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
_species_names = None


def _load_species_names():
    """Load Crystal species data for name lookups."""
    global _species_names
    if _species_names is not None:
        return _species_names
    species_path = Path(__file__).resolve().parent.parent.parent / "data" / "crystal" / "species.json"
    if species_path.exists():
        with open(species_path) as f:
            data = json.load(f)
        _species_names = {}
        for name in data:
            _species_names[name.lower()] = name
    else:
        _species_names = {}
    return _species_names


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


def _internal_to_species_name(internal_id):
    """Convert Gen 2 internal species index to species name.

    Uses the internal→National Dex table, then maps to name.
    """
    if internal_id == 0 or internal_id == 0xFF:
        return ""
    if internal_id == 0xFD:  # Egg marker
        return "Egg"

    # Try to convert via National Dex
    ndex_map = _get_ndex_to_name()
    if internal_id < len(_GEN2_SPECIES_TABLE):
        ndex = _GEN2_SPECIES_TABLE[internal_id]
        name = ndex_map.get(ndex)
        if name:
            return name

    # Fallback: load species names and try to match by index
    names = _load_species_names()
    # Gen 2 species index 1-100 = Johto dex, 101-251 = Kanto dex
    # Our species.json has 251 entries alphabetically
    # Last resort: return unknown
    return f"Species_{internal_id}"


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
# Gen 2 Crystal item table from pokecrystal/constants/item_constants.asm
# Index = item ID (0 = no item). Covers all standard items through TM/HM range.
_GEN2_ITEMS = {
    0x01: "Master Ball", 0x02: "Ultra Ball", 0x03: "Bright Powder",
    0x04: "Great Ball", 0x05: "Poké Ball",
    0x06: "Town Map", 0x07: "Bicycle", 0x08: "Moon Stone",
    0x09: "Antidote", 0x0A: "Burn Heal", 0x0B: "Ice Heal",
    0x0C: "Awakening", 0x0D: "Parlyz Heal", 0x0E: "Full Restore",
    0x0F: "Max Potion", 0x10: "Hyper Potion", 0x11: "Super Potion",
    0x12: "Full Heal", 0x13: "Revive", 0x14: "Max Revive",
    0x15: "Fresh Water", 0x16: "Soda Pop", 0x17: "Lemonade",
    0x18: "X Attack", 0x19: "X Defend", 0x1A: "X Speed",
    0x1B: "X Special", 0x1C: "Coin Case", 0x1D: "Itemfinder",
    0x1E: "Old Rod", 0x1F: "Good Rod", 0x20: "Silver Leaf",
    0x21: "Super Rod", 0x22: "PP Up", 0x23: "Ether",
    0x24: "Max Ether", 0x25: "Elixer", 0x26: "Red Scale",
    0x27: "SecretPotion", 0x28: "S.S. Ticket", 0x29: "Mystery Egg",
    0x2A: "Clear Bell", 0x2B: "Silver Wing", 0x2C: "Moomoo Milk",
    0x2D: "Quick Claw", 0x2E: "PsnCureBerry", 0x2F: "Gold Leaf",
    0x30: "Soft Sand", 0x31: "Sharp Beak", 0x32: "PrzCureBerry",
    0x33: "Burnt Berry", 0x34: "Ice Berry", 0x35: "Poison Barb",
    0x36: "King's Rock", 0x37: "Bitter Berry", 0x38: "Mint Berry",
    0x39: "Red Apricorn", 0x3A: "TinyMushroom", 0x3B: "Big Mushroom",
    0x3C: "SilverPowder", 0x3D: "Blu Apricorn", 0x3E: "Amulet Coin",
    0x3F: "Ylw Apricorn", 0x40: "Grn Apricorn", 0x41: "Cleanse Tag",
    0x42: "Mystic Water", 0x43: "TwistedSpoon", 0x44: "Wht Apricorn",
    0x45: "Black Belt", 0x46: "Blk Apricorn", 0x47: "Pnk Apricorn",
    0x48: "BlackGlasses", 0x49: "SlowpokeTail", 0x4A: "Pink Bow",
    0x4B: "Stick", 0x4C: "Smoke Ball", 0x4D: "NeverMeltIce",
    0x4E: "Magnet", 0x4F: "MiracleBerry", 0x50: "Pearl",
    0x51: "Big Pearl", 0x52: "Everstone", 0x53: "Spell Tag",
    0x54: "Rage Candy Bar", 0x55: "GS Ball", 0x56: "Blue Card",
    0x57: "Miracle Seed", 0x58: "Thick Club", 0x59: "Focus Band",
    0x5A: "Berry", 0x5B: "Gold Berry",
    0x5C: "Energypowder", 0x5D: "Energy Root", 0x5E: "Heal Powder",
    0x5F: "Revival Herb", 0x60: "Hard Stone", 0x61: "Lucky Egg",
    0x62: "Card Key", 0x63: "Machine Part", 0x64: "Egg Ticket",
    0x65: "Lost Item", 0x66: "Stardust", 0x67: "Star Piece",
    0x68: "Basement Key", 0x69: "Pass", 0x6A: "Charcoal",
    0x6B: "Berry Juice", 0x6C: "Scope Lens", 0x6D: "Metal Coat",
    0x6E: "Dragon Fang", 0x6F: "Dragon Scale", 0x70: "Up-Grade",
    0x71: "TM01", 0x72: "TM02", 0x73: "TM03", 0x74: "TM04",
    0x75: "TM05", 0x76: "TM06", 0x77: "TM07", 0x78: "TM08",
    0x79: "TM09", 0x7A: "TM10", 0x7B: "TM11", 0x7C: "TM12",
    0x7D: "TM13", 0x7E: "TM14", 0x7F: "TM15", 0x80: "TM16",
    0x81: "TM17", 0x82: "TM18", 0x83: "TM19", 0x84: "TM20",
    0x85: "TM21", 0x86: "TM22", 0x87: "TM23", 0x88: "TM24",
    0x89: "TM25", 0x8A: "TM26", 0x8B: "TM27", 0x8C: "TM28",
    0x8D: "TM29", 0x8E: "TM30", 0x8F: "TM31", 0x90: "TM32",
    0x91: "TM33", 0x92: "TM34", 0x93: "TM35", 0x94: "TM36",
    0x95: "TM37", 0x96: "TM38", 0x97: "TM39", 0x98: "TM40",
    0x99: "TM41", 0x9A: "TM42", 0x9B: "TM43", 0x9C: "TM44",
    0x9D: "TM45", 0x9E: "TM46", 0x9F: "TM47", 0xA0: "TM48",
    0xA1: "TM49", 0xA2: "TM50",
    0xA3: "HM01", 0xA4: "HM02", 0xA5: "HM03", 0xA6: "HM04",
    0xA7: "HM05", 0xA8: "HM06", 0xA9: "HM07",
    # Key items (Crystal-specific)
    0xAA: "Squirt Bottle", 0xAB: "Secret Potion",  # duplicate ID space in some refs
    0xAC: "Red Scale", 0xAD: "Card Key",
    0xB4: "Basement Key", 0xB5: "S.S. Ticket",
    0xC3: "Clear Bell", 0xC4: "Silver Wing",
    0xCA: "Rainbow Wing", 0xCB: "Mystery Egg",
    # Balls (Crystal extended)
    0xBE: "Level Ball", 0xBF: "Lure Ball", 0xC0: "Moon Ball",
    0xC1: "Friend Ball", 0xC2: "Fast Ball", 0xC5: "Heavy Ball",
    0xC6: "Love Ball", 0xC7: "Park Ball",
}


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


# ─── Stat calculation (Gen 2) ───────────────────────────────────────────────
def _calc_hp(base, dv, ev, level):
    """Gen 2 HP stat: floor((base+dv+floor(ev/8)+50)*level/50)+10"""
    return int((base + dv + (ev >> 2) + 50) * level / 50) + 10


def _calc_stat(base, dv, ev, level):
    """Gen 2 non-HP stat: floor((base+dv+floor(ev/8))*level/50)+5"""
    return int((base + dv + (ev >> 2)) * level / 50) + 5


def _calc_stats_from_base(base_stats, dvs, stat_exp, level):
    """Calculate all stats from base stats, DVs, stat EXP, and level.

    base_stats: dict with hp, atk, def, spa, spd, spe
    dvs: 16-bit value encoding Atk/Def/SpA/SpD
    stat_exp: tuple of (hp_exp, atk_exp, def_exp, spd_exp, spc_exp) - 16-bit each
    level: int

    Returns dict with HP, max_hp, attack, defense, sp_attack, sp_defense, speed
    """
    # Extract DVs from 16-bit word
    dv_atk = (dvs >> 12) & 0xF
    dv_def = (dvs >> 8) & 0xF
    dv_spa = (dvs >> 4) & 0xF
    dv_spd = (dvs >> 0) & 0xF

    # HP DV derived from other DVs
    dv_hp = ((dv_atk & 1) << 3) | ((dv_def & 1) << 2) | ((dv_spa & 1) << 1) | (dv_spd & 1)

    # Stat EXPs (16-bit each, max 65535)
    hp_exp, atk_exp, def_exp, spd_exp, spc_exp = stat_exp

    hp = _calc_hp(base_stats["hp"], dv_hp, hp_exp, level)
    attack = _calc_stat(base_stats["atk"], dv_atk, atk_exp, level)
    defense = _calc_stat(base_stats["def"], dv_def, def_exp, level)
    # In Gen 2, SpA and SpD share the same base stat for calculation
    # but use the actual base stat from data. SpA uses SPC base+DV+EXP,
    # SpD uses SPC base+DV+EXP (same calculation in Gen 1/2)
    sp_attack = _calc_stat(base_stats["spa"], dv_spa, spc_exp, level)
    sp_defense = _calc_stat(base_stats["spd"], dv_spd, spc_exp, level)  # Same EXP
    speed = _calc_stat(base_stats["spe"], dv_spd, spd_exp, level)

    return {
        "hp": hp, "max_hp": hp,
        "attack": attack, "defense": defense,
        "sp_attack": sp_attack, "sp_defense": sp_defense,
        "speed": speed,
    }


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
#  +0:  u8 species (internal index, 0 = empty)
#  +1:  u8 held_item
#  +2:  u8[4] moves
#  +6:  u16 ot_id (big-endian)
#  +8:  u8[3] exp (3 bytes, big-endian 24-bit)
#  +11: u16[5] stat_exp (hp, atk, def, spd, spc)
#  +21: u16 dvs
#  +23: u8[4] pp (with PP Ups in upper 2 bits)
#  +27: u8 happiness
#  +28: u8 pokerus
#  +29: u16 caught_data (time+gender / level+location)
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
    species_name = _internal_to_species_name(species_id)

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
        # TMHM: positional format — each byte is the count for that slot.
        # Slot 0 = TM01 (ID 0x71), ..., Slot 49 = TM50 (ID 0xA2)
        # Slot 50 = HM01 (ID 0xA3), ..., Slot 56 = HM07 (ID 0xA9)
        for i in range(max_items):
            count = data[offset + i]
            if count == 0:
                continue
            if i < 50:
                item_id = 0x71 + i   # TM01–TM50
            else:
                item_id = 0xA3 + (i - 50)  # HM01–HM07
            name = _item_id_to_name(item_id)
            items.append((name, count))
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
    dv_spa = (dvs >> 4) & 0xF
    dv_spd = dvs & 0xF
    dv_hp = ((dv_atk & 1) << 3) | ((dv_def & 1) << 2) | ((dv_spa & 1) << 1) | (dv_spd & 1)

    # Convert DVs (0-15) to IVs (0-31) for compatibility with Gen 3+ code
    # Gen 2 DV * 2 maps to Gen 3 IV range, but odd values lose 1 point
    mon["ivs"] = {
        "HP": dv_hp * 2,
        "Atk": dv_atk * 2,
        "Def": dv_def * 2,
        "SpA": dv_spa * 2,
        "SpD": dv_spd * 2,
        "Spd": dv_spd * 2,
    }
    mon["dvs_raw"] = {
        "hp": dv_hp, "atk": dv_atk, "def": dv_def,
        "spa": dv_spa, "spd": dv_spd,
    }

    # Convert stat EXP to EV-equivalent (Gen 2 stat EXP max 65535 = Gen 3 EV max 252 effectively)
    stat_exp = mon.get("stat_exp", (0, 0, 0, 0, 0))
    mon["evs"] = {
        "HP": min(stat_exp[0] >> 2, 252) if len(stat_exp) > 0 else 0,
        "Atk": min(stat_exp[1] >> 2, 252) if len(stat_exp) > 1 else 0,
        "Def": min(stat_exp[2] >> 2, 252) if len(stat_exp) > 2 else 0,
        "SpA": min(stat_exp[4] >> 2, 252) if len(stat_exp) > 4 else 0,
        "SpD": min(stat_exp[4] >> 2, 252) if len(stat_exp) > 4 else 0,
        "Spd": min(stat_exp[3] >> 2, 252) if len(stat_exp) > 3 else 0,
    }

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
