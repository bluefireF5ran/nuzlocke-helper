# Testing Guide — Nuzlocke Helper

## Running Tests

```bash
cd Nuzlocke_Helper
python3 -m pytest tests/ -x          # Run all tests, stop on first failure
python3 -m pytest tests/ -v          # Verbose output
python3 -m pytest tests/test_core.py # Run specific test file
python3 -m pytest tests/ -k "registry" # Run tests matching name pattern
```

**Important**: Tests must be run from the `Nuzlocke_Helper/` directory so that `sys.path` resolves correctly.

## Test Files

| File | Tests | Description |
|------|-------|-------------|
| `tests/test_core.py` | `TestGameRegistry`, `TestGameData`, `TestGenMechanics`, `TestRunState` | Core module unit tests |
| `tests/test_gen_mechanics.py` | Gen-specific mechanics | Generation-varying battle constants |
| `tests/test_simulator.py` | `BattleSimulator` | Quick greedy mode tests |
| `tests/test_battle_debug.py` | Battle system | Battle simulation debugging |
| `tests/test_evaluator.py` | Encounter evaluator | Encounter scoring tests |
| `tests/test_evaluator_full.py` | Full evaluator | Bridge-backed evaluation tests |
| `tests/test_progression.py` | Route progression | Route access and ordering |
| `tests/test_access.py` | Route access | Key item requirements |
| `tests/test_stages.py` | Stat stages | Battle stat modifier tests |
| `tests/test_strategic_plans.py` | Strategic plans | Battle plan generation |
| `tests/test_conflict.py` | TM conflicts | TM resource conflict resolution |
| `tests/test_tm_fix.py` | TM handling | TM usage tracking |
| `tests/test_run.py` | Run state | Full run state lifecycle |
| `tests/test_smoke_refactor.py` | Smoke tests | Basic import/load smoke tests |

### Debug/Manual Test Scripts (not pytest)

| File | Purpose |
|------|---------|
| `tests/_check_save.py` | Manual save file parsing verification |
| `tests/_test_deep_e4.py` | Manual deep E4 prep analysis |
| `tests/_test_e4_prep.py` | Manual E4 prep testing |

## Test Conventions

### Path Setup

Every test file adds the project root to `sys.path`:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

### Data Directory

Tests reference the data directory directly:

```python
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
```

### Fixtures

Use `pytest.fixture` with `autouse=True` for setup:

```python
class TestGameRegistry:
    @pytest.fixture(autouse=True)
    def setup(self):
        from core.game_registry import GameRegistry
        self.reg = GameRegistry(data_dir=str(DATA_DIR))
```

### Game Registry in Tests

Always create a fresh `GameRegistry` instance in tests rather than using the module-level singleton. This avoids state leakage between tests:

```python
# GOOD — fresh instance
from core.game_registry import GameRegistry
reg = GameRegistry(data_dir=str(DATA_DIR))
reg.load("emerald")

# AVOID in tests — shared singleton
from core.game_registry import registry
registry.load("emerald")
```

### Testing Multiple Games

Tests that verify cross-game compatibility iterate over game IDs:

```python
GAMES = ["frlg", "emerald", "crystal"]

def test_all_games(self):
    for game_id in self.GAMES:
        self.reg.load(game_id)
        assert self.reg.bosses()
        assert self.reg.species()
```

### Save File Tests

Tests that need save data reference test save files in `Emulator/ROMs/save_tests/`:

```
Emulator/ROMs/save_tests/fr/
├── 01_fr_squirtle_starter.sav
├── 02_fr_squirtle_pre_22_rival.sav
├── 03_fr_squirtle_pre_brock.sav
├── 04_fr_squirtle_post_brock_actual_save.sav
├── 05_fr_squirtle_rival_cerulean.sav
└── 99_fr_bulbasaur_pokemon_fire_red_game_beaten.sav
```

## Writing New Tests

### For a Core Module

```python
"""Tests for core/new_module.py"""
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

class TestNewModule:
    @pytest.fixture(autouse=True)
    def setup(self):
        from core.game_registry import GameRegistry
        self.reg = GameRegistry(data_dir=str(DATA_DIR))
        self.reg.load("emerald")

    def test_basic_functionality(self):
        # Test implementation
        pass
```

### For an Analysis Module

```python
"""Tests for analysis/new_analyzer.py"""
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

class TestNewAnalyzer:
    def test_with_sample_data(self):
        """Test with minimal sample data, no save file needed."""
        # Use BOSSES, SPECIES_DATA etc. from game_data
        from core.game_data import BOSSES, SPECIES_DATA
        # Test analysis logic
        pass
```

### For an API Endpoint

API tests typically use Flask's test client:

```python
"""Tests for web/api/ endpoint"""
import sys
import json
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

class TestNewEndpoint:
    @pytest.fixture(autouse=True)
    def setup_app(self):
        from web.routes import create_app
        app = create_app()
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_endpoint_returns_json(self):
        resp = self.client.get("/api/new_endpoint")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert "expected_field" in data
```

## Common Test Pitfalls

1. **Don't assume a specific game is loaded** — always load the game you need in your test
2. **Don't rely on save file presence** — use test save files from `save_tests/` or mock the save parser
3. **Don't modify module-level globals** — use fresh `GameRegistry` instances
4. **Don't assume bridge availability** — Smogon bridge requires Node.js; PKHeX bridge requires .NET. Wrap bridge tests in try/except
5. **Don't hardcode paths** — use `Path(__file__).resolve().parent.parent` for project root
6. **Gen 2 differences** — Crystal has no abilities, different crit mechanics, DVs instead of IVs. Test gen-specific behavior separately
