"""Grinding optimizer: EXP formula, spots, candies, cap limits and missing data."""
import pytest
from flask import Flask

import analysis.grinding as gr
import web.api.training as training
from core.pokemon_data import exp_for_level


@pytest.mark.parametrize("game", ["frlg", "crystal"])
def test_exp_formula(load_game, game):
    load_game(game)
    assert gr.exp_gain(64, 20) == 182                       # 64*20/7
    assert gr.exp_gain(64, 20, trainer=True) == 273
    assert gr.exp_gain(64, 20, trainer=True, traded=True, lucky_egg=True) == 613
    assert gr.exp_gain(0, 20) is None


def test_split_rounds_differently_in_gen_2(load_game):
    load_game("frlg")
    assert gr.exp_gain(65, 20, split=2) == 92               # (65*20//7)//2
    load_game("crystal")
    assert gr.exp_gain(65, 20, split=2) == 91               # (65//2)*20//7


def test_wild_spots_use_real_levels_and_respect_access(load_game):
    load_game("emerald")
    spots, _unknown, _locked = gr.wild_spots("Roxanne")
    by_name = {s["name"]: s for s in spots}
    assert by_name["Route 101"]["levels"] == (2, 3)
    assert "Route 110" not in by_name                       # opens after Brawly
    _spots, _unknown, locked = gr.wild_spots("Norman")
    assert {"area": "Meteor Falls B1F 1R", "needs": ["waterfall"]} in locked
    assert not any("Safari Zone" in s["name"] for s in gr.wild_spots("Wallace")[0])


def test_missing_levels_are_reported_not_invented(load_game, monkeypatch):
    load_game("crystal")
    monkeypatch.setattr(gr, "load_game_file", lambda *_: {"Route 29": {"pokemon": ["Pidgey"]}})
    spots, unknown, _locked = gr.wild_spots("Falkner")
    assert spots == [] and "Route 29" in unknown


def test_trainer_sections_follow_badges_and_defeated(load_game):
    load_game("frlg")
    names = {s["name"] for s in gr.trainer_spots("Brock")}
    assert "Viridian Forest" in names and "Route 3" not in names
    beaten = [t for t, _ in next(s for s in gr.trainer_spots("Brock")
                                 if s["name"] == "Viridian Forest")["trainers"]]
    assert "Viridian Forest" not in {s["name"] for s in gr.trainer_spots("Brock", beaten)}


def _need(make_mon, species, level, cap):
    mon = make_mon(species, level, exp=exp_for_level(species, level))
    return gr._need({"key": species, "mon": mon, "in_party": True}, cap)


def test_need_stays_under_the_next_level(load_game, make_mon):
    load_game("frlg")
    need = _need(make_mon, "Mankey", 21, 24)
    assert need["exp_needed"] == 24 ** 3 - 21 ** 3
    assert need["exp_limit"] == 25 ** 3 - 1
    assert _need(make_mon, "Mankey", 24, 24)["status"] == "at_cap"
    assert _need(make_mon, "Mankey", 30, 24)["status"] == "over"


def test_candies_replace_the_most_expensive_levels(load_game, make_mon):
    load_game("frlg")
    mons = [_need(make_mon, "Mankey", 20, 24), _need(make_mon, "Mewtwo", 20, 24)]
    plan = gr.candy_plan(mons, 1)
    assert plan == [{"mon": "Mewtwo", "candies": 1, "grind_to": 23,
                     "exp_left": exp_for_level("Mewtwo", 23) - exp_for_level("Mewtwo", 20),
                     "exp_saved": exp_for_level("Mewtwo", 24) - exp_for_level("Mewtwo", 23)}]
    everyone = gr.candy_plan(mons, 999)
    assert [(p["candies"], p["exp_left"]) for p in everyone] == [(4, 0), (4, 0)]


def _plan(party, boss, **extra):
    from core.game_logic import BOSSES
    return gr.build_grinding_plan(party, [], boss, BOSSES[boss], **extra)


def test_plan_ranks_safe_spots_and_flags_cap(load_game, make_mon):
    load_game("frlg")
    party = [make_mon("Wartortle", 23, ["Water Gun", "Bite", "Tackle"],
                      exp=exp_for_level("Wartortle", 23)),
             make_mon("Pidgeotto", 30, ["Gust"])]
    plan = _plan(party, "Lt. Surge", bag={"items": [("Rare Candy", 1)]}, player_otid=2)
    row = plan["mons"][0]
    assert row["mon"] == "Wartortle" and row["traded"]
    assert plan["mons"][1]["status"] == "over"
    assert row["wild"] and row["wild"][0]["rating"] == "safe"
    spot = row["wild"][0]
    assert spot["exp_low"] <= spot["exp_avg"] <= spot["exp_high"]
    assert spot["battles_range"][0] <= spot["battles"] <= spot["battles_range"][1]
    assert any(t["passes_cap"] for t in row["trainers"])
    assert plan["rare_candy"]["count"] == 1


def test_weak_mon_gets_a_carry(load_game, make_mon):
    load_game("emerald")
    party = [make_mon("Mudkip", 14, ["Tackle", "Water Gun", "Mud-Slap"]),
             make_mon("Wurmple", 2, ["Tackle"])]
    plan = _plan(party, "Roxanne")
    row = next(r for r in plan["mons"] if r["mon"] == "Wurmple")
    assert not any(s["rating"] == "safe" for s in row["wild"])
    assert row["carry"]["fighter"] == "Mudkip"


def test_unknown_base_exp_gives_no_numbers(load_game, make_mon, monkeypatch):
    load_game("frlg")
    monkeypatch.setattr(gr, "BASE_EXP", {})
    plan = _plan([make_mon("Wartortle", 23, ["Water Gun", "Bite"])], "Lt. Surge")
    assert any("Base EXP" in text for text in plan["unknown"])
    assert all(s["exp_avg"] is None and s["battles"] is None for s in plan["mons"][0]["wild"])
    assert all(t["exp_total"] is None for t in plan["mons"][0]["trainers"])


def test_endpoint(load_game, make_mon, monkeypatch):
    load_game("frlg")
    from core.game_logic import BOSSES
    state = {"party": [make_mon("Wartortle", 23, ["Water Gun", "Bite"])], "pc": [], "bag": {},
             "player_otid": 1}
    monkeypatch.setattr(training, "load_state_full", lambda: (
        state, {}, 23, "Lt. Surge", BOSSES["Lt. Surge"], "Squirtle"))
    app = Flask(__name__)
    app.register_blueprint(training.bp)
    client = app.test_client()
    reply = client.get("/api/grinding")
    assert reply.status_code == 200 and reply.get_json()["mons"][0]["sprite"].endswith(".png")
    assert client.get("/api/hm_planner?ahead=99").status_code == 200
    assert client.get("/api/grinding?boss=Nobody").status_code == 404

    def broken(*_args, **_kwargs):
        raise RuntimeError("calc down")
    monkeypatch.setattr(training, "build_grinding_plan", broken)
    assert client.get("/api/grinding").status_code == 503
