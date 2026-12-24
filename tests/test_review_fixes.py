"""Dead mons, lost mons and next-boss selection across the decision tools."""
import json

import pytest

from core.run_state import record_death


def grave(mon, **extra):
    run = {"graveyard": [], "claimed_encounters": {}, "defeated_trainers": []}
    record_death(run, mon["species"], level=mon["level"], met_location=mon["met_location"],
                 met_level=mon["met_level"], mon=mon)
    run.update(extra)
    return run


@pytest.fixture
def served(client, monkeypatch, load_game, tmp_path):
    """client plus a function that serves a given state and run state."""
    load_game("frlg")
    import config
    import web.api.state as state_api
    import web.helpers as helpers
    config_path = tmp_path / "frlg.sav"
    config_path.write_bytes(b"x")
    monkeypatch.setattr(config, "ACTIVE_GAME", "frlg")

    def serve(party, pc=(), run=None):
        state = {"party": party, "pc": list(pc), "badges": 2, "bag": {}, "player_otid": 1}
        monkeypatch.setattr(helpers, "read_save", lambda *a, **k: json.loads(json.dumps(state)))
        path = tmp_path / "frlg.nuzlocke_state.json"
        path.write_text(json.dumps(run or {}), encoding="utf-8")
        assert state_api.get_sav_path() == str(config_path)
        return path
    return client, serve


def test_dead_boxed_mon_is_never_offered(served, make_mon):
    client, serve = served
    live = make_mon("Rattata", 20, ["Tackle"], pid=1)
    dead = make_mon("Starmie", 21, ["Surf", "Psychic"], pid=2)
    serve([live], [dead], grave(dead))
    for url in ("/api/boss_queue?boss=Lt. Surge", "/api/switch_in?boss=Lt. Surge&pc=1",
                "/api/hm_planner?boss=Koga", "/api/grinding?boss=Lt. Surge&pc=1",
                "/api/evolution", "/api/viability"):
        reply = client.get(url)
        assert reply.status_code == 200, url
        assert "Starmie" not in reply.get_data(as_text=True).replace("Starmie Lv", ""), url
    serve([live], [dead])  # alive again: the planner wants it
    assert "Take Starmie" in client.get("/api/boss_queue?boss=Lt. Surge").get_data(as_text=True)


def test_death_with_unknown_pid_does_not_take_a_twin(served, make_mon):
    client, serve = served
    twin = make_mon("Zubat", 20, pid=22, met_location=127)
    path = serve([twin])
    client.post("/api/death", json={"species": "Zubat", "level": 20, "pid": 11})
    entry = json.loads(path.read_text(encoding="utf-8"))["graveyard"][0]
    assert entry["pid"] == 11 and "met_location" not in entry


def test_missing_mon_is_recorded_from_history(served, make_mon):
    client, serve = served
    twin = make_mon("Zubat", 20, pid=22)
    lost = make_mon("Zubat", 20, pid=11, met_location=127, nature="Jolly")
    path = serve([twin], run={"team_history": [{"party": [lost, twin]}]})
    client.post("/api/death", json={"species": "Zubat", "level": 20, "pid": 11, "missing": True})
    entry = json.loads(path.read_text(encoding="utf-8"))["graveyard"][0]
    assert (entry["pid"], entry["nature"], entry["met_location"]) == (11, "Jolly", 127)


def test_missing_mon_without_history_keeps_what_the_page_knows(served, make_mon):
    client, serve = served
    path = serve([make_mon("Zubat", 20, pid=22)])
    client.post("/api/death", json={"species": "Zubat", "level": 20, "missing": True,
                                    "met_location": 127, "met_level": 8})
    entry = json.loads(path.read_text(encoding="utf-8"))["graveyard"][0]
    assert "pid" not in entry and (entry["met_location"], entry["met_level"]) == (127, 8)


def test_released_dead_mon_still_spends_its_area(load_game, make_mon):
    load_game("frlg")
    from analysis.route_strategy import _used_areas
    dead = make_mon("Mankey", 12, pid=5, met_location=122, met_location_name="Route 22")
    state = {"party": [], "pc": [], "player_otid": 1}
    assert _used_areas(state, {}) == {}
    assert "Route 22" in _used_areas(state, grave(dead))


def test_recovery_skips_defeated_bosses(load_game, make_mon):
    load_game("frlg")
    from analysis.death_recovery import compute_death_recovery
    party = [make_mon("Pidgey", 8, ["Tackle"], pid=1), make_mon("Rattata", 8, ["Tackle"], pid=2)]
    state = {"party": party, "pc": [], "badges": 0, "player_otid": 1}
    done = ["Rival - Oak's Lab", "Rival - Route 22", "Rival - Cerulean"]
    report = compute_death_recovery(state, {"defeated_trainers": done}, species="Pidgey")
    assert report["next_boss"] == "Brock"
    assert not set(done) & {b["boss"] for b in report["bosses"]}


def test_level_up_move_is_not_limited_by_a_spent_tm(load_game):
    load_game("frlg")
    from analysis.boss_queue import _best_change

    class Plan:
        party, entries, movesets = ["B"], {"B": {}}, {"B": []}

        def total(self, party=None, override=None):
            return 1.0 if override else 0.0
    candidate = {"B": {"Thunderbolt": {"source": "levelup"}}}
    assert _best_change(Plan(), candidate, {"Thunderbolt": 0})["move"] == "Thunderbolt"
    candidate["B"]["Thunderbolt"]["source"] = "bag"
    assert _best_change(Plan(), candidate, {"Thunderbolt": 0}) is None


def test_missing_node_is_a_runtime_error(monkeypatch):
    from bridge import smogon_bridge_client as bridge
    monkeypatch.setattr(bridge, "_NODE_BIN", "no-such-node-binary")
    with pytest.raises(RuntimeError, match="Node.js"):
        bridge._BridgeServer().request("{}")


def test_python_parser_pv_identifies_the_dead(load_game, make_mon):
    load_game("emerald")
    from analysis.death_recovery import living_state
    mon = make_mon("Zubat", 9, pid=0, pv=1234)
    assert living_state({"party": [mon], "pc": []}, grave(mon))["party"] == []


def test_next_boss_is_marked(served, make_mon):
    client, serve = served
    serve([make_mon("Pidgey", 20)])
    marked = [b["name"] for b in client.get("/api/bosses").get_json() if b.get("next")]
    assert marked == [client.get("/api/dashboard").get_json()["boss_name"]]


def test_static_mons_wait_for_their_unlock(load_game):
    load_game("emerald")
    from analysis.death_recovery import _static_is_open
    from core.game_logic import BOSSES
    names = list(BOSSES)
    assert not _static_is_open("Anorith", names.index("Roxanne"))
    assert _static_is_open("Anorith", names.index("Winona"))
    assert not _static_is_open("Rayquaza", len(names) - 1)  # unlock not in the data
