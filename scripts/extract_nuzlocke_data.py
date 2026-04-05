#!/usr/bin/env python3
"""
Extract boss teams, encounters, and route progression from nuzlocke.data-main.

Parses leagues/*.txt  → bosses.json + rival_fights.json
Parses routes/*.txt   → encounters.json + route_progression.json
Derives starter_families.json from evolutions.json

Usage:
    python scripts/extract_nuzlocke_data.py [game_ids...]
    python scripts/extract_nuzlocke_data.py           # all games
"""
import json
import os
import shutil
import sys
from collections import OrderedDict

# ─── Paths ───────────────────────────────────────────────────────────────────

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
DATA_DIR = os.path.join(PROJECT_DIR, "data")
NUZLOCKE_DATA = os.path.normpath(
    os.path.join(PROJECT_DIR, "..", "data", "nuzlocke-data")
)
LEAGUES_DIR = os.path.join(NUZLOCKE_DATA, "leagues")
ROUTES_DIR = os.path.join(NUZLOCKE_DATA, "routes")
LEARNSETS_REPO = os.path.normpath(
    os.path.join(PROJECT_DIR, "..", "data", "learnsets", "output")
)

# ─── Game definitions ────────────────────────────────────────────────────────

GAMES = {
    "crystal": {
        "league_file": "gsc.txt",
        "route_files": {"crystal": "crys.txt"},
        "generation": 2,
        "name": "Pokemon Crystal",
        "region": "Johto",
        "source_data": "crystal",
        "starters": {"grass": "Chikorita", "fire": "Cyndaquil", "water": "Totodile"},
    },
    "rs": {
        "league_file": "rs.txt",
        "route_files": {"ruby": "ruby.txt", "sapphire": "saph.txt"},
        "generation": 3,
        "name": "Ruby/Sapphire",
        "region": "Hoenn",
        "source_data": "rse",
        "starters": {"grass": "Treecko", "fire": "Torchic", "water": "Mudkip"},
    },
    "emerald": {
        "league_file": "em.txt",
        "route_files": {"emerald": "em.txt"},
        "generation": 3,
        "name": "Emerald",
        "region": "Hoenn",
        "source_data": "rse",
        "starters": {"grass": "Treecko", "fire": "Torchic", "water": "Mudkip"},
    },
    "dp": {
        "league_file": "dp.txt",
        "route_files": {"diamond_pearl": "dp.txt"},
        "generation": 4,
        "name": "Diamond/Pearl",
        "region": "Sinnoh",
        "source_data": "dppt",
        "starters": {"grass": "Turtwig", "fire": "Chimchar", "water": "Piplup"},
    },
    "platinum": {
        "league_file": "plat.txt",
        "route_files": {"platinum": "plat.txt"},
        "generation": 4,
        "name": "Platinum",
        "region": "Sinnoh",
        "source_data": "dppt",
        "starters": {"grass": "Turtwig", "fire": "Chimchar", "water": "Piplup"},
    },
    "hgss": {
        "league_file": "hgss.txt",
        "route_files": {"heartgold": "hg.txt", "soulsilver": "ss.txt"},
        "generation": 4,
        "name": "HeartGold/SoulSilver",
        "region": "Johto",
        "source_data": "hgss",
        "starters": {"grass": "Chikorita", "fire": "Cyndaquil", "water": "Totodile"},
    },
    "bw": {
        "league_file": "bw.txt",
        "route_files": {"black": "bl.txt", "white": "wh.txt"},
        "generation": 5,
        "name": "Black/White",
        "region": "Unova",
        "source_data": "bw",
        "starters": {"grass": "Snivy", "fire": "Tepig", "water": "Oshawott"},
    },
    "b2w2": {
        "league_file": "b2w2.txt",
        "route_files": {"b2w2": "b2w2.txt"},
        "generation": 5,
        "name": "Black 2/White 2",
        "region": "Unova",
        "source_data": "b2w2",
        "starters": {"grass": "Snivy", "fire": "Tepig", "water": "Oshawott"},
    },
}

# Core data files to copy from source game directory
CORE_FILES = [
    "species.json", "moves.json", "learnsets.json",
    "evolutions.json", "catch_rates.json", "growth_rates.json",
]


# ─── Utilities ───────────────────────────────────────────────────────────────

def load_json(filepath):
    if not os.path.exists(filepath):
        return {}
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


# ─── Name resolution ─────────────────────────────────────────────────────────

def _normalize(name):
    """Strip to lowercase alphanumeric for fuzzy matching."""
    return (name.lower()
            .replace("♀", "f").replace("♂", "m")
            .replace("'", "").replace("\u2019", "")
            .replace(".", "").replace(" ", "").replace("-", ""))


def build_name_lookup(data_dict):
    """Build lookup: various name forms → canonical key from data_dict."""
    lookup = {}
    for name in data_dict:
        norm = _normalize(name)
        lookup[norm] = name
        # hyphenated form (nuzlocke.data-main convention)
        hyph = (name.lower()
                .replace("♀", "-f").replace("♂", "-m")
                .replace("'", "").replace("\u2019", "")
                .replace(".", "").replace(" ", "-"))
        lookup[hyph] = name
        # lowercase with spaces
        lookup[name.lower()] = name
    return lookup


def resolve_name(raw, lookup):
    """Resolve a nuzlocke.data-main name to our canonical format."""
    if not raw or not raw.strip():
        return raw.strip() if raw else ""
    raw = raw.strip()
    # exact
    if raw in lookup:
        return lookup[raw]
    # normalized (strip everything)
    norm = _normalize(raw)
    if norm in lookup:
        return lookup[norm]
    # title-case fallback
    return raw.replace("-", " ").title()


def format_ability(raw):
    """Convert hyphenated ability name to Title Case."""
    if not raw or not raw.strip():
        return ""
    return " ".join(w.capitalize() for w in raw.strip().split("-"))


def format_item(raw):
    """Convert hyphenated item name to Title Case."""
    if not raw or not raw.strip():
        return ""
    return " ".join(w.capitalize() for w in raw.strip().split("-"))


# ─── Leagues file parser ─────────────────────────────────────────────────────

def parse_leagues(filepath):
    """Parse leagues/*.txt → OrderedDict {boss_id: boss_data}.

    boss_data keys: name, location, pokemon[], is_double
    pokemon entry keys: species, level, moves[], ability, item, starter
    """
    bosses = OrderedDict()
    current_id = None
    current = None

    def _save():
        nonlocal current_id, current
        if current_id and current:
            bosses[current_id] = current
        current_id = None
        current = None

    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n\r")

            # Empty or comment → save any pending boss
            if not line.strip() or line.strip().startswith("#"):
                _save()
                continue

            # Metadata directive (e.g. ==double:true)
            if line.strip().startswith("=="):
                if current:
                    key_val = line.strip()[2:].split(":", 1)
                    if len(key_val) == 2:
                        k, v = key_val[0].strip(), key_val[1].strip()
                        if k == "double" and v.lower() == "true":
                            current["is_double"] = True
                continue

            # Boss header: --id|Name|specialization|ref
            if line.startswith("--"):
                _save()
                parts = line[2:].split("|")
                boss_id = parts[0].strip()
                name = parts[1].strip() if len(parts) > 1 else boss_id
                ref = parts[3].strip() if len(parts) > 3 else ""

                location = ""
                if "#" in ref:
                    location = ref.split("#", 1)[1].strip()

                current_id = boss_id
                current = {
                    "name": name,
                    "location": location,
                    "pokemon": [],
                    "is_double": "&" in name,
                }
                continue

            # Pokemon line
            if current:
                parts = line.split("|")
                if len(parts) >= 3:
                    species_raw = parts[0].strip()
                    try:
                        level = int(parts[1].strip())
                    except ValueError:
                        continue
                    moves_raw = parts[2].strip()
                    moves = [m.strip() for m in moves_raw.split(",") if m.strip()]
                    ability = parts[3].strip() if len(parts) > 3 else ""
                    item = parts[4].strip() if len(parts) > 4 else ""
                    starter = parts[5].strip() if len(parts) > 5 else ""

                    current["pokemon"].append({
                        "species": species_raw,
                        "level": level,
                        "moves": moves,
                        "ability": ability,
                        "item": item,
                        "starter": starter,
                    })

    _save()
    return bosses


# ─── Routes file parser ──────────────────────────────────────────────────────

def parse_routes(filepath):
    """Parse routes/*.txt → ordered list of event dicts.

    Each event is either:
      {"type": "route", "name": str, "pokemon": [str]}
      {"type": "boss",  "location": str, "id": str, "boss_type": str, "name": str}
    """
    events = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if not line.strip() or line.strip().startswith("#"):
                continue

            if line.startswith("--"):
                parts = line[2:].split("|")
                events.append({
                    "type": "boss",
                    "location": parts[0].strip() if len(parts) > 0 else "",
                    "id": parts[1].strip() if len(parts) > 1 else "",
                    "boss_type": parts[2].strip() if len(parts) > 2 else "",
                    "name": parts[3].strip() if len(parts) > 3 else "",
                })
            else:
                parts = line.split("|", 1)
                route_name = parts[0].strip()
                pokemon = []
                if len(parts) > 1:
                    raw = parts[1].strip().lstrip("|")
                    if raw:
                        pokemon = [p.strip() for p in raw.split(",") if p.strip()]
                events.append({
                    "type": "route",
                    "name": route_name,
                    "pokemon": pokemon,
                })
    return events


# ─── Build bosses.json ───────────────────────────────────────────────────────

def _merge_boss_order(route_events_by_version, league_bosses):
    """Build merged boss ID ordering from all route files.

    Uses primary route file as backbone, then inserts version-specific
    bosses from secondary files at the correct progression points.
    """
    versions = list(route_events_by_version.values())
    # Primary boss order
    order = []  # (boss_id, location)
    for e in versions[0]:
        if e["type"] == "boss" and e["id"] in league_bosses:
            order.append((e["id"], e.get("location", "")))

    all_ids = set(oid for oid, _ in order)

    # Insert bosses from secondary route files at correct positions
    for sec_events in versions[1:]:
        sec_bosses = [(e["id"], e.get("location", ""))
                      for e in sec_events if e["type"] == "boss"]
        for i, (sec_id, sec_loc) in enumerate(sec_bosses):
            if sec_id in all_ids or sec_id not in league_bosses:
                continue
            # Find the closest preceding boss that's already in our order
            prev_shared = None
            for j in range(i - 1, -1, -1):
                if sec_bosses[j][0] in all_ids:
                    prev_shared = sec_bosses[j][0]
                    break
            if prev_shared:
                for k in range(len(order)):
                    if order[k][0] == prev_shared:
                        # Insert after prev_shared and any already-inserted
                        # version-specific bosses at this point
                        insert_at = k + 1
                        while insert_at < len(order) and order[insert_at][0] not in all_ids:
                            insert_at += 1
                        order.insert(insert_at, (sec_id, sec_loc))
                        all_ids.add(sec_id)
                        break
            else:
                order.insert(0, (sec_id, sec_loc))
                all_ids.add(sec_id)

    # Append league bosses not in ANY route file
    for bid in league_bosses:
        if bid not in all_ids:
            order.append((bid, league_bosses[bid].get("location", "")))
    return order


def build_bosses(league_bosses, route_events_by_version, species_data,
                 species_lookup, move_lookup, starters):
    """Build bosses.json in progression order.

    Returns OrderedDict: {display_name: {pokemon: [...], level_cap: N, ...}}
    """
    # Count fights per trainer name for disambiguation
    name_counts = {}
    for b in league_bosses.values():
        name_counts[b["name"]] = name_counts.get(b["name"], 0) + 1

    # Determine boss ordering from all route files
    ordered_ids = _merge_boss_order(route_events_by_version, league_bosses)

    result = OrderedDict()
    for boss_id, route_location in ordered_ids:
        boss = league_bosses[boss_id]
        trainer = boss["name"]
        location = boss["location"] or route_location

        # Display name
        if name_counts.get(trainer, 1) > 1 and location:
            display = f"{trainer} - {location}"
        elif name_counts.get(trainer, 1) > 1:
            display = f"{trainer} ({boss_id})"
        else:
            display = trainer

        # Build pokemon list
        poke_list = []
        for mon in boss["pokemon"]:
            sp_name = resolve_name(mon["species"], species_lookup)
            sp_info = species_data.get(sp_name, {})
            types = sp_info.get("types", [])

            mv_names = [resolve_name(m, move_lookup) for m in mon["moves"]]
            entry = {
                "name": sp_name,
                "level": mon["level"],
                "types": types,
                "moves": mv_names,
            }
            ability_str = format_ability(mon["ability"])
            if ability_str:
                entry["ability"] = ability_str
            item_str = format_item(mon["item"])
            if item_str:
                entry["item"] = item_str
            if mon["starter"]:
                starter_name = starters.get(mon["starter"], mon["starter"])
                entry["notes"] = f"If player chose {starter_name}"
            poke_list.append(entry)

        level_cap = max((m["level"] for m in boss["pokemon"]), default=0)
        boss_entry = {"pokemon": poke_list, "level_cap": level_cap}
        if boss["is_double"]:
            boss_entry["doubles"] = True

        # Tag version-specific bosses (RS ruby/sapphire prefixes)
        if boss_id.startswith("ruby"):
            boss_entry["version"] = "ruby"
        elif boss_id.startswith("saph"):
            boss_entry["version"] = "sapphire"

        result[display] = boss_entry

    return result


# ─── Build encounters.json ───────────────────────────────────────────────────

def build_encounters(route_events_by_version, species_lookup):
    """Build encounters.json, merging multiple version route files.

    Returns OrderedDict: {route_name: {pokemon: [...], version_only: [...]}}
    """
    version_names = list(route_events_by_version.keys())
    all_events = list(route_events_by_version.values())

    if len(all_events) == 1:
        # Single version — straightforward
        encounters = OrderedDict()
        for evt in all_events[0]:
            if evt["type"] == "route" and evt["pokemon"]:
                resolved = [resolve_name(p, species_lookup) for p in evt["pokemon"]]
                encounters[evt["name"]] = {"pokemon": resolved}
        return encounters

    # Multiple versions — merge with version-exclusive tagging
    # Collect per-route per-version pokemon
    route_data = OrderedDict()  # {route_name: {version: [pokemon]}}
    for events, vname in zip(all_events, version_names):
        for evt in events:
            if evt["type"] == "route":
                if evt["name"] not in route_data:
                    route_data[evt["name"]] = {}
                resolved = [resolve_name(p, species_lookup) for p in evt["pokemon"]]
                route_data[evt["name"]][vname] = resolved

    encounters = OrderedDict()
    for route_name, versions in route_data.items():
        if not any(versions.values()):
            continue

        # Build sets for comparison
        sets = {v: set(plist) for v, plist in versions.items()}
        all_pokemon = set()
        for s in sets.values():
            all_pokemon |= s

        if not all_pokemon:
            continue

        # Shared = intersection of all version sets
        shared = set.intersection(*sets.values()) if len(sets) > 1 else all_pokemon

        # Use primary version's order, append any extras
        primary_list = versions.get(version_names[0], [])
        ordered = list(primary_list)
        for p in all_pokemon:
            if p not in ordered:
                ordered.append(p)

        entry = {"pokemon": ordered}

        # Tag version-exclusive pokemon
        if len(sets) > 1:
            for vname, vset in sets.items():
                exclusive = sorted(vset - shared)
                if exclusive:
                    entry[f"{vname}_only"] = exclusive

        encounters[route_name] = entry

    return encounters


# ─── Build route_progression.json ────────────────────────────────────────────

def build_route_progression(primary_events, league_bosses, bosses_json):
    """Build route_progression.json from routes file event order.

    Returns list of [boss_display_name, [route_names]].
    """
    # Build mapping from boss_id → display name in bosses_json
    id_to_display = {}
    for boss_id in league_bosses:
        boss = league_bosses[boss_id]
        trainer = boss["name"]
        # Find matching key in bosses_json
        for display_name in bosses_json:
            if display_name == trainer or display_name.startswith(f"{trainer} -") or \
               display_name.startswith(f"{trainer} ("):
                if boss_id not in id_to_display:
                    id_to_display[boss_id] = display_name

    # Walk events collecting routes between bosses
    progression = []
    pending_routes = []

    for evt in primary_events:
        if evt["type"] == "route":
            pending_routes.append(evt["name"])
        elif evt["type"] == "boss":
            display = id_to_display.get(evt["id"])
            if display:
                progression.append([display, list(pending_routes)])
                pending_routes = []

    return progression


# ─── Build rival_fights.json ─────────────────────────────────────────────────

def build_rival_fights(league_bosses, primary_events, species_data,
                       species_lookup, move_lookup, starters, bosses_json):
    """Build rival_fights.json with starter-conditional team structure.

    Returns list of {name, before_boss, level_cap, teams: {starter: {pokemon, level_cap}}}.
    """
    # Identify rival boss IDs from routes
    rival_ids = []
    boss_order = []
    for evt in primary_events:
        if evt["type"] == "boss":
            boss_order.append(evt["id"])
            if evt["boss_type"] == "rival":
                rival_ids.append(evt["id"])

    if not rival_ids:
        return []

    # Build boss_id → display name mapping
    id_to_display = {}
    for bid in league_bosses:
        boss = league_bosses[bid]
        for dname in bosses_json:
            if dname == boss["name"] or dname.startswith(f"{boss['name']} -"):
                if bid not in id_to_display:
                    id_to_display[bid] = dname

    # Non-rival boss types that define "before_boss"
    non_rival_types = {"gym-leader", "elite-four", "evil-team", "mini-boss"}

    result = []
    for rival_id in rival_ids:
        if rival_id not in league_bosses:
            continue
        boss = league_bosses[rival_id]
        display = id_to_display.get(rival_id, boss["name"])

        # Has starter-conditional pokemon?
        has_starters = any(m["starter"] for m in boss["pokemon"])
        if not has_starters:
            continue  # Not a starter-conditional rival fight

        # Find next non-rival boss after this one
        before_boss = ""
        try:
            idx = boss_order.index(rival_id)
            for subsequent_id in boss_order[idx + 1:]:
                if subsequent_id in league_bosses:
                    # Check if it's a gym leader, E4, etc. from route events
                    for evt in primary_events:
                        if evt["type"] == "boss" and evt["id"] == subsequent_id:
                            if evt["boss_type"] in non_rival_types:
                                before_boss = id_to_display.get(subsequent_id, evt["name"])
                            break
                    if before_boss:
                        break
        except ValueError:
            pass

        # Group pokemon by starter
        shared = []  # pokemon without starter condition
        starter_groups = {}  # {starter_key: [pokemon]}

        for mon in boss["pokemon"]:
            if mon["starter"]:
                starter_groups.setdefault(mon["starter"], []).append(mon)
            else:
                shared.append(mon)

        # Build teams keyed by player's starter choice
        teams = {}
        for starter_key, starter_name in starters.items():
            team_mons = list(shared) + starter_groups.get(starter_key, [])
            if not team_mons:
                continue

            poke_list = []
            for mon in team_mons:
                sp_name = resolve_name(mon["species"], species_lookup)
                sp_info = species_data.get(sp_name, {})
                entry = {
                    "name": sp_name,
                    "level": mon["level"],
                    "types": sp_info.get("types", []),
                    "moves": [resolve_name(m, move_lookup) for m in mon["moves"]],
                }
                ability_str = format_ability(mon["ability"])
                if ability_str:
                    entry["ability"] = ability_str
                item_str = format_item(mon["item"])
                if item_str:
                    entry["item"] = item_str
                poke_list.append(entry)

            cap = max(m["level"] for m in team_mons)
            teams[starter_name] = {"pokemon": poke_list, "level_cap": cap}

        if teams:
            overall_cap = max(t["level_cap"] for t in teams.values())
            result.append({
                "name": display,
                "before_boss": before_boss,
                "level_cap": overall_cap,
                "teams": teams,
            })

    return result


# ─── Build starter_families.json ─────────────────────────────────────────────

def build_starter_families(evolutions_data, starters):
    """Trace evolution chains for each starter → {starter: [family members]}."""
    families = {}
    for starter_name in starters.values():
        chain = [starter_name]
        current = starter_name
        while current in evolutions_data:
            evo = evolutions_data[current]
            entries = evo if isinstance(evo, list) else [evo]
            # Follow the first evolution (starters have linear chains)
            found_next = False
            for e in entries:
                if isinstance(e, dict) and "evolves_to" in e:
                    nxt = e["evolves_to"]
                    if nxt not in chain:
                        chain.append(nxt)
                        current = nxt
                        found_next = True
                        break
            if not found_next:
                break
        families[starter_name] = chain
    return families


# ─── Build TM compatibility ──────────────────────────────────────────────────

def build_tm_compat(generation, species_data, moves_data):
    """Extract TM compatibility from data/learnsets repo.

    Returns {species_name: [move_name, ...]} for TM/HM learnable moves.
    """
    learnset_file = os.path.join(LEARNSETS_REPO, f"gen{generation}.json")
    if not os.path.exists(learnset_file):
        return {}

    with open(learnset_file, "r", encoding="utf-8") as f:
        raw = json.load(f)

    # Build species ID → display name lookup
    species_id_map = {}  # showdown_id → display_name
    for name in species_data:
        sid = _normalize(name)
        species_id_map[sid] = name

    # Build move ID → display name lookup
    move_id_map = {}  # showdown_id → display_name
    for name in moves_data:
        mid = _normalize(name)
        move_id_map[mid] = name

    tm_compat = {}
    for sid, data in raw.items():
        if not isinstance(data, dict):
            continue
        species_name = species_id_map.get(sid)
        if not species_name:
            continue

        tm_moves = data.get("tm", [])
        if not tm_moves:
            continue

        resolved = []
        for move_id in tm_moves:
            mid = _normalize(move_id) if isinstance(move_id, str) else str(move_id)
            move_name = move_id_map.get(mid)
            if move_name:
                resolved.append(move_name)

        if resolved:
            tm_compat[species_name] = sorted(resolved)

    return tm_compat


# ─── Copy core data files ────────────────────────────────────────────────────

def copy_core_files(source_dir, target_dir):
    """Copy core data files (species, moves, etc.) from source → target if missing."""
    for fname in CORE_FILES:
        src = os.path.join(source_dir, fname)
        dst = os.path.join(target_dir, fname)
        if os.path.exists(src) and not os.path.exists(dst):
            shutil.copy2(src, dst)


# ─── Main extraction ─────────────────────────────────────────────────────────

def extract_game(game_id, config):
    """Extract all data files for one game."""
    print(f"\n{'='*60}")
    print(f"  {config['name']} ({game_id})")
    print(f"{'='*60}")

    # Load species/moves for name resolution
    source_dir = os.path.join(DATA_DIR, config["source_data"])
    species_data = load_json(os.path.join(source_dir, "species.json"))
    moves_data = load_json(os.path.join(source_dir, "moves.json"))
    evolutions_data = load_json(os.path.join(source_dir, "evolutions.json"))

    if not species_data:
        print(f"  ERROR: No species.json in {source_dir}, skipping")
        return False

    species_lookup = build_name_lookup(species_data)
    move_lookup = build_name_lookup(moves_data)
    starters = config["starters"]

    # Parse leagues file
    league_path = os.path.join(LEAGUES_DIR, config["league_file"])
    if not os.path.exists(league_path):
        print(f"  ERROR: League file not found: {league_path}")
        return False
    league_bosses = parse_leagues(league_path)
    print(f"  Leagues: {len(league_bosses)} boss entries from {config['league_file']}")

    # Parse route files
    route_events_by_version = OrderedDict()
    for vname, rfile in config["route_files"].items():
        rpath = os.path.join(ROUTES_DIR, rfile)
        if not os.path.exists(rpath):
            print(f"  WARNING: Route file not found: {rpath}")
            continue
        events = parse_routes(rpath)
        route_events_by_version[vname] = events
        nr = sum(1 for e in events if e["type"] == "route")
        nb = sum(1 for e in events if e["type"] == "boss")
        print(f"  Routes: {rfile} → {nr} routes, {nb} boss refs")

    if not route_events_by_version:
        print(f"  ERROR: No route files found, skipping")
        return False

    primary_events = list(route_events_by_version.values())[0]

    # Prepare target directory
    target_dir = os.path.join(DATA_DIR, game_id)
    os.makedirs(target_dir, exist_ok=True)

    # Copy core files
    copy_core_files(source_dir, target_dir)

    # Write game.json
    game_json = {
        "id": game_id,
        "name": config["name"],
        "generation": config["generation"],
        "region": config["region"],
        "save_format": f"gen{config['generation']}",
    }
    write_json(os.path.join(target_dir, "game.json"), game_json)

    # Build and write bosses.json
    bosses = build_bosses(league_bosses, route_events_by_version, species_data,
                          species_lookup, move_lookup, starters)
    write_json(os.path.join(target_dir, "bosses.json"), bosses)
    print(f"  → bosses.json: {len(bosses)} bosses")

    # Build and write encounters.json
    encounters = build_encounters(route_events_by_version, species_lookup)
    write_json(os.path.join(target_dir, "encounters.json"), encounters)
    print(f"  → encounters.json: {len(encounters)} routes")

    # Build and write route_progression.json
    progression = build_route_progression(primary_events, league_bosses, bosses)
    write_json(os.path.join(target_dir, "route_progression.json"), progression)
    print(f"  → route_progression.json: {len(progression)} steps")

    # Build and write rival_fights.json
    rivals = build_rival_fights(league_bosses, primary_events, species_data,
                                species_lookup, move_lookup, starters, bosses)
    write_json(os.path.join(target_dir, "rival_fights.json"), rivals)
    print(f"  → rival_fights.json: {len(rivals)} rival fights")

    # Build and write starter_families.json
    families = build_starter_families(evolutions_data, starters)
    write_json(os.path.join(target_dir, "starter_families.json"), families)
    print(f"  → starter_families.json: {len(families)} families")

    # Build and write tm_compat.json
    tm_compat = build_tm_compat(config["generation"], species_data, moves_data)
    if tm_compat:
        write_json(os.path.join(target_dir, "tm_compat.json"), tm_compat)
        print(f"  → tm_compat.json: {len(tm_compat)} species with TM moves")
    else:
        print(f"  → tm_compat.json: SKIPPED (no learnset data found)")

    return True


def main():
    game_ids = sys.argv[1:] if len(sys.argv) > 1 else list(GAMES.keys())

    # Validate
    for gid in game_ids:
        if gid not in GAMES:
            print(f"Unknown game ID: {gid}")
            print(f"Available: {', '.join(GAMES.keys())}")
            sys.exit(1)

    print(f"Extracting data for: {', '.join(game_ids)}")
    print(f"nuzlocke.data-main: {NUZLOCKE_DATA}")
    print(f"Output: {DATA_DIR}")

    success = 0
    for gid in game_ids:
        if extract_game(gid, GAMES[gid]):
            success += 1

    print(f"\n{'='*60}")
    print(f"Done: {success}/{len(game_ids)} games extracted successfully")


if __name__ == "__main__":
    main()
