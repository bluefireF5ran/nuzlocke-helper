"""Gen 4 battle rules and enemy AI, checked against the decompiled Platinum."""
import random

import pytest

from analysis.battle import ai_scripts
from analysis.battle.ai_scripts import gen3, gen4
from analysis.battle.battle_state import Status, Weather
from core.game_registry import GameRegistry, registry
from tests.test_battle_rules import battle, mon, move, use


@pytest.fixture(autouse=True)
def _platinum(load_game):
    random.seed(1)
    load_game("platinum")


# ── Data ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("before", ["emerald", "crystal", None])
@pytest.mark.parametrize("game", ["dp", "platinum", "hgss"])
def test_gen4_scripts_load_whatever_was_loaded_before(before, game):
    reg = GameRegistry()
    if before:
        reg.load(before)
    reg.load(game)
    assert "fling" in reg.battle_ai() and "Stealth Rock" in reg.battle_moves()
    reg.load("emerald")
    assert "fling" not in reg.battle_ai()


# ── Moves ────────────────────────────────────────────────────────────────

def test_stealth_rock_hurts_by_type(load_game):
    state = battle()
    use(state, "Stealth Rock")
    assert state.boss_side.stealth_rock
    for types, lost in ((["Fire", "Flying"], 100), (["Normal"], 25), (["Fighting"], 12)):
        entering = mon(types=types, boss=True)
        state.send_out(entering)
        assert 200 - entering.hp == lost, types


def test_toxic_spikes_poison_and_poison_types_remove_them():
    state = battle()
    use(state, "Toxic Spikes")
    use(state, "Toxic Spikes")
    flier, walker = mon(types=["Flying"], boss=True), mon(types=["Normal"], boss=True)
    state.send_out(flier)
    assert flier.status == Status.NONE
    state.send_out(walker)
    assert walker.status == Status.TOXIC
    state.send_out(mon(types=["Poison"], boss=True))
    assert state.boss_side.toxic_spikes == 0


def test_sucker_punch_needs_an_attack_to_come():
    state = battle()
    state.pending = {id(state.boss): move("Growl")}
    use(state, "Sucker Punch", damage=50)
    assert state.boss.hp == 200
    state.pending = {id(state.boss): move("Tackle", 10)}
    use(state, "Sucker Punch", damage=50)
    assert state.boss.hp < 200


def test_hammer_arm_slows_its_user_and_rock_tomb_the_target():
    state = battle()
    use(state, "Hammer Arm", damage=10)
    assert (state.player.stages["spe"], state.boss.stages["spe"]) == (-1, 0)
    use(state, "Rock Tomb", damage=10, secondary_chance=100)
    assert (state.player.stages["spe"], state.boss.stages["spe"]) == (-1, -1)


def test_trick_room_turns_the_order_around():
    state = battle()
    state.boss.stats = {**state.boss.stats, "spe": 200}
    assert state.speed_rank(state.boss) > state.speed_rank(state.player)
    use(state, "Trick Room")
    assert state.speed_rank(state.boss) < state.speed_rank(state.player)
    for _ in range(5):
        state.process_end_of_turn()
    assert state.trick_room_turns == 0


def test_tailwind_lasts_three_turns():
    state = battle()
    before = state.speed_of(state.player)
    use(state, "Tailwind")
    assert state.speed_of(state.player) == 2 * before
    for _ in range(3):
        state.process_end_of_turn()
    assert state.speed_of(state.player) == before


def test_roost_takes_flying_away_until_the_turn_ends():
    state = battle(player=mon(types=("Normal", "Flying")))
    state.player.hp = 50
    use(state, "Roost")
    assert state.player.hp == 150 and state.player.types == ["Normal"]
    state.process_end_of_turn()
    assert state.player.types == ["Normal", "Flying"]


# ── Abilities and items ──────────────────────────────────────────────────

def test_mold_breaker_ignores_levitate_only_while_it_attacks():
    state = battle(player=mon(ability="Mold Breaker"), boss=mon(boss=True, ability="Levitate"))
    use(state, "Earthquake", damage=50)
    assert state.boss.hp < 200 and state.boss.ability == "Levitate"
    state = battle(boss=mon(boss=True, ability="Levitate"))
    use(state, "Earthquake", damage=50)
    assert state.boss.hp == 200


def test_motor_drive_absorbs_electric_moves():
    state = battle(boss=mon(boss=True, ability="Motor Drive"))
    use(state, "Thunderbolt", damage=50)
    assert state.boss.hp == 200 and state.boss.stages["spe"] == 1


def test_focus_sash_works_once_and_from_full_health():
    state = battle(boss=mon(boss=True, item="Focus Sash"))
    use(state, "Tackle", damage=500)
    assert state.boss.hp == 1 and not state.boss.item


def test_sitrus_berry_heals_a_quarter_at_once():
    state = battle(boss=mon(boss=True, item="Sitrus Berry"))
    state.boss.hp = 101
    use(state, "Seismic Toss", damage=20)
    assert not state.boss.item and state.boss.hp > 101 - 100


def test_life_orb_costs_a_tenth():
    state = battle(player=mon(item="Life Orb"))
    use(state, "Tackle", damage=50)
    assert state.player.hp == 180


def test_no_guard_always_hits_both_ways():
    state = battle(player=mon(ability="No Guard"))
    weak = {**move("Dynamic Punch"), "accuracy": 50}
    assert state.hit_chance(state.player, state.boss, weak) == 1
    assert state.hit_chance(state.boss, state.player, weak) == 1


def test_snow_warning_brings_hail_and_blizzard_never_misses():
    state = battle(player=mon(ability="Snow Warning"))
    state.entry_abilities(state.player)
    assert state.weather == Weather.HAIL
    assert state.hit_chance(state.player, state.boss, move("Blizzard")) == 1


# ── Enemy AI ─────────────────────────────────────────────────────────────

def test_each_generation_uses_its_own_scripts(load_game):
    assert ai_scripts.gen4 is gen4 and isinstance(gen3._load(), gen4.Scripts)
    load_game("emerald")
    assert not isinstance(gen3._load(), gen4.Scripts)


def test_every_boss_move_of_gen4_can_be_used(load_game):
    for game in ("dp", "platinum", "hgss"):
        load_game(game)
        names = {m for boss in registry.bosses().values() for p in boss["pokemon"] for m in p["moves"]}
        missing = names - set(registry.battle_moves())
        assert not missing
        for name in sorted(names):
            state = battle(bench=[mon(boss=True)])
            use(state, name, damage=10)
            state.process_end_of_turn()


# ── Game data ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("game", ["dp", "platinum", "hgss"])
def test_encounter_rates_add_up_and_every_species_exists(load_game, game):
    load_game(game)
    from core.game_data import ENCOUNTERS, SPECIES_DATA, WATER_ENCOUNTERS
    for book in (ENCOUNTERS, WATER_ENCOUNTERS):
        for place, entry in book.items():
            for key, value in entry.items():
                if key.endswith("_rates"):
                    only = {s for k, v in entry.items() if k.startswith(("ss_only", "p_only")) for s in v}
                    total = sum(rate for s, rate in value.items() if s not in only)
                    assert total == pytest.approx(100, abs=1), (place, key)
                elif isinstance(value, list) and key != "rates_vary":
                    assert set(value) <= set(SPECIES_DATA), (place, key)
    assert {r for _, routes in registry.route_progression() for r in routes} - set(ENCOUNTERS) <= {"Pokémon League", "Indigo Plateau"}
