"""Species spelling is shared by every table, and used TMs are recognised."""
import pytest

GAMES = ["frlg", "emerald", "crystal"]


@pytest.mark.parametrize("game", GAMES)
def test_every_table_uses_the_species_table_names(load_game, game):
    load_game(game)
    from core.game_registry import registry
    species = set(registry.species())
    assert {"Nidoran F", "Nidoran M", "Mr. Mime", "Farfetch'd", "Ho-Oh"} <= species
    for table in ("learnsets", "tm_compat", "evolutions", "base_exp", "catch_rates"):
        assert set(getattr(registry, table)() or {}) <= species, table
    for route, data in registry.encounters().items():
        assert set(data.get("pokemon", [])) <= species, route


@pytest.mark.parametrize("raw,expected", [
    ("Nidoran♀", "Nidoran F"), ("Nidoran\\sm", "Nidoran M"), ("MrMime", "Mr. Mime"),
    ("Farfetch\u2019d", "Farfetch'd"), ("Pikachu", "Pikachu"), (None, None)])
def test_aliases(raw, expected):
    from core.species_names import canonical_species
    assert canonical_species(raw) == expected


@pytest.mark.parametrize("name", ["Nidoran F", "Mr. Mime", "Farfetch'd", "Ho-Oh"])
def test_calculator_knows_the_shared_names(load_game, make_mon, name):
    load_game("frlg")
    from analysis.matchup_eval import build_payload, fetch_matchups, roster_entries
    from core.game_logic import BOSSES
    entry = roster_entries([make_mon(name, 14, ["Tackle"])])[0]
    team, table = fetch_matchups([build_payload(entry, 14)], BOSSES["Brock"], "Charmander")
    assert len(table) >= 1 and team
    first = next(iter(table[name].values()))
    assert first["player_hp"] > 0 and "error" not in first


@pytest.mark.parametrize("game", GAMES)
def test_used_tms_are_found_by_code(load_game, game):
    load_game(game)
    from core.game_logic import TMS
    from core.run_state import get_used_tm_moves
    for key, info in TMS.items():
        expected = set() if info.get("renewable") else {info["move"]}
        assert get_used_tm_moves({"used_tms": {key.split(" ")[0]: "X"}}) == expected


@pytest.mark.parametrize("game,starter,location", [
    ("crystal", "Quilava", 1), ("emerald", "Mudkip", 16)])
def test_owned_starter_closes_its_area(load_game, make_mon, game, starter, location):
    load_game(game)
    from analysis.encounter_tracker import build_encounter_tracker
    mon = make_mon(starter, 20, met_location=location, met_level=5, otid=9)
    other = make_mon("Zubat", 20, met_location=location, met_level=3, otid=9)
    status = build_encounter_tracker({"party": [mon], "pc": [], "player_otid": 9})["route_status"]
    assert status["Starter"]["species"] == starter
    assert all(m is None for r, m in status.items() if r != "Starter")
    status = build_encounter_tracker({"party": [other], "pc": [], "player_otid": 9})["route_status"]
    assert status["Starter"] is None
