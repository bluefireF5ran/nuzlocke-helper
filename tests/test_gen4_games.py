"""Platinum and HeartGold/SoulSilver in the game selector: saves, versions, sprites and tabs."""
import json
from pathlib import Path

import pytest

import config
from core.game_logic import reload_game
from core.game_registry import registry
from web.helpers import ENABLED_GAMES, game_look, has_save, species_to_sprite, sprite_dir

ROOT = Path(__file__).resolve().parent.parent
GEN4 = ["dp", "platinum", "hgss"]


@pytest.fixture
def client(monkeypatch, tmp_path):
    from web_app import app
    for game in config.SAVE_PATHS:
        monkeypatch.setitem(config.SAVE_PATHS, game, str(tmp_path / f"{game}.sav"))
    previous, version = registry.game_id, config.GAME_VERSION
    yield app.test_client()
    reload_game(previous or "frlg")
    config.set_game_version(version)


def test_selector_lists_gen4_and_marks_missing_saves(client, tmp_path):
    games = {g["id"]: g for g in client.get("/api/games").get_json()["games"]}
    assert set(GEN4) <= set(games)
    assert not games["platinum"]["has_save"]
    assert games["hgss"]["versions"] == [{"id": "heartgold", "label": "HG"}, {"id": "soulsilver", "label": "SS"}]
    assert games["frlg"]["versions"] == [{"id": "firered", "label": "FR"}, {"id": "leafgreen", "label": "LG"}]
    (tmp_path / "platinum.sav").write_bytes(b"\0")
    assert has_save("platinum")


@pytest.mark.parametrize("game", GEN4)
def test_tabs_without_a_save_answer_without_errors(client, game):
    assert client.post("/api/switch_game", json={"game_id": game}).get_json()["has_save"] is False
    for url in ("dashboard", "bosses", "tracker", "items", "progression", "gauntlets", "routes/plan",
                "best_encounters", "evolution", "e4_prep"):
        assert client.get(f"/api/{url}").status_code in (200, 404), url


@pytest.mark.parametrize("version,title,logo", [
    ("heartgold", "Pokemon HeartGold", "hooh"), ("soulsilver", "Pokemon SoulSilver", "lugia"),
    (None, "HeartGold/SoulSilver", "hooh"), ("diamond", "Pokemon Diamond", "dialga"), ("pearl", "Pokemon Pearl", "palkia")])
def test_version_gives_title_and_logo(client, version, title, logo):
    client.post("/api/switch_game", json={"game_id": "dp" if version in ("diamond", "pearl") else "hgss"})
    client.post("/api/set_version", json={"version": version})
    assert game_look() == (title, logo)


@pytest.mark.parametrize("game", sorted(ENABLED_GAMES - {"frlg"}))
def test_every_species_has_its_sprite(client, game):
    folder = ROOT / "sprites" / "pokemon"
    if not folder.is_dir():
        pytest.skip("sprites not installed")
    client.post("/api/switch_game", json={"game_id": game})
    species = json.loads((ROOT / "data" / game / "species.json").read_text(encoding="utf-8"))
    url = f"/sprites/pokemon/{sprite_dir()}/normal/"
    missing = [s for s in species if client.get(f"{url}{species_to_sprite(s)}.png").status_code != 200]
    assert missing == []


def test_bridge_keeps_egg_and_gender():
    from bridge.pkhex_bridge import _convert_pokemon
    mon = _convert_pokemon({"species": "Togepi", "level": 1, "is_egg": True, "gender": "F"})
    assert mon["is_egg"] and mon["gender"] == "F"


def test_deep_cave_species_wait_for_their_key_item(client):
    from core.game_logic import get_accessible_encounters
    client.post("/api/switch_game", json={"game_id": "hgss"})
    assert "Golbat" not in get_accessible_encounters("Dark Cave", set())[0]
    assert "Golbat" in get_accessible_encounters("Dark Cave", {"whirlpool"})[0]


def test_tier_lists_respect_items_and_include_both_versions(client):
    from scripts.precompute_boss_matchups import _obtainable_species_at_boss, _species_first_route
    client.post("/api/switch_game", json={"game_id": "hgss"})
    early = _obtainable_species_at_boss("Falkner", 0, 13)
    assert {"Caterpie", "Weedle", "Geodude"} <= early and not {"Golbat", "Graveler", "Golem"} & early
    assert _species_first_route("Falkner", 0, 13)["Weedle"] == "Route 30"
    client.post("/api/switch_game", json={"game_id": "frlg"})
    assert {"Shellder", "Staryu"} <= _obtainable_species_at_boss("Koga", 4, 43)  # FireRed's and LeafGreen's fishing


def test_unreadable_save_says_why(client, tmp_path):
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    (tmp_path / "platinum.sav").write_bytes(b"\0" * 100)
    client.post("/api/switch_game", json={"game_id": "platinum"})
    response = client.get("/api/dashboard")
    assert response.status_code == 500 and "platinum.sav could not be read" in response.get_json()["error"]


@pytest.mark.parametrize("game,count", [("crystal", 16), ("hgss", 16), ("dp", 8), ("platinum", 8), ("frlg", 8)])
def test_badges_of_both_regions(client, game, count):
    client.post("/api/switch_game", json={"game_id": game})
    badges = client.get("/api/dashboard").get_json()["all_badges"]
    assert len(set(badges)) == count
    folder = ROOT / "sprites" / "badges"
    if folder.is_dir():
        from web.helpers import badge_dir
        assert all((folder / badge_dir() / f"{b}.png").exists() for b in badges)


def test_diamond_and_pearl_have_their_own_data(client):
    client.post("/api/switch_game", json={"game_id": "dp"})
    assert registry.battle_moves()["Hypnosis"]["accuracy"] == 70  # 60 from Platinum on
    forest = registry.encounters()["Eterna Forest"]
    assert "Murkrow" in forest["d_only"] and "Misdreavus" in forest["p_only"] and "Gastly" not in forest["pokemon"]
    bosses = registry.bosses()
    assert [m["name"] for m in bosses["Flint"]["pokemon"]] == ["Rapidash", "Steelix", "Drifblim", "Lopunny", "Infernape"]
    assert all(b["ai_flags"] == 1 for b in bosses.values())
