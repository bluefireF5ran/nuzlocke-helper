"""
Trainer gauntlet data — mandatory trainer battles by route section.
Loads from JSON via the game registry.
"""
from collections import OrderedDict
from core.game_registry import registry

# Ensure the default game is loaded
if registry.game_id is None:
    from config import ACTIVE_GAME
    registry.load(ACTIVE_GAME)

_raw = registry.gauntlets()
GAUNTLETS = OrderedDict(_raw) if not isinstance(_raw, OrderedDict) else _raw
