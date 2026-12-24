"""Tests for death recovery and for individual-based change detection."""
import copy
import json

import pytest
from flask import Flask

from core.run_state import (
    detect_changes, load_state, record_death, save_state, snapshot_team,
)

ROUTES = {"frlg": "Route 1", "emerald": "Route 101", "crystal": "Route 29"}


def _state(party, pc=(), **extra):
    return {"party": list(party), "pc": list(pc), "badges": 0, "bag": {},
            "player_otid": 1, "trainer": "T", **extra}


def _recover(state, run_state=None, **kw):
    from analysis.death_recovery import compute_death_recovery
    return compute_death_recovery(state, run_state or {}, **kw)


@pytest.fixture
def frlg(load_game, monkeypatch):
    import config
    load_game("frlg")
    monkeypatch.setattr(config, "GAME_VERSION", "firered")


# ── Change detection ─────────────────────────────────────────────────────────

def test_boxed_mons_are_not_new_encounters(make_mon):
    party, box = [make_mon("Pidgey", pid=1)], [make_mon("Rattata", pid=2, met_location=101)]
    rs = {}
    snapshot_team(rs, party, pc=box)
    new = make_mon("Caterpie", pid=3, met_location=126, met_location_name="Viridian Forest")
    found = detect_changes(rs["team_history"][-1], _state(party, box + [new]), rs)
    assert [e["species"] for e in found["potential_encounters"]] == ["Caterpie"]
    assert found["potential_encounters"][0]["met_location_name"] == "Viridian Forest"
    assert found["potential_deaths"] == []


def test_old_snapshot_without_box_reports_no_encounters(make_mon):
    old = {"party": [{"species": "Pidgey", "level": 5, "pid": 1}]}
    state = _state([], [make_mon("Rattata", pid=2, met_location=101)])
    found = detect_changes(old, state, {})
    assert found["potential_encounters"] == []
    assert [d["species"] for d in found["potential_deaths"]] == ["Pidgey"]


def test_second_death_of_a_species_is_detected(make_mon):
    first, second = make_mon("Pidgey", 12, pid=1), make_mon("Pidgey", 12, pid=2)
    survivor = make_mon("Rattata", pid=3)
    rs = {"graveyard": []}
    snapshot_team(rs, [first, second, survivor], pc=[])
    record_death(rs, "Pidgey", level=12, mon=first)
    gone = detect_changes(rs["team_history"][-1], _state([survivor]), rs)
    assert [d["pid"] for d in gone["potential_deaths"]] == [2]


def test_legacy_grave_entry_hides_only_one_mon(make_mon):
    twins = [make_mon("Pidgey", 12, pid=1), make_mon("Pidgey", 12, pid=2)]
    rs = {"graveyard": [{"species": "Pidgey", "level": 12, "cause": "x"}]}
    gone = detect_changes({"party": twins, "pc": []}, _state([make_mon("Rattata", pid=3)]), rs)
    assert len(gone["potential_deaths"]) == 1


def test_boxed_death_and_evolution(make_mon):
    old = {"party": [make_mon("Pidgey", 17, pid=1)], "pc": [make_mon("Rattata", pid=2)]}
    found = detect_changes(old, _state([make_mon("Pidgeotto", 18, pid=1)]), {})
    assert [d["species"] for d in found["potential_deaths"]] == ["Rattata"]
    assert found["potential_encounters"] == []


def test_gen2_mons_without_pid_are_told_apart(make_mon):
    dvs = dict.fromkeys(("HP", "Atk", "Def", "SpA", "SpD", "Spd"), 4)
    geodude = make_mon("Geodude", 20, pid=0, met_location=45)
    zubat = make_mon("Zubat", 20, pid=0, met_location=44, ivs=dvs)
    rs = {}
    snapshot_team(rs, [geodude], pc=[zubat])
    graveler = {**geodude, "species": "Graveler", "level": 25}
    found = detect_changes(rs["team_history"][-1], _state([graveler]), rs)
    assert [d["species"] for d in found["potential_deaths"]] == ["Zubat"]


def test_empty_save_and_trades_are_ignored(make_mon):
    old = {"party": [make_mon("Pidgey", pid=1)], "pc": []}
    assert detect_changes(old, _state([]), {})["potential_deaths"] == []
    traded = make_mon("Jynx", pid=9, otid=77, ot="NPC", met_location=1)
    found = detect_changes(old, _state(old["party"] + [traded]), {})
    assert found["potential_encounters"] == []


def test_only_the_last_snapshot_keeps_the_box(make_mon):
    rs, box = {}, [make_mon("Rattata", pid=2)]
    snapshot_team(rs, [make_mon("Pidgey", 5, pid=1)], pc=box)
    snapshot_team(rs, [make_mon("Pidgey", 6, pid=1)], pc=box)
    assert ["pc" in s for s in rs["team_history"]] == [False, True]
    # Same team, new box: no extra timeline entry, but a fresh baseline
    snapshot_team(rs, [make_mon("Pidgey", 6, pid=1)], pc=box + [make_mon("Zubat", pid=3)])
    assert len(rs["team_history"]) == 2 and len(rs["team_history"][-1]["pc"]) == 2


def test_state_files_from_older_versions_load(tmp_path):
    sav = tmp_path / "run.sav"
    old = {"graveyard": [{"species": "Pidgey", "level": 9, "cause": "x"}],
           "team_history": [{"badges": 1, "party": [{"species": "Pidgey", "level": 9}]}]}
    (tmp_path / "run.nuzlocke_state.json").write_text(json.dumps(old), encoding="utf-8")
    loaded = load_state(str(sav))
    assert loaded["graveyard"] == old["graveyard"]
    save_state(loaded, str(sav))
    assert load_state(str(sav)) == loaded


def test_reload_and_death_endpoints(make_mon, monkeypatch, tmp_path):
    from web.api import state as api
    sav = tmp_path / "run.sav"
    sav.write_bytes(b"x")
    twins = [make_mon("Pidgey", 9, pid=1), make_mon("Pidgey", 9, pid=2, moves=["Gust"])]
    saves = [_state(twins, [make_mon("Zubat", pid=4)])]
    monkeypatch.setattr(api, "get_sav_path", lambda: str(sav))
    monkeypatch.setattr(api, "load_state_full",
                        lambda: (saves[-1], load_state(str(sav)), 9, None, None, None))
    app = Flask(__name__)
    app.register_blueprint(api.bp)
    client = app.test_client()
    client.post("/api/reload")
    body = client.post("/api/death", json={"species": "Pidgey", "level": 9, "pid": 2}).get_json()
    assert body["graveyard"][0]["pid"] == 2 and body["graveyard"][0]["moves"] == ["Gust"]
    saves.append(_state([], [make_mon("Zubat", pid=4)]))
    found = client.post("/api/auto_detect").get_json()["suggestions"]
    assert [d["pid"] for d in found["potential_deaths"]] == [1]
    assert found["potential_encounters"] == []


# ── Recovery analysis ────────────────────────────────────────────────────────

def test_gap_names_what_only_the_dead_mon_gave(frlg, make_mon):
    party = [make_mon("Squirtle", 10, ["Bubble"], pid=1), make_mon("Rattata", 10, ["Tackle"], pid=2)]
    d = _recover(_state(party), species="Squirtle", boss_name="Brock")
    assert d["mode"] == "what_if" and d["team_after"] == ["Rattata"]
    assert "Water" in {g["type"] for g in d["gap"]["offensive"]}
    brock = d["bosses"][0]
    assert brock["harder"] and {u["species"] for u in brock["unanswered"]} == {"Geodude", "Onix"}


def test_box_replacement_beats_an_irrelevant_mon(frlg, make_mon):
    party = [make_mon("Squirtle", 10, ["Bubble"], pid=1), make_mon("Rattata", 10, ["Tackle"], pid=2)]
    box = [make_mon("Pidgey", 10, ["Gust"], pid=3),
           make_mon("Bulbasaur", 10, ["Vine Whip"], pid=4)]
    d = _recover(_state(party, box), species="Squirtle", boss_name="Brock")
    assert d["box"][0]["species"] == "Bulbasaur"
    assert d["box"][0]["regained"] and d["box"][0]["reasons"]
    assert [s["step"] for s in d["plan"]] == list(range(1, len(d["plan"]) + 1))


def test_dead_mons_are_never_candidates(frlg, make_mon):
    dead_old = make_mon("Bulbasaur", 10, ["Vine Whip"], pid=4)
    dying = make_mon("Squirtle", 10, ["Bubble"], pid=1)
    state = _state([dying, make_mon("Rattata", 10, pid=2)], [dead_old])
    rs = {"graveyard": [{"species": "Bulbasaur", "level": 10, "cause": "x"}]}
    d = _recover(state, rs, species="Squirtle")
    names = [c["species"] for c in d["box"] + d["party_cover"]]
    assert names == ["Rattata"]
    from analysis.death_recovery import list_recovery_options
    assert "Bulbasaur" not in [m["species"] for m in list_recovery_options(state, rs)["alive"]]


def test_twin_of_the_dead_mon_stays_available(frlg, make_mon):
    twins = [make_mon("Pidgey", 9, ["Gust"], pid=1), make_mon("Pidgey", 9, ["Gust"], pid=2)]
    d = _recover(_state(twins), species="Pidgey", pid=2)
    assert [c["pid"] for c in d["party_cover"]] == [1]


@pytest.mark.parametrize("entry", [
    {"species": "Squirtle", "level": 9, "cause": "crit"}, {"species": "Squirtle"}])
def test_graveyard_entry_with_minimum_data(frlg, make_mon, entry):
    state = _state([make_mon("Rattata", 10, ["Tackle"], pid=2)])
    before = copy.deepcopy(state)
    d = _recover(state, {"graveyard": [entry]}, grave_index=0)
    assert d["mode"] == "graveyard" and not d["dead"]["moves_known"] and d["dead"]["moves"]
    assert any("not recorded" in n for n in d["notes"])
    assert state == before and entry.get("moves") is None  # inputs untouched


def test_wild_pool_respects_dupes_claims_versions_and_items(frlg, make_mon):
    state = _state([make_mon("Pidgeotto", 14, pid=1), make_mon("Squirtle", 14, pid=2)])
    rs = {"claimed_encounters": {"Route 3": "Nidoran M", "Route 4": None}}
    d = _recover(state, rs, species="Squirtle", boss_name="Misty")
    routes = {r["route"]: r for r in d["open_routes"]}
    assert "Route 3" not in routes and "Route 4" not in routes
    assert "Pidgey" in routes["Route 1"]["duped"]
    species = {s for r in routes.values() for s in r["new_species"]}
    assert "Pidgey" not in species
    assert "Bellsprout" not in species  # LeafGreen only
    assert "Tentacool" not in species   # needs Surf
    assert "Squirtle" not in species    # the dead mon's own line


def test_route_of_the_dead_mon_is_spent(frlg, make_mon):
    dead = make_mon("Rattata", 9, pid=5, met_location=101)
    rs = {"graveyard": []}
    record_death(rs, "Rattata", level=9, met_location=101, mon=dead)
    d = _recover(_state([make_mon("Squirtle", 9, pid=1)]), rs, grave_index=0)
    assert "Route 1" not in {r["route"] for r in d["open_routes"]}


def test_over_cap_mon_is_shown_but_not_usable(frlg, make_mon):
    state = _state([make_mon("Squirtle", 10, pid=1)], [make_mon("Venusaur", 60, pid=2)])
    d = _recover(state, species="Squirtle", boss_name="Brock")
    assert d["box"][0]["usable"] is False and d["box"][0]["warnings"]
    assert not any(s["kind"] == "replace" for s in d["plan"])


def test_lost_tms_hms_and_item(frlg, make_mon):
    dead = make_mon("Squirtle", 25, ["Surf", "Ice Beam", "Bubble"], pid=1, item="Mystic Water")
    state = _state([dead, make_mon("Psyduck", 25, ["Water Gun"], pid=2)])
    d = _recover(state, {"used_tms": {"TM03": "Squirtle"}}, species="Squirtle")
    evidence = {t["tm"]: t["evidence"] for t in d["resources"]["tms"]}
    assert evidence == {"TM03": "recorded", "TM13": "inferred"}
    assert [h["move"] for h in d["resources"]["hms"]] == ["Surf"]
    assert d["resources"]["item"]["give_to"] == "Psyduck"
    assert any(s["kind"] == "hm" and "Psyduck" in s["text"] for s in d["plan"])


def test_no_team_left(frlg, make_mon):
    d = _recover(_state([make_mon("Squirtle", 10, pid=1)]), species="Squirtle")
    assert d["team_after"] == [] and d["bosses"] and d["plan"]


def test_losing_a_mon_never_makes_a_boss_easier(frlg, make_mon):
    rank = ["easy", "moderate", "hard", "dangerous"]
    party = [make_mon(s, 20, m, pid=i) for i, (s, m) in enumerate(
        [("Squirtle", ["Bubble"]), ("Rattata", ["Tackle"]), ("Pikachu", ["Thunder Shock"])], 1)]
    for m in party:
        for b in _recover(_state(party), species=m["species"])["bosses"]:
            assert rank.index(b["after"]) >= rank.index(b["before"])
            assert b["expected_losses_after"] >= b["expected_losses_before"]


def test_repeated_rival_names_do_not_open_later_routes(load_game, make_mon):
    """Emerald repeats one rival name in its progression; stages go by position."""
    load_game("emerald")
    from analysis.death_recovery import _open_stage
    from core.game_logic import BOSSES
    names = list(BOSSES)
    early, _ = _open_stage(names.index("May - Rout 110"))
    late, _ = _open_stage(len(names) - 1)
    assert len(early) < len(late)
    assert "Victory Road" in late and "Victory Road" not in early


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_every_game_end_to_end(load_game, make_mon, game):
    load_game(game)
    from core.game_logic import STARTER_FAMILIES
    from core.pokemon_data import MOVE_DATA
    starter = next(iter(STARTER_FAMILIES))
    pid = 0 if game == "crystal" else 7
    state = _state([make_mon(starter, 12, ["Tackle"], pid=pid),
                    make_mon("Zubat", 12, ["Leech Life"], pid=8)],
                   [make_mon("Geodude", 11, ["Tackle"], pid=9)])
    d = _recover(state, species=starter)
    json.dumps(d)
    assert d["bosses"] and d["box"][0]["species"] == "Geodude" and d["wild"]
    for c in d["box"] + d["wild"] + d["party_cover"]:
        assert 0 <= c["score"] <= 100 and len(c["moves"]) <= 4
        assert all(m in MOVE_DATA for m in c["moves"])
    assert all(0 < c["chance"] <= 1 for c in d["wild"])


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def api_client(frlg, make_mon, monkeypatch):
    from web.api import recovery
    state = _state([make_mon("Squirtle", 10, ["Bubble"], pid=1), make_mon("Rattata", 10, pid=2)])
    rs = {"graveyard": [{"species": "Pidgey", "level": 5, "cause": "<b>x</b>"}]}
    monkeypatch.setattr(recovery, "load_state_full", lambda: (state, rs, 10, None, None, None))
    app = Flask(__name__)
    app.register_blueprint(recovery.bp)
    return app.test_client()


def test_api_ok(api_client):
    options = api_client.get("/api/recovery/options").get_json()
    assert [m["species"] for m in options["alive"]] == ["Squirtle", "Rattata"]
    assert options["graveyard"][0]["grave"] == 0
    for query in ("species=Squirtle&level=10&pid=1", "grave=0", "species=Pidgey",
                  "species=Squirtle&boss=Misty"):
        res = api_client.get(f"/api/recovery?{query}")
        assert res.status_code == 200, query
        assert res.get_json()["dead"]["sprite"].endswith(".png")


@pytest.mark.parametrize("query,status", [
    ("", 400), ("grave=abc", 400), ("grave=-1", 400), ("grave=9", 404),
    ("species=Mew", 404), ("species=Squirtle&boss=Nobody", 404)])
def test_api_errors(api_client, query, status):
    res = api_client.get(f"/api/recovery?{query}")
    assert res.status_code == status and res.get_json()["error"]
