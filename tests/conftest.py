"""Shared pytest fixtures. No test may touch the user's real save files."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def load_game():
    """Return reload_game(game_id); FRLG is restored afterwards."""
    from core.game_logic import reload_game
    yield reload_game
    reload_game("frlg")


@pytest.fixture
def make_mon():
    """Factory for party/PC mon dicts shaped like the save parser output."""
    def _make(species, level=20, moves=(), pid=None, **extra):
        stats = ("HP", "Atk", "Def", "SpA", "SpD", "Spd")
        mon = {
            "species": species, "nickname": species, "level": level,
            "nature": "Hardy", "ability": "", "item": "",
            "moves": list(moves), "ivs": dict.fromkeys(stats, 15),
            "evs": dict.fromkeys(stats, 0), "exp": 0,
            "met_location": 0, "met_location_name": "", "met_level": 5,
            "pid": pid if pid is not None else abs(hash((species, level))),
            "ot": "T", "otid": 1,
        }
        mon.update(extra)
        return mon
    return _make


@pytest.fixture
def client(monkeypatch, tmp_path):
    """Flask client whose save path points at an empty temp location."""
    import config
    monkeypatch.setattr(config, "SAVE_PATHS",
                        {g: str(tmp_path / f"{g}.sav") for g in config.SAVE_PATHS})
    from web_app import app
    return app.test_client()
