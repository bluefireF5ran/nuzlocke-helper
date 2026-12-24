"""Encounter fixes and the run-wide route planner."""
import json

import pytest
from flask import Flask

import analysis.route_strategy as rs
from analysis.encounter_evaluator import _get_special_evolutions, build_hypothetical_mon
from analysis.encounter_tracker import _build_evo_families, access_before, resolve_species


class FakeEvaluator:
    """Scores species from a dict; ignores damage calcs."""

    def __init__(self, scores, bosses=("A", "B", "C")):
        self.scores, self.bosses, self.key_mon = scores, list(bosses), None

    def gain(self, species, without=None, skip=0):
        score = 0.0 if skip >= len(self.bosses) else self.scores.get(species, 0.0)
        return {"score": score, "form": species, "how": None, "answers": []}


def option(species, rates=None, stage=0, choice=False, method="wild"):
    return {"method": method, "species": species, "rates": rates or {},
            "rates_known": bool(rates) or choice, "choice": choice, "stage": stage}


def pools_for(scores, owned=()):
    return rs._Pools(FakeEvaluator(scores), {}, set(owned), 0)


def area(pools, name, options):
    value, best = pools.best(options)
    return {"route": name, "options": options, "options_now": options, "usable": options,
            "stage": 0, "value": value, "best": best, "reasons": []}


# ─── Evaluator and tracker fixes ─────────────────────────────────────────────

@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_stone_and_friendship_evolutions_are_found(game, load_game):
    load_game(game)
    stones = _get_special_evolutions("Growlithe", 60, 16)
    assert ("Arcanine", "stone") in {(e["target"], e["method"]) for e in stones}
    golbat = _get_special_evolutions("Golbat", 60, 16)
    expected = set() if game == "frlg" else {"Crobat"}  # FRLG stops at the regional dex
    assert {e["target"] for e in golbat if e["method"] == "friendship"} == expected


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_nidoran_spellings_resolve(game, load_game):
    load_game(game)
    from core.game_logic import BOSSES
    boss = next(iter(BOSSES.values()))
    families = _build_evo_families()
    for name, evolved in (("Nidoran F", "Nidorina"), ("Nidoran♀", "Nidorina"),
                          ("Nidoran-M", "Nidorino"), ("Nidoran\\sm", "Nidorino")):
        assert families.get(name, name) == families.get(evolved, evolved)
        mon = build_hypothetical_mon(name, 10, 0, [boss])
        assert mon["species"] in ("Nidoran-F", "Nidoran-M")
    assert resolve_species("Missingno") == "Missingno"


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_every_boss_has_its_own_access_point(game, load_game):
    load_game(game)
    from core.game_logic import BOSSES
    sizes = [len(access_before(b)[0]) for b in BOSSES]
    assert sizes == sorted(sizes) and sizes[0] < sizes[-1]
    assert access_before("Nobody") == ([], set())


# ─── Odds and advice ─────────────────────────────────────────────────────────

def test_odds_reroll_dupes_and_use_rates():
    pools = pools_for({}, owned={"Rattata"})
    wild = option(["Rattata", "Abra", "Oddish"], {"Rattata": 50, "Abra": 10, "Oddish": 40})
    assert pools.odds(wild) == {"Abra": 0.2, "Oddish": 0.8}
    assert pools.odds(wild, "Oddish") == {"Abra": 1.0}
    assert pools.odds(option(["Abra", "Oddish"])) == {"Abra": 0.5, "Oddish": 0.5}
    assert pools.odds(option(["Rattata"])) == {}


def test_gift_is_picked_but_wild_is_averaged():
    pools = pools_for({"Good": 10, "Bad": 0})
    assert pools.value(option(["Good", "Bad"])) == 5
    assert pools.value(option(["Good", "Bad"], choice=True)) == 10


def test_owning_a_common_family_improves_the_wanted_odds():
    pools = pools_for({"Star": 20})
    first = area(pools, "First", [option(["Common"])])
    second = area(pools, "Second", [option(["Common", "Star"], {"Common": 90, "Star": 10})])
    effects, benefit = rs._dupes_effect(first, [first, second], pools)
    assert (effects[0]["wanted_before"], effects[0]["wanted_after"]) == (0.1, 1.0)
    assert benefit == pytest.approx(18)
    # Losing the target because you already have it is shown, not penalised
    twin = area(pools, "Twin", [option(["Star"])])
    other = area(pools, "Other", [option(["Star"])])
    effects, benefit = rs._dupes_effect(twin, [twin, other], pools)
    assert effects[0]["change"] == -20 and benefit == 0


def test_advice(load_game):
    load_game("frlg")
    pools = pools_for({"Good": 10, "Great": 40, "Bad": 0}, owned={"Mine"})

    def advice(*options):
        item = area(pools, "X", list(options))
        item["options_now"] = [o for o in options if o["stage"] == 0]
        item["value"], item["best"] = pools.best(item["options_now"])
        rs._advise(item, pools, 0)
        return item["advice"], " ".join(item["reasons"])

    assert advice(option(["Good"]))[0] == "claim_now"
    assert advice(option(["Bad"]))[0] == "skip"
    assert advice(option(["Mine"]))[0] == "skip"
    # A small average still matters if it can give the only answer to a boss mon
    plain = pools.ev.gain
    pools.ev.gain = lambda sp, *a: {**plain(sp, *a), "answers": [{"boss": "A", "species": "Gengar"}]
                                    if sp == "Bad" else []}
    assert advice(option(["Bad", "Other"]))[0] == "claim_now"
    pools.ev.gain = plain
    saved, why = advice(option(["Good"]), option(["Great"], stage=1, method="surf"))
    assert saved == "save" and "Surf" in why
    # A method that opens after the planned bosses cannot justify waiting
    assert advice(option(["Good"]), option(["Great"], stage=9, method="surf"))[0] == "claim_now"


# ─── Pools built from the real data ──────────────────────────────────────────

def stages():
    from core.game_logic import ROUTE_PROGRESSION
    return {b: i for i, (b, _) in enumerate(ROUTE_PROGRESSION)}


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_areas_from_data(game, load_game):
    load_game(game)
    from analysis.encounter_tracker import key_item_stages
    items = key_item_stages()
    gifts = rs._gift_entries(stages())
    areas, _, _ = rs._collect_areas(gifts, stages(), items, {})
    methods = {o["method"] for opts in areas.values() for o in opts}
    assert {"wild", "surf", "old_rod", "good_rod", "super_rod", "gift"} <= methods
    assert "trade" not in methods and "Starter" not in areas
    for options in areas.values():
        for o in options:
            assert o["method"] not in items or o["stage"] >= items[o["method"]]
        names = [sp for o in options if o["choice"] for sp in o["species"]]
        assert len(names) == len(set(names))
    wild = [o for opts in areas.values() for o in opts if o["method"] == "wild"]
    assert sum(o["rates_known"] for o in wild) > 0.8 * len(wild)  # a few entries only list water mons


def test_gift_details(load_game):
    load_game("frlg")
    gifts = rs._gift_entries(stages())
    assert {g["area"] for g in gifts if g["species"] == "Snorlax"} == {"Route 12", "Route 16"}
    assert not [g["area"] for g in gifts if "coins" in g["area"]]
    load_game("emerald")
    gifts = {g["species"]: g for g in rs._gift_entries(stages())}
    assert gifts["Seedot"]["kind"] == "trade" and gifts["Seedot"]["gives"] == "Ralts"
    assert gifts["Anorith"]["stage"] == stages()["Norman"] + 1  # note says "after Norman"
    areas, _, _ = rs._collect_areas(list(gifts.values()), stages(), {}, {})
    assert "Chikorita" not in {s for opts in areas.values() for o in opts for s in o["species"]}


# ─── Whole plan and endpoint (real damage calc) ──────────────────────────────

@pytest.mark.parametrize("game,mons", [
    ("frlg", [("Charmander", ["Scratch", "Ember"]), ("Nidoran♀", ["Tackle"])]),
    ("emerald", [("Mudkip", ["Tackle", "Water Gun"])]),
    ("crystal", [("Totodile", ["Scratch"]), ("Nidoran♂", ["Tackle"])]),
])
def test_plan(game, mons, load_game, make_mon):
    load_game(game)
    from core.game_logic import BOSSES, ENCOUNTERS
    boss = list(BOSSES)[1]
    party = [make_mon(sp, 8, moves) for sp, moves in mons]
    skipped = next(r for r in ENCOUNTERS if r != "Starter" and r in access_before(boss)[0])
    plan = rs.plan_routes({"party": party, "pc": [], "player_otid": 1},
                          {"claimed_encounters": {skipped: ""}}, boss)
    json.dumps(plan)
    assert [b["boss"] for b in plan["bosses"]] == list(BOSSES)[1:4]
    assert skipped not in {r["route"] for r in plan["queue"]}
    assert any(r["expected"] > 0 for r in plan["queue"])
    assert all(r["reasons"] for r in plan["queue"] if r["advice"] != "locked")
    assert bool([n for n in plan["notes"] if "no rates" in n]) == (game == "crystal")  # headbutt
    last = rs.plan_routes({"party": party, "pc": []}, {}, list(BOSSES)[-1])
    assert len(last["bosses"]) == 1


def test_endpoint(monkeypatch, load_game, make_mon):
    load_game("emerald")
    import web.api.routes_plan as api
    app = Flask(__name__)
    app.register_blueprint(api.bp)
    http = app.test_client()
    state = {"party": [make_mon("Mudkip", 8, ["Tackle"])], "pc": [], "player_otid": 1}
    monkeypatch.setattr(api, "load_state_full", lambda: (state, {}, 8, None, None, "Mudkip"))
    assert http.get("/api/routes/plan").status_code == 404
    assert http.get("/api/routes/plan?boss=Nobody").status_code == 404
    data = http.get("/api/routes/plan?boss=Roxanne").get_json()
    assert data["boss_name"] == "Roxanne" and data["queue"][0]["options"][0]["species"][0]["sprite"]
    monkeypatch.setattr(api, "load_state_full",
                        lambda: ({"party": [], "pc": []}, {}, 0, None, None, None))
    assert http.get("/api/routes/plan").status_code == 404
