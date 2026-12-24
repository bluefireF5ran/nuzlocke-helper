"""Enums, dataclasses and constants for battle state tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import lru_cache

from core.gen_mechanics import GEN

# Moves that hit through semi-invulnerable states (and for double damage)
HITS_FLYING = frozenset({"Thunder", "Twister", "Gust", "Sky Uppercut", "Whirlwind"})
HITS_UNDERGROUND = frozenset({"Earthquake", "Magnitude", "Fissure"})
HITS_UNDERWATER = frozenset({"Surf", "Whirlpool"})

# Held items by what they do; ids are lower case letters and digits
HEALING_ITEMS = {"berry": 10, "goldberry": 30, "berryjuice": 20, "oranberry": 10, "sitrusberry": 30}
# item id -> statuses it cures ("CONFUSION" for confusion)
CURING_ITEMS = {
    "przcureberry": {"PARALYSIS"}, "cheriberry": {"PARALYSIS"},
    "mintberry": {"SLEEP"}, "chestoberry": {"SLEEP"},
    "psncureberry": {"POISON", "TOXIC"}, "pechaberry": {"POISON", "TOXIC"},
    "iceberry": {"BURN"}, "rawstberry": {"BURN"},
    "burntberry": {"FREEZE"}, "aspearberry": {"FREEZE"},
    "bitterberry": {"CONFUSION"}, "persimberry": {"CONFUSION"},
}
CURING_ITEMS["miracleberry"] = CURING_ITEMS["lumberry"] = set().union(*CURING_ITEMS.values())


@lru_cache(maxsize=None)
def item_id(name) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


class Status(Enum):
    NONE = auto()
    SLEEP = auto()
    POISON = auto()
    TOXIC = auto()
    BURN = auto()
    PARALYSIS = auto()
    FREEZE = auto()


class Weather(Enum):
    NONE = auto()
    RAIN = auto()
    SUN = auto()
    SANDSTORM = auto()
    HAIL = auto()


STAT_NAMES = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")

# Everything a mon loses when it leaves the field, with its starting value
_VOLATILE = {
    "confusion_turns": 0, "focus_energy": False, "infatuated": False, "flinch": False,
    "seeded": False, "cursed": False, "nightmare": False, "foresight": False,
    "trapped": False,           # Mean Look and the like
    "trap_turns": 0,            # Wrap, Bind, Fire Spin...
    "protect": False, "endure": False, "protect_uses": 0,
    "perish_count": -1,         # -1 = not active
    "yawn_turns": 0,
    "encored_move": None, "encore_turns": 0,
    "disabled_move": "", "disable_turns": 0,
    "taunt_turns": 0, "tormented": False,
    "rooted": False, "destiny_bond": False, "lock_on": 0, "charged": 0,
    "flash_fire": False, "minimized": False, "defense_curl": False,
    "mud_sport": False, "water_sport": False,
    "substitute_hp": 0, "stockpile": 0,
    "rage": 0,                  # 1 once used, plus one per hit taken
    "bide_turns": 0, "bide_damage": 0,
    "chain": 0,                 # Rollout and Fury Cutter hits in a row
    "choice_move": None,        # locked by a Choice Band
    "loafing": False,           # Truant: will not act next turn
    "recharging": False,
    "charging_move": None,      # move being charged
    "semi_invulnerable": False,
    "rampage_turns": 0,
    "locked_move": None,        # Thrash, Rollout...
    "physical_taken": 0, "special_taken": 0,   # this turn, for Counter and Mirror Coat
    "last_move": None,          # last move used since it came in
    "last_landed": None,        # last move that hit it
    "first_turn": True,         # has not had a turn since it came in
    "turns_out": 0,             # turns it has tried to move
    "just_arrived": False,      # came in this turn instead of moving
}


@dataclass(eq=False)  # two mons with the same values are still two mons
class FighterState:
    species: str = ""
    types: list[str] = field(default_factory=list)
    max_hp: int = 1
    hp: int = 1
    level: int = 50
    ability: str = ""
    item: str = ""
    gender: str = ""              # "M", "F", "N" or "" when unknown
    stats: dict[str, int] = field(default_factory=dict)  # real atk, def, spa, spd, spe
    status: Status = Status.NONE
    sleep_turns: int = 0          # turns left; it acts on the turn this reaches 0
    toxic_counter: int = 0        # last N in N/16
    index: int = 0                # position in its party
    is_boss: bool = False
    moves: list[dict] = field(default_factory=list)      # against the current opponent
    pp: dict[str, int] = field(default_factory=dict)     # by move name, once used
    used_moves: dict[str, dict] = field(default_factory=dict)  # what the opponent has seen
    item_used: bool = False
    ability_known: bool = False
    item_known: bool = False
    damage_mult: float = 1.0      # outgoing damage after a mid-battle level-up

    def __post_init__(self):
        self.innate = (self.ability, list(self.types))
        self.reset_volatile()

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def hp_fraction(self) -> float:
        return self.hp / self.max_hp if self.max_hp > 0 else 0.0

    def pp_left(self, move: dict) -> int:
        name = move["name"]
        return self.pp[name] if name in self.pp else move["pp"]

    def reset_volatile(self):
        """Clear everything that ends when the mon leaves the field."""
        self.__dict__.update(_VOLATILE)
        self.ability, self.types = self.innate[0], list(self.innate[1])
        self.stages = dict.fromkeys(STAT_NAMES, 0)
        if self.status == Status.TOXIC:
            self.toxic_counter = 0
            if GEN.generation <= 2:
                self.status = Status.POISON

    def interrupt(self):
        """The mon could not act: whatever it was in the middle of ends."""
        self.charging_move = self.locked_move = None
        self.semi_invulnerable = False
        self.rampage_turns = self.chain = self.bide_turns = 0


@dataclass
class FieldSide:
    """Conditions on one side of the field, in turns left."""
    reflect_turns: int = 0
    light_screen_turns: int = 0
    safeguard_turns: int = 0
    mist_turns: int = 0
    spikes: int = 0
    wish: tuple[int, int] = (0, 0)            # turns left, HP
    future_sight: tuple[int, int] = (0, 0)    # turns left, damage

    @property
    def has_reflect(self) -> bool:
        return self.reflect_turns > 0

    @property
    def has_light_screen(self) -> bool:
        return self.light_screen_turns > 0
