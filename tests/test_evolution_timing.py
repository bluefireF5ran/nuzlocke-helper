"""Tests for evolution timing: data, recommendation, stones and endpoint."""
import json
from pathlib import Path

import pytest
from flask import Flask

from analysis.evolution_timing import (
    _species_key, _wurmple_target, analyze_evolutions, compare_learnsets,
)

DATA = Path(__file__).resolve().parent.parent / "data"
GAMES = ["frlg", "emerald", "crystal", "dp", "platinum", "hgss"]
BOSS = {"level_cap": 30, "pokemon": [
    {"name": "Oddish", "level": 28, "types": ["Grass", "Poison"], "moves": ["Absorb"]}]}


def run(party, pc=(), bag=(), badges=3, boss=BOSS, **kw):
    state = {"party": party, "pc": list(pc), "bag": {"items": list(bag)}, "badges": badges}
    return analyze_evolutions(state, {}, "Test boss" if boss else None, boss, **kw)


def option(result, target, mon=0):
    return next(o for o in result["mons"][mon]["options"] if o["target"] == target)


def entries(game):
    data = json.loads((DATA / game / "evolutions.json").read_text(encoding="utf-8"))
    return [(sp, e) for sp, v in data.items() for e in (v if isinstance(v, list) else [v])]


# ── Data ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("game", GAMES)
def test_every_item_evolution_names_its_item(game):
    missing = [sp for sp, e in entries(game)
               if (e.get("method") in ("item", "useItem") or "item" in e) and not e.get("item")]
    assert missing == []


@pytest.mark.parametrize("game", GAMES)
def test_stone_file_agrees_with_evolutions(game):
    norm = lambda s: s.replace(" ", "").lower()
    by_pair = {(sp, e["evolves_to"]): e.get("item", "") for sp, e in entries(game)}
    stones = json.loads((DATA / game / "evolution_stones.json").read_text(encoding="utf-8"))
    for stone, info in stones.items():
        for pre, evo in info["evolves"].items():
            assert norm(by_pair[(pre, evo)]) == norm(stone)


@pytest.mark.parametrize("game", GAMES)
def test_every_evolution_is_understood(load_game, make_mon, game):
    load_game(game)
    party = [make_mon(sp, 20) for sp in {sp for sp, _ in entries(game)}]
    result = run(party, badges=8)
    assert result["unknown_species"] == []
    assert [o["how"] for m in result["mons"] for o in m["options"]
            if o["status"] == "unknown"] == []


def test_emerald_feebas_evolves_by_beauty(load_game, make_mon):
    load_game("emerald")
    opt = option(run([make_mon("Feebas", 20)]), "Milotic")
    assert opt["status"] == "conditional" and "Beauty 170" in opt["how"]


# ── Names and branches ───────────────────────────────────────────────────────

@pytest.mark.parametrize("game", GAMES)
@pytest.mark.parametrize("name,evo", [("Nidoran♀", "Nidorina"), ("Nidoran♂", "Nidorino"),
                                      ("Nidoran F", "Nidorina"), ("Nidoran-M", "Nidorino")])
def test_nidoran_names_resolve(load_game, make_mon, game, name, evo):
    load_game(game)
    assert _species_key(name)
    assert run([make_mon(name, 10)])["mons"][0]["best"] == evo


def test_unknown_species_is_reported(load_game, make_mon):
    load_game("frlg")
    assert run([make_mon("MissingNo", 10)])["unknown_species"] == ["MissingNo"]


def test_wurmple_branch_uses_upper_pid_half(load_game, make_mon):
    assert _wurmple_target(4 << 16) == "Silcoon"
    assert _wurmple_target(5 << 16 | 1) == "Cascoon"
    load_game("emerald")
    result = run([make_mon("Wurmple", 5, pid=5 << 16)])
    assert option(result, "Silcoon")["status"] == "locked"
    assert option(result, "Cascoon")["status"] == "soon"


def test_tyrogue_branch_uses_real_stats(load_game, make_mon):
    load_game("emerald")
    ivs = dict.fromkeys(("HP", "Atk", "Def", "SpA", "SpD", "Spd"), 0)
    result = run([make_mon("Tyrogue", 19, ivs={**ivs, "Atk": 31})])
    assert result["mons"][0]["best"] == "Hitmonlee"
    assert option(result, "Hitmonchan")["status"] == "locked"


def test_non_kanto_evolution_needs_national_dex(load_game, make_mon):
    load_game("frlg")
    opt = option(run([make_mon("Golbat", 25)]), "Crobat")
    assert opt["status"] == "locked" and "National Dex" in opt["how"]


# ── Recommendation ───────────────────────────────────────────────────────────

def test_growlithe_waits_for_flamethrower(load_game, make_mon):
    load_game("frlg")
    party = [make_mon("Growlithe", 45, ["Bite"])]
    # Two badges: the Flamethrower TM is not for sale yet
    result = run(party, bag=[("Fire Stone", 1)], badges=2, boss={**BOSS, "level_cap": 50})
    opt = option(result, "Arcanine")
    assert opt["recommendation"]["verdict"] == "wait"
    assert opt["recommendation"]["wait_until"] == 49
    assert [a["severity"] for a in result["alerts"] if a["move"] == "Flamethrower"] == ["high"]


def test_move_above_cap_does_not_delay_evolution(load_game, make_mon):
    load_game("frlg")
    opt = option(run([make_mon("Growlithe", 28)], bag=[("Fire Stone", 1)], badges=2),
                 "Arcanine")
    assert opt["recommendation"]["verdict"] == "evolve_now"
    assert any(r.startswith("Gives up Flamethrower") for r in opt["recommendation"]["reasons"])


def test_tm_in_bag_replaces_the_move(load_game, make_mon):
    load_game("frlg")
    result = run([make_mon("Growlithe", 45)], bag=[("Fire Stone", 1), ("TM35", 1)],
                 badges=2, boss={**BOSS, "level_cap": 50})
    assert option(result, "Arcanine")["recommendation"]["verdict"] == "evolve_now"
    assert {a["severity"] for a in result["alerts"] if a["move"] == "Flamethrower"} == {"info"}


def test_used_single_use_tm_is_not_an_alternative(load_game, make_mon):
    load_game("frlg")
    from analysis.evolution_timing import _teachable_moves
    from core.game_logic import TMS
    key, info = next((k, v) for k, v in TMS.items()
                     if k.startswith("TM") and not v.get("renewable") and v["badge_req"] <= 8)
    norm = info["move"].replace(" ", "").lower()
    assert norm in _teachable_moves({"bag": {}}, {}, 8)
    after = _teachable_moves({"bag": {}}, {"used_tms": {key.split()[0]: "X"}}, 8)
    assert "TM" not in after.get(norm, {}).get("source", "")


def test_level_evolution_above_cap_is_locked(load_game, make_mon):
    load_game("frlg")
    assert option(run([make_mon("Wartortle", 28)]), "Blastoise")["status"] == "locked"


def test_level_evolution_at_cap_or_max_level_is_locked(load_game, make_mon):
    load_game("frlg")
    assert option(run([make_mon("Abra", 30)]), "Kadabra")["status"] == "locked"
    assert option(run([make_mon("Abra", 100)], boss=None), "Kadabra")["status"] == "locked"


def test_learnset_level_boundaries(load_game):
    load_game("frlg")
    from core.game_logic import LEARNSETS
    saved = {k: LEARNSETS[k] for k in ("Growlithe", "Arcanine")}
    try:
        LEARNSETS["Growlithe"] = [(20, "A"), (21, "B"), (30, "C"), (30, "D")]
        LEARNSETS["Arcanine"] = [(20, "E"), (19, "F"), (35, "C"), (25, "D")]
        kinds = {r["move"]: r["kind"] for r in compare_learnsets("Growlithe", "Arcanine", 20)}
    finally:
        LEARNSETS.update(saved)
    assert kinds == {"B": "lost", "C": "later", "D": "earlier", "E": "evo_only"}


def test_stat_change_matches_formula(load_game, make_mon):
    load_game("frlg")
    change = option(run([make_mon("Nidorino", 25)], bag=[("Moon Stone", 1)]), "Nidoking")["stat_change"]
    assert change["level"] == 25
    assert change["bst_gain"] > 0
    assert all(change["after"][k] - change["before"][k] == v for k, v in change["delta"].items())


# ── Stones ───────────────────────────────────────────────────────────────────

def test_scarce_stone_goes_to_one_mon(load_game, make_mon):
    load_game("frlg")
    result = run([make_mon("Nidorino", 25)], pc=[make_mon("Jigglypuff", 25)],
                 bag=[("Moon Stone", 1)])
    stone = next(s for s in result["stones"] if s["stone"] == "Moon Stone")
    assert stone["contested"] and stone["owned"] == 1
    assert [(c["species"], c["decision"]) for c in stone["claims"]] == [
        ("Nidorino", "use_owned"), ("Jigglypuff", "short")]


def test_each_mon_gets_a_single_stone(load_game, make_mon):
    load_game("frlg")
    result = run([make_mon("Eevee", 25)], bag=[("Fire Stone", 1), ("Water Stone", 1)])
    decisions = [c["decision"] for s in result["stones"] for c in s["claims"]]
    assert decisions.count("use_owned") + decisions.count("buy") == 1


def test_crystal_thunderstone_spelling(load_game, make_mon):
    load_game("crystal")
    opt = option(run([make_mon("Pikachu", 20)], bag=[("Thunderstone", 1)]), "Raichu")
    assert opt["item"] == "Thunder Stone" and opt["status"] == "ready"


# ── Endpoint ─────────────────────────────────────────────────────────────────

@pytest.fixture
def api(monkeypatch, make_mon):
    from web.api import evolution
    state = {"party": [make_mon("Eevee", 20)], "pc": [make_mon("Abra", 20)], "bag": {}, "badges": 3}
    monkeypatch.setattr(evolution, "load_state_full",
                        lambda: (state, {}, 20, None, None, None))
    app = Flask(__name__)
    app.register_blueprint(evolution.bp)
    return app.test_client(), state


@pytest.mark.parametrize("game", GAMES)
def test_endpoint(load_game, api, game):
    load_game(game)
    from core.game_logic import BOSSES
    http, _ = api
    boss = list(BOSSES)[-1]
    data = http.get("/api/evolution", query_string={"boss": boss}).get_json()
    assert data["boss_name"] == boss
    assert [m["species"] for m in data["mons"]] == ["Eevee", "Abra"]
    assert len(http.get("/api/evolution?pc=0").get_json()["mons"]) == 1


def test_endpoint_errors(load_game, api):
    load_game("frlg")
    http, state = api
    assert http.get("/api/evolution?boss=Nobody").status_code == 404
    state["party"], state["pc"] = [], []
    assert http.get("/api/evolution").status_code == 404
