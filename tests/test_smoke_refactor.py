"""Smoke test for the refactored module system."""
from core.game_logic import (
    BOSSES, ENCOUNTERS, TMS, LEARNSETS, ROUTE_PROGRESSION,
    reload_game, detect_player_starter, get_next_boss, get_accessible_encounters,
    get_available_key_items,
)
from core.trainers import GAUNTLETS
from core.game_data import SPECIES_DATA
from core.game_registry import registry

# Test FRLG
print(f"Game: {registry.game_id} - {registry.game_name}")
assert len(BOSSES) > 0, "No bosses loaded"
assert len(ENCOUNTERS) > 0, "No encounters loaded"
assert len(TMS) > 0, "No TMs loaded"

# Test version-exclusive config
ve = registry.version_exclusive_config()
assert "versions" in ve, "FRLG should have version_exclusives"
assert registry.get_version_include_suffixes("firered") == ["fr_only"]
assert registry.get_version_include_suffixes("leafgreen") == ["lg_only"]
labels = registry.get_exclusive_labels()
assert labels == {"fr_only": "FR", "lg_only": "LG"}, f"Unexpected labels: {labels}"

# Test encounter access with version exclusives
items = get_available_key_items("Brock")
grass, water, methods = get_accessible_encounters("Route 1", items)
assert len(grass) > 0, "Route 1 should have encounters"

# Switch to Emerald
reload_game("emerald")
print(f"Switched to: {registry.game_id} - {registry.game_name}")
assert len(BOSSES) > 0, "Emerald should have bosses"
assert registry.e4_sequence() == ["Sidney", "Phoebe", "Glacia", "Drake", "Wallace"]
ve2 = registry.version_exclusive_config()
assert ve2 == {}, f"Emerald should have no version_exclusives, got: {ve2}"
assert registry.get_version_include_suffixes("emerald") == []

# Switch back
reload_game("frlg")
assert registry.game_id == "frlg"
assert len(BOSSES) > 0

print("\n=== ALL SMOKE TESTS PASSED ===")
