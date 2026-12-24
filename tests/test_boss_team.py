"""Boss teams, badge boosts and Gen 2 stats, checked against the games' data."""
import shutil

import pytest

STATS = ("HP", "Atk", "Def", "SpA", "SpD", "Spd")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node for the damage bridge")


def boss(name):
    from core.game_registry import registry
    return registry.bosses()[name]


def test_iv_zero_is_not_read_as_31(load_game):
    load_game("frlg")
    from core.boss_team import mon_ivs
    assert set(mon_ivs({"iv": 0}).values()) == {0}
    assert set(mon_ivs({"iv": 250}).values()) == {30}
    assert set(mon_ivs({}).values()) == {31}


def test_crystal_dvs_give_the_hp_dv(load_game):
    load_game("crystal")
    from core.boss_team import mon_ivs
    # Odd DVs set the bits of the HP DV: atk 8, def 4, speed 2, special 1
    ivs = mon_ivs({}, {"dvs": {"atk": 9, "def": 10, "spe": 7, "spc": 7}})
    assert ivs == {"HP": 22, "Atk": 18, "Def": 20, "SpA": 14, "SpD": 14, "Spd": 14}


def test_only_the_real_rival_team_is_used(load_game):
    load_game("frlg")
    from bridge.smogon_bridge_client import build_smogon_boss_team
    team = [m["species"] for m in build_smogon_boss_team(boss("Rival - Cerulean City"), "Squirtle")]
    assert "Ivysaur" in team or "Bulbasaur" in team
    assert not {"Charmander", "Charmeleon", "Squirtle", "Wartortle"} & set(team)


@pytest.mark.parametrize("game,name,copies", [
    ("crystal", "Clair", "Dragonair"), ("emerald", "Roxanne", "Geodude")])
def test_repeated_boss_mons_have_their_own_key(load_game, game, name, copies):
    load_game(game)
    from bridge.smogon_bridge_client import build_smogon_boss_team
    from core.boss_team import mon_key
    team = build_smogon_boss_team(boss(name), None)
    keys = [mon_key(m) for m in team]
    assert len(set(keys)) == len(team)
    assert sum(m["species"] == copies for m in team) > 1  # the name itself is unchanged


@pytest.mark.parametrize("game,name,stats", [
    ("frlg", "Brock", None), ("frlg", "Misty", ["Atk"]), ("frlg", "Champion", ["Atk", "Spd", "Def", "SpA", "SpD"]),
    ("emerald", "Wattson", ["Atk"]), ("crystal", "Bugsy", ["Atk"])])
def test_badge_boosts_follow_the_boss_order(load_game, game, name, stats):
    load_game(game)
    assert (boss(name).get("player_boosts") or {}).get("stats") == stats


def fight(party_mon, team):
    from bridge.smogon_bridge_client import call_smogon_bridge
    result = call_smogon_bridge({"mode": "batch", "party": [party_mon], "boss_team": team})
    return result["matchups"][party_mon["species"]]


@needs_node
def test_bridge_uses_stat_experience_and_badges_in_gen_2(load_game):
    load_game("crystal")
    from core.gen_mechanics import GEN
    from core.pokemon_data import SPECIES_DATA
    foe = {"species": "Kingdra", "level": 40, "moves": ["Surf"], "ivs": {**dict.fromkeys(STATS, 14), "HP": 30},
           "evs": dict.fromkeys(STATS, 0), "nature": "Hardy", "ability": "", "item": ""}
    mon = {"species": "Typhlosion", "level": 40, "moves": ["Swift", "Flamethrower"], "nature": "Hardy", "ability": "",
           "item": "", "ivs": dict.fromkeys(STATS, 30), "evs": dict.fromkeys(STATS, 10000)}
    plain = fight(mon, [foe])["Kingdra_Lv40"]
    assert plain["boss_hp"] == GEN.calc_stat(SPECIES_DATA["Kingdra"][1][0], 30, 0, 40, is_hp=True)
    assert plain["player_hp"] == GEN.calc_stat(SPECIES_DATA["Typhlosion"][1][0], 30, 10000, 40, is_hp=True)
    boosts = {"mult": 1.125, "stats": ["Spd"], "types": ["Normal"]}
    boosted = fight(mon, [{**foe, "player_boosts": boosts}])["Kingdra_Lv40"]
    assert boosted["player_speed"] == plain["player_speed"] + plain["player_speed"] // 8
    assert boosted["boss_speed"] == plain["boss_speed"]
    was, now = ({o["move"]: o["damage_range"] for o in m["outgoing"]} for m in (plain, boosted))
    assert now["Swift"] == [d + d // 8 for d in was["Swift"]]
    assert now["Flamethrower"] == was["Flamethrower"]


@needs_node
def test_bridge_understands_the_games_item_names(load_game):
    load_game("frlg")
    foe = {"species": "Machop", "level": 20, "moves": ["Low Kick"], "ivs": {}, "evs": {},
           "nature": "Hardy", "ability": "Guts", "item": ""}
    mon = {"species": "Kadabra", "level": 20, "moves": ["Confusion"], "ivs": {}, "evs": {},
           "nature": "Hardy", "ability": "Synchronize", "item": ""}
    hits = {item: fight({**mon, "item": item}, [foe])["Machop_Lv20"]["outgoing"][0]["damage_range"][1]
            for item in ("", "TwistedSpoon", "Twisted Spoon")}
    assert hits["TwistedSpoon"] == hits["Twisted Spoon"] > hits[""]


def test_post_game_tutors_and_tms_are_not_offered(load_game):
    from core.game_registry import registry
    for game, late in (("emerald", {"Ice Punch", "Rock Slide", "Swords Dance"}), ("frlg", {"Swords Dance", "Body Slam"})):
        load_game(game)
        assert not late & {t["move"] for t in registry.move_tutors() if t["badge_req"] <= 8}
    load_game("crystal")
    assert not [t for t in registry.move_tutors() if t["badge_req"] <= 8]


def test_route_trainers_and_gifts_use_known_names(load_game):
    from core.game_registry import registry
    for game in ("frlg", "emerald", "crystal"):
        load_game(game)
        species, bosses = registry.species(), registry.bosses()
        for section in registry.gauntlets().values():
            assert all(name in species for _, team in section["trainers"] for name, _ in team)
        for gift in registry.gifts():
            assert gift["when"] in bosses
            assert gift["pokemon"] in species or gift["pokemon"] in ("Starter", "Odd Egg", "Red Gyarados")
