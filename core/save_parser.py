"""Save parsing helpers — routes to PKHeX bridge or Python parser.

Prefers PKHeX.Bridge (published .exe on Windows, .dll via dotnet on Linux)
for accuracy (correct item names, met locations, badge names per game).
Supports Gen 2-5 (Crystal, FRLG/RSE, DP/Pt/HGSS, BW/B2W2).
Falls back to the Python parser (Gen 2 or Gen 3) if PKHeX bridge unavailable.
"""
import logging
import os

from core.move_names import canonical_move
from core.species_names import canonical_species
from core.save.gen3 import Gen3SaveParser

log = logging.getLogger(__name__)

_gen3_parser = Gen3SaveParser()

_GEN4_GAMES = ("dp", "platinum", "hgss")
_GEN5_GAMES = ("bw", "b2w2")


class SaveReadError(RuntimeError):
    """The save exists but no parser could read it; the message is for the player."""


def read_save(sav_path, game_id=None):
    """Read a save and give its names the spelling used by the game data."""
    try:
        state = _read_raw_save(sav_path, game_id)
    except Exception as exc:
        raise SaveReadError(f"The save {os.path.basename(sav_path)} could not be read: {exc}") from exc
    for mon in state.get("party", []) + state.get("pc", []):
        if mon.get("pv") and not mon.get("pid"):
            mon["pid"] = mon["pv"]  # the Python Gen 3 parser uses another name
        mon["species"] = canonical_species(mon.get("species"))
        if mon.get("moves"):
            mon["moves"] = [canonical_move(m) for m in mon["moves"]]
    return state


def _read_raw_save(sav_path, game_id=None):
    """Read and parse the save file, returning structured game state.

    game_id: optional game identifier (e.g. 'crystal', 'frlg') to help
             route to the correct parser when PKHeX bridge is unavailable.
    """
    # Try PKHeX bridge first (handles Gen 2-5 with proper string tables)
    failure = None
    try:
        from bridge.pkhex_bridge import read_save_pkhex
        return read_save_pkhex(sav_path)
    except FileNotFoundError:
        log.info("PKHeX Bridge not built; falling back to Python parser")
    except Exception as e:
        log.warning("PKHeX Bridge failed (%s); falling back to Python parser", e)
        failure = e

    # Route to correct Python parser based on game
    if game_id in ("crystal", "gold", "silver", "gs"):
        from core.save.gen2 import Gen2SaveParser
        gen2_parser = Gen2SaveParser()
        return gen2_parser.read_save(sav_path)

    # Gen 4/5 require PKHeX bridge (no Python parser available)
    if game_id and (game_id in _GEN4_GAMES or game_id in _GEN5_GAMES):
        if failure:
            raise failure
        raise RuntimeError(
            f"Gen {'4' if game_id in _GEN4_GAMES else '5'} save parsing requires "
            f"PKHeX Bridge. Build it: cd repos/PKHeX-source/PKHeX.Bridge && "
            f"dotnet publish -c Release"
        )

    # Fallback: Python Gen3 binary parser
    return _gen3_parser.read_save(sav_path)
