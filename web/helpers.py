"""Shared helpers and constants for web route blueprints."""

import os
from flask import jsonify
from core.save_parser import read_save
from core.game_data import SPECIES_DATA, detect_player_starter, get_next_boss
from core.game_logic import set_player_gender
from core.game_registry import registry
from core.run_state import load_state

import config

_HERE = os.path.dirname(os.path.abspath(__file__))


# ── Standardized API error response ──────────────────────────────────────────

def api_error(message: str, status: int = 400, **extra):
    """Return a consistent JSON error response with HTTP status code.

    Usage::
        return api_error("No party", 404)
        return api_error("Missing species", 400, field="species")
    """
    body = {"error": message, "status": "error"}
    body.update(extra)
    return jsonify(body), status


# ── Sprite / region mappings ─────────────────────────────────────────────────

REGION_SPRITE_DIRS = {
    "Kanto": "firered-leafgreen",
    "Hoenn": "emerald",
    "Sinnoh": "diamond-pearl",
    "Johto": "heartgold-soulsilver",
    "Unova": "black-white",
}

REGION_BADGE_DIRS = {
    "Kanto": "kanto",
    "Hoenn": "hoenn",
    "Sinnoh": "sinnoh",
    "Johto": "jhoto",
    "Unova": "unova",
}

REGION_BADGES = {
    "Kanto":  ["boulder", "cascade", "thunder", "rainbow",
               "marsh", "soul", "volcano", "earth"],
    "Hoenn":  ["stone", "knuckle", "dynamo", "heat",
               "balance", "feather", "mind", "rain"],
    "Sinnoh": ["coal", "forest", "cobble", "fen",
               "relic", "mine", "icicle", "beacon"],
    "Johto":  ["zephyr", "hive", "plain", "fog",
               "storm", "mineral", "glacier", "rising"],
    "Unova":  ["trio", "basic", "insect", "bolt",
               "quake", "jet", "freeze", "legend"],
}

# Games that are fully set up with complete data
ENABLED_GAMES = {"frlg", "emerald", "crystal", "dp", "platinum", "hgss", "bw"}


def has_save(game_id):
    """Whether the game's save file is there to read."""
    return os.path.exists(config.SAVE_PATHS.get(game_id) or "")


def get_sav_path():
    """Get the active save file path from config."""
    return config.SAVE_PATHS.get(config.ACTIVE_GAME, "")


VERSION_LOOKS = {  # version → (title, logo)
    "firered": ("Pokemon Fire Red", "charizard"),
    "leafgreen": ("Pokemon Leaf Green", "venusaur"),
    "diamond": ("Pokemon Diamond", "dialga"),
    "pearl": ("Pokemon Pearl", "palkia"),
    "heartgold": ("Pokemon HeartGold", "Ho-Oh"),
    "soulsilver": ("Pokemon SoulSilver", "Lugia"),
    "black": ("Pokemon Black", "Reshiram"),
    "white": ("Pokemon White", "Zekrom"),
}
GAME_LOGOS = {"emerald": "rayquaza", "crystal": "suicune", "dp": "dialga", "platinum": "giratina", "hgss": "Ho-Oh", "bw": "Reshiram"}


def game_look():
    """(title, logo sprite) of the active game or version."""
    title, logo = VERSION_LOOKS.get(
        config.get_game_version(), (registry.game_name, GAME_LOGOS.get(registry.game_id, "charizard")))
    return title, species_to_sprite(logo)


def sprite_dir():
    """Return the sprite sub-directory for the active game's region."""
    return REGION_SPRITE_DIRS.get(registry.region, "firered-leafgreen")


def badge_dir():
    """Return the badge sub-directory for the active game's region."""
    return REGION_BADGE_DIRS.get(registry.region, "kanto")


def badge_list():
    """Return the ordered badge names of the active game (Johto's games go on to Kanto)."""
    badges = REGION_BADGES.get(registry.region, REGION_BADGES["Kanto"])
    return badges + REGION_BADGES["Kanto"] if registry.region == "Johto" else badges


def species_to_sprite(species):
    """Convert code species name to sprite filename."""
    mapping = {"mr-mime": "mrmime", "mime-jr": "mimejr", "ho-oh": "hooh", "porygon-z": "porygonz",
               "nidoran-m": "nidoran"}
    species = species.split(" → ")[-1]  # "Magikarp → Gyarados" shows the evolution
    name = species.lower().replace("♀", "-f").replace("♂", "-m").replace(" ", "-")
    name = name.replace(".", "").replace("'", "").replace("’", "")
    return mapping.get(name, name)


def badge_to_sprite(badge_name):
    """Convert badge name to sprite path."""
    return badge_name.lower() + ".png"


def load_state_full():
    """Reload save + run state from disk.

    Returns (state, run_state, max_level, boss_name, boss_data, player_starter).
    """
    sav_path = get_sav_path()
    if not sav_path or not os.path.exists(sav_path):
        empty = {
            "party": [], "pc": [], "trainer": "?", "playtime": "?",
            "badges": 0, "badge_list": [], "money": 0, "gender": "?",
            "bag": {},
        }
        return empty, {}, 0, None, None, None
    state = read_save(sav_path, game_id=config.ACTIVE_GAME)
    run_state = load_state(sav_path)
    set_player_gender(state.get("gender"))
    max_level = max(
        (m["level"] for m in state["party"] if not m.get("is_egg")), default=0
    )
    boss_name, boss_data = get_next_boss(
        max_level, state.get("badges", 0), run_state.get("defeated_trainers", ()))
    player_starter = detect_player_starter(state)
    return state, run_state, max_level, boss_name, boss_data, player_starter


def load_living_state():
    """load_state_full() without the mons recorded as dead, for anything that picks a team."""
    from analysis.death_recovery import living_state
    state, run_state, *rest = load_state_full()
    return (living_state(state, run_state), run_state, *rest)


def enrich_mon(mon, is_pc=False):
    """Add sprite path and extra display info to a mon dict."""
    sp = mon["species"]
    sp_data = SPECIES_DATA.get(sp)
    types = sp_data[0] if sp_data else []
    bst = sum(sp_data[1]) if sp_data else 0
    return {
        "species": sp,
        "level": mon.get("level", 0),
        "pid": mon.get("pid"),
        "nature": mon.get("nature", ""),
        "ability": mon.get("ability", ""),
        "moves": mon.get("moves", []),
        "stats": mon.get("stats", {}),
        "ivs": mon.get("ivs", {}),
        "types": types,
        "bst": bst,
        "held_item": mon.get("held_item") or mon.get("item") or "",
        "sprite": species_to_sprite(sp) + ".png",
        "is_pc": is_pc,
    }


def filter_boss_team(pokemon_list: list, player_starter: str) -> list:
    """Filter conditional rival mons from a boss team based on player starter."""
    if not player_starter:
        return pokemon_list
    from core.boss_team import applies
    from core.game_logic import get_rival_starter
    rival = get_rival_starter(player_starter)
    return [p for p in pokemon_list if applies(p, player_starter, rival)]
