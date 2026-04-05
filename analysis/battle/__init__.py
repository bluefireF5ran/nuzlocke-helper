"""Battle analysis package — boss fight planning and matchup evaluation.

Public API re-exported for backward compatibility:
  analyze_boss_fight, recommend_roster, find_best_plan, find_status_threats,
  BattleSimulator, BattleResults
"""
from analysis.battle.roster import (  # noqa: F401
    analyze_boss_fight,
    recommend_roster,
    find_status_threats,
    get_dangerous_status,
)
from analysis.battle.planner import find_best_plan  # noqa: F401
from analysis.battle.simulator import BattleSimulator, BattleResults  # noqa: F401
from analysis.battle.matchup import (  # noqa: F401
    get_matchup,
    combat_damage,
    can_handle,
    can_handle_risky,
    has_leech_seed,
    get_hp,
)
