"""Analysis routes — coverage, E4 prep, EXP, future value, gauntlets."""

from web.api.analysis._core import api_boss_list
from web.api.analysis._core import api_boss_prep
from web.api.analysis._core import api_boss_prep_stream
from web.api.analysis._core import api_coverage
from web.api.analysis._core import api_e4_prep
from web.api.analysis._core import api_exp
from web.api.analysis._core import api_gauntlet
from web.api.analysis._core import api_gauntlets
from web.api.analysis._core import api_learnable_moves
from web.api.analysis._core import api_value
from web.api.analysis._core import api_what_if_move
from web.api.analysis._core import bp


__all__ = [
    "api_boss_list",
    "api_boss_prep",
    "api_boss_prep_stream",
    "api_coverage",
    "api_e4_prep",
    "api_exp",
    "api_gauntlet",
    "api_gauntlets",
    "api_learnable_moves",
    "api_value",
    "api_what_if_move",
    "bp",
]
