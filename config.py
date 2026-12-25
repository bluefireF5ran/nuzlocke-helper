"""
Nuzlocke Helper configuration.
Paths, active game, save file location.

All paths are resolved dynamically using os.path.join / pathlib so the app
works on both Windows and Linux without manual changes.
"""
import os
import sys

# ── Platform detection ────────────────────────────────────────────────────────
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"

# Project root
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Data directory
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

# ROMs directory (cross-platform: relative to project root)
_ROMS_DIR = os.path.normpath(os.path.join(PROJECT_ROOT, "..", "Emulator", "ROMs"))

# Active game (change this to switch games)
# Available: frlg, rs, emerald, dp, platinum, hgss, bw, b2w2
ACTIVE_GAME = "frlg"

def _ds_save(*rom_names):
    """The first DS save that exists (melonDS writes .sav, DeSmuME .dsv), or the first expected path."""
    paths = [os.path.join(_ROMS_DIR, "DS", name + ext) for name in rom_names for ext in (".sav", ".dsv")]
    return next((p for p in paths if os.path.exists(p)), paths[0])


# Save file paths per game — dynamically resolved for both Linux and Windows.
# Override individual entries with absolute paths if your layout differs.
SAVE_PATHS = {
    "frlg":    os.path.join(_ROMS_DIR, "Pokemon - FireRed Version (USA).sav"),
    "emerald": os.path.join(_ROMS_DIR, "Pokemon - Emerald Version (USA, Europe).sav"),
    "crystal": os.path.join(_ROMS_DIR, "Pokemon - Crystal Version (USA, Europe) (Rev A).sav"),
    "dp":      _ds_save("1284 - Pokemon Diamond Version (v1.13) (E)(Independent)",
                        "1016 - Pokemon - Pearl Version (USA) (Rev 5)"),
    "platinum": _ds_save("3787 - Pokemon - Edicion Platino (Spain)"),
    "hgss":    _ds_save("4832 - Pokemon - Edicion Oro HeartGold (S)",
                        "4833 - Pokemon - Edicion Plata SoulSilver (Spain)"),
    "bw":      _ds_save("5585 - Pokemon - Black Version (DSi Enhanced)(USA) (E)(SweeTnDs)",
                        "5586 - Pokemon - White Version (DSi Enhanced)(USA) (E)(SweeTnDs)"),
}

# Legacy alias — uses ACTIVE_GAME's path or first available
SAV_PATH = SAVE_PATHS.get(ACTIVE_GAME, next(iter(SAVE_PATHS.values()), ""))

# Game version for paired games (e.g. "firered" or "leafgreen" for frlg).
# Auto-detected from save filename if not set.
# Set to None to show all version exclusives.
GAME_VERSION = None  # auto-detect

def detect_game_version():
    """Detect specific version from save file path."""
    path = SAV_PATH.lower()
    if "firered" in path or "fire red" in path:
        return "firered"
    if "leafgreen" in path or "leaf green" in path:
        return "leafgreen"
    if "diamond" in path:
        return "diamond"
    if "pearl" in path:
        return "pearl"
    if "heartgold" in path or "heart gold" in path:
        return "heartgold"
    if "soulsilver" in path or "soul silver" in path:
        return "soulsilver"
    if "black version" in path or "pokemon black" in path:
        return "black"
    if "white version" in path or "pokemon white" in path:
        return "white"
    if "ruby" in path:
        return "ruby"
    if "sapphire" in path:
        return "sapphire"
    return None

def get_game_version():
    """Return the active game version (auto-detects if not explicitly set)."""
    return GAME_VERSION or detect_game_version()

def set_game_version(version):
    """Explicitly set the game version (e.g. 'firered', 'leafgreen', or None for auto)."""
    global GAME_VERSION
    GAME_VERSION = version

# Processes that play the battle simulations at the same time (1: none besides the app)
SIMULATION_WORKERS = min(4, max(1, (os.cpu_count() or 1) // 2))

# Smogon bridge
SMOGON_CALC_DIR = os.path.join(os.path.dirname(PROJECT_ROOT), "repos", "damage-calc", "calc", "dist")
