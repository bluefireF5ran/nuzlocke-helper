"""Regression tests for core bugs fixed on 2026-12-24."""
import subprocess

import pytest


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_boss_cache_is_loaded(load_game, game):
    load_game(game)
    from core.game_logic import BOSS_MATCHUP_CACHE
    assert BOSS_MATCHUP_CACHE.get("bosses")


@pytest.mark.parametrize("level,exp", [(10, 540), (20, 5440), (50, 142500), (100, 1640000)])
def test_fluctuating_growth(level, exp):
    from core.mechanics import _exp_fluctuating
    assert _exp_fluctuating(level) == exp


def _matchup(move="Tackle"):
    return {
        "best_outgoing": {"move": move, "damage_range": [10, 12]},
        "worst_incoming": {"move": "Icy Wind", "damage_range": [5, 8]},
        "incoming": [{"move": "Icy Wind", "damage_range": [5, 8]}],
        "outgoing": [], "boss_hp": 50, "player_faster": True,
        "turns_to_ko_boss": [5, 5], "boss_types": ["Ice"],
    }


def test_speed_drop_move_does_not_crash():
    from analysis.battle.matchup import can_handle
    assert can_handle(_matchup(), 100) in (True, False)


def test_accuracy_is_read_from_move_tuple():
    from analysis.battle.matchup._core import _move_accuracy, combat_damage
    assert _move_accuracy("Thunder") == pytest.approx(0.7)
    assert _move_accuracy("Swift") == 1.0
    assert combat_damage(_matchup()) > 0  # path without combat_hp


@pytest.mark.parametrize("encoding", ["utf-8", "cp850"])
def test_bridge_output_decoding(monkeypatch, encoding):
    import platform
    from bridge import pkhex_bridge
    if encoding == "cp850" and platform.system() != "Windows":
        pytest.skip("OEM code page is Windows-only")
    out = "Poké Ball".encode(encoding)
    monkeypatch.setattr(pkhex_bridge, "_ensure_bridge", lambda: ["x"])
    monkeypatch.setattr(pkhex_bridge.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, out, b""))
    assert pkhex_bridge._run_bridge([]) == "Poké Ball"


def test_underleveled_severity_is_the_worst(make_mon):
    from analysis.readiness import compute_readiness
    from core.game_logic import BOSSES
    boss = BOSSES["Brock"]
    cap = boss["level_cap"]
    party = [make_mon("Pidgey", cap - 3), make_mon("Rattata", cap - 8)]
    levels = [c for c in compute_readiness(party, "Brock", boss)
              if c["category"] == "levels"]
    assert [c["status"] for c in levels] == ["crit"]
