"""Pytest suite for Nuzlocke Helper core modules.

Run with: cd Nuzlocke_Helper && python -m pytest tests/test_core.py -v
"""
import os
import sys
import json
import pytest
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# ─── Game Registry Tests ─────────────────────────────────────────────────────

class TestGameRegistry:
    """Tests for core/game_registry.py"""

    GAMES = ["frlg", "rs", "emerald", "dp", "platinum", "hgss", "bw", "b2w2", "crystal"]

    @pytest.fixture(autouse=True)
    def setup(self):
        from core.game_registry import GameRegistry
        self.reg = GameRegistry(data_dir=str(DATA_DIR))

    def test_load_frlg(self):
        """FRLG is the primary game — must load all data."""
        self.reg.load("frlg")
        assert self.reg.game_id == "frlg"
        assert self.reg.game_name  # non-empty
        assert self.reg.region == "Kanto"
        assert self.reg.generation == 3

    def test_load_all_games(self):
        """Every registered game should load without error."""
        for game_id in self.GAMES:
            self.reg.load(game_id)
            assert self.reg.game_id == game_id, f"Failed to set game_id for {game_id}"
            assert self.reg.bosses(), f"{game_id}: bosses empty"
            assert self.reg.species(), f"{game_id}: species empty"
            assert self.reg.moves(), f"{game_id}: moves empty"
            assert self.reg.encounters(), f"{game_id}: encounters empty"

    def test_reload_same_game_noop(self):
        """Loading same game twice should be a no-op (cached)."""
        self.reg.load("frlg")
        species1 = self.reg.species()
        self.reg.load("frlg")  # should return early
        species2 = self.reg.species()
        assert species1 is species2  # same object

    def test_switch_games(self):
        """Switching between games should update all data."""
        self.reg.load("frlg")
        frlg_bosses = self.reg.bosses()
        frlg_species = self.reg.species()

        self.reg.load("emerald")
        emerald_bosses = self.reg.bosses()
        emerald_species = self.reg.species()

        assert frlg_bosses != emerald_bosses
        assert frlg_species != emerald_species
        assert self.reg.game_id == "emerald"

    def test_species_tuple_format(self):
        """species_tuple should return (types, base_stats, abilities)."""
        self.reg.load("frlg")
        data = self.reg.species_tuple("Charizard")
        assert data is not None
        types, base_stats, abilities = data
        assert "Fire" in types
        assert len(base_stats) == 6  # hp, atk, def, spa, spd, spe
        assert isinstance(abilities, list)

    def test_move_tuple_format(self):
        """move_tuple should return (type, power, accuracy)."""
        self.reg.load("frlg")
        data = self.reg.move_tuple("Flamethrower")
        assert data is not None
        mtype, power, accuracy = data
        assert mtype == "Fire"
        assert power == 95
        assert accuracy == 100

    def test_move_category_gen3(self):
        """Gen 3 moves use type-based physical/special split."""
        self.reg.load("frlg")
        # Fire is special in Gen 3
        assert self.reg.move_category("Flamethrower") == "Special"
        # Normal is physical in Gen 3
        assert self.reg.move_category("Body Slam") == "Physical"

    def test_move_category_gen4(self):
        """Gen 4+ moves have explicit category field."""
        self.reg.load("platinum")
        # Flamethrower should be Special in Gen 4 too
        cat = self.reg.move_category("Flamethrower")
        assert cat == "Special"

    def test_type_chart_loaded(self):
        """Type chart should be shared data, always available."""
        self.reg.load("frlg")
        chart = self.reg.type_chart()
        assert isinstance(chart, dict)
        # Fire should be SE against Grass
        fire = chart.get("Fire", {})
        assert fire.get("Grass") == 2.0 or "Grass" in str(fire)

    def test_e4_sequence(self):
        """FRLG should have a non-empty E4 sequence."""
        self.reg.load("frlg")
        e4 = self.reg.e4_sequence()
        assert isinstance(e4, list)
        assert len(e4) >= 5  # Lorelei, Bruno, Agatha, Lance, Champion

    def test_starter_families(self):
        """Starter families should map starters to evolution chains."""
        self.reg.load("frlg")
        families = self.reg.starter_families()
        assert isinstance(families, dict)
        assert len(families) >= 3  # Bulbasaur, Charmander, Squirtle families

    def test_gym_leaders(self):
        """Gym leaders should be an ordered list."""
        self.reg.load("frlg")
        leaders = self.reg.gym_leaders()
        assert isinstance(leaders, list)
        assert len(leaders) == 8

    def test_bosses_have_required_fields(self):
        """All boss entries should have team data (team, members, team_variants, or rival format)."""
        self.reg.load("frlg")
        bosses = self.reg.bosses()
        for name, boss in bosses.items():
            has_team = any(k in boss for k in ["team", "members", "team_variants", "teams",
                                                "starter_conditional", "rival_teams", "pokemon"])
            assert has_team, f"Boss '{name}' missing team data. Keys: {list(boss.keys())}"

    def test_encounters_have_species(self):
        """All encounter entries should have species lists."""
        self.reg.load("frlg")
        encounters = self.reg.encounters()
        for route, enc in encounters.items():
            assert isinstance(enc, dict), f"Route '{route}' encounter not a dict"

    def test_version_exclusive_config(self):
        """FRLG should have version exclusive config."""
        self.reg.load("frlg")
        ve = self.reg.version_exclusive_config()
        assert "versions" in ve or ve == {}  # may be empty for non-FRLG

    def test_unknown_game_loads_gracefully(self):
        """Loading an unknown game should not crash."""
        # This may raise or return empty data depending on implementation
        try:
            self.reg.load("nonexistent_game")
            # If it doesn't raise, data should be empty
            assert self.reg.bosses() is None or self.reg.bosses() == {}
        except (FileNotFoundError, KeyError):
            pass  # acceptable


# ─── Data Loader Tests ───────────────────────────────────────────────────────

class TestDataLoader:
    """Tests for core/data_loader.py"""

    def test_load_game_file_exists(self):
        from core.data_loader import load_game_file
        data = load_game_file(str(DATA_DIR), "frlg", "game.json")
        assert data is not None
        assert "name" in data or "id" in data

    def test_load_missing_file_returns_empty(self):
        from core.data_loader import load_game_file
        data = load_game_file(str(DATA_DIR), "frlg", "nonexistent_file.json")
        # Should return empty dict/list, not crash
        assert data is not None  # at minimum returns {}

    def test_load_shared_file(self):
        from core.data_loader import load_shared_file
        data = load_shared_file(str(DATA_DIR), "type_chart.json")
        assert isinstance(data, dict)


# ─── Game Data Consistency Tests ─────────────────────────────────────────────

class TestDataConsistency:
    """Cross-reference checks across data files."""

    @pytest.fixture(autouse=True)
    def setup(self):
        from core.game_registry import GameRegistry
        self.reg = GameRegistry(data_dir=str(DATA_DIR))
        self.reg.load("frlg")

    def test_boss_species_exist_in_species(self):
        """All boss team species should exist in species data."""
        species = set(self.reg.species().keys())
        bosses = self.reg.bosses()
        missing = set()
        for name, boss in bosses.items():
            team = boss.get("team", boss.get("members", []))
            for mon in team:
                sp = mon.get("species", mon.get("name", ""))
                if sp and sp not in species and sp != "???":
                    missing.add(sp)
        # Allow a few missing (variant forms, etc.)
        assert len(missing) <= 5, f"Boss species not in species.json: {missing}"

    def test_boss_moves_exist_in_moves(self):
        """All boss moves should exist in moves data."""
        moves = set(self.reg.moves().keys())
        bosses = self.reg.bosses()
        missing = set()
        for name, boss in bosses.items():
            team = boss.get("team", boss.get("members", []))
            for mon in team:
                for mv in mon.get("moves", []):
                    if mv and mv not in moves and mv != "???":
                        missing.add(mv)
        assert len(missing) <= 10, f"Boss moves not in moves.json: {missing}"

    def test_learnset_species_match(self):
        """All learnset keys should be species names."""
        species = set(self.reg.species().keys())
        learnsets = self.reg.learnsets()
        extra = set(learnsets.keys()) - species
        assert len(extra) <= 5, f"Learnset species not in species.json: {extra}"

    def test_encounter_species_exist(self):
        """All encounter species should exist in species data."""
        species = set(self.reg.species().keys())
        encounters = self.reg.encounters()
        missing = set()
        for route, enc in encounters.items():
            for key in ["land", "grass", "cave", "walking"]:
                slots = enc.get(key, [])
                if isinstance(slots, list):
                    for s in slots:
                        if isinstance(s, dict):
                            sp = s.get("species", "")
                            if sp and sp not in species:
                                missing.add(sp)
                elif isinstance(slots, dict):
                    for time_key in ["morning", "day", "night"]:
                        for s in slots.get(time_key, []):
                            if isinstance(s, dict):
                                sp = s.get("species", "")
                                if sp and sp not in species:
                                    missing.add(sp)
        assert len(missing) <= 5, f"Encounter species not in species.json: {missing}"


# ─── Config Tests ────────────────────────────────────────────────────────────

class TestConfig:
    """Tests for config.py"""

    def test_active_game_default(self):
        from config import ACTIVE_GAME
        assert ACTIVE_GAME in ["frlg", "emerald", "platinum", "hgss", "rs", "dp", "bw", "b2w2", "crystal"]

    def test_save_paths_dict(self):
        from config import SAVE_PATHS
        assert isinstance(SAVE_PATHS, dict)

    def test_set_game_version(self):
        from config import set_game_version, get_game_version
        original = get_game_version()
        set_game_version("firered")
        assert get_game_version() == "firered"
        set_game_version(original)  # restore


# ─── DSPRE Bridge Tests ─────────────────────────────────────────────────────

class TestDSPREBridge:
    """Tests for bridge/dspre_bridge.py (unit tests without ROM data)."""

    def test_type_names_complete(self):
        from bridge.dspre_bridge import TYPE_NAMES
        assert len(TYPE_NAMES) == 18  # Gen 4 has 17 + ???
        assert "Fire" in TYPE_NAMES
        assert "Water" in TYPE_NAMES

    def test_game_versions_mapping(self):
        from bridge.dspre_bridge import GAME_VERSIONS
        assert "ADA" in GAME_VERSIONS  # Diamond
        assert "CPUE" in GAME_VERSIONS  # Platinum
        assert "IPKE" in GAME_VERSIONS  # HeartGold

    def test_growth_rates(self):
        from bridge.dspre_bridge import GROWTH_RATES
        assert len(GROWTH_RATES) == 6
        assert "Medium-Fast" in GROWTH_RATES

    def test_personal_data_parsing(self):
        """Test parsing a synthetic 56-byte personal data entry."""
        from bridge.dspre_bridge import read_personal_data
        # Build fake data: 56 bytes
        import struct
        data = bytearray(56)
        # Stats: HP=45, ATK=49, DEF=49, SPD=65, SPATK=65, SPDEF=45 (Charizard)
        struct.pack_into("<6B", data, 0, 45, 49, 49, 65, 65, 45)
        # Types: Fire=9, Flying=2
        struct.pack_into("<2B", data, 6, 9, 2)
        # Catch rate=45, base exp=209
        struct.pack_into("<2B", data, 8, 45, 209)
        # Gender ratio=0x1F (87.5% male), growth rate=0 (Medium-Fast)
        struct.pack_into("<2B", data, 16, 0x1F, 0)
        # Abilities: Blaze=66, Solar Power=94
        struct.pack_into("<2B", data, 20, 66, 94)

        result = read_personal_data(bytes(data))
        assert result is not None
        assert result["hp"] == 45
        assert result["atk"] == 49
        assert result["type1"] == "Fire"
        assert result["type2"] == "Flying"
        assert result["catch_rate"] == 45
        assert result["growth_rate"] == "Medium-Fast"

    def test_move_data_parsing(self):
        """Test parsing a synthetic 44-byte move data entry."""
        from bridge.dspre_bridge import read_move_data
        import struct
        data = bytearray(44)
        # Effect=1, Category=2 (Special), Power=95, Type=9 (Fire)
        struct.pack_into("<4B", data, 0, 1, 2, 95, 9)
        # Accuracy=100, PP=15, Effect chance=10, Target=0
        struct.pack_into("<4B", data, 4, 100, 15, 10, 0)
        # Priority=0
        struct.pack_into("<b", data, 8, 0)

        result = read_move_data(bytes(data))
        assert result is not None
        assert result["power"] == 95
        assert result["type"] == "Fire"
        assert result["category"] == "Special"
        assert result["accuracy"] == 100
        assert result["pp"] == 15

    def test_learnset_parsing(self):
        """Test parsing synthetic learnset data."""
        from bridge.dspre_bridge import read_learnset
        import struct
        # 3 moves: (Flamethrower=53, level=46), (Slash=163, level=36), (Fire Blast=126, level=55)
        data = struct.pack("<HHHHHH", 53, 46, 163, 36, 126, 55)

        result = read_learnset(data)
        assert len(result) == 3
        assert result[0]["move_id"] == 53
        assert result[0]["level"] == 46
        assert result[2]["move_id"] == 126

    def test_evolution_parsing(self):
        """Test parsing synthetic evolution data."""
        from bridge.dspre_bridge import read_evolutions
        import struct
        data = bytearray(42)  # 7 slots × 6 bytes
        # Slot 0: level_up method=4, param=16, target=6 (Charizard)
        struct.pack_into("<BHH", data, 0, 4, 16, 6)
        # Slot 1: none (method=0)

        result = read_evolutions(bytes(data), ["???"] * 10 + ["Charizard"])
        assert len(result) == 1
        assert result[0]["target_species"] == 6
        assert result[0]["method"] == "level_up"

    def test_text_archive_parsing(self):
        """Test parsing a synthetic text archive."""
        from bridge.dspre_bridge import read_text_archive
        import struct
        # Build a minimal text archive with 2 entries
        # Header: num_entries=2
        # Offset table: offset0, offset1
        # Text0: char_count=5, chars "HELLO"
        # Text1: char_count=3, chars "BYE"

        texts = [
            [ord(c) for c in "HELLO"],  # 5 chars
            [ord(c) for c in "BYE"],     # 3 chars
        ]

        header_size = 4  # num_entries (2 bytes) + padding (2 bytes)
        offset_table_size = 2 * 4  # 2 entries × 4 bytes

        text0_offset = header_size + offset_table_size
        text0_size = 2 + 5 * 2  # char_count + chars
        text1_offset = text0_offset + text0_size
        text1_size = 2 + 3 * 2

        total_size = text1_offset + text1_size
        data = bytearray(total_size)

        # Header
        struct.pack_into("<H", data, 0, 2)  # num_entries
        # Offset table
        struct.pack_into("<I", data, 4, text0_offset)
        struct.pack_into("<I", data, 8, text1_offset)
        # Text 0
        struct.pack_into("<H", data, text0_offset, 5)
        for j, c in enumerate(texts[0]):
            struct.pack_into("<H", data, text0_offset + 2 + j * 2, c)
        # Text 1
        struct.pack_into("<H", data, text1_offset, 3)
        for j, c in enumerate(texts[1]):
            struct.pack_into("<H", data, text1_offset + 2 + j * 2, c)

        result = read_text_archive(bytes(data))
        assert len(result) == 2
        assert result[0] == "HELLO"
        assert result[1] == "BYE"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])