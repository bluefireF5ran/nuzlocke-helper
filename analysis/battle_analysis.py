"""Backward-compatibility facade -- delegates to analysis.battle package.

Original file backed up to analysis/_old_battle_analysis.py.
"""
from analysis.battle.roster import (  # noqa: F401
    analyze_boss_fight,
    recommend_roster,
    find_status_threats,
    get_dangerous_status,
)
from analysis.battle.planner import (  # noqa: F401
    find_best_plan,
    try_safe_tag_team as _try_safe_tag_team,
    try_tag_team as _try_tag_team,
    find_pivot as _find_pivot,
)
from analysis.battle.matchup import (  # noqa: F401
    get_matchup as _get_matchup,
    is_immune_to_boss as _is_immune_to_boss,
    has_leech_seed as _has_leech_seed,
    combat_damage as _combat_damage,
    can_handle as _can_handle,
    can_handle_risky as _can_handle_risky,
    hp_after_fight as _hp_after_fight,
    voluntary_switch_dmg as _voluntary_switch_dmg,
    get_hp as _get_hp,
    chip_info as _chip_info,
)


