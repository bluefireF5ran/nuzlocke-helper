"""Full battle state for the simulation of fights.

Generation-specific constants are read from the GEN singleton.
"""

from analysis.battle.battle_state.types import FieldSide, FighterState, Status, Weather
from analysis.battle.battle_state.state import BattleState

__all__ = ["BattleState", "FieldSide", "FighterState", "Status", "Weather"]
