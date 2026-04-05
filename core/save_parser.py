"""Save parsing helpers — routes to PKHeX bridge or Python parser.

Prefers PKHeX.Bridge (published .exe on Windows, .dll via dotnet on Linux)
for accuracy (correct item names, met locations, badge names per game).
Supports Gen 2 (Crystal) and Gen 3 (FRLG/RSE).
Falls back to the Python parser (Gen 2 or Gen 3) if PKHeX bridge unavailable.
"""
import logging

from core.save.gen3 import Gen3SaveParser

log = logging.getLogger(__name__)

_gen3_parser = Gen3SaveParser()


def read_save(sav_path, game_id=None):
    """Read and parse the save file, returning structured game state.

    game_id: optional game identifier (e.g. 'crystal', 'frlg') to help
             route to the correct parser when PKHeX bridge is unavailable.
    """
    # Try PKHeX bridge first (handles Gen 2 + Gen 3 with proper string tables)
    try:
        from bridge.pkhex_bridge import read_save_pkhex
        return read_save_pkhex(sav_path)
    except FileNotFoundError:
        log.info("PKHeX Bridge not built; falling back to Python parser")
    except Exception as e:
        log.warning("PKHeX Bridge failed (%s); falling back to Python parser", e)

    # Route to correct Python parser based on game
    if game_id in ("crystal", "gold", "silver", "gs"):
        from core.save.gen2 import Gen2SaveParser
        gen2_parser = Gen2SaveParser()
        return gen2_parser.read_save(sav_path)

    # Fallback: Python Gen3 binary parser
    return _gen3_parser.read_save(sav_path)
