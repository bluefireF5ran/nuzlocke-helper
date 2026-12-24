#!/usr/bin/env python3
"""
Generate FRLG battle planner test data as .pk3 files.

Creates pseudo-random teams for each boss across all 3 starters.
5 quality tiers per starter: lucky, above_average, average, below_average, unlucky.
Output: tests/battle_test_data/frlg/{starter}/{NN}_{boss}/{quality}/*.pk3

Usage:
    cd Nuzlocke_Helper
    python3 scripts/generate_test_teams.py
    python3 scripts/generate_test_teams.py --starter Squirtle
    python3 scripts/generate_test_teams.py --boss Brock
    python3 scripts/generate_test_teams.py --validate-only
"""

import json
import random
import struct
import shutil
import argparse
import sys
from pathlib import Path

# Ensure Nuzlocke_Helper is in path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.save.parse_save_binary import (
    SPECIES, MOVES, NATURES, NATURE_MODS, CHARMAP,
)

# ── Configuration ────────────────────────────────────────────────────────────

STARTERS = {
    "Squirtle":   {"rival": "Bulbasaur"},
    "Bulbasaur":  {"rival": "Charmander"},
    "Charmander": {"rival": "Squirtle"},
}
VERSION = "fr"

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data" / "frlg"
OUTPUT_BASE = PROJECT_DIR / "tests" / "battle_test_data" / "frlg"

SEED_PROFILES = [
    {"id": 1, "quality": "lucky",         "seed": 11111},
    {"id": 2, "quality": "above_average", "seed": 22222},
    {"id": 3, "quality": "average",       "seed": 33333},
    {"id": 4, "quality": "below_average", "seed": 44444},
    {"id": 5, "quality": "unlucky",       "seed": 55555},
]

# Encounter quality tiers (for bias weighting)
TIER_S = {
    "Mankey", "Abra", "Diglett", "Snorlax", "Lapras", "Eevee",
    "Gastly", "Machop", "Tauros", "Kangaskhan", "Dratini", "Magnemite",
}
TIER_A = {
    "Geodude", "Nidoran M", "Nidoran F", "Oddish", "Magikarp", "Paras",
    "Clefairy", "Drowzee", "Growlithe", "Tentacool", "Doduo", "Psyduck",
    "Slowpoke", "Seel", "Horsea", "Cubone", "Exeggcute", "Pikachu",
    "Scyther", "Pinsir", "Vulpix", "Venonat", "Poliwag", "Shellder",
    "Staryu", "Voltorb", "Krabby", "Sandshrew", "Ekans", "Bellsprout",
    "Tangela", "Rhyhorn", "Chansey", "Aerodactyl", "Wobbuffet",
    "Heracross", "Larvitar", "Phanpy", "Skarmory", "Houndour", "Mareep",
}
TIER_WEAK = {
    "Rattata", "Pidgey", "Caterpie", "Metapod", "Kakuna", "Weedle",
    "Zubat", "Ditto", "Spearow", "Meowth", "Jigglypuff",
}

# Competitive stone-evolution choices
STONE_EVOS = {
    "Eevee": "Jolteon",
    "Nidorino": "Nidoking",
    "Nidorina": "Nidoqueen",
    "Clefairy": "Clefable",
    "Vulpix": "Ninetales",
    "Growlithe": "Arcanine",
    "Shellder": "Cloyster",
    "Exeggcute": "Exeggutor",
    "Staryu": "Starmie",
    "Pikachu": "Raichu",
    "Gloom": "Vileplume",
    "Poliwhirl": "Poliwrath",
    "Weepinbell": "Victreebel",
}
MOON_STONE_EVOS = {"Nidorino", "Nidorina", "Clefairy"}
CELADON_STONE_MIN_BOSS = 7

# Gift "when" field → boss index in route_progression
GIFT_WHEN_MAP = {
    "Rival - Cerulean City": 3,
    "Lt. Surge": 6,
    "Rival - S.S. Anne": 5,
    "Rival - Pokemon Tower": 7,
    "Erika": 9,
    "Giovanni - Silph Co.": 11,
    "Sabrina": 13,
    "Giovanni - Viridian Gym": 15,
}
SKIP_GIFT_POKEMON = {"Hitmonchan", "Omanyte"}

# Starter inclusion probability per quality tier
STARTER_INCLUDE_PROB = {
    "lucky": 1.0,
    "above_average": 1.0,
    "average": 0.8,
    "below_average": 0.5,
    "unlucky": 0.3,
}

# Gen 3 Physical/Special split is by TYPE (not by move category)
PHYSICAL_TYPES = {"Normal", "Fighting", "Poison", "Ground", "Flying", "Bug", "Rock", "Ghost", "Steel"}
SPECIAL_TYPES = {"Fire", "Water", "Grass", "Electric", "Ice", "Psychic", "Dragon", "Dark"}

# ── PK3 Binary Helpers ───────────────────────────────────────────────────────

# Reverse charmap: character → byte value
REVERSE_CHARMAP = {}
for _bv, _ch in CHARMAP.items():
    if _ch:  # Skip empty string (0xFF terminator)
        REVERSE_CHARMAP[_ch] = _bv


def encode_str(text, max_len):
    """Encode text to Gen 3 binary format (max_len bytes, 0xFF terminated)."""
    result = bytearray(max_len)
    pos = 0
    for ch in text[: max_len - 1]:
        if ch in REVERSE_CHARMAP:
            result[pos] = REVERSE_CHARMAP[ch]
            pos += 1
    result[pos] = 0xFF  # Terminator
    return bytes(result)


# Move name normalization for cross-format matching
def _norm_move(name):
    return name.lower().replace(" ", "").replace("-", "").replace("'", "").replace(".", "")


# Build move name → ID map (from MOVES list in parse_save_binary)
MOVE_ID_MAP = {}
for _i, _n in enumerate(MOVES):
    MOVE_ID_MAP[_norm_move(_n)] = _i


def get_move_id(name):
    """Get move ID from name, with fuzzy matching."""
    return MOVE_ID_MAP.get(_norm_move(name), 0)


# Build species name → ID map (from SPECIES list)
SPECIES_ID_MAP = {}
for _i, _n in enumerate(SPECIES):
    SPECIES_ID_MAP[_n] = _i


def get_species_id(name):
    """Get species ID from name, handling Nidoran F/M aliases."""
    for c in _candidates(name):
        if c in SPECIES_ID_MAP:
            return SPECIES_ID_MAP[c]
    return 0


# ── Stat / EXP Calculation ───────────────────────────────────────────────────

def calc_hp_stat(base, iv, ev, level):
    """Gen 3 HP stat formula."""
    return ((2 * base + iv + ev // 4) * level // 100) + level + 10


def calc_stat(base, iv, ev, level, nature_mod=1.0):
    """Gen 3 non-HP stat formula (before nature)."""
    raw = ((2 * base + iv + ev // 4) * level // 100) + 5
    return int(raw * nature_mod)


def calc_stats(base_stats, ivs, evs, level, nature):
    """Calculate all stats with nature modifier.
    Returns dict with HP, Atk, Def, Spd, SpA, SpD."""
    mods = {"Atk": 1.0, "Def": 1.0, "Spd": 1.0, "SpA": 1.0, "SpD": 1.0}
    nmod = NATURE_MODS.get(nature, "")
    if nmod:
        parts = nmod.split("/")
        plus_stat = parts[0][1:]   # e.g. 'Atk' from '+Atk'
        minus_stat = parts[1][1:]  # e.g. 'SpA' from '-SpA'
        if plus_stat in mods:
            mods[plus_stat] = 1.1
        if minus_stat in mods:
            mods[minus_stat] = 0.9

    hp = calc_hp_stat(base_stats["hp"], ivs["HP"], evs["HP"], level)
    stats = {"HP": hp}
    for sname, bkey in [
        ("Atk", "atk"), ("Def", "def"), ("Spd", "spe"),
        ("SpA", "spa"), ("SpD", "spd"),
    ]:
        stats[sname] = calc_stat(
            base_stats[bkey], ivs[sname], evs[sname], level, mods[sname]
        )
    return stats


def calc_exp(level, growth_rate):
    """Minimum total EXP for a given level and growth rate type."""
    L = max(level, 1)
    if growth_rate == "fast":
        return 4 * L ** 3 // 5
    elif growth_rate == "medium_fast":
        return L ** 3
    elif growth_rate == "medium_slow":
        return 6 * L ** 3 // 5 - 15 * L ** 2 + 100 * L - 140
    elif growth_rate == "slow":
        return 5 * L ** 3 // 4
    elif growth_rate == "erratic":
        if L <= 50:
            return L ** 3 * (100 - L) // 50
        elif L <= 68:
            return L ** 3 * (150 - L) // 100
        elif L <= 98:
            return L ** 3 * ((1911 - 10 * L) // 3) // 500
        else:
            return L ** 3 * (160 - L) // 100
    elif growth_rate == "fluctuating":
        if L % 3 == 0:
            return L ** 3 * (24 + (L + 1) // 3) // 50
        elif L % 3 == 1:
            return L ** 3 * (14 + L) // 50
        else:
            return L ** 3 * (24 + (L + 2) // 3) // 50
    return L ** 3  # fallback: medium_fast


# ── Nature Selection ─────────────────────────────────────────────────────────

def pick_nature(base_stats, rng):
    """Pick a beneficial nature based on base stats."""
    atk = base_stats.get("atk", 50)
    spa = base_stats.get("spa", 50)
    if atk > spa + 15:
        return rng.choice(["Adamant", "Jolly", "Lonely", "Brave"])
    elif spa > atk + 15:
        return rng.choice(["Modest", "Timid", "Mild", "Quiet"])
    else:
        return rng.choice(["Hardy", "Docile", "Serious", "Hasty", "Naive"])


def make_pv(nature_idx, rng):
    """Generate a personality value where pv % 25 == nature_idx."""
    pv = rng.getrandbits(32)
    pv = (pv // 25) * 25 + (nature_idx % 25)
    return pv


# ── PK3 Builder ──────────────────────────────────────────────────────────────

def build_pk3(
    species_name, level, moves, ivs, evs, nature,
    growth_rate="medium_fast", base_stats=None,
    ot_name="TEST", ot_tid=12345, ot_sid=54321,
    friendship=70, met_location=88, met_level=5,
    held_item=0, ability_slot=0,
):
    """Build a 100-byte PK3 binary (Gen 3 party Pokémon format).

    Layout (100 bytes):
      0x00-0x03  Personality Value (uint32 LE)
      0x04-0x07  OT ID: SID<<16 | TID (uint32 LE)
      0x08-0x11  Nickname (10 bytes, Gen3 charmap)
      0x12       Language (1 = Japanese, 2 = English)
      0x13       Egg Name flag
      0x14-0x1A  OT Name (7 bytes, Gen3 charmap)
      0x1B       Markings
      0x1C-0x1D  Checksum (uint16 LE)
      0x1E-0x1F  Padding
      0x20-0x4F  Unencrypted substructs in fixed order [0,1,2,3] (48 bytes)
      0x50-0x53  Status condition (4 bytes)
      0x54       Level
      0x55       Pokerus / Capsule
      0x56-0x57  Current HP (uint16 LE)
      0x58-0x59  Max HP
      0x5A-0x5B  Attack
      0x5C-0x5D  Defense
      0x5E-0x5F  Speed
      0x60-0x61  Sp. Attack
      0x62-0x63  Sp. Defense

    NOTE: PKHeX .pk3 files store substructs WITHOUT XOR encryption in fixed
    order [Growth, Attacks, EVs, Misc]. The XOR encryption is only used in
    the actual save file format, not standalone .pk3 files.
    """
    species_id = get_species_id(species_name)
    if species_id == 0:
        raise ValueError(f"Unknown species: {species_name}")

    # Personality value (determines nature via pv%25)
    nature_idx = NATURES.index(nature) if nature in NATURES else 0
    pv_rng = random.Random(species_id * 10000 + level * 100 + nature_idx)
    pv = make_pv(nature_idx, pv_rng)

    # OT ID: (SID << 16) | TID
    otid = (ot_sid << 16) | ot_tid

    # Nickname (all caps, max 10 chars)
    nick = _species_to_nickname(species_name)
    nick_bytes = encode_str(nick, 10)

    # OT name (max 7 chars)
    ot_bytes = encode_str(ot_name[:7], 7)

    # Move IDs and PP
    move_ids = [get_move_id(m) for m in (moves or [])]
    while len(move_ids) < 4:
        move_ids.append(0)
    pp_vals = [_move_pp(mid) for mid in move_ids]

    # EXP: 1 point below next level (level-edging)
    exp = calc_exp(level + 1, growth_rate) - 1

    # ── Build substructs (unencrypted) ───────────────────────────────────

    # Substruct 0: Growth
    g_w0 = species_id | (held_item << 16)
    g_w1 = exp & 0xFFFFFFFF
    g_w2 = 0 | (friendship << 8)  # pp_ups = 0, friendship at bits 8-15
    growth = [g_w0, g_w1, g_w2]

    # Substruct 1: Attacks
    a_w0 = move_ids[0] | (move_ids[1] << 16)
    a_w1 = move_ids[2] | (move_ids[3] << 16)
    a_w2 = pp_vals[0] | (pp_vals[1] << 8) | (pp_vals[2] << 16) | (pp_vals[3] << 24)
    attacks = [a_w0, a_w1, a_w2]

    # Substruct 2: EVs
    e_w0 = evs["HP"] | (evs["Atk"] << 8) | (evs["Def"] << 16) | (evs["Spd"] << 24)
    e_w1 = evs["SpA"] | (evs["SpD"] << 8)
    ev_sub = [e_w0, e_w1, 0]

    # Substruct 3: Misc
    m_w0 = 0 | (met_location << 8) | (met_level << 16) | (4 << 24)  # ball=4 (Poké Ball)
    iv_w = (
        (ivs["HP"] & 0x1F)
        | ((ivs["Atk"] & 0x1F) << 5)
        | ((ivs["Def"] & 0x1F) << 10)
        | ((ivs["Spd"] & 0x1F) << 15)
        | ((ivs["SpA"] & 0x1F) << 20)
        | ((ivs["SpD"] & 0x1F) << 25)
        | (0 << 30)  # is_egg = 0
        | (ability_slot << 31)
    )
    misc = [m_w0, iv_w, 0]

    # ── Write substructs in fixed order [0,1,2,3] WITHOUT encryption ────
    # PKHeX .pk3 format uses plaintext substructs, not XOR-encrypted.
    # (XOR encryption is only for the in-save format.)
    substructs = [growth, attacks, ev_sub, misc]
    sub_area = bytearray(48)
    for si in range(4):
        base = si * 12
        for w in range(3):
            struct.pack_into("<I", sub_area, base + w * 4, substructs[si][w])

    # ── Checksum (sum of uint16 values in substruct area) ───────────────
    checksum = 0
    for i in range(0, 48, 2):
        checksum = (checksum + struct.unpack_from("<H", sub_area, i)[0]) & 0xFFFF

    # ── Assemble full 100-byte structure ─────────────────────────────────
    buf = bytearray(100)
    struct.pack_into("<I", buf, 0, pv)  # 0x00: Personality
    struct.pack_into("<I", buf, 4, otid)  # 0x04: OT ID
    buf[8:18] = nick_bytes  # 0x08: Nickname
    buf[18] = 2  # 0x12: Language (English)
    buf[19] = 0  # 0x13: Egg name
    buf[20:27] = ot_bytes  # 0x14: OT name
    buf[27] = 0  # 0x1B: Markings
    struct.pack_into("<H", buf, 28, checksum)  # 0x1C: Checksum
    struct.pack_into("<H", buf, 30, 0)  # 0x1E: Padding
    buf[32:80] = sub_area  # 0x20: Substructs (unencrypted, fixed order)
    buf[80:84] = b"\x00\x00\x00\x00"  # 0x50: Status condition
    buf[84] = level  # 0x54: Level
    buf[85] = 0  # 0x55: Pokerus

    # Party stats (calculated from base/IV/EV/nature/level)
    if base_stats:
        stats = calc_stats(base_stats, ivs, evs, level, nature)
        struct.pack_into("<H", buf, 86, stats["HP"])  # Current HP
        struct.pack_into("<H", buf, 88, stats["HP"])  # Max HP
        struct.pack_into("<H", buf, 90, stats["Atk"])
        struct.pack_into("<H", buf, 92, stats["Def"])
        struct.pack_into("<H", buf, 94, stats["Spd"])
        struct.pack_into("<H", buf, 96, stats["SpA"])
        struct.pack_into("<H", buf, 98, stats["SpD"])

    return bytes(buf)


def _species_to_nickname(name):
    """Convert species name to Gen 3 nickname (all caps, max 10 chars)."""
    nick = name.upper()
    nick = nick.replace(" F", "\u2640").replace(" M", "\u2641")  # ♀ ♂
    # Remove characters not in charmap, keep only encodable chars
    result = ""
    for ch in nick[:10]:
        if ch in REVERSE_CHARMAP or ch == " ":
            result += ch
    return result


# Move PP cache (populated in load_all)
_MOVE_PP_CACHE = {}


def _move_pp(move_id):
    """Get base PP for a move ID from the cache."""
    if move_id == 0:
        return 0
    name = MOVES[move_id] if move_id < len(MOVES) else ""
    return _MOVE_PP_CACHE.get(name, 10)


# ── Data Loading ─────────────────────────────────────────────────────────────

def _load(filename):
    p = DATA_DIR / filename
    return json.loads(p.read_text()) if p.exists() else {}


def load_all():
    d = {}
    for key, fn in [
        ("bosses", "bosses.json"),
        ("progression", "route_progression.json"),
        ("encounters", "encounters.json"),
        ("gifts", "gifts.json"),
        ("evolutions", "evolutions.json"),
        ("learnsets", "learnsets.json"),
        ("species", "species.json"),
        ("moves", "moves.json"),
        ("growth_rates", "growth_rates.json"),
        ("boss_matchup_cache", "boss_matchup_cache.json"),
    ]:
        d[key] = _load(fn)

    # Build growth rate lookup: species_name → growth_rate
    gr = d["growth_rates"]
    d["species_growth"] = {}
    for rate, species_list in gr.items():
        for sp in species_list:
            d["species_growth"][sp] = rate

    # Build evolution line map: species → frozenset of all species in its line
    d["evo_lines"] = _build_evo_lines(d["evolutions"])

    # Build boss-tier lookup: (boss_name, evolved_species) → {tier, score, best_moveset, ...}
    d["boss_tiers"] = {}
    bmc = d.get("boss_matchup_cache", {})
    for boss_name, boss_data in bmc.get("bosses", {}).items():
        for entry in boss_data.get("rankings", []):
            key = (boss_name, entry.get("evolved", ""))
            d["boss_tiers"][key] = entry

    # Build move PP cache: MOVES list name → PP
    global _MOVE_PP_CACHE
    _MOVE_PP_CACHE = {}
    moves_json = d["moves"]
    # Direct lookup by name
    for name, info in moves_json.items():
        _MOVE_PP_CACHE[name] = info.get("pp", 10)
    # Also cache by MOVES list name (may differ in spacing/capitalization)
    for i, mname in enumerate(MOVES):
        if i == 0 or mname in _MOVE_PP_CACHE:
            continue
        norm = _norm_move(mname)
        for json_name in moves_json:
            if _norm_move(json_name) == norm:
                _MOVE_PP_CACHE[mname] = moves_json[json_name].get("pp", 10)
                break
        else:
            _MOVE_PP_CACHE[mname] = 10

    return d


# ── Name Resolution ──────────────────────────────────────────────────────────

def _candidates(name):
    """Generate candidate names for cross-file lookups."""
    c = [name]
    if name == "Nidoran F":
        c += ["Nidoran\u2640", "Nidoran\\sf"]
    elif name == "Nidoran M":
        c += ["Nidoran\u2642", "Nidoran\\sm"]
    elif "\\sf" in name:
        c.append("Nidoran F")
    elif "\\sm" in name:
        c.append("Nidoran M")
    return c


def _lookup(name, data_dict):
    for c in _candidates(name):
        if c in data_dict:
            return data_dict[c]
    return None


# ── Evolution Line Map ────────────────────────────────────────────────────────

def _build_evo_lines(evo_data):
    """Build map: species_name → frozenset of all species in its evolution line."""
    children = {}   # parent → set of children
    parents = {}    # child → parent
    for name, evo in evo_data.items():
        targets = []
        if isinstance(evo, dict):
            t = evo.get("evolves_to")
            if t:
                targets.append(t)
        elif isinstance(evo, list):
            for branch in evo:
                if isinstance(branch, dict):
                    t = branch.get("evolves_to")
                    if t:
                        targets.append(t)
        for t in targets:
            children.setdefault(name, set()).add(t)
            parents[t] = name

    all_species = set(evo_data.keys()) | {t for ts in children.values() for t in ts}
    lines = {}
    visited = set()
    for sp in all_species:
        if sp in visited:
            continue
        # Walk up to root
        root = sp
        while root in parents:
            root = parents[root]
        # BFS from root to collect full line
        line = set()
        queue = [root]
        while queue:
            current = queue.pop(0)
            if current in line:
                continue
            line.add(current)
            for child in children.get(current, set()):
                if child not in line:
                    queue.append(child)
        frozen = frozenset(line)
        for member in line:
            lines[member] = frozen
            # Also register alternative names (Nidoran F ↔ Nidoran\\sf)
            for alt in _candidates(member):
                lines[alt] = frozen
        visited |= line
    return lines


def _learnset_score(name, learnsets, moves_data):
    """Score a species' learnset quality. Higher = more/better damaging moves."""
    ls = _lookup(name, learnsets)
    if not ls:
        return 0
    score = 0
    for entry in ls:
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            mv_name = entry[1]
            mv_info = moves_data.get(mv_name, {})
            power = mv_info.get("power", 0)
            if power and power > 0:
                score += power
            else:
                score += 10  # Status/utility move has some value
    return score


def _stat_bias(name, level, learnsets, moves_data, base_stats):
    """Determine offensive stat preference from learnset moves and base stats.
    Returns (prefer_physical, prefer_special) — at most one is True."""
    ls = _lookup(name, learnsets)

    phys_power = 0
    spec_power = 0

    if ls:
        for entry in ls:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                lv, mv_name = entry[0], entry[1]
                if lv > level:
                    continue
                mv_info = moves_data.get(mv_name, {})
                power = mv_info.get("power", 0)
                if power and power > 0:
                    mv_type = mv_info.get("type", "Normal")
                    if mv_type in PHYSICAL_TYPES:
                        phys_power += power
                    elif mv_type in SPECIAL_TYPES:
                        spec_power += power

    # Also weigh base stats (40% weight) — species.json uses lowercase keys
    atk = base_stats.get("atk", base_stats.get("Atk", 50))
    spa = base_stats.get("spa", base_stats.get("SpA", 50))
    phys_score = phys_power * 0.6 + atk * 40 * 0.4
    spec_score = spec_power * 0.6 + spa * 40 * 0.4

    total = phys_score + spec_score
    if total == 0:
        return False, False

    phys_ratio = phys_score / total
    if phys_ratio > 0.55:
        return True, False    # Physical preference
    elif phys_ratio < 0.45:
        return False, True    # Special preference
    else:
        return False, False   # Mixed — no strong bias


def _roll_ivs(quality, rng, prefer_physical, prefer_special):
    """Generate quality-tiered IVs with stat bias.
    Biased offensive stats get a bonus; the disfavoured one gets a small penalty."""
    # (base_min, base_max) for neutral stats per quality tier
    ranges = {
        "lucky":          (15, 25),
        "above_average":  (12, 22),
        "average":        (8, 20),
        "below_average":  (4, 16),
        "unlucky":        (2, 12),
    }
    # (bonus_min, bonus_max) added to preferred stats
    bias_bonus = {
        "lucky":          (5, 10),
        "above_average":  (4, 8),
        "average":        (3, 6),
        "below_average":  (2, 4),
        "unlucky":        (0, 3),
    }

    base_min, base_max = ranges.get(quality, (8, 20))
    bonus_min, bonus_max = bias_bonus.get(quality, (3, 6))

    ivs = {}
    for stat in ["HP", "Atk", "Def", "Spd", "SpA", "SpD"]:
        lo, hi = base_min, base_max

        # Offensive stat bias
        if stat == "Atk" and prefer_physical:
            lo += bonus_min; hi += bonus_max
        elif stat == "SpA" and prefer_special:
            lo += bonus_min; hi += bonus_max
        elif stat == "Atk" and prefer_special:
            lo = max(0, lo - 2)   # Disfavoured physical
        elif stat == "SpA" and prefer_physical:
            lo = max(0, lo - 2)   # Disfavoured special

        # Speed is always somewhat valuable
        if stat == "Spd":
            lo += bonus_min // 2
            hi += bonus_max // 2

        # HP is universally useful
        if stat == "HP":
            lo += bonus_min // 3
            hi += bonus_max // 3

        lo = max(0, min(31, lo))
        hi = max(lo, min(31, hi))
        ivs[stat] = rng.randint(lo, hi)

    return ivs


# ── Encounter Simulation ────────────────────────────────────────────────────

def _bias_rates(pool, rates, quality):
    """Modify encounter rates based on quality tier."""
    m = dict(rates)
    if quality == "lucky":
        for p in pool:
            if p in TIER_S:
                m[p] = m.get(p, 25) * 3.0
            elif p in TIER_A:
                m[p] = m.get(p, 25) * 1.5
    elif quality == "above_average":
        for p in pool:
            if p in TIER_S:
                m[p] = m.get(p, 25) * 2.0
            elif p in TIER_A:
                m[p] = m.get(p, 25) * 1.2
    elif quality == "below_average":
        for p in pool:
            if p in TIER_WEAK:
                m[p] = m.get(p, 25) * 2.0
            elif p in TIER_S:
                m[p] = m.get(p, 25) * 0.5
    elif quality == "unlucky":
        for p in pool:
            if p in TIER_WEAK:
                m[p] = m.get(p, 25) * 3.0
            elif p in TIER_S:
                m[p] = m.get(p, 25) * 0.3
            elif p in TIER_A:
                m[p] = m.get(p, 25) * 0.7
    return m


def roll_route(route_name, rng, enc_data, quality, data=None):
    """Roll one encounter for a route. Returns (pokemon_or_None, [static_encounters]).
    When data is provided, applies evolution-line awareness: on lucky runs prefers
    the form with better learnset access, on unlucky runs prefers the worse form."""
    if route_name not in enc_data:
        return None, []

    rd = enc_data[route_name]
    if rd.get("gift"):
        pk = rd.get("pokemon", [])
        return (pk[0] if pk else None), rd.get("static", [])

    pool = list(rd.get("pokemon", []))
    if VERSION == "fr":
        pool += rd.get("fr_only", [])
    else:
        pool += rd.get("lg_only", [])
    if not pool:
        return None, rd.get("static", [])

    rates = dict(rd.get("encounter_rates", {}))
    biased = _bias_rates(pool, rates, quality)

    # Evolution-line awareness: detect when both evolved and unevolved forms
    # of the same line appear in the pool, then boost the form with better
    # (lucky) or worse (unlucky) learnset access.
    if data and quality != "average":
        evo_lines = data.get("evo_lines", {})
        learnsets = data.get("learnsets", {})
        moves_data = data.get("moves", {})

        # Group pool members by their evolution line
        line_groups = {}  # frozenset(line) → [species names from pool]
        for p in pool:
            line = None
            for c in _candidates(p):
                if c in evo_lines:
                    line = evo_lines[c]
                    break
            line_id = line if line else frozenset([p])
            line_groups.setdefault(line_id, []).append(p)

        for line_id, members in line_groups.items():
            if len(members) < 2:
                continue
            # Score each member's learnset
            scores = {m: _learnset_score(m, learnsets, moves_data) for m in members}
            best = max(members, key=lambda m: scores[m])
            worst = min(members, key=lambda m: scores[m])
            if best == worst:
                continue

            if quality in ("lucky", "above_average"):
                boost = 2.5 if quality == "lucky" else 1.8
                biased[best] = biased.get(best, 25) * boost
            elif quality in ("below_average", "unlucky"):
                boost = 2.5 if quality == "unlucky" else 1.8
                biased[worst] = biased.get(worst, 25) * boost

    weights = [biased.get(p, 25) for p in pool]
    encounter = rng.choices(pool, weights=weights, k=1)[0]
    return encounter, rd.get("static", [])


# ── Evolution Engine ─────────────────────────────────────────────────────────

def _try_branch(current, branch, level, boss_idx):
    """Try to apply one evolution branch."""
    method = branch.get("method", "level")
    target = branch.get("evolves_to")
    if method == "level":
        if level >= branch.get("level", 100):
            return target
    elif method == "item":
        if current in STONE_EVOS:
            if current in MOON_STONE_EVOS and boss_idx >= 3:
                return STONE_EVOS[current]
            if boss_idx >= CELADON_STONE_MIN_BOSS:
                return STONE_EVOS[current]
    elif method == "friendship":
        if level >= 30:
            return target
    return None


def evolve(name, level, boss_idx, evo_data):
    """Apply all applicable evolutions to a pokemon."""
    current = name
    for _ in range(5):
        evo = _lookup(current, evo_data)
        if evo is None:
            break
        if isinstance(evo, list):
            applied = False
            for branch in evo:
                if not isinstance(branch, dict):
                    continue
                result = _try_branch(current, branch, level, boss_idx)
                if result:
                    current = result
                    applied = True
                    break
            if not applied:
                break
        elif isinstance(evo, dict):
            result = _try_branch(current, evo, level, boss_idx)
            if result:
                current = result
            else:
                break
        else:
            break
    return current


# ── Moveset Builder ──────────────────────────────────────────────────────────

def _evo_path(caught, evolved, evo_data, evo_lines):
    """Return ordered list of species from caught to evolved along the evolution chain.
    For branched evolutions, follows the branch that leads to `evolved`."""
    if caught == evolved:
        return [caught]
    path = [caught]
    current = caught
    target_line = evo_lines.get(evolved, frozenset([evolved]))
    for _ in range(10):
        if current == evolved:
            break
        evo = _lookup(current, evo_data)
        if evo is None:
            break
        targets = []
        if isinstance(evo, dict):
            t = evo.get("evolves_to")
            if t:
                targets.append(t)
        elif isinstance(evo, list):
            for branch in evo:
                if isinstance(branch, dict):
                    t = branch.get("evolves_to")
                    if t:
                        targets.append(t)
        # Pick the target that leads toward evolved
        next_mon = None
        for t in targets:
            if t == evolved or t in target_line:
                next_mon = t
                break
        if next_mon is None:
            # Fallback: pick first target (shouldn't happen for valid chains)
            if targets:
                next_mon = targets[0]
            else:
                break
        path.append(next_mon)
        current = next_mon
    return path


def build_moves(name, level, learnsets, caught_name=None, evo_data=None,
                evo_lines=None):
    """Build a 4-move set from level-up moves at or below `level`.
    If caught_name is provided, accumulates moves from the entire evolution
    chain (caught → evolved), so a Weedle that evolved to Beedrill retains
    Poison Sting and String Shot from its Weedle stage."""
    if caught_name and caught_name != name and evo_data and evo_lines:
        chain = _evo_path(caught_name, name, evo_data, evo_lines)
    else:
        chain = [name]

    available = []
    for species in chain:
        ls = _lookup(species, learnsets)
        if not ls:
            continue
        for entry in ls:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                lv, mv = entry[0], entry[1]
                if lv <= level:
                    available.append((lv, mv))

    if not available:
        return ["Tackle"]

    available.sort(key=lambda x: x[0], reverse=True)
    seen, moves = set(), []
    for _, mv in available:
        if mv not in seen:
            seen.add(mv)
            moves.append(mv)
        if len(moves) >= 4:
            break
    return moves or ["Tackle"]


# ── Team Selection ───────────────────────────────────────────────────────────

def _bst(name, species):
    sp = _lookup(name, species)
    return sum(sp["base_stats"].values()) if sp and "base_stats" in sp else 300


# Tier ordering for quality-based selection
TIER_ORDER = {"S": 0, "A": 1, "B": 2, "C": 3, "D": 4, "F": 5}


def _boss_score(boss_name, evolved_species, data):
    """Get boss-specific matchup score from the pre-computed cache.
    Falls back to BST-based heuristic for species not ranked for this boss."""
    if boss_name:
        entry = data.get("boss_tiers", {}).get((boss_name, evolved_species))
        if entry:
            return entry.get("score", 0)
    # Fallback: normalize BST to approximate score range
    sp = _lookup(evolved_species, data["species"])
    if sp and "base_stats" in sp:
        return sum(sp["base_stats"].values()) * 0.5
    return 100


def select_team(catches, level_cap, boss_idx, data, quality, rng,
                starter_name, include_starter, boss_name=None):
    """Select up to 6 pokemon using boss tier list rankings as source of truth.
    The tier list defines what Pokémon are available for each boss.
    Quality tier determines which matchup tiers to prioritize:
      lucky         → S > A > B (best counters)
      above_average → A > B > S (good but with variance)
      average       → random from all tiers
      below_average → C > D > B (skip S tier)
      unlucky       → F > D > C (worst counters)
    Returns list of (route, evolved_mon, caught_mon) tuples."""
    evo = data["evolutions"]
    bmc = data.get("boss_matchup_cache", {}).get("bosses", {})

    # Get boss rankings — the source of truth for available Pokémon
    boss_data = bmc.get(boss_name, {}) if boss_name else {}
    rankings = boss_data.get("rankings", [])

    # Evolve starter to current level cap
    starter_evo = evolve(starter_name, level_cap, boss_idx, evo)

    # Build candidate pool from tier list, excluding player's starter
    seen = set()
    candidates = []  # (route, evolved, caught, tier, score)
    for r in rankings:
        evolved_sp = r.get("evolved", r.get("species", ""))
        caught_sp = r.get("species", evolved_sp)
        # Skip player's starter (handled separately)
        if caught_sp == starter_name or evolved_sp == starter_evo:
            continue
        if evolved_sp in seen:
            continue
        seen.add(evolved_sp)
        route = r.get("first_route", "Unknown")
        tier = r.get("tier", "C")
        score = r.get("score", 0)
        candidates.append((route, evolved_sp, caught_sp, tier, score))

    # Optionally include starter
    team = []
    if include_starter:
        team.append(("Starter", starter_evo, starter_name))

    # If no tier list data, fall back to route-based catches
    if not candidates:
        evolved = {r: evolve(m, level_cap, boss_idx, evo) for r, m in catches.items()}
        rest = [(r, evolved[r], catches[r]) for r in evolved if r != "Starter"]
        seen_sp = {t[1] for t in team}
        for route, mon, caught in rest:
            if mon not in seen_sp:
                candidates.append((route, mon, caught, "C", 0))
                seen_sp.add(mon)

    # Quality-aware selection from tier list
    if quality == "lucky":
        # Pick from best tiers first (S > A > B > ...)
        candidates.sort(key=lambda x: (TIER_ORDER.get(x[3], 5), -x[4]))
        for entry in candidates:
            if len(team) >= 6:
                break
            team.append((entry[0], entry[1], entry[2]))

    elif quality == "above_average":
        # Mostly good tiers with some variance
        candidates.sort(key=lambda x: (TIER_ORDER.get(x[3], 5), -x[4]))
        pool = list(candidates)
        rng.shuffle(pool)
        pool.sort(key=lambda x: TIER_ORDER.get(x[3], 5) + rng.randint(-1, 1))
        for entry in pool:
            if len(team) >= 6:
                break
            team.append((entry[0], entry[1], entry[2]))

    elif quality == "average":
        # Random from all tiers
        pool = list(candidates)
        rng.shuffle(pool)
        while len(team) < 6 and pool:
            idx = rng.randint(0, len(pool) - 1)
            entry = pool.pop(idx)
            team.append((entry[0], entry[1], entry[2]))

    elif quality == "below_average":
        # Skip S tier, pick from lower tiers
        pool = [c for c in candidates if c[3] not in ("S",)]
        if not pool:
            pool = list(candidates)
        rng.shuffle(pool)
        for entry in pool:
            if len(team) >= 6:
                break
            team.append((entry[0], entry[1], entry[2]))

    elif quality == "unlucky":
        # Pick from worst tiers first (F > D > C > ...)
        candidates.sort(key=lambda x: (-TIER_ORDER.get(x[3], 5), x[4]))
        pool = list(candidates)
        rng.shuffle(pool)
        pool.sort(key=lambda x: -TIER_ORDER.get(x[3], 5) + rng.randint(-1, 1))
        for entry in pool:
            if len(team) >= 6:
                break
            team.append((entry[0], entry[1], entry[2]))

    return team


# ── Boss Team Filter ─────────────────────────────────────────────────────────

def filter_boss_team(boss_name, bosses, rival_starter):
    """Get boss team filtered for our starter choice."""
    if boss_name not in bosses:
        return []
    team = []
    for mon in bosses[boss_name].get("pokemon", []):
        notes = mon.get("notes", "")
        if "Rival starter:" not in notes:
            team.append(mon)
        elif f"Rival starter: {rival_starter}" in notes:
            team.append(mon)
    return team


# ── Gift Handling ────────────────────────────────────────────────────────────

def gather_gifts(boss_idx, gifts_data, catches):
    """Return [(key, pokemon)] for gifts available at this checkpoint.
    Skips gifts whose species is already claimed."""
    result = []
    claimed_species = set(catches.values())
    for g in gifts_data:
        when = g.get("when", "")
        if when not in GIFT_WHEN_MAP:
            continue
        if GIFT_WHEN_MAP[when] > boss_idx:
            continue
        if g.get("type") == "trade":
            continue
        pokemon = g.get("pokemon", "")
        if pokemon in SKIP_GIFT_POKEMON:
            continue
        if pokemon in claimed_species:
            continue
        loc = g.get("location", "unknown")
        result.append((f"Gift: {loc}", pokemon))
        claimed_species.add(pokemon)
    return result


# ── Party Builder ────────────────────────────────────────────────────────────

def build_party(team, level_cap, rng, data, quality="average", boss_name=None):
    """Build full party member dicts with IVs, EVs, nature for PK3 generation.
    All Pokémon are raised to the level cap. IVs vary by quality tier with stat
    bias derived from learnset and base stats.
    Uses pre-computed best_moveset from boss_matchup_cache when available.
    Team tuples are (route, evolved_mon, caught_mon) — moves accumulate across
    the full evolution chain from the originally-caught species."""
    party = []
    moves_json = data.get("moves", {})
    for i, entry in enumerate(team):
        route, mon = entry[0], entry[1]
        caught = entry[2] if len(entry) > 2 else mon
        level = level_cap  # All Pokémon raised to level cap
        sp = _lookup(mon, data["species"])

        # Use pre-computed best moveset from boss cache if available
        cache_entry = data.get("boss_tiers", {}).get((boss_name, mon)) if boss_name else None
        if cache_entry and cache_entry.get("best_moveset"):
            # Validate moves exist in our moves data
            raw = cache_entry["best_moveset"]
            moves = [m for m in raw if m in moves_json or m == "Tackle"][:4]
            if len(moves) < 2:
                moves = None  # Fall back to learnset
        else:
            moves = None

        if not moves:
            moves = build_moves(mon, level, data["learnsets"],
                                caught_name=caught,
                                evo_data=data.get("evolutions"),
                                evo_lines=data.get("evo_lines"))
        base_stats = sp.get("base_stats", {}) if sp else {}

        # Pick nature based on stats
        nature = pick_nature(base_stats, rng) if base_stats else "Hardy"

        # IVs: quality-based variance with stat bias from learnset/base stats
        prefer_phys, prefer_spec = _stat_bias(
            mon, level, data["learnsets"], data["moves"], base_stats,
        )
        ivs = _roll_ivs(quality, rng, prefer_phys, prefer_spec)

        # EVs: scaled by level, even spread across all 6 stats
        total_evs = min(510, level * 8)
        per_stat = total_evs // 6
        remainder = total_evs % 6
        evs = {}
        for j, stat in enumerate(["HP", "Atk", "Def", "Spd", "SpA", "SpD"]):
            evs[stat] = per_stat + (1 if j < remainder else 0)

        # Growth rate
        growth_rate = data.get("species_growth", {}).get(mon, "medium_fast")

        party.append({
            "species": mon,
            "level": level,
            "types": sp.get("types", ["Normal"]) if sp else ["Normal"],
            "ability": sp.get("abilities", ["Unknown"])[0] if sp else "Unknown",
            "base_stats": base_stats,
            "moves": moves,
            "item": None,
            "nature": nature,
            "ivs": ivs,
            "evs": evs,
            "growth_rate": growth_rate,
            "friendship": 70,
            "route": route,
        })
    return party


# ── Simulation ───────────────────────────────────────────────────────────────

def simulate(profile, data, starter_name):
    """Simulate a full Nuzlocke run for one seed profile and starter."""
    rng = random.Random(profile["seed"])
    quality = profile["quality"]
    enc = data["encounters"]
    gifts = data.get("gifts", [])
    prog = data["progression"]
    bosses = data["bosses"]
    rival_starter = STARTERS[starter_name]["rival"]

    catches = {"Starter": starter_name}
    results = []
    include_prob = STARTER_INCLUDE_PROB.get(quality, 0.8)

    for boss_idx, entry in enumerate(prog):
        boss_name = entry[0]
        new_routes = entry[1]

        # Roll encounters for new routes
        for route in new_routes:
            if route in catches:
                continue
            mon, statics = roll_route(route, rng, enc, quality, data)
            if mon:
                catches[route] = mon
            for s in statics:
                key = f"{route} (static)"
                if key not in catches:
                    catches[key] = s

        # Add available gifts
        for key, pokemon in gather_gifts(boss_idx, gifts, catches):
            if key not in catches:
                catches[key] = pokemon

        if boss_name not in bosses:
            continue

        # Decide per-boss whether starter is included (simulates death/suboptimal)
        include_starter = rng.random() < include_prob

        level_cap = bosses[boss_name].get("level_cap", 50)
        team = select_team(
            catches, level_cap, boss_idx, data, quality, rng,
            starter_name, include_starter, boss_name=boss_name,
        )
        party = build_party(team, level_cap, rng, data, quality,
                            boss_name=boss_name)

        results.append({
            "boss_name": boss_name,
            "boss_index": boss_idx,
            "level_cap": level_cap,
            "team_id": profile["id"],
            "quality": quality,
            "seed": profile["seed"],
            "starter": starter_name,
            "rival_starter": rival_starter,
            "include_starter": include_starter,
            "encounters_claimed": dict(catches),
            "party": party,
        })

    return results


# ── Output ───────────────────────────────────────────────────────────────────

def _slug(name, idx):
    s = name.lower().replace("'", "").replace(".", "").replace(" - ", "_")
    s = s.replace(" ", "_").replace(",", "")
    return f"{idx + 1:02d}_{s}"


def _safe_filename(name):
    """Make a species name safe for filenames."""
    return (
        name.replace(" ", "_")
        .replace("'", "")
        .replace(".", "")
        .replace("\u2640", "F")
        .replace("\u2641", "M")
        .replace("\u2642", "M")
    )


def write_pk3_files(all_results, data, boss_filter=None, starter_filter=None):
    """Write .pk3 files in per-checkpoint folder structure."""
    written_teams = 0
    written_pk3 = 0

    # Organize by starter → boss
    by_starter = {}
    for run in all_results:
        for r in run:
            st = r["starter"]
            bn = r["boss_name"]
            by_starter.setdefault(st, {}).setdefault(bn, []).append(r)

    prog = data["progression"]

    for starter_name, boss_dict in by_starter.items():
        if starter_filter and starter_name.lower() != starter_filter.lower():
            continue

        for idx, entry in enumerate(prog):
            bn = entry[0]
            if bn not in boss_dict:
                continue
            if boss_filter and boss_filter.lower() not in bn.lower():
                continue

            teams = boss_dict[bn]
            boss_slug = _slug(bn, idx)
            boss_dir = OUTPUT_BASE / starter_name.lower() / boss_slug

            for t in teams:
                quality = t["quality"]
                team_dir = boss_dir / f"team{t['team_id']}_{quality}"
                # Clean stale files from previous runs
                if team_dir.exists():
                    shutil.rmtree(team_dir)
                team_dir.mkdir(parents=True, exist_ok=True)

                # Write each Pokémon as .pk3
                party_meta = []
                for slot, member in enumerate(t["party"], 1):
                    pk3_data = build_pk3(
                        species_name=member["species"],
                        level=member["level"],
                        moves=member["moves"],
                        ivs=member["ivs"],
                        evs=member["evs"],
                        nature=member["nature"],
                        growth_rate=member.get("growth_rate", "medium_fast"),
                        base_stats=member.get("base_stats"),
                        friendship=member.get("friendship", 70),
                    )
                    safe_name = _safe_filename(member["species"])
                    filename = f"{slot:02d}_{safe_name}.pk3"
                    (team_dir / filename).write_bytes(pk3_data)
                    written_pk3 += 1

                    party_meta.append({
                        "species": member["species"],
                        "level": member["level"],
                        "nature": member["nature"],
                        "ivs": member["ivs"],
                        "evs": member["evs"],
                        "moves": member["moves"],
                        "ability": member.get("ability", "Unknown"),
                        "types": member.get("types", []),
                        "item": member.get("item"),
                        "filename": filename,
                    })

                # Write team metadata JSON
                bd = data["bosses"].get(bn, {})
                rival_starter = t["rival_starter"]
                meta = {
                    "boss_name": bn,
                    "boss_index": idx,
                    "level_cap": t["level_cap"],
                    "starter": t["starter"],
                    "rival_starter": rival_starter,
                    "quality": quality,
                    "team_id": t["team_id"],
                    "seed": t["seed"],
                    "include_starter": t["include_starter"],
                    "boss_team": [
                        {
                            "name": m.get("name", ""),
                            "level": m.get("level", 50),
                            "types": m.get("types", []),
                            "moves": m.get("moves", []),
                        }
                        for m in filter_boss_team(bn, data["bosses"], rival_starter)
                    ],
                    "trainer_items": bd.get("trainer_items", []),
                    "party": party_meta,
                    "encounters_claimed": t["encounters_claimed"],
                }
                (team_dir / "team_info.json").write_text(
                    json.dumps(meta, indent=2, ensure_ascii=False)
                )
                written_teams += 1

            cap = teams[0]["level_cap"] if teams else "?"
            print(f"  {starter_name}/{boss_slug}  ({len(teams)} teams, cap {cap})")

    return written_teams, written_pk3


# ── Validation ───────────────────────────────────────────────────────────────

def validate():
    """Check generated .pk3 files for common issues."""
    errors = []
    teams_found = 0
    pk3_found = 0

    for team_dir in sorted(OUTPUT_BASE.rglob("team*")):
        if not team_dir.is_dir():
            continue
        teams_found += 1
        meta_path = team_dir / "team_info.json"
        if not meta_path.exists():
            errors.append(f"{team_dir.relative_to(OUTPUT_BASE)}: no team_info.json")
            continue

        meta = json.loads(meta_path.read_text())
        party = meta.get("party", [])
        cap = meta["level_cap"]
        bn = meta["boss_name"]

        if len(party) > 6:
            errors.append(f"{bn} {team_dir.name}: {len(party)} mons (>6)")
        if len(party) < 1:
            errors.append(f"{bn} {team_dir.name}: empty party")
            continue

        species_seen = set()
        for m in party:
            sp = m["species"]
            pk3_path = team_dir / m.get("filename", "")

            if not pk3_path.exists():
                errors.append(f"{bn} {team_dir.name}: missing {m.get('filename', '?')}")
            else:
                pk3_found += 1
                size = pk3_path.stat().st_size
                if size != 100:
                    errors.append(
                        f"{bn} {team_dir.name}: {sp} pk3 is {size}B (expected 100)"
                    )

            if sp in species_seen:
                errors.append(f"{bn} {team_dir.name}: duplicate {sp}")
            species_seen.add(sp)

            if m["level"] > cap:
                errors.append(f"{bn} {team_dir.name}: {sp} lv{m['level']} > cap {cap}")
            if m["level"] < 5:
                errors.append(f"{bn} {team_dir.name}: {sp} lv{m['level']} < 5")
            if not m.get("moves"):
                errors.append(f"{bn} {team_dir.name}: {sp} has no moves")
            if not m.get("nature"):
                errors.append(f"{bn} {team_dir.name}: {sp} has no nature")

            # Verify IVs in range
            for stat, val in m.get("ivs", {}).items():
                if val < 0 or val > 31:
                    errors.append(f"{bn} {team_dir.name}: {sp} IV {stat}={val} out of range")

            # Verify EVs in range
            total_ev = sum(m.get("evs", {}).values())
            if total_ev > 510:
                errors.append(f"{bn} {team_dir.name}: {sp} total EVs={total_ev} > 510")

    print(f"\n  Teams: {teams_found}, PK3 files: {pk3_found}")
    if errors:
        print(f"\u26a0  {len(errors)} validation issue(s):")
        for e in errors[:25]:
            print(f"   - {e}")
        if len(errors) > 25:
            print(f"   ... and {len(errors) - 25} more")
    else:
        print("\u2713  All validation checks passed!")
    return len(errors)


# ── Reusable API ──────────────────────────────────────────────────────────────

def generate_teams_for_boss(boss_name, starter_name="Squirtle"):
    """Generate 5 test teams for a specific boss. Returns list of team dicts.

    Each team dict: {quality, team_id, party, boss_name, level_cap, starter, rival_starter}
    Each party member: {species, level, moves, ivs, evs, nature, growth_rate, base_stats, ...}

    Reuses the existing simulation pipeline but filters to one boss.
    """
    data = load_all()
    all_teams = []
    rival = STARTERS[starter_name]["rival"]

    for profile in SEED_PROFILES:
        rng = random.Random(profile["seed"])
        quality = profile["quality"]
        prog = data["progression"]
        catches = {"Starter": starter_name}

        for boss_idx, entry in enumerate(prog):
            bn = entry[0]
            new_routes = entry[1]

            # Roll encounters for new routes
            for route in new_routes:
                if route in catches:
                    continue
                mon, statics = roll_route(route, rng, data["encounters"], quality, data)
                if mon:
                    catches[route] = mon
                for s in statics:
                    key = f"{route} (static)"
                    if key not in catches:
                        catches[key] = s

            # Add available gifts
            for key, pokemon in gather_gifts(boss_idx, data.get("gifts", []), catches):
                if key not in catches:
                    catches[key] = pokemon

            if bn != boss_name:
                continue

            include_starter = rng.random() < STARTER_INCLUDE_PROB.get(quality, 0.8)
            level_cap = data["bosses"][boss_name].get("level_cap", 50)
            team = select_team(
                catches, level_cap, boss_idx, data, quality, rng,
                starter_name, include_starter, boss_name=boss_name,
            )
            party = build_party(team, level_cap, rng, data, quality, boss_name=boss_name)

            all_teams.append({
                "quality": quality,
                "team_id": profile["id"],
                "party": party,
                "boss_name": boss_name,
                "boss_index": boss_idx,
                "level_cap": level_cap,
                "starter": starter_name,
                "rival_starter": rival,
                "include_starter": include_starter,
            })

    return all_teams


# ── Entry Point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generate FRLG battle test data as .pk3 files"
    )
    parser.add_argument(
        "--starter",
        help="Generate only for this starter (Squirtle/Bulbasaur/Charmander)",
    )
    parser.add_argument(
        "--boss", help="Generate only for bosses matching this substring"
    )
    parser.add_argument(
        "--validate-only", action="store_true", help="Only run validation"
    )
    args = parser.parse_args()

    if args.validate_only:
        return validate()

    print("Loading FRLG data...")
    data = load_all()
    print(
        f"  {len(data['bosses'])} bosses, "
        f"{len(data['encounters'])} encounter areas, "
        f"{len(data['species'])} species\n"
    )

    starters_to_run = [args.starter] if args.starter else list(STARTERS.keys())
    all_results = []

    for starter_name in starters_to_run:
        if starter_name not in STARTERS:
            print(f"\u26a0  Unknown starter: {starter_name}")
            continue
        print(f"Simulating {starter_name} runs...")
        for p in SEED_PROFILES:
            results = simulate(p, data, starter_name)
            all_results.append(results)
            inc = "w/ starter" if (results and results[0]["include_starter"]) else "no starter"
            print(
                f"  {p['quality']:>15} (seed {p['seed']:>5})  \u2192  "
                f"{len(results)} bosses, {inc}"
            )

    print(f"\nWriting .pk3 files to {OUTPUT_BASE}...")
    teams, pk3s = write_pk3_files(all_results, data, args.boss, args.starter)
    print(f"\nGenerated {teams} teams ({pk3s} .pk3 files)")

    validate()


if __name__ == "__main__":
    main()
