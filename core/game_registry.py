"""
Game Registry: loads and provides access to all game data.

Usage:
    from core.game_registry import registry
    registry.load("frlg")
    bosses = registry.bosses()
    species = registry.species()
"""
import os
from core.data_loader import load_game_file, load_shared_file, clear_cache
from core.move_names import canonical_keys, canonical_move, canonical_moves_in
from core.species_names import canonical_species_in

_DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class GameRegistry:
    """Holds all loaded game data. One active game at a time."""

    def __init__(self, data_dir=None):
        self._data_dir = data_dir or _DEFAULT_DATA_DIR
        self._game_id = None
        self._game_data = {}
        self._shared_data = {}

    def load(self, game_id):
        """Load all data for a game. Caches internally."""
        if self._game_id == game_id:
            return
        clear_cache()
        self._game_id = game_id
        d = self._data_dir

        # Shared data (cross-game)
        self._shared_data = {
            "type_chart": load_shared_file(d, "type_chart.json"),
            "move_effects": load_shared_file(d, "move_effects.json"),
            "multi_turn_moves": load_shared_file(d, "multi_turn_moves.json"),
            "ability_effects": load_shared_file(d, "ability_effects.json"),
            "nature_stat_mods": load_shared_file(d, "nature_stat_mods.json"),
            "gen3_type_split": load_shared_file(d, "gen3_type_split.json"),
        }

        # Game-specific data
        game = load_game_file(d, game_id, "game.json")
        # HeartGold/SoulSilver's battles are the same as Platinum's. Gen 5 has its own moves, but not its own AI
        battle_game = game_id if game.get("generation", 3) <= 3 else "platinum"
        self._game_data = {
            "game": game,
            "bosses": load_game_file(d, game_id, "bosses.json"),
            "gauntlets": load_game_file(d, game_id, "gauntlets.json"),
            "encounters": load_game_file(d, game_id, "encounters.json"),
            "water_encounters": load_game_file(d, game_id, "water_encounters.json"),
            "route_progression": load_game_file(d, game_id, "route_progression.json"),
            "key_item_progression": load_game_file(d, game_id, "key_item_progression.json"),
            "tms": load_game_file(d, game_id, "tms.json"),
            "items": load_game_file(d, game_id, "items.json"),
            "evolution_stones": load_game_file(d, game_id, "evolution_stones.json"),
            "move_tutors": load_game_file(d, game_id, "move_tutors.json"),
            "met_locations": load_game_file(d, game_id, "met_locations.json"),
            "learnsets": load_game_file(d, game_id, "learnsets.json"),
            "tm_compat": load_game_file(d, game_id, "tm_compat.json"),
            "species": load_game_file(d, game_id, "species.json"),
            "moves": load_game_file(d, game_id, "moves.json"),
            "catch_rates": load_game_file(d, game_id, "catch_rates.json"),
            "evolutions": load_game_file(d, game_id, "evolutions.json"),
            "growth_rates": load_game_file(d, game_id, "growth_rates.json"),
            "starter_families": load_game_file(d, game_id, "starter_families.json"),
            "rival_fights": load_game_file(d, game_id, "rival_fights.json"),
            "gifts": load_game_file(d, game_id, "gifts.json"),
            "encounter_met_ids": load_game_file(d, game_id, "encounter_met_ids.json"),
            "surf_only_routes": load_game_file(d, game_id, "surf_only_routes.json"),
            "route_access_requirements": load_game_file(d, game_id, "route_access_requirements.json"),
            "gym_leaders": load_game_file(d, game_id, "gym_leaders.json"),
            "shops": load_game_file(d, game_id, "shops.json"),
            "trainer_map": load_game_file(d, game_id, "trainer_map.json"),
            "base_exp": load_game_file(d, game_id, "base_exp.json"),
            "berry_locations": load_game_file(d, game_id, "berry_locations.json"),
            "battle_ai": load_game_file(d, battle_game, "battle_ai.json")
            or load_game_file(d, "emerald", "battle_ai.json"),
            "battle_moves": (load_game_file(d, game_id, "battle_moves.json")
                             or load_game_file(d, battle_game, "battle_moves.json")
                             or load_game_file(d, "", "move_effects.json"))["moves"],
        }

        self._game_data = canonical_species_in(self._game_data)
        self._normalize_move_names()
        self._add_player_boosts()

    def _normalize_move_names(self):
        """Give every loaded table the same spelling for each move."""
        shared, game = self._shared_data, self._game_data
        shared["move_effects"] = canonical_keys(shared["move_effects"])
        if isinstance(shared["multi_turn_moves"], list):
            shared["multi_turn_moves"] = [canonical_move(m) for m in shared["multi_turn_moves"]]
        game["moves"] = canonical_keys(game["moves"])
        game["battle_moves"] = canonical_keys(game["battle_moves"])
        if self.generation >= 4:
            # The effects can be Platinum's: take the rest from the game
            effects = game["battle_moves"]
            for name, move in game["moves"].items():
                known = effects.get(name, {"effect": "EFFECT_HIT", "secondary_chance": 0, "priority": 0})
                own = {k: move[k] for k in ("type", "accuracy", "pp", "priority") if move.get(k) is not None}
                effects[name] = {**known, **own, "power": move.get("power") or known.get("power", 0)}
        for table in ("bosses", "gauntlets", "rival_fights", "tms", "move_tutors"):
            game[table] = canonical_moves_in(game[table])
        game["learnsets"] = {
            sp: [[entry[0], canonical_move(entry[1])] for entry in moves]
            for sp, moves in (game["learnsets"] or {}).items()
        }
        game["tm_compat"] = {
            sp: list(dict.fromkeys(canonical_move(m) for m in moves))
            for sp, moves in (game["tm_compat"] or {}).items()
        }

    def _add_player_boosts(self):
        """Note in each boss the badge boosts the player has by then.

        {"mult": 1.1, "stats": ["Atk", ...], "types": [...]}, from the leaders
        that come earlier in the game's order.
        """
        rules, beaten = self.badge_boosts(), set()
        if not rules:
            return
        for name, boss in self._game_data["bosses"].items():
            stats = [s for leader, given in rules["stats"].items() if leader in beaten for s in given]
            types = [t for leader, t in rules.get("types", {}).items() if leader in beaten]
            if stats or types:
                boss["player_boosts"] = {"mult": rules["mult"], "stats": stats, "types": types}
            beaten.add(name)

    @property
    def game_id(self):
        return self._game_id

    @property
    def game_name(self):
        return self._game_data.get("game", {}).get("name", self._game_id or "Unknown")

    @property
    def region(self):
        return self._game_data.get("game", {}).get("region", "")

    @property
    def generation(self):
        return self._game_data.get("game", {}).get("generation", 3)

    @property
    def regional_dex_size(self):
        return self._game_data.get("game", {}).get("regional_dex_size", 0)

    # ─── Shared data accessors ───────────────────────────────────────────

    def type_chart(self):
        return self._shared_data["type_chart"]

    def move_effects(self):
        return self._shared_data["move_effects"]

    def battle_moves(self):
        """{move: effect, power, accuracy, secondary_chance...} in this game."""
        return self._game_data["battle_moves"]

    def battle_ai(self):
        """The AI scripts (Gen 3) or move lists (Crystal) of the enemy trainers."""
        return self._game_data["battle_ai"]

    def multi_turn_moves(self):
        data = self._shared_data["multi_turn_moves"]
        return set(data) if isinstance(data, list) else set()

    def ability_effects(self):
        return self._shared_data["ability_effects"]

    def nature_stat_mods(self):
        return self._shared_data["nature_stat_mods"]

    def physical_types(self):
        data = self._shared_data.get("gen3_type_split", {})
        return set(data.get("physical", []))

    def special_types(self):
        data = self._shared_data.get("gen3_type_split", {})
        return set(data.get("special", []))

    # ─── Game-specific data accessors ────────────────────────────────────

    def bosses(self):
        return self._game_data["bosses"]

    def gauntlets(self):
        return self._game_data["gauntlets"]

    def encounters(self):
        return self._game_data["encounters"]

    def water_encounters(self):
        return self._game_data["water_encounters"]

    def route_progression(self):
        return self._game_data["route_progression"]

    def key_item_progression(self):
        return self._game_data["key_item_progression"]

    def tms(self):
        return self._game_data["tms"]

    def items(self):
        return self._game_data["items"]

    def evolution_stones(self):
        return self._game_data["evolution_stones"]

    def move_tutors(self):
        return self._game_data["move_tutors"]

    def met_locations(self):
        return self._game_data["met_locations"]

    def learnsets(self):
        return self._game_data["learnsets"]

    def tm_compat(self):
        return self._game_data["tm_compat"]

    def species(self):
        """Returns dict: {name: {types, base_stats, abilities}}."""
        return self._game_data["species"]

    def moves(self):
        """Returns dict: {name: {type, power, accuracy}}."""
        return self._game_data["moves"]

    def catch_rates(self):
        return self._game_data["catch_rates"]

    def evolutions(self):
        """Returns dict: {name: {evolves_to, level}}."""
        return self._game_data["evolutions"]

    def growth_rates(self):
        return self._game_data["growth_rates"]

    def base_exp(self):
        """Returns dict: {species_name: base_exp_yield}."""
        return self._game_data["base_exp"]

    def starter_families(self):
        """Returns dict: {starter: [family_members]}."""
        return self._game_data["starter_families"]

    def badge_boosts(self):
        """Stat (and Gen 2 type) boosts each badge gives the player in battle."""
        return self._game_data.get("game", {}).get("badge_boosts")

    def rival_fights(self):
        return self._game_data["rival_fights"]

    def gifts(self):
        return self._game_data["gifts"]

    def encounter_met_ids(self):
        return self._game_data["encounter_met_ids"]

    def surf_only_routes(self):
        data = self._game_data["surf_only_routes"]
        return set(data) if isinstance(data, list) else set()

    def route_access_requirements(self):
        return self._game_data["route_access_requirements"]

    def gym_leaders(self):
        """Returns ordered list of gym leader boss names."""
        data = self._game_data["gym_leaders"]
        return data if isinstance(data, list) else []

    def shops(self):
        """Returns dict: {location: [item_names]}. Empty dict if no shop data."""
        return self._game_data.get("shops") or {}

    def trainer_map(self):
        """Returns dict: {location: {count, trainers}}. Empty dict if no data."""
        return self._game_data.get("trainer_map") or {}

    def berry_locations(self):
        """Returns dict: {berry_name: {locations: [{source, badge_req}], ...}}. Empty dict if no data."""
        return self._game_data.get("berry_locations") or {}

    def e4_sequence(self):
        """Returns ordered list of E4 boss names for this game."""
        data = self._game_data.get("game", {}).get("e4_sequence", [])
        return data if isinstance(data, list) else []

    def water_gates(self):
        """Returns {method: boss_name} water access gates from game.json."""
        return self._game_data.get("game", {}).get("water_gates", {})

    def starter_met(self):
        """Returns {location_id, level} for starter detection."""
        return self._game_data.get("game", {}).get("starter_met", {})

    def gift_location_ids(self):
        """Returns set of met location IDs corresponding to town/gift locations."""
        data = self._game_data.get("game", {}).get("gift_location_ids", [])
        return set(data) if isinstance(data, list) else set()

    def version_exclusive_config(self):
        """Returns the version_exclusives config from game.json, or empty dict.

        Schema: {"versions": {"firered": ["fr_only"], ...}, "labels": {"fr_only": "FR", ...}}
        """
        return self._game_data.get("game", {}).get("version_exclusives", {})

    def get_version_include_suffixes(self, version):
        """Get encounter key suffixes to include for the active game version.

        If version is not recognized (or game has no exclusives), includes all suffixes.
        """
        ve = self.version_exclusive_config()
        versions_map = ve.get("versions", {})
        if not versions_map:
            return []
        include = versions_map.get(version, [])
        if not include:
            # Unknown version: include all exclusives
            return [s for v_suffixes in versions_map.values() for s in v_suffixes]
        return include

    def get_exclusive_labels(self):
        """Returns {suffix: label} for display (e.g. {"fr_only": "FR", "lg_only": "LG"})."""
        return self.version_exclusive_config().get("labels", {})

    # ─── Convenience: get species data in legacy tuple format ────────────

    def species_tuple(self, name):
        """Get species data as (types, base_stats_tuple, abilities) for backward compat."""
        sp = self._game_data["species"].get(name)
        if not sp:
            return None
        bs = sp["base_stats"]
        return (sp["types"], (bs["hp"], bs["atk"], bs["def"], bs["spa"], bs["spd"], bs["spe"]), sp["abilities"])

    def move_tuple(self, name):
        """Get move data as (type, power, accuracy) for backward compat."""
        clean = canonical_move(name.split(" (")[0].strip())
        m = self._game_data["moves"].get(clean)
        if not m:
            return None
        return (m["type"], m["power"], m["accuracy"])

    def move_category(self, move_name):
        """Get the category of a move. Gen 4+ reads from moves.json, Gen 3 uses type split."""
        clean = canonical_move(move_name.split(" (")[0].strip())
        m = self._game_data["moves"].get(clean)
        # Gen 2-3 split by type; some of their data files still carry a
        # per-move category taken from later games, which must be ignored.
        if m and "category" in m and self.generation >= 4:
            return m["category"]
        # Fallback: type-based (Gen 3)
        if m:
            mtype = m["type"]
            if mtype in self.physical_types():
                return "Physical"
            elif mtype in self.special_types():
                return "Special"
            return "Status"
        return None


# ─── Module-level singleton ──────────────────────────────────────────────────
registry = GameRegistry()
