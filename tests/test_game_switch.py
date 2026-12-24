"""Switching games must refresh every per-game table and share move names."""
import pytest

GAMES = ["frlg", "emerald", "crystal"]


@pytest.mark.parametrize("game", GAMES)
def test_tables_match_the_active_game(load_game, game):
    load_game("frlg")
    load_game(game)
    from core import pokemon_data as pd
    from core.game_logic import BASE_EXP
    from core.game_registry import registry
    from core.trainers import GAUNTLETS
    assert set(pd.MOVE_DATA) == set(registry.moves())
    assert set(pd.SPECIES_DATA) == set(registry.species())
    assert pd.LEVEL_EVOLUTIONS == pd._build_level_evolutions()
    assert BASE_EXP == registry.base_exp()
    assert dict(GAUNTLETS) == dict(registry.gauntlets())


@pytest.mark.parametrize("game", GAMES)
def test_every_known_move_has_data(load_game, game):
    load_game(game)
    from core.game_logic import BOSSES, LEARNSETS, MOVE_TUTORS, TM_COMPAT, TMS
    from core.pokemon_data import MOVE_DATA
    used = {m for b in BOSSES.values() for p in b["pokemon"] for m in p.get("moves", [])}
    used |= {t["move"] for t in TMS.values()} | {t["move"] for t in MOVE_TUTORS}
    used |= {m for moves in LEARNSETS.values() for _, m in moves}
    used |= {m for moves in TM_COMPAT.values() for m in moves}
    # Gen 4 move in the Kanto Erika entry; its real moveset needs a source
    known_bad = {"Wring Out"} if game == "crystal" else set()
    assert used - set(MOVE_DATA) == known_bad


@pytest.mark.parametrize("raw,expected", [
    ("Solarbeam", "Solar Beam"), ("Faint Attack", "Feint Attack"),
    ("Tackle (35pp)", "Tackle (35pp)"), ("SOFTBOILED", "Soft-Boiled"),
    ("Not A Move", "Not A Move"), ("", ""), (None, None),
])
def test_canonical_move(raw, expected):
    from core.move_names import canonical_move
    assert canonical_move(raw) == expected


def test_early_gens_split_by_type_even_with_category_in_data(load_game):
    load_game("emerald")
    from core.game_registry import registry
    from core.mechanics import get_move_category
    assert registry.move_category("Bite") == "Special"
    assert get_move_category("Bite") == "Special"


@pytest.mark.parametrize("game", GAMES)
def test_no_move_has_negative_accuracy(load_game, game):
    load_game(game)
    from core.pokemon_data import MOVE_DATA
    assert not [m for m, (_, _, acc) in MOVE_DATA.items() if (acc or 0) < 0]


def test_sure_hit_moves_are_worth_picking(load_game):
    load_game("frlg")
    from analysis.moveset_utils import optimize_moveset
    from core.game_logic import BOSSES
    picked = optimize_moveset("Pidgeot", ["Aerial Ace", "Growl", "Leer", "Sand Attack"],
                              50, [BOSSES["Erika"]], {}, {}, set(),
                              excluded={"Wing Attack", "Fly", "Sky Attack"})
    assert "Aerial Ace" in picked
