"""HM planner: needs per stretch, carriers, box users and unknown data."""
import pytest
from flask import Flask

import analysis.hm_planner as hm


@pytest.fixture
def hms_in_bag():
    return {"tmhms": [(f"HM0{i}", 1) for i in range(1, 9)]}


def test_match_route_handles_floors_and_spellings():
    routes = ["Route 1", "Route 10", "Granite Cave", "Diglett's Cave", "Mt. Mortar",
              "Team Magma Hideout"]
    assert hm.match_route("Granite Cave B2F", routes) == "Granite Cave"
    assert hm.match_route("Route 10 North", routes) == "Route 10"
    assert hm.match_route("Digletts Cave B1F", routes) == "Diglett's Cave"
    assert hm.match_route("Mount Mortar 1F Inside", routes) == "Mt. Mortar"
    assert hm.match_route("Magma Hideout 1F", routes) == "Team Magma Hideout"
    assert hm.match_route("Nowhere", routes) is None


def _stage(boss):
    return [b for b, _ in hm.ROUTE_PROGRESSION].index(boss)


def test_uses_split_required_optional_and_later(load_game):
    load_game("emerald")
    norman = _stage("Norman")
    uses = hm.hm_uses(norman, norman)
    assert {r["area"] for r in uses["Rock Smash"]["required"]} == {"Route 111", "Mirage Tower"}
    assert not uses["Surf"]["required"]          # usable now, but only for older areas
    assert "Route 105" in {r["area"] for r in uses["Surf"]["optional"]}
    # Route 105 is listed before Brawly, long before Surf can be used.
    early = hm.hm_uses(_stage("Brawly"), _stage("Brawly"))
    assert [r["area"] for r in early["Surf"]["later"]] == ["Route 105"]


def test_flexible_mon_is_kept_for_the_hard_hm(load_game, make_mon, hms_in_bag):
    load_game("emerald")
    party = [make_mon("Mudkip", 30, ["Tackle", "Growl", "Mud-Slap", "Water Gun"]),
             make_mon("Machop", 30, ["Karate Chop", "Low Kick", "Leer", "Focus Energy"])]
    plan = hm.build_hm_plan(party, [], "Norman", bag=hms_in_bag, ahead=3)
    assert plan["required"] == ["Rock Smash", "Strength", "Surf"]
    assert plan["missing"] == [] and plan["not_owned"] == []
    carriers = {h: c["mon"] for c in plan["party_plan"]["carriers"] for h in c["hms"]}
    assert carriers["Surf"] == "Mudkip"
    for carrier in plan["party_plan"]["carriers"]:
        assert not set(carrier["drop"]) & hm.HM_MOVES


def test_mon_that_already_knows_the_hm_is_preferred(load_game, make_mon):
    load_game("frlg")
    party = [make_mon("Wartortle", 40, ["Tackle", "Bite", "Tail Whip", "Withdraw"]),
             make_mon("Nidoking", 40, ["Surf", "Thunderbolt", "Ice Beam", "Flamethrower"])]
    plan = hm.build_hm_plan(party, [], "Koga", ahead=3)
    carriers = {h: c for c in plan["party_plan"]["carriers"] for h in c["hms"]}
    assert carriers["Surf"]["mon"] == "Nidoking" and carriers["Surf"]["teach"] == []


def test_known_hm_moves_are_never_dropped(load_game, make_mon):
    load_game("emerald")
    party = [make_mon("Mudkip", 30, ["Surf", "Dive", "Waterfall", "Strength"])]
    plan = hm.build_hm_plan(party, [], "Norman", ahead=3)
    assert plan["missing"] == ["Rock Smash"]     # four HM moves: no room left
    assert plan["stuck"][0]["not_needed"] == ["Dive", "Waterfall"]


def test_box_user_and_catch_options_cover_a_gap(load_game, make_mon):
    load_game("emerald")
    party = [make_mon("Wurmple", 10, ["Tackle", "String Shot"], pid=i) for i in range(6)]
    alone = hm.build_hm_plan(party, [], "Norman", ahead=3)
    assert alone["missing"] == ["Rock Smash", "Strength", "Surf"]
    assert alone["catch_options"] and all(c["where"] for c in alone["catch_options"])

    boxed = hm.build_hm_plan(party, [make_mon("Mudkip", 10, ["Tackle"])], "Norman", ahead=3)
    assert boxed["recommendation"] == "box" and boxed["missing"] == []
    assert sorted(boxed["box_options"][0]["covers"]) == ["Rock Smash", "Strength", "Surf"]
    assert boxed["box_options"][0]["replaces"].startswith("Wurmple")


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_every_boss_gives_a_plan(load_game, monkeypatch, game):
    load_game(game)
    monkeypatch.setattr(hm, "fetch_matchups", lambda payloads, boss, starter: ([], {}))
    for boss, _routes in hm.ROUTE_PROGRESSION:
        plan = hm.build_hm_plan([], [], boss)
        assert plan["missing"] == plan["required"]
        assert "Move Deleter location" in plan["unknown"] or plan["move_deleter"]


def test_endpoint_errors(monkeypatch, tmp_path):
    import config
    from web.api.training import bp
    monkeypatch.setattr(config, "SAVE_PATHS",
                        {g: str(tmp_path / f"{g}.sav") for g in config.SAVE_PATHS})
    app = Flask(__name__)
    app.register_blueprint(bp)
    client = app.test_client()
    assert client.get("/api/hm_planner").status_code == 404
    assert client.get("/api/hm_planner?boss=Nobody").status_code == 404
