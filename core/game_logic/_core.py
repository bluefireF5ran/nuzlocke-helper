"""
Game data facade — loads all data from JSON via the game registry
and re-exports named symbols that consumers expect (moved from game_logic.py).

Supports any game via ACTIVE_GAME config. All names are generic (no game prefix).
"""
import json
import os

from core.game_registry import registry
from core.move_names import canonical_moves_in
from core.species_names import canonical_species_in
from core.gen_mechanics import GEN as _GEN_SINGLETON
from core.pokemon_data import LEVEL_EVOLUTIONS

# Ensure the default game is loaded
if registry.game_id is None:
    from config import ACTIVE_GAME
    registry.load(ACTIVE_GAME)

# Initialize gen mechanics from loaded game
_GEN_SINGLETON.generation = registry.generation

# ─── Data variables ──────────────────────────────────────────────────────────

BOSSES = registry.bosses()

# Starter families: JSON stores lists, legacy code expects sets
_sf_raw = registry.starter_families()
STARTER_FAMILIES = {k: set(v) for k, v in _sf_raw.items()}

RIVAL_FIGHTS = registry.rival_fights()

# Learnsets: JSON stores [[level, move], ...], legacy code expects [(level, move), ...]
_ls_raw = registry.learnsets()
LEARNSETS = {sp: [(pair[0], pair[1]) for pair in moves]
             for sp, moves in _ls_raw.items()}

MET_LOCATIONS = registry.met_locations()
ENCOUNTER_MET_IDS = registry.encounter_met_ids()
ENCOUNTERS = registry.encounters()
GIFTS = registry.gifts()

# Route progression: JSON stores [[boss, [routes]], ...], legacy expects list of (boss, routes) tuples
_rp_raw = registry.route_progression()
ROUTE_PROGRESSION = [(pair[0], pair[1]) for pair in _rp_raw]

KEY_ITEM_PROGRESSION = registry.key_item_progression()
WATER_ENCOUNTERS = registry.water_encounters()
SURF_ONLY_ROUTES = registry.surf_only_routes()
ROUTE_ACCESS_REQUIREMENTS = registry.route_access_requirements()

TMS = registry.tms()
HM_MOVES = {v["move"] for k, v in TMS.items() if k.startswith("HM")}
HELD_ITEMS = registry.items()
EVOLUTION_STONES = registry.evolution_stones()
MOVE_TUTORS = registry.move_tutors()
TM_COMPAT = registry.tm_compat()
GYM_LEADERS = registry.gym_leaders()
SHOPS = registry.shops()
TRAINER_MAP = registry.trainer_map()
WATER_GATES = registry.water_gates()
BASE_EXP = registry.base_exp()
BERRY_LOCATIONS = registry.berry_locations()


# ─── Pre-computed boss matchup cache ─────────────────────────────────────────

def _load_boss_matchup_cache(game_id: str) -> dict:
    """Load the pre-computed boss matchup cache for *game_id*, or {}.

    Supports two layouts:
    1. Per-boss files in ``data/{game}/cache/`` (preferred).
    2. Monolithic ``data/{game}/boss_matchup_cache.json`` (legacy fallback).
    """
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    data_dir = os.path.join(project_root, "data", game_id)
    cache_dir = os.path.join(data_dir, "cache")

    # ── Try per-boss files first ──
    if os.path.isdir(cache_dir):
        result: dict = {"bosses": {}}
        meta_path = os.path.join(cache_dir, "_meta.json")
        if os.path.isfile(meta_path):
            with open(meta_path, "r", encoding="utf-8") as f:
                result["meta"] = json.load(f)
        for fname in os.listdir(cache_dir):
            if not fname.startswith("boss_") or not fname.endswith(".json"):
                continue
            fpath = os.path.join(cache_dir, fname)
            with open(fpath, "r", encoding="utf-8") as f:
                boss_data = canonical_species_in(canonical_moves_in(json.load(f)))
            boss_name = boss_data.get("boss_name", fname[5:-5].replace("_", " "))
            result["bosses"][boss_name] = boss_data
        if result["bosses"]:
            return result

    # ── Fallback: monolithic file ──
    mono_path = os.path.join(data_dir, "boss_matchup_cache.json")
    if os.path.isfile(mono_path):
        with open(mono_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

BOSS_MATCHUP_CACHE: dict = _load_boss_matchup_cache(
    registry.game_id or "frlg"
)


# ─── Game Switching ──────────────────────────────────────────────────────────

def reload_game(game_id):
    """Switch the active game, refreshing all module-level data in place.

    Mutates existing dicts/lists so that references held by other modules
    (via ``from core.game_logic import BOSSES``) stay valid.
    """
    import config
    registry.load(game_id)
    config.ACTIVE_GAME = game_id
    config.SAV_PATH = config.SAVE_PATHS.get(game_id, "")

    def _refresh_dict(target, source):
        copy = dict(source)  # Copy first — source may alias target
        target.clear()
        target.update(copy)

    def _refresh_list(target, source):
        copy = list(source)  # Copy first — source may alias target
        target.clear()
        target.extend(copy)

    _refresh_dict(BOSSES, registry.bosses())

    # Starter families: JSON lists → sets
    _sf = registry.starter_families()
    _refresh_dict(STARTER_FAMILIES, {k: set(v) for k, v in _sf.items()})

    _rf = registry.rival_fights()
    if isinstance(_rf, list):
        _refresh_list(RIVAL_FIGHTS, _rf)

    # Learnsets: JSON [[level, move], ...] → [(level, move), ...]
    _ls = registry.learnsets()
    _refresh_dict(LEARNSETS, {
        sp: [(pair[0], pair[1]) for pair in moves]
        for sp, moves in _ls.items()
    })

    _refresh_dict(MET_LOCATIONS, registry.met_locations())
    _refresh_dict(ENCOUNTER_MET_IDS, registry.encounter_met_ids())
    _refresh_dict(ENCOUNTERS, registry.encounters())
    _refresh_list(GIFTS, registry.gifts())

    # Route progression: JSON [[boss, [routes]], ...] → [(boss, routes), ...]
    _rp = registry.route_progression()
    ROUTE_PROGRESSION.clear()
    if isinstance(_rp, list):
        ROUTE_PROGRESSION.extend([(pair[0], pair[1]) for pair in _rp])

    _refresh_dict(KEY_ITEM_PROGRESSION, registry.key_item_progression())
    _refresh_dict(WATER_ENCOUNTERS, registry.water_encounters())

    SURF_ONLY_ROUTES.clear()
    SURF_ONLY_ROUTES.update(registry.surf_only_routes())

    _refresh_dict(ROUTE_ACCESS_REQUIREMENTS, registry.route_access_requirements())
    _refresh_dict(TMS, registry.tms())
    HM_MOVES.clear()
    HM_MOVES.update({v["move"] for k, v in TMS.items() if k.startswith("HM")})
    _refresh_dict(HELD_ITEMS, registry.items())
    _refresh_dict(EVOLUTION_STONES, registry.evolution_stones())
    _refresh_dict(BERRY_LOCATIONS, registry.berry_locations())

    _mt = registry.move_tutors()
    if isinstance(_mt, list):
        _refresh_list(MOVE_TUTORS, _mt)

    _refresh_dict(TM_COMPAT, registry.tm_compat())

    _gl = registry.gym_leaders()
    if isinstance(_gl, list):
        _refresh_list(GYM_LEADERS, _gl)

    _refresh_dict(SHOPS, registry.shops())
    _refresh_dict(TRAINER_MAP, registry.trainer_map())

    _refresh_dict(WATER_GATES, registry.water_gates())
    _refresh_dict(BASE_EXP, registry.base_exp())

    # Species, moves and trainer gauntlets live in sibling modules
    from core import pokemon_data, trainers
    pokemon_data.refresh()
    _refresh_dict(trainers.GAUNTLETS, registry.gauntlets())

    # Boss matchup cache
    _new_cache = _load_boss_matchup_cache(game_id)
    BOSS_MATCHUP_CACHE.clear()
    BOSS_MATCHUP_CACHE.update(_new_cache)

    # Update generation mechanics singleton
    _GEN_SINGLETON.generation = registry.generation

    # Clear Smogon bridge cache (generation/type chart may have changed)
    from bridge.smogon_bridge_client import clear_bridge_cache
    clear_bridge_cache()


# ─── Functions ───────────────────────────────────────────────────────────────


def detect_player_starter(state):
    """Detect which starter the player chose by scanning party and PC."""
    all_species = set()
    for mon in state.get("party", []):
        if not mon.get("is_egg"):
            all_species.add(mon["species"])
    for mon in state.get("pc", []):
        if not mon.get("is_egg"):
            all_species.add(mon["species"])
    for starter, family in STARTER_FAMILIES.items():
        if all_species & family:
            return starter
    return None


def get_rival_starter(player_starter):
    """Return the rival's starter (the one that beats the player's).
    Uses starter_families + species types for generic support across all games.
    """
    families = registry.starter_families() or {}
    if player_starter not in families:
        # Legacy FRLG fallback
        return {"Bulbasaur": "Charmander", "Charmander": "Squirtle",
                "Squirtle": "Bulbasaur"}.get(player_starter)
    starters = list(families.keys())
    if len(starters) != 3:
        return None
    species = registry.species()
    starter_types = {}
    for s in starters:
        sp = species.get(s)
        if sp:
            starter_types[s] = sp["types"][0]
    BEATS = {"Fire": "Grass", "Water": "Fire", "Grass": "Water"}
    player_type = starter_types.get(player_starter, "")
    for s, stype in starter_types.items():
        if s != player_starter and BEATS.get(stype) == player_type:
            return s
    return None


def set_player_gender(gender):
    """Give the rival the team they bring against a boy or a girl (Emerald: May or Brendan)."""
    for name, data in registry.bosses().items():
        if "if_girl" in data:
            BOSSES[name] = {**data, **data["if_girl"], "rival": "Brendan"} if gender == "Girl" else data


def get_next_rival_fight(party_max_level, rival_starter):
    """Get the next upcoming rival fight for the given rival starter.

    Returns (fight_name, boss_data_dict) or (None, None).
    """
    if not rival_starter:
        return None, None

    for fight in RIVAL_FIGHTS:
        team_data = fight["teams"].get(rival_starter)
        if not team_data:
            continue
        fight_cap = team_data["level_cap"]
        ace_level = max(m["level"] for m in team_data["pokemon"])
        if party_max_level <= fight_cap and party_max_level <= ace_level + 5:
            return fight["name"], team_data

    return None, None


def get_next_boss(party_max_level, badges=0, defeated=()):
    """Get the next boss the player still has to beat.

    Bosses up to the last gym leader implied by *badges* are behind the player,
    whatever their levels say. Bosses marked as defeated are skipped too.
    """
    order = list(BOSSES)
    start = 0
    if badges and GYM_LEADERS:
        leader = GYM_LEADERS[min(badges, len(GYM_LEADERS)) - 1]
        if leader in BOSSES:
            start = order.index(leader) + 1
    for boss_name in order[start:]:
        if boss_name not in defeated and party_max_level <= BOSSES[boss_name]["level_cap"]:
            return boss_name, BOSSES[boss_name]
    return None, None


def get_remaining_bosses(current_boss_name):
    """Return ordered list of boss names from *current_boss_name* onward (inclusive).

    Uses ROUTE_PROGRESSION ordering. Returns empty list if boss not found.
    """
    boss_order = [b for b, _ in ROUTE_PROGRESSION]
    try:
        idx = boss_order.index(current_boss_name)
    except ValueError:
        return []
    return boss_order[idx:]


def project_upcoming_moves(species, current_level, target_level):
    """Return list of (level, move_name) the species learns between current_level+1 and target_level."""
    learnset = LEARNSETS.get(species, [])
    return [(lvl, mv) for lvl, mv in learnset if current_level < lvl <= target_level]


def compute_learnset_projection(party, level_cap):
    """Compute upcoming moves for each party mon projected to the level cap."""
    if not party or not level_cap:
        return ""

    lines = []
    for mon in party:
        if mon.get("is_egg"):
            continue
        current_sp = mon["species"]
        current_lvl = mon["level"]
        if current_lvl >= level_cap:
            continue

        upcoming = []
        seen_moves = set()
        sp = current_sp
        scan_from = current_lvl
        while True:
            for lvl, mv in project_upcoming_moves(sp, scan_from, level_cap):
                if mv not in seen_moves:
                    upcoming.append((lvl, mv, sp))
                    seen_moves.add(mv)
            if sp in LEVEL_EVOLUTIONS:
                evo_name, evo_lvl = LEVEL_EVOLUTIONS[sp]
                if evo_lvl <= level_cap:
                    scan_from = evo_lvl
                    sp = evo_name
                    continue
            break

        if upcoming:
            label = current_sp
            items = [f"Lv.{lvl} {mv}" for lvl, mv, _ in upcoming]
            lines.append(f"  {label}: {', '.join(items)}")

    if not lines:
        return ""
    return "UPCOMING MOVES BY LEVEL CAP:\n" + "\n".join(lines)


def get_available_routes(boss_name):
    """Get routes unlocked by a boss stage (cumulative from all prior stages)."""
    routes = []
    for boss, route_list in ROUTE_PROGRESSION:
        routes.extend(route_list)
        if boss == boss_name:
            break
    return routes


def get_available_key_items(boss_name):
    """Get set of key items available after beating up to and including boss_name."""
    available = set()
    for boss, _ in ROUTE_PROGRESSION:
        for item, item_boss in KEY_ITEM_PROGRESSION.items():
            if item_boss == boss:
                available.add(item)
        if boss == boss_name:
            break
    return available


def within_reach(encounters, species, available_items):
    """Whether the maps of the location where *species* lives are open ("needs" of the data)."""
    needed = encounters.get("needs", {}).get(species)
    return needed is None or needed in available_items


# Methods of water_encounters.json and the key item each one takes
METHOD_ITEMS = {"surf": "surf", "old_rod": "old_rod", "good_rod": "good_rod", "super_rod": "super_rod",
                "dark_grass": None, "shaking": None, "rippling": "surf", "rippling_rod": "super_rod"}


def method_species(water, method, suffixes, available_items=None):
    """Species of *method*, with the exclusives of *suffixes*. With *available_items*,
    without those of the parts of the place that open later."""
    species = [sp for key in (method, *(f"{s}_{method}" for s in suffixes)) for sp in water.get(key, [])]
    needs = water.get(f"{method}_needs", {})
    return [sp for sp in species if available_items is None or needs.get(sp) is None
            or needs[sp] in available_items]


def version_gifts():
    """The gifts of the active version."""
    from config import get_game_version
    versions = registry.version_exclusive_config().get("versions", {})
    version = get_game_version()
    if version not in versions:
        return list(GIFTS)
    return [g for g in GIFTS if g.get("version") in (None, version)]


def get_accessible_encounters(route_name, available_items):
    """Get the full encounter pool for a route, filtered by available key items
    and the active game version (version exclusives are data-driven)."""
    from config import get_game_version
    version = get_game_version()
    include_suffixes = registry.get_version_include_suffixes(version)

    enc = ENCOUNTERS.get(route_name, {})
    water = WATER_ENCOUNTERS.get(route_name, {})

    requirements = ROUTE_ACCESS_REQUIREMENTS.get(route_name, [])
    for req in requirements:
        if req not in available_items:
            return [], [], set()

    grass = list(enc.get("pokemon", []))
    # Add version-exclusive pokemon matching the active version
    for suffix in include_suffixes:
        grass += enc.get(suffix, [])
    grass = [sp for sp in grass if within_reach(enc, sp, available_items)]
    grass += enc.get("static", [])

    if route_name in SURF_ONLY_ROUTES:
        if "surf" not in available_items:
            return [], [], set()

    water_pool = []
    methods = set()
    for method, item_needed in METHOD_ITEMS.items():
        if item_needed is None or item_needed in available_items:
            species = method_species(water, method, include_suffixes, available_items)
            if species:
                methods.add(method)
                water_pool += [(sp, method) for sp in species]

    return grass, water_pool, methods


def get_all_routes_up_to(boss_name):
    """Get all routes available up to and including the current boss stage."""
    routes = []
    for boss, route_list in ROUTE_PROGRESSION:
        routes.extend(route_list)
        if boss == boss_name:
            break
    return routes


def _gift_pokemon_name(gift, version):
    """Return the correct pokemon name for a gift/trade given the active version."""
    if version == "leafgreen" and gift.get("pokemon_lg"):
        return gift["pokemon_lg"]
    return gift["pokemon"]


def format_encounter_context(boss_name):
    """Format current-stage encounter routes for AI context. Compact."""
    from config import get_game_version
    version = get_game_version()
    routes = get_available_routes(boss_name)
    if not routes:
        return ""

    lines = [f"AVAILABLE ENCOUNTERS (before {boss_name}):"]
    exclusive_labels = registry.get_exclusive_labels()
    for route in routes:
        enc = ENCOUNTERS.get(route)
        if not enc:
            continue
        mons = list(enc["pokemon"])
        for suffix, label in exclusive_labels.items():
            if enc.get(suffix):
                mons += [f"{m} [{label}]" for m in enc[suffix]]
        if enc.get("static"):
            mons += [f"{m} (static)" for m in enc["static"]]
        route_line = f"  {route}: {', '.join(mons)}"
        if enc.get("notes"):
            route_line += f" — {enc['notes']}"
        lines.append(route_line)

    boss_order = [b for b, _ in ROUTE_PROGRESSION]
    boss_idx = boss_order.index(boss_name) if boss_name in boss_order else -1
    gifts = [g for g in version_gifts()
             if g["when"] in boss_order and boss_order.index(g["when"]) <= boss_idx]
    if gifts:
        true_gifts = [g for g in gifts if g.get("type") != "trade"]
        trades = [g for g in gifts if g.get("type") == "trade"]
        if true_gifts:
            lines.append("  GIFT POKEMON (each CONSUMES the area encounter):")
            for g in true_gifts:
                pkmn = _gift_pokemon_name(g, version)
                lines.append(f"    {pkmn} — {g['location']} — {g['notes']}")
        if trades:
            lines.append("  NPC TRADES (do NOT consume any encounter):")
            for g in trades:
                pkmn = _gift_pokemon_name(g, version)
                lines.append(f"    {pkmn} — {g['location']} — {g['notes']}")

    return "\n".join(lines)
