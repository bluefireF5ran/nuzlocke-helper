"""Run viability score and run archive."""
import json

import pytest

from analysis.viability import _assign, _rate, _strongest, build_viability, remaining_bosses


def cell(status="safe", value=0.9, lost=0.4):
    return (value if status != "none" else 0.0, status, "Tackle", lost)


def test_damage_carries_over_between_foes():
    foes = ["A_Lv5", "A_Lv5", "A_Lv5"]
    table = {"Solo": {"A_Lv5": cell(lost=0.4)}}
    assert [s for _k, s, _m in _assign(table, ["Solo"], foes)] == ["safe", "safe", "worn"]
    result = _rate(table, foes)
    assert result["worn"] == ["A Lv5"] and result["difficulty"] == "hard"


def test_foe_with_one_answer_gets_it_first():
    table = {"X": {"A_Lv5": cell(lost=0.6), "B_Lv5": cell(lost=0.6)},
             "Y": {"A_Lv5": cell(lost=0.7), "B_Lv5": cell("none")}}
    plan = _assign(table, ["X", "Y"], ["A_Lv5", "B_Lv5"])
    assert [p[0] for p in plan] == ["Y", "X"]


def test_labels():
    def rate(*states):
        foes = [f"F{i}_Lv5" for i in range(len(states))]
        return _rate({"X": {f: cell(s, lost=0.1) for f, s in zip(foes, states)}}, foes)
    assert rate("safe", "safe")["difficulty"] == "easy"
    assert rate("safe", "safe", "none")["difficulty"] == "hard"
    assert rate("none", "none")["difficulty"] == "deadly"
    assert rate("none")["score"] == 0


def test_no_mons():
    result = _rate({}, ["A_Lv5"])
    assert result["team"] == [] and result["unanswered"] == ["A Lv5"]


def test_strongest_keeps_the_best_two_per_type(load_game):
    load_game("frlg")
    kept = _strongest(["Tackle", "Scratch", "Body Slam", "Return", "Strength", "Growl", "Ember"])
    assert "Growl" not in kept and "Tackle" not in kept and "Ember" in kept


def test_remaining_skips_defeated(load_game):
    load_game("frlg")
    from core.game_logic import BOSSES
    names = list(BOSSES)
    assert remaining_bosses(names[2], [names[3]]) == [names[2]] + names[4:]
    assert remaining_bosses(None) == []


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_report(load_game, make_mon, game):
    load_game(game)
    from core.game_logic import BOSSES
    names = list(BOSSES)
    state = {"party": [make_mon("Geodude", 10, ["Tackle", "Rock Throw"]),
                       make_mon("Pidgey", 10, ["Tackle", "Gust"])], "pc": [], "badges": 0}
    # Keep it short: four fights whose cap allows this team
    left = [n for n in names if BOSSES[n]["level_cap"] >= 10][:4]
    done = [n for n in names if n not in left]
    starter = {"frlg": "Charmander", "emerald": "Mudkip", "crystal": "Cyndaquil"}[game]
    report = build_viability(state, {"defeated_trainers": done}, left[0], starter)
    assert [b["boss"] for b in report["bosses"]] == left
    assert report["health"]["total"] == sum(report["health"]["parts"].values()) <= 100
    assert report["worst_case"]["lost"] in {"Geodude", "Pidgey"}
    json.dumps(report)
    assert build_viability(state, {"defeated_trainers": names}, names[0], "") is None


def test_dead_mons_do_not_count(load_game, make_mon):
    load_game("frlg")
    from core.game_logic import BOSSES
    names = list(BOSSES)
    mon = make_mon("Geodude", 10, ["Tackle"], pid=77)
    run = {"defeated_trainers": [n for n in names if n != "Brock"],
           "graveyard": [{"species": "Geodude", "level": 10, "pid": 77}]}
    report = build_viability({"party": [mon], "pc": [], "badges": 0}, run, "Brock", "")
    assert report["stats"]["alive"] == 0 and report["status"] == "danger"


def test_archive(tmp_path):
    from core.run_archive import archive_run, load_runs
    save = str(tmp_path / "game.sav")
    assert load_runs(save) == []
    archive_run(save, {"outcome": "lost"})
    assert [r["outcome"] for r in archive_run(save, {"outcome": "won"})] == ["lost", "won"]
    path = tmp_path / "game.nuzlocke_runs.json"
    path.write_text("broken", encoding="utf-8")
    with pytest.raises(ValueError):
        archive_run(save, {"outcome": "won"})
    assert path.read_text(encoding="utf-8") == "broken"
    assert [p.name for p in tmp_path.iterdir()] == ["game.nuzlocke_runs.json"]


def test_endpoints_without_a_save(client):
    assert client.get("/api/viability").status_code == 404
    assert client.get("/api/runs").status_code == 200
    assert client.post("/api/runs", json={"outcome": "maybe"}).status_code == 400
    assert client.post("/api/runs", json={"outcome": "won"}).status_code == 404
