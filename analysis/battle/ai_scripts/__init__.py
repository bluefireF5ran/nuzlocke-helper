"""Battle AI script translation — score-based move selection."""

from analysis.battle.ai_scripts._core import AI_FLAG_CHECK_BAD_MOVE
from analysis.battle.ai_scripts._core import AI_FLAG_CHECK_VIABILITY
from analysis.battle.ai_scripts._core import AI_FLAG_DOUBLE_BATTLE
from analysis.battle.ai_scripts._core import AI_FLAG_HP_AWARE
from analysis.battle.ai_scripts._core import AI_FLAG_PREFER_BATON_PASS
from analysis.battle.ai_scripts._core import AI_FLAG_PREFER_STRONGEST
from analysis.battle.ai_scripts._core import AI_FLAG_RISKY
from analysis.battle.ai_scripts._core import AI_FLAG_SETUP_FIRST_TURN
from analysis.battle.ai_scripts._core import AI_FLAG_TRY_TO_FAINT
from analysis.battle.ai_scripts._core import AI_SCRIPTS
from analysis.battle.ai_scripts._core import DISCOURAGED_EFFECTS
from analysis.battle.ai_scripts._core import PHYSICAL_TYPES
from analysis.battle.ai_scripts._core import RISKY_EFFECTS
from analysis.battle.ai_scripts._core import SETUP_EFFECTS
from analysis.battle.ai_scripts._core import SOUND_MOVES
from analysis.battle.ai_scripts._core import SPECIAL_TYPES
from analysis.battle.ai_scripts._core import ai_check_bad_move
from analysis.battle.ai_scripts._core import ai_check_viability
from analysis.battle.ai_scripts._core import ai_hp_aware
from analysis.battle.ai_scripts._core import ai_prefer_baton_pass
from analysis.battle.ai_scripts._core import ai_prefer_strongest
from analysis.battle.ai_scripts._core import ai_risky
from analysis.battle.ai_scripts._core import ai_setup_first_turn
from analysis.battle.ai_scripts._core import ai_try_to_faint
from analysis.battle.ai_scripts._core import move_category
from analysis.battle.ai_scripts._core import predict_move
from analysis.battle.ai_scripts._core import type_effectiveness


__all__ = [
    "AI_FLAG_CHECK_BAD_MOVE",
    "AI_FLAG_CHECK_VIABILITY",
    "AI_FLAG_DOUBLE_BATTLE",
    "AI_FLAG_HP_AWARE",
    "AI_FLAG_PREFER_BATON_PASS",
    "AI_FLAG_PREFER_STRONGEST",
    "AI_FLAG_RISKY",
    "AI_FLAG_SETUP_FIRST_TURN",
    "AI_FLAG_TRY_TO_FAINT",
    "AI_SCRIPTS",
    "DISCOURAGED_EFFECTS",
    "PHYSICAL_TYPES",
    "RISKY_EFFECTS",
    "SETUP_EFFECTS",
    "SOUND_MOVES",
    "SPECIAL_TYPES",
    "ai_check_bad_move",
    "ai_check_viability",
    "ai_hp_aware",
    "ai_prefer_baton_pass",
    "ai_prefer_strongest",
    "ai_risky",
    "ai_setup_first_turn",
    "ai_try_to_faint",
    "move_category",
    "predict_move",
    "type_effectiveness",
]
