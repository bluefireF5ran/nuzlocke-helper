"""Battle rules and enemy AI, checked against the decompiled games."""
import random
from collections import Counter

import pytest

from analysis.battle import ai_scripts
from analysis.battle.ai_scripts import crystal, gen3, trainer_crystal, trainer_gen3
from analysis.battle.battle_state import BattleState, FighterState, Status, Weather
from analysis.battle.battle_state import effects
from analysis.battle.monte_carlo._core import _simulate_one_battle
from core.game_registry import registry

STATS = dict.fromkeys(("atk", "def", "spa", "spd", "spe"), 100)


@pytest.fixture(autouse=True)
def _seed():
    random.seed(1)


def move(name, damage=0, **extra):
    """A move with the data of the active game and a fixed damage."""
    data = registry.battle_moves()[name]
    return {"name": name, "ai_effect": data["effect"], "contact": False, "hits": 1, "immune": False,
            "category": ai_scripts.move_category(data["type"]), "damage_min": damage, "damage_max": damage,
            **data, **extra}


def mon(species="Mew", types=("Psychic",), hp=200, moves=(), boss=False, **extra):
    extra.setdefault("stats", dict(STATS))
    return FighterState(species=species, types=list(types), max_hp=hp, hp=hp, moves=list(moves),
                        is_boss=boss, **extra)


def battle(player=None, boss=None, bench=()):
    player, boss = player or mon(), boss or mon(boss=True)
    for m in (boss, *bench):
        m.is_boss = True
    return BattleState(player=player, boss=boss, player_party=[player], boss_party=[boss, *bench], turn=1)


def use(state, name, by="player", damage=0, **extra):
    """Use a move that always hits, without critical hits."""
    state.check_crit = lambda *_: False
    state.take_turn(getattr(state, by), move(name, damage, **{"accuracy": 0, **extra}))


def turns_lost_to_sleep(tries=600):
    lost = Counter()
    for _ in range(tries):
        state = battle()
        effects.try_inflict_status(state, state.boss, Status.SLEEP)
        turns = 0
        while not state.check_can_move(state.boss):
            turns += 1
        lost[turns] += 1
    return min(lost), max(lost)


# ── Moves ────────────────────────────────────────────────────────────────

def test_explosion_faints_its_user_even_if_it_is_blocked(load_game):
    load_game("frlg")
    state = battle()
    state.boss.protect = True
    use(state, "Explosion", damage=150)
    assert state.player.hp == 0 and state.boss.hp == 200


def test_recover_heals_half_and_rest_everything(load_game):
    load_game("emerald")
    state = battle()
    state.player.hp = 10
    use(state, "Recover")
    assert state.player.hp == 110
    use(state, "Rest")
    assert state.player.hp == 200 and state.player.status == Status.SLEEP
    assert [state.check_can_move(state.player) for _ in range(3)] == [False, False, True]


def test_fixed_damage_ignores_stat_stages(load_game):
    load_game("frlg")
    state = battle()
    state.player.stages["atk"] = 6
    use(state, "Seismic Toss", damage=50)
    assert state.boss.hp == 150
    use(state, "Tackle", damage=20)
    assert state.boss.hp == 150 - 80


def test_multi_hit_damage_is_not_counted_twice(load_game):
    load_game("frlg")
    state = battle()
    use(state, "Double Kick", damage=40, hits=2)
    assert state.boss.hp == 160


def test_protect_blocks_the_opponent_and_fails_for_the_last_to_move(load_game):
    load_game("emerald")
    state = battle()
    use(state, "Protect")
    use(state, "Tackle", by="boss", damage=50)
    assert state.player.hp == 200
    state.process_end_of_turn()
    state.acted_first = state.boss
    use(state, "Protect")
    assert not state.player.protect


def test_substitute_takes_the_damage_and_stops_status(load_game):
    load_game("emerald")
    state = battle()
    use(state, "Substitute")
    assert (state.player.hp, state.player.substitute_hp) == (150, 50)
    use(state, "Toxic", by="boss")
    use(state, "Tackle", by="boss", damage=80)
    assert (state.player.hp, state.player.substitute_hp, state.player.status) == (150, 0, Status.NONE)


def test_toxic_grows_and_starts_again_after_switching(load_game):
    load_game("emerald")
    state = battle(player=mon(hp=160))
    use(state, "Toxic", by="boss")
    for left in (150, 130, 100):
        state.process_end_of_turn()
        assert state.player.hp == left
    state.send_out(state.player)
    state.process_end_of_turn()
    assert state.player.hp == 90


def test_crystal_turns_bad_poison_into_poison_on_switching(load_game):
    load_game("crystal")
    state = battle()
    effects.try_inflict_status(state, state.player, Status.TOXIC)
    state.send_out(state.player)
    assert state.player.status == Status.POISON


def test_solar_beam_and_hyper_beam_take_two_turns(load_game):
    load_game("frlg")
    state = battle()
    use(state, "Solar Beam", damage=50)
    assert state.boss.hp == 200
    use(state, "Tackle", damage=10)  # it is locked into Solar Beam
    assert state.boss.hp == 150
    use(state, "Hyper Beam", damage=50)
    use(state, "Tackle", damage=10)
    assert state.boss.hp == 100
    state.weather = Weather.SUN
    use(state, "Solar Beam", damage=50)
    assert state.boss.hp == 50


def test_ohko_moves_need_the_level(load_game):
    load_game("frlg")
    state = battle(boss=mon(level=51))
    assert not any(state._lands(state.player, state.boss, move("Fissure")) for _ in range(200))
    state.player.level = 60
    hits = sum(state._lands(state.player, state.boss, move("Fissure")) for _ in range(2000))
    assert 700 < hits < 860  # 30 + 9 %


def test_perish_song_counts_three_turns(load_game):
    load_game("emerald")
    state = battle()
    use(state, "Perish Song", by="boss")
    for alive in (True, True, True, False):
        state.process_end_of_turn()
        assert state.player.alive == alive


def test_abilities_absorb_moves(load_game):
    load_game("emerald")
    state = battle(boss=mon(ability="Volt Absorb"))
    state.boss.hp = 100
    use(state, "Thunderbolt", damage=90)
    assert state.boss.hp == 150 and state.boss.ability_known
    state = battle(boss=mon(ability="Flash Fire"))
    use(state, "Ember", damage=30)
    assert state.boss.hp == 200 and state.boss.flash_fire and not state.player.flash_fire


def test_truant_acts_every_other_turn(load_game):
    load_game("emerald")
    state = battle(boss=mon(ability="Truant"))
    acted = []
    for _ in range(4):
        acted.append(state.check_can_move(state.boss))
        state.process_end_of_turn()
    assert acted == [True, False, True, False]


@pytest.mark.parametrize("game, expected", [("emerald", (1, 4)), ("crystal", (1, 6))])
def test_sleep_length(load_game, game, expected):
    load_game(game)
    assert turns_lost_to_sleep() == expected


def test_crystal_enemy_status_moves_fail_a_quarter_more(load_game):
    load_game("crystal")
    state = battle()
    toxic = move("Toxic", accuracy=0)
    boss = sum(state._lands(state.boss, state.player, toxic) for _ in range(2000))
    assert 1420 < boss < 1580
    assert all(state._lands(state.player, state.boss, toxic) for _ in range(200))


def test_crystal_poison_hurts_after_each_move(load_game):
    load_game("crystal")
    state = battle()
    effects.try_inflict_status(state, state.player, Status.POISON)
    state.process_end_of_turn()
    assert state.player.hp == 200
    state.after_action(state.player)
    assert state.player.hp == 175


def test_baton_pass_hands_over_the_boosts(load_game):
    load_game("emerald")
    other = mon("Blaziken", boss=True)
    state = battle(bench=[other])
    state.boss.stages["spe"] = 2
    use(state, "Baton Pass", by="boss")
    assert state.passing is state.boss
    state.send_out(other, mid_turn=True)
    assert state.boss is other and other.stages["spe"] == 2 and state.boss_party[0].stages["spe"] == 0


# ── Gen 3 AI ─────────────────────────────────────────────────────────────

def chosen(state, flags=7, tries=60):
    names = Counter()
    for _ in range(tries):
        options = ai_scripts.predict_move(flags, state.boss.moves, state)
        names[ai_scripts.sample(options)["name"]] += 1
    return set(names)


@pytest.mark.parametrize("game", ["frlg", "emerald"])
def test_every_script_runs_for_every_move(load_game, game):
    load_game(game)
    state = battle(boss=mon(moves=[move("Tackle", 20)]))
    scripts = gen3.Scripts(game, registry.battle_ai())
    for name in registry.battle_moves():
        # Resolving a path fails on any instruction or label that is missing
        scripts.scores((1 << 10) - 1, [move(name, 20)], state, [True])


@pytest.mark.parametrize("game", ["frlg", "emerald"])
def test_ai_takes_the_ko_and_avoids_useless_moves(load_game, game):
    load_game(game)
    state = battle(boss=mon(moves=[move("Tackle", 30), move("Thunderbolt", 90), move("Thunder Wave")]))
    state.player.hp = 60
    assert chosen(state) == {"Thunderbolt"}
    state.player.hp, state.player.status = 200, Status.BURN
    assert "Thunder Wave" not in chosen(state)


def test_ai_only_avoids_an_ability_it_can_know(load_game):
    load_game("emerald")
    moves = [move("Tackle", 30), move("Thunderbolt")]
    # Lanturn may have Volt Absorb or Illuminate: the AI guesses until it sees it
    state = battle(player=mon("Lanturn", ("Normal",), ability="Volt Absorb"), boss=mon(moves=moves))
    assert "Thunderbolt" in chosen(state, tries=200)
    state.player.ability_known = True
    assert chosen(state, tries=200) == {"Tackle"}


def test_ai_type_values(load_game):
    load_game("frlg")
    scripts = gen3.Scripts("frlg", registry.battle_ai())
    assert scripts.type_calc("Water", ["Normal"], ["Fire", "Rock"]) == 160
    assert scripts.type_calc("Water", ["Water"], ["Fire", "Rock"]) == 160   # STAB folded back
    assert scripts.type_calc("Normal", ["Normal"], ["Ghost"]) == 0
    assert scripts.type_calc("Normal", ["Normal"], ["Fire"]) == 60  # equal to none of the script's values


def test_unusable_moves_are_never_chosen(load_game):
    load_game("emerald")
    strong = move("Thunderbolt", 90)
    state = battle(boss=mon(moves=[strong, move("Tackle", 10)]))
    state.boss.pp["Thunderbolt"] = 0
    assert chosen(state) == {"Tackle"}


def test_gen3_next_mon_is_the_weakest_to_the_player_that_hits_hard(load_game):
    load_game("emerald")
    surf = [move("Surf", 80)]
    steel, water, grass = (mon("A", ("Steel",), moves=surf), mon("B", ("Water",), moves=surf),
                           mon("C", ("Grass",), moves=surf))
    state = battle(player=mon(types=("Fire",)), bench=[water, steel, grass])
    assert ai_scripts.next_mon(state) is steel  # first of the two that Fire hits for double
    steel.moves = grass.moves = [move("Tackle", 10)]
    assert ai_scripts.next_mon(state) is water


def test_gen3_switches_to_an_absorber(load_game):
    load_game("emerald")
    absorber = mon("Lanturn", ("Water", "Electric"), ability="Volt Absorb")
    state = battle(boss=mon(moves=[move("Tackle", 10)]), bench=[absorber])
    assert trainer_gen3.wants_to_switch(state) is None
    state.boss.last_landed = move("Thunderbolt", 90)
    assert {trainer_gen3.wants_to_switch(state) for _ in range(50)} == {None, absorber}
    state.boss.trapped = True
    assert all(trainer_gen3.wants_to_switch(state) is None for _ in range(50))


def test_gen3_potions(load_game):
    load_game("emerald")
    state = battle()
    items = ["Hyper Potion", "Full Restore"]
    assert ai_scripts.pick_item(state, items) is None
    state.boss.hp = 49
    assert ai_scripts.pick_item(state, items) == 0
    assert ai_scripts.pick_item(state, [None, "Full Restore"]) == 1
    # The second item waits until few mons are left
    state.boss_party += [mon(boss=True) for _ in range(4)]
    assert ai_scripts.pick_item(state, [None, "Full Restore"]) is None


# ── Crystal AI ───────────────────────────────────────────────────────────

def test_crystal_handlers_run_for_every_move(load_game):
    load_game("crystal")
    known = {m["ai_effect"][7:] for m in registry.battle_moves().values()}
    assert not set(crystal._SMART) - known
    foe = move("Dig", 60)
    for hp in (200, 90, 30):
        for name in registry.battle_moves():
            state = battle(boss=mon(moves=[move(name, 20), move("Tackle", 30)]))
            state.boss.hp = state.player.hp = hp
            state.player.last_move, state.player.used_moves = foe, {"Dig": foe}
            assert ai_scripts.predict_move(crystal.LAYERS, state.boss.moves, state)


def test_crystal_ai_avoids_redundant_moves_and_weaker_attacks(load_game):
    load_game("crystal")
    state = battle(boss=mon(moves=[move("Recover"), move("Tackle", 30), move("Thunderbolt", 60)]))
    assert chosen(state, crystal.DEFAULT_LAYERS) == {"Thunderbolt"}
    state.boss.hp = 20
    assert "Recover" in chosen(state, crystal.DEFAULT_LAYERS)


def test_crystal_matchup_score(load_game):
    load_game("crystal")
    state = battle(player=mon(types=("Fire",)), boss=mon(types=("Grass",), moves=[move("Vine Whip", 10)]))
    assert trainer_crystal.matchup_score(state) == 8   # threatened, and only resisted moves
    state.boss.moves = [move("Surf", 80)]
    assert trainer_crystal.matchup_score(state) == 10
    state.player.used_moves = {"Tackle": move("Tackle", 10)}
    assert trainer_crystal.matchup_score(state) == 11


def test_crystal_switches_to_what_it_should(load_game):
    load_game("crystal")
    ghost = mon("Gengar", ("Ghost",), moves=[move("Surf", 80)])
    state = battle(player=mon(types=("Fire",)), boss=mon(types=("Grass",), moves=[move("Vine Whip", 10)]),
                   bench=[mon("Snorlax", ("Normal",), moves=[move("Tackle", 10)]), ghost])
    state.player.last_move = move("Tackle", 30)
    state.player.used_moves = {"Tackle": state.player.last_move}
    assert trainer_crystal._able_to_switch(state, state.others(state.boss)) == (ghost, 2)
    wanted = [trainer_crystal.wants_to_switch(state) for _ in range(1000)]
    assert 440 < wanted.count(ghost) < 560


def test_crystal_only_heals_its_highest_level(load_game):
    load_game("crystal")
    state = battle(bench=[mon(boss=True, level=60)])
    state.boss.hp = 20
    assert ai_scripts.pick_item(state, ["Hyper Potion"]) is None
    state.boss.level = 60
    assert ai_scripts.pick_item(state, ["Hyper Potion"]) == 0


# ── Whole battles ────────────────────────────────────────────────────────

def _fight(**boss_extra):
    boss = [{"species": "Geodude", "types": ["Rock", "Ground"], "hp": 40, "level": 12, "ability": "Sturdy",
             "item": "", **boss_extra},
            {"species": "Onix", "types": ["Rock", "Ground"], "hp": 45, "level": 14, "ability": "Sturdy", "item": ""}]
    team = [{"species": "Squirtle", "types": ["Water"], "hp": 40, "level": 14, "ability": "Torrent", "item": ""},
            {"species": "Pidgey", "types": ["Normal", "Flying"], "hp": 35, "level": 12, "ability": "Keen Eye", "item": ""}]
    matchup = {"outgoing": [{"move": "Water Gun", "damage_range": [30, 36], "hits": 1}],
               "incoming": [{"move": "Tackle", "damage_range": [4, 5], "hits": 1}],
               "player_stats": STATS, "boss_stats": {**STATS, "spe": 40}, "player_hp": 40, "boss_hp": 40}
    return team, boss, {m["species"]: {"Geodude_Lv12": matchup, "Onix_Lv14": matchup} for m in team}


@pytest.mark.parametrize("game, ai", [("frlg", 7), ("emerald", 7), ("crystal", ["BASIC", "SMART"])])
def test_simulated_battle(load_game, game, ai):
    load_game(game)
    team, boss, matchups = _fight()
    result = _simulate_one_battle(team, boss, matchups, ai, ["Potion"], plan_order=["Pidgey"])
    assert result["won"] and result["deaths"] == 0
    assert result["turn_data"][0]["player_species"] == "Pidgey"
    assert set(result["move_log"]) == {"Tackle"}


def test_battle_goes_on_with_struggle_without_pp(load_game):
    load_game("frlg")
    team, boss, matchups = _fight()
    for by_boss in matchups.values():
        for matchup in by_boss.values():
            matchup["outgoing"], matchup["incoming"] = [], []
    result = _simulate_one_battle(team, boss, matchups, 7, [])
    assert set(result["move_log"]) == {"Struggle"} and result["turns"] < 200


def test_later_generations_use_their_own_move_data(load_game):
    load_game("platinum")
    moves = registry.battle_moves()
    assert (moves["Dark Pulse"]["type"], moves["Dark Pulse"]["power"]) == ("Dark", 80)
    assert moves["Bullet Punch"]["priority"] == 1
    assert moves["Thunder Wave"]["effect"] == "EFFECT_PARALYZE"


def test_move_pool_offers_return_instead_of_frustration(load_game):
    from analysis.moveset_utils import candidate_moves
    load_game("frlg")
    tms = {"Return", "Frustration"}
    assert "Frustration" not in candidate_moves("Mankey", [], 24, tms, {}, {})
    assert "Return" in candidate_moves("Mankey", [], 24, tms, {}, {})
    assert "Frustration" in candidate_moves("Mankey", ["Frustration"], 24, tms, {}, {})


# ── Moves that copy or call others ───────────────────────────────────────

def known(state, fighter, *names):
    fighter.moveset = list(names)


def test_transform_copies_and_is_undone_on_leaving(load_game):
    load_game("emerald")
    state = battle(mon("Ditto", ("Normal",)), mon("Machamp", ("Fighting",), boss=True, ability="Guts",
                                                  stats={**STATS, "atk": 250}))
    state.boss.stages["atk"] = 2
    known(state, state.player, "Transform")
    known(state, state.boss, "Cross Chop", "Bulk Up")
    use(state, "Transform")
    ditto = state.player
    assert (ditto.types, ditto.ability, ditto.stats["atk"], ditto.stages["atk"]) == (["Fighting"], "Guts", 250, 2)
    assert [m["name"] for m in state.moves_of(ditto)] == ["Cross Chop", "Bulk Up"]
    assert all(ditto.pp[n] == 5 for n in ditto.moveset) and ditto.hp == 200
    ditto.reset_volatile()
    assert ditto.stats["atk"] == 100 and ditto.types == ["Normal"] and not ditto.transformed


def test_mimic_learns_the_last_move(load_game):
    load_game("emerald")
    state = battle()
    known(state, state.player, "Mimic", "Tackle")
    use(state, "Mimic")
    assert state.player.moveset == ["Mimic", "Tackle"]  # nothing to copy yet
    use(state, "Surf", by="boss", damage=10)
    use(state, "Mimic")
    assert state.player.moveset == ["Surf", "Tackle"] and state.player.pp["Surf"] == 5


@pytest.mark.parametrize("game", ["frlg", "crystal"])
def test_metronome_uses_other_moves(load_game, game):
    load_game(game)
    dealt = set()
    for _ in range(80):
        state = battle()
        state.take_turn(state.player, move("Metronome"))
        dealt.add(state.boss.hp)
    assert len(dealt) > 10


def test_grudge_takes_all_the_pp(load_game):
    load_game("emerald")
    state = battle(boss=mon("Banette", ("Ghost",), hp=10, boss=True))
    use(state, "Grudge", by="boss")
    use(state, "Crunch", damage=50)
    assert not state.boss.alive and state.player.pp["Crunch"] == 0


def test_snatch_and_magic_coat(load_game):
    load_game("emerald")
    state = battle()
    use(state, "Snatch")
    use(state, "Swords Dance", by="boss")
    assert state.player.stages["atk"] == 2 and state.boss.stages["atk"] == 0
    use(state, "Magic Coat")
    use(state, "Thunder Wave", by="boss")
    assert state.boss.status == Status.PARALYSIS and state.player.status == Status.NONE


def test_uproar_keeps_everybody_awake(load_game):
    load_game("emerald")
    state = battle()
    effects.try_inflict_status(state, state.boss, Status.SLEEP)
    use(state, "Uproar", damage=10)
    assert state.boss.status == Status.NONE and state.player.locked_move
    assert not effects.try_inflict_status(state, state.boss, Status.SLEEP)


# ── Double battles ───────────────────────────────────────────────────────

def double(ours=(), theirs=(), bench=(), moves=()):
    from analysis.battle.battle_state.doubles import DoublesState
    ours = list(ours) or [mon(), mon()]
    theirs = list(theirs) or [mon(boss=True), mon(boss=True)]
    for m in (*theirs, *bench):
        m.is_boss = True
    state = DoublesState(player_party=ours, boss_party=[*theirs, *bench], turn=1,
                         slots={False: ours[:2], True: theirs[:2]},
                         find_moves=lambda user, target: [dict(m) for m in user.moves or moves])
    state.check_crit = lambda *_: False
    return state


def hit(state, user, target, name, damage=0):
    state.focus(user, target)
    state.take_turn(user, move(name, damage, accuracy=0))


def test_surf_hits_both_foes_and_earthquake_also_the_ally(load_game):
    load_game("emerald")
    for name, ally_hp in (("Surf", 200), ("Earthquake", 150)):
        attack = move(name, 50, accuracy=0, calculated=True)
        user = mon(moves=[attack])
        state = double([user, mon()])
        hit(state, user, state.slots[True][0], name, 50)
        assert [m.hp for m in state.slots[True]] == [150, 150]
        assert (state.slots[False][1].hp < 200) == (ally_hp < 200) and user.hp == 200


def test_spread_moves_are_only_halved_while_there_are_two_foes(load_game):
    load_game("emerald")
    state = double()
    user, foe = state.slots[False][0], state.slots[True][0]
    surf = move("Surf", 50, calculated=True)
    assert state.calc_damage(user, foe, surf) == 50
    state.slots[True][1].hp = 0
    assert state.calc_damage(user, foe, surf) == 50  # it is counted at the start of the turn
    state.count_standing()
    assert state.calc_damage(user, foe, surf) == 100


def test_redirection_and_fallen_targets(load_game):
    load_game("emerald")
    state = double()
    user, (left, right) = state.slots[False][0], state.slots[True]
    assert state._reached(user, left, move("Tackle")) == [left]
    right.ability = "Lightning Rod"
    assert state._reached(user, left, move("Thunderbolt")) == [right]
    right.follow_me = True
    assert state._reached(user, left, move("Tackle")) == [right]
    right.hp = 0
    assert state._reached(user, right, move("Tackle")) == [left]


def test_intimidate_lowers_both_foes_and_helping_hand_lasts_a_turn(load_game):
    load_game("emerald")
    state = double(theirs=[mon("Mightyena", boss=True, ability="Intimidate"), mon(boss=True)])
    state.entry_abilities(*state.on_field())
    assert [m.stages["atk"] for m in state.slots[False]] == [-1, -1]
    user, ally = state.slots[False]
    hit(state, user, state.slots[True][0], "Helping Hand")
    assert ally.helped and state.calc_damage(ally, state.slots[True][0], move("Seismic Toss", 50)) == 50
    state.process_end_of_turn()
    assert not ally.helped


def test_ai_does_not_attack_its_ally_and_picks_the_weak_foe(load_game):
    load_game("emerald")
    weak = mon("Magikarp", ("Water",), hp=20)
    tackle = move("Tackle", 30)
    state = double([mon(hp=400), weak], [mon(boss=True, moves=[tackle]), mon(boss=True)])
    picks = Counter(gen3.choose_with_target(7, state, state.slots[True][0])[1].species for _ in range(60))
    assert picks == {"Magikarp": 60}


def test_each_trainer_only_sends_their_own_mons(load_game):
    load_game("emerald")
    first, second = mon("Mightyena", boss=True), mon("Camerupt", boss=True, owner=1)
    bench = [mon("Crobat"), mon("Golbat", owner=1)]
    state = double(theirs=[first, second], bench=bench)
    assert state.others(first) == [bench[0]] and state.others(second) == [bench[1]]
    state.entering = [bench[0]]
    assert state.others(first) == []


# ── Emerald data ─────────────────────────────────────────────────────────

def test_rival_team_depends_on_the_player(load_game):
    load_game("emerald")
    from core.boss_team import ai_flags
    from core.game_logic import BOSSES, set_player_gender

    def names():
        team = [m for m in BOSSES["May - Rustboro city"]["pokemon"] if "Torchic" in m["notes"]]
        return [m["name"] for m in team]
    set_player_gender("Girl")
    assert names() == ["Slugma", "Mudkip"] and BOSSES["May - Rustboro city"]["rival"] == "Brendan"
    assert ai_flags(BOSSES["May - Rustboro city"], "Treecko") == 1
    set_player_gender("Boy")
    assert names() == ["Torkoal", "Mudkip"] and "rival" not in BOSSES["May - Rustboro city"]
    assert ai_flags(BOSSES["May - Rustboro city"], "Mudkip") == 11


def test_the_space_center_fight_is_fought_beside_steven(load_game):
    load_game("emerald")
    from analysis.battle.partner import partner_party, set_owners
    boss = registry.bosses()["Maxie & Tabitha"]
    assert [m["species"] for m in partner_party(boss)] == ["Metang", "Skarmory", "Aggron"]
    mons = [{} for _ in boss["pokemon"]]
    set_owners(mons, boss)
    assert [m["owner"] for m in mons] == [0, 0, 0, 1, 1, 1] and boss["team_size"] == 3
    assert partner_party(registry.bosses()["Tate & Liza"]) == []


def test_player_without_attacks_borrows_one(load_game):
    load_game("emerald")
    from analysis.battle.player_ai import select_player_move
    options = [move("Splash"), move("Transform")]
    assert select_player_move(battle(), options, [])["name"] == "Transform"
