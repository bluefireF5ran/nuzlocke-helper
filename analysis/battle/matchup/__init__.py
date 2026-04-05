"""Matchup evaluation, damage calculation, and capability assessment."""

from analysis.battle.matchup._core import adjusted_boss_dmg
from analysis.battle.matchup._core import adjusted_player_dmg
from analysis.battle.matchup._core import ai_simulate
from analysis.battle.matchup._core import can_handle
from analysis.battle.matchup._core import can_handle_risky
from analysis.battle.matchup._core import chip_info
from analysis.battle.matchup._core import combat_damage
from analysis.battle.matchup._core import get_hp
from analysis.battle.matchup._core import get_matchup
from analysis.battle.matchup._core import has_leech_seed
from analysis.battle.matchup._core import hp_after_fight
from analysis.battle.matchup._core import is_immune_to_boss
from analysis.battle.matchup._core import voluntary_switch_dmg


__all__ = [
    "adjusted_boss_dmg",
    "adjusted_player_dmg",
    "ai_simulate",
    "can_handle",
    "can_handle_risky",
    "chip_info",
    "combat_damage",
    "get_hp",
    "get_matchup",
    "has_leech_seed",
    "hp_after_fight",
    "is_immune_to_boss",
    "voluntary_switch_dmg",
]
