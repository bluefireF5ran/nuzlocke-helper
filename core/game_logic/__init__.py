"""Game data facade — loads all data from JSON via the game registry."""

from core.game_logic._core import BASE_EXP
from core.game_logic._core import BERRY_LOCATIONS
from core.game_logic._core import BOSSES
from core.game_logic._core import BOSS_MATCHUP_CACHE
from core.game_logic._core import ENCOUNTERS
from core.game_logic._core import ENCOUNTER_MET_IDS
from core.game_logic._core import EVOLUTION_STONES
from core.game_logic._core import GIFTS
from core.game_logic._core import GYM_LEADERS
from core.game_logic._core import HELD_ITEMS
from core.game_logic._core import HM_MOVES
from core.game_logic._core import KEY_ITEM_PROGRESSION
from core.game_logic._core import LEARNSETS
from core.game_logic._core import MET_LOCATIONS
from core.game_logic._core import MOVE_TUTORS
from core.game_logic._core import RIVAL_FIGHTS
from core.game_logic._core import ROUTE_ACCESS_REQUIREMENTS
from core.game_logic._core import ROUTE_PROGRESSION
from core.game_logic._core import SHOPS
from core.game_logic._core import STARTER_FAMILIES
from core.game_logic._core import SURF_ONLY_ROUTES
from core.game_logic._core import TMS
from core.game_logic._core import TM_COMPAT
from core.game_logic._core import TRAINER_MAP
from core.game_logic._core import WATER_ENCOUNTERS
from core.game_logic._core import WATER_GATES
from core.game_logic._core import compute_learnset_projection
from core.game_logic._core import detect_player_starter
from core.game_logic._core import format_encounter_context
from core.game_logic._core import METHOD_ITEMS
from core.game_logic._core import get_accessible_encounters
from core.game_logic._core import method_species
from core.game_logic._core import version_gifts
from core.game_logic._core import within_reach
from core.game_logic._core import get_all_routes_up_to
from core.game_logic._core import get_available_key_items
from core.game_logic._core import get_available_routes
from core.game_logic._core import get_next_boss
from core.game_logic._core import get_next_rival_fight
from core.game_logic._core import set_player_gender
from core.game_logic._core import get_remaining_bosses
from core.game_logic._core import get_rival_starter
from core.game_logic._core import project_upcoming_moves
from core.game_logic._core import reload_game


__all__ = [
    "BASE_EXP",
    "BERRY_LOCATIONS",
    "BOSSES",
    "BOSS_MATCHUP_CACHE",
    "ENCOUNTERS",
    "ENCOUNTER_MET_IDS",
    "EVOLUTION_STONES",
    "GIFTS",
    "GYM_LEADERS",
    "HELD_ITEMS",
    "HM_MOVES",
    "KEY_ITEM_PROGRESSION",
    "LEARNSETS",
    "MET_LOCATIONS",
    "MOVE_TUTORS",
    "RIVAL_FIGHTS",
    "ROUTE_ACCESS_REQUIREMENTS",
    "ROUTE_PROGRESSION",
    "SHOPS",
    "STARTER_FAMILIES",
    "SURF_ONLY_ROUTES",
    "TMS",
    "TM_COMPAT",
    "TRAINER_MAP",
    "WATER_ENCOUNTERS",
    "WATER_GATES",
    "compute_learnset_projection",
    "detect_player_starter",
    "format_encounter_context",
    "METHOD_ITEMS",
    "get_accessible_encounters",
    "method_species",
    "version_gifts",
    "within_reach",
    "get_all_routes_up_to",
    "get_available_key_items",
    "get_available_routes",
    "get_next_boss",
    "get_next_rival_fight",
    "set_player_gender",
    "get_remaining_bosses",
    "get_rival_starter",
    "project_upcoming_moves",
    "reload_game",
]
