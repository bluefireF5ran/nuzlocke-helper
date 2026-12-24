"""Pre-boss queue, switch-in table and next-boss selection."""
import pytest

from analysis.boss_queue import (
    build_boss_queue, exp_alerts, level_up_moves, machine_sources, status_answers,
)
from analysis.matchup_eval import best_duel, crit_can_ko, duel, roster_entries
from analysis.switch_in import build_switch_table


def matchup(out=(30, 36), incoming=(20, 24), hp=60, boss_hp=60, faster=True, **flags):
    return {"player_hp": hp, "boss_hp": boss_hp, "player_faster": faster,
            "outgoing": [{"move": "Tackle", "damage_range": list(out), **flags}],
            "worst_incoming": {"move": "Pound", "damage_range": list(incoming)} if incoming else None}


def test_duel_outcomes():
    assert duel(matchup(), "Tackle") == {"status": "safe", "hp_left": 36, "turns": 2}
    # Slower: takes both hits, 60 - 2*24
    assert duel(matchup(faster=False), "Tackle")["hp_left"] == 12
    # Needs three hits on worst rolls, two on best ones
    assert duel(matchup(out=(29, 31), incoming=(20, 30), faster=False), "Tackle")["status"] == "risky"
    assert duel(matchup(incoming=(70, 80), faster=False), "Tackle")["status"] == "loses"
    assert duel(matchup(incoming=None), "Tackle")["hp_left"] == 60


def test_duel_flags():
    assert duel(matchup(two_turn=True), "Tackle")["turns"] == 4
    assert duel(matchup(self_ko=True), "Tackle")["status"] == "loses"
    assert duel(matchup(variable=True), "Tackle")["status"] == "risky"
    assert duel(matchup(), "Unknown Move")["status"] == "loses"


def test_unusable_moves_are_never_the_answer():
    m = matchup()
    m["outgoing"][0]["move"] = "Focus Punch"
    assert best_duel(m, ["Focus Punch"])[0] is None


def test_crit_flag():
    assert crit_can_ko(matchup(incoming=(20, 30)))
    assert not crit_can_ko(matchup(incoming=(20, 29)))


def test_two_of_a_species_get_different_keys(make_mon):
    keys = [e["key"] for e in roster_entries([make_mon("Zubat", 5), make_mon("Zubat", 9)],
                                             [make_mon("Zubat", 7), make_mon("Abra", 7, is_egg=True)])]
    assert keys == ["Zubat", "Zubat #2", "Zubat #3"]


def test_level_up_moves_follow_the_evolution(load_game):
    load_game("frlg")
    learned = level_up_moves("Charmander", 15, 20)
    assert all(sp == "Charmeleon" for _lvl, _mv, sp in learned)
    assert level_up_moves("Charmander", 20, 20) == []


@pytest.mark.parametrize("game,code", [("frlg", "TM13"), ("crystal", "TM02")])
def test_machine_sources(load_game, game, code):
    load_game(game)
    from core.game_logic import TMS
    move = next(i["move"] for k, i in TMS.items() if k.split(" ")[0] == code)
    owned = machine_sources({"tmhms": [(code, 2)]}, 0, {})
    assert owned[move]["source"] == "bag" and owned[move]["uses"] >= 2
    assert move not in machine_sources({}, 0, {})  # not in the bag, no badges
    assert not [m for m, i in machine_sources({}, 16, {}).items() if i["label"].startswith("HM")]


def test_used_single_use_tm_is_not_offered_again(load_game):
    load_game("frlg")
    from core.game_logic import TMS
    key, info = next((k, i) for k, i in TMS.items()
                     if not i["renewable"] and k.startswith("TM") and i["badge_req"] <= 8)
    assert info["move"] in machine_sources({}, 8, {})
    left = machine_sources({}, 8, {key: "Nidoking"})
    assert left.get(info["move"], {}).get("source") != "obtain"


def test_status_answers(load_game, make_mon):
    load_game("frlg")
    entries = roster_entries([make_mon("Geodude"), make_mon("Hypno", ability="Insomnia"),
                              make_mon("Grimer")])
    boss = [{"species": "X", "moves": ["Thunder Wave", "Hypnosis", "Toxic", "Tackle"]}]
    rows = {r["move"]: r["answers"] for r in status_answers(entries, boss)}
    assert rows == {"Thunder Wave": ["Geodude"], "Hypnosis": ["Hypno"], "Toxic": ["Grimer"]}


def test_exp_alerts(load_game, make_mon):
    load_game("frlg")
    from core.game_logic import LEARNSETS
    from core.mechanics import exp_for_level
    lvl, move = next((l, m) for l, m in LEARNSETS["Pidgey"] if 5 < l < 18)
    soon = make_mon("Pidgey", lvl - 1, exp=exp_for_level("Pidgey", lvl) - 10)
    full = make_mon("Rattata", 20, exp=exp_for_level("Rattata", 21) - 5)
    alerts = exp_alerts(roster_entries([soon, full]), 20)
    assert {"kind": "learns_soon", "mon": "Pidgey", "level": lvl, "move": move, "exp": 10} in alerts
    assert {"kind": "near_cap", "mon": "Rattata", "level": 20, "exp": 5} in alerts


def _queue(party, boss, pc=(), **kw):
    from core.game_logic import BOSSES
    return build_boss_queue(party, list(pc), boss, BOSSES[boss], "Charmander",
                            kw.pop("badges", 0), **kw)


def test_queue_boxes_over_cap_and_swaps_in_the_answer(load_game, make_mon):
    load_game("frlg")
    party = [make_mon("Mewtwo", 70, ["Psychic"]), make_mon("Rattata", 12, ["Tackle"])]
    result = _queue(party, "Brock", pc=[make_mon("Squirtle", 12, ["Water Gun", "Tackle"])])
    kinds = [a["kind"] for a in result["actions"]]
    assert kinds[0] == "box" and "swap" in kinds and kinds[-1] == "lead"
    assert "Mewtwo" not in result["party_after"]
    assert result["actions"][-1]["mon"] == "Squirtle"
    assert result["score_after"]["total"] > result["score_now"]["total"]
    assert [a["step"] for a in result["actions"]] == list(range(1, len(kinds) + 1))


def test_queue_never_forgets_an_hm_and_spends_each_tm_once(load_game, make_mon):
    load_game("frlg")
    party = [make_mon(sp, 24, ["Cut", "Tackle", "Growl", "Leer"]) for sp in ("Nidoking", "Nidoqueen")]
    result = _queue(party, "Lt. Surge", badges=2, bag={"tmhms": [("TM28", 1)]})
    taught = [a for a in result["actions"] if a["kind"] == "teach"]
    assert taught and all(a["forget"] != "Cut" for a in taught)
    digs = [a for a in taught if a["move"] == "Dig" and a["source"] == "bag"]
    assert len(digs) <= 1


def test_empty_usable_team(load_game, make_mon):
    load_game("frlg")
    result = _queue([make_mon("Mewtwo", 70, ["Psychic"])], "Brock")
    assert result["score_after"]["parts"]["matchups"] == 0
    assert len(result["unanswered"]) == len(result["matchups_after"])


def test_switch_table(load_game, make_mon):
    load_game("frlg")
    from core.game_logic import BOSSES
    party = [make_mon("Geodude", 24, ["Magnitude"]), make_mon("Gyarados", 24, ["Tackle"])]
    table = build_switch_table(party, [], "Lt. Surge", BOSSES["Lt. Surge"], "Charmander")
    for boss in table["bosses"]:
        for row in boss["rows"]:
            assert 0 <= row["entry_pct"][0] <= row["entry_pct"][1]
            assert (row["entry_pct"][1] >= 100) == (row["verdict"] == "dies") or row["entry_pct"][1] == 100
    assert build_switch_table([], [], "Brock", BOSSES["Brock"], "")["bosses"][0]["rows"] == []


@pytest.mark.parametrize("game,level,badges,expected", [
    ("crystal", 20, 3, "Silver - Burned tower"), ("crystal", 20, 0, "Whitney"),
    ("frlg", 5, 0, "Rival - Oak's Lab"), ("frlg", 24, 3, "Rival - Pokemon Tower"),
    ("frlg", 100, 8, None), ("emerald", 7, 0, "Roxanne"),
])
def test_next_boss_uses_badges(load_game, game, level, badges, expected):
    load_game(game)
    from core.game_logic import get_next_boss
    assert get_next_boss(level, badges)[0] == expected


@pytest.mark.parametrize("game", ["frlg", "emerald", "crystal"])
def test_progression_and_bosses_agree(load_game, game):
    load_game(game)
    from core.game_logic import BOSSES, ROUTE_PROGRESSION
    assert [b for b, _ in ROUTE_PROGRESSION] == list(BOSSES)


def test_endpoints_without_a_save(client):
    for url in ("/api/boss_queue", "/api/switch_in"):
        assert client.get(url).status_code == 404
        assert client.get(url, query_string={"boss": "Nobody"}).status_code == 404
