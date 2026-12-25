"""Gen 5 battle rules: what Black and White change and add."""
import random

import pytest

from analysis import grinding
from analysis.battle.battle_state import Status, Weather, gen5
from core.game_registry import registry
from tests.test_battle_rules import battle, mon, move, use


@pytest.fixture(autouse=True)
def _black(load_game):
    random.seed(1)
    load_game("bw")


def test_moves_come_from_the_game_itself():
    moves = registry.battle_moves()
    assert moves["Extreme Speed"]["priority"] == 2 and moves["Fake Out"]["priority"] == 3
    assert moves["Quiver Dance"]["effect"] == "EFFECT_QUIVER_DANCE"
    assert registry.battle_ai()  # the scripts are Platinum's


@pytest.mark.parametrize("name,stages", [
    ("Quiver Dance", {"spa": 1, "spd": 1, "spe": 1}), ("Shell Smash", {"def": -1, "spd": -1, "atk": 2, "spa": 2, "spe": 2}),
    ("Coil", {"atk": 1, "def": 1, "accuracy": 1}), ("Work Up", {"atk": 1, "spa": 1}), ("Growth", {"atk": 1, "spa": 1}),
])
def test_boosting_moves(name, stages):
    state = battle()
    use(state, name)
    assert {k: v for k, v in state.player.stages.items() if v} == stages
    assert not any(state.boss.stages.values())


def test_growth_doubles_in_the_sun():
    state = battle()
    state.weather, state.weather_turns = Weather.SUN, 5
    use(state, "Growth")
    assert state.player.stages["atk"] == 2


def test_flame_charge_speeds_up_its_user():
    state = battle()
    use(state, "Flame Charge", damage=10, secondary_chance=100)
    assert (state.player.stages["spe"], state.boss.stages["spe"]) == (1, 0)


def test_dragon_tail_drags_the_target_only_if_someone_can_come():
    state = battle()
    use(state, "Dragon Tail", damage=10, accuracy=0)
    assert state.dragged is None
    state.boss_party.append(mon(boss=True))
    use(state, "Dragon Tail", damage=10, accuracy=0)
    assert state.dragged is state.boss


def test_venoshock_and_hex_double_on_a_status():
    state = battle()
    factor = lambda name: gen5.power_factor(state, state.player, state.boss, move(name))
    assert factor("Venoshock") == factor("Hex") == 1
    state.boss.status = Status.BURN
    assert (factor("Venoshock"), factor("Hex")) == (1, 2)
    state.boss.status = Status.POISON
    assert factor("Venoshock") == 2


def test_retaliate_after_an_ally_falls():
    state = battle()
    state.turn, state.player_side.fell_on = 5, 4
    assert gen5.power_factor(state, state.player, state.boss, move("Retaliate")) == 2
    state.turn = 6
    assert gen5.power_factor(state, state.player, state.boss, move("Retaliate")) == 1


def test_sturdy_survives_from_full_hp():
    state = battle()
    state.boss.ability = "Sturdy"
    use(state, "Tackle", damage=500, accuracy=0)
    assert state.boss.hp == 1
    use(state, "Tackle", damage=500, accuracy=0)
    assert not state.boss.alive


def test_moxie_and_justified():
    state = battle()
    state.player.ability, state.boss.ability = "Moxie", "Justified"
    use(state, "Bite", damage=10, accuracy=0, secondary_chance=0)
    assert (state.player.stages["atk"], state.boss.stages["atk"]) == (0, 1)
    use(state, "Bite", damage=500, accuracy=0, secondary_chance=0)
    assert state.player.stages["atk"] == 1


@pytest.mark.parametrize("ability,name,stat", [
    ("Sap Sipper", "Energy Ball", "atk"), ("Lightningrod", "Thunderbolt", "spa"), ("Storm Drain", "Surf", "spa")])
def test_abilities_that_draw_a_type_in(ability, name, stat):
    state = battle()
    state.boss.ability = ability
    use(state, name, damage=50, accuracy=0)
    assert state.boss.hp == 200 and state.boss.stages[stat] == 1


def test_teravolt_goes_through_them():
    state = battle()
    state.player.ability, state.boss.ability = "Teravolt", "Lightningrod"
    use(state, "Thunderbolt", damage=50, accuracy=0, secondary_chance=0)
    assert state.boss.hp < 200


def test_defiant_only_against_the_opponent():
    state = battle()
    state.boss.ability = "Defiant"
    use(state, "Leer")
    assert (state.boss.stages["def"], state.boss.stages["atk"]) == (-1, 2)
    state.apply_stat_change(state.boss, "spe", -1, source=state.boss)
    assert state.boss.stages["atk"] == 2


def test_mummy_and_iron_barbs_need_contact():
    state = battle()
    state.boss.ability = "Mummy"
    use(state, "Surf", damage=5, accuracy=0)
    assert state.player.ability != "Mummy"
    use(state, "Tackle", damage=5, accuracy=0)
    assert state.player.ability == "Mummy"
    state.boss.ability, hp = "Iron Barbs", state.player.hp
    use(state, "Tackle", damage=5, accuracy=0)
    assert state.player.hp == hp - state.player.max_hp // 8


def test_sheer_force_gives_up_the_effect_but_not_the_cost():
    state = battle()
    state.player.ability = "Sheer Force"
    use(state, "Flamethrower", damage=5, accuracy=0, secondary_chance=100)
    assert state.boss.status == Status.NONE
    use(state, "Superpower", damage=5, accuracy=0)
    assert state.player.stages["atk"] == -1


def test_prankster_moves_first_with_status_moves_only():
    state = battle()
    state.player.ability = "Prankster"
    assert state.priority(state.player, move("Growl")) == 1
    assert state.priority(state.player, move("Tackle", 10)) == 0


def test_regenerator_and_sleep_when_switching_out():
    state = battle()
    out = state.boss
    out.ability, out.hp = "Regenerator", 50
    out.status, out.sleep_turns, out.sleep_total = Status.SLEEP, 1, 4
    state.send_out(mon(boss=True))
    assert out.hp == 50 + out.max_hp // 3 and out.sleep_turns == 4


def test_gem_is_used_up_and_balloon_pops():
    state = battle()
    state.player.item, state.boss.item = "Normal Gem", "Air Balloon"
    use(state, "Tackle", damage=5, accuracy=0)
    assert not state.player.item and not state.boss.item


def test_rocky_helmet_hurts_on_contact():
    state = battle()
    state.boss.item = "Rocky Helmet"
    use(state, "Tackle", damage=5, accuracy=0)
    assert state.player.hp == 200 - 200 // 6


def test_unnerve_stops_berries():
    state = battle()
    assert gen5.can_eat(state, state.player)
    state.boss.ability = "Unnerve"
    assert not gen5.can_eat(state, state.player)


def test_exp_depends_on_the_level_of_the_winner():
    same, low, high = (grinding.exp_gain(100, 20, own_level=n) for n in (20, 10, 30))
    assert same == 401 and high < same < low
    assert grinding.exp_gain(100, 20, trainer=True, own_level=20) == 601


def test_version_tells_the_final_dragon(client, load_game):
    from bridge.smogon_bridge_client import build_smogon_boss_team
    from web.helpers import game_look
    client.post("/api/switch_game", json={"game_id": "bw"})
    for version, title, dragon in (("black", "Pokemon Black", "Reshiram"), ("white", "Pokemon White", "Zekrom")):
        client.post("/api/set_version", json={"version": version})
        assert game_look() == (title, dragon.lower())
        team = [m["species"] for m in build_smogon_boss_team(registry.bosses()["N"], "Snivy")]
        assert len(team) == 6 and ("Zekrom" in team, "Reshiram" in team) == (version == "black", version == "white")
