"""The simulations give the same result however many processes play them."""
import random

import pytest

import config
from analysis.battle.monte_carlo import pool, simulate_battles
from bridge.smogon_bridge_client import build_smogon_boss_team, call_smogon_bridge
from core.boss_team import mon_key
from core.game_registry import registry


def _fight(boss, doubles=False):
    """The boss against its own team."""
    team = build_smogon_boss_team(registry.bosses()[boss], "")
    party = [{**m, "species": s} for s, m in {m["species"]: m for m in team}.items()]
    for mon in party:
        mon.pop("key", None)  # it tells apart the repeated species of a boss
    matchups = call_smogon_bridge({"mode": "batch", "party": party, "boss_team": team})["matchups"]
    hp = {mon_key(m): next(iter(matchups.values()))[mon_key(m)]["boss_hp"] for m in team}
    boss_mons = [{**m, "hp": hp[mon_key(m)]} for m in team]
    player = [{**m, "hp": next(iter(matchups[m["species"]].values()))["player_hp"]} for m in party]
    return dict(player_mons=player, boss_mons=boss_mons, matchups=matchups, n_trials=50, doubles=doubles)


@pytest.fixture(autouse=True)
def small_chunks(monkeypatch):
    monkeypatch.setattr(pool, "CHUNK", 20)
    monkeypatch.setattr(pool, "WORTH_IT", 1)
    yield
    pool._pool.close()


@pytest.mark.parametrize("game,boss,doubles", [
    ("emerald", "Juan", False), ("emerald", "Tate & Liza", True), ("crystal", "Clair", False),
    ("platinum", "Volkner", True)])
def test_same_result_with_and_without_helpers(load_game, monkeypatch, game, boss, doubles):
    load_game(game)
    fights = [_fight(boss, doubles)] * 2
    results = []
    for workers in (1, 2):
        monkeypatch.setattr(config, "SIMULATION_WORKERS", workers)
        random.seed(5)
        results.append([r.to_dict() for r in simulate_battles(fights)])
    assert results[0] == results[1]
    assert results[0][0] != results[0][1]  # each fight has its own luck
    assert results[0][0]["n_trials"] == 50
    assert pool._pool.idle  # the helpers did work


def test_a_broken_helper_is_replaced(load_game, monkeypatch):
    load_game("emerald")
    monkeypatch.setattr(config, "SIMULATION_WORKERS", 2)
    fights = [{**_fight("Roxanne"), "n_trials": 50}]
    random.seed(5)
    first = simulate_battles(fights)[0].to_dict()
    for helper in pool._pool.idle:
        helper.proc.kill()
        helper.proc.wait()
    random.seed(5)
    assert simulate_battles(fights)[0].to_dict() == first


def test_helpers_follow_a_game_switch(load_game, monkeypatch):
    monkeypatch.setattr(config, "SIMULATION_WORKERS", 2)
    for game, boss in (("frlg", "Misty"), ("crystal", "Morty")):
        load_game(game)
        result = simulate_battles([{**_fight(boss), "n_trials": 50}])[0]
        assert result.n_trials == 50 and all(h.proc.poll() is None for h in pool._pool.idle)
