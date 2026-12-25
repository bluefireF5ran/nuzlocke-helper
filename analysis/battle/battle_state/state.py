"""The state of a battle: damage, accuracy, speed and the use of one move."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from analysis.battle.battle_state import effects
from analysis.battle.battle_state import field as field_effects
from analysis.battle.battle_state import gen4, gen5
from analysis.battle.battle_state import moves as move_data
from analysis.battle.battle_state.types import (
    HITS_FLYING, HITS_UNDERGROUND, HITS_UNDERWATER, FieldSide, FighterState, Status, Weather, held,
)
from core.gen_mechanics import GEN

HIGH_CRIT = frozenset({"EFFECT_HIGH_CRITICAL", "EFFECT_SKY_ATTACK", "EFFECT_BLAZE_KICK", "EFFECT_POISON_TAIL"})
MULTI_HIT = frozenset({"EFFECT_MULTI_HIT", "EFFECT_DOUBLE_HIT", "EFFECT_TRIPLE_KICK", "EFFECT_TWINEEDLE"})
CHARGE_EFFECTS = frozenset({"EFFECT_SOLAR_BEAM", "EFFECT_SKY_ATTACK", "EFFECT_SKULL_BASH",
                            "EFFECT_RAZOR_WIND"}) | gen5.CHARGE
# Damage that no stat, screen or weather changes
FIXED_DAMAGE = frozenset({"EFFECT_LEVEL_DAMAGE", "EFFECT_SONICBOOM", "EFFECT_DRAGON_RAGE", "EFFECT_SUPER_FANG",
                          "EFFECT_PSYWAVE", "EFFECT_ENDEAVOR", "EFFECT_COUNTER", "EFFECT_MIRROR_COAT",
                          "EFFECT_BIDE", "EFFECT_FINAL_GAMBIT"})
PINCH = {"Overgrow": "Grass", "Blaze": "Fire", "Torrent": "Water", "Swarm": "Bug"}
ABSORBING = {"Volt Absorb": "Electric", "Water Absorb": "Water"}
SOUND_MOVES = frozenset({"Growl", "Roar", "Sing", "Supersonic", "Screech", "Snore", "Uproar", "Metal Sound",
                         "Grass Whistle", "Hyper Voice", "Heal Bell", "Perish Song", "Bug Buzz", "Chatter"})
# Crystal's enemies fail these a quarter of the time even when they would hit
_GEN2_UNRELIABLE = frozenset({"EFFECT_SLEEP", "EFFECT_POISON", "EFFECT_TOXIC", "EFFECT_PARALYZE"}
                             | {f"EFFECT_{s}_DOWN{n}" for s in effects.LONG_NAMES for n in ("", "_2")})
# What Baton Pass hands over
_PASSED = ("stages", "confusion_turns", "focus_energy", "seeded", "cursed", "perish_count", "substitute_hp",
           "rooted", "lock_on", "trapped", "aqua_ring", "magnet_rise_turns", "embargo_turns",
           "heal_block_turns")
_WEATHER_BOOST = {(Weather.RAIN, "Water"): 1.5, (Weather.RAIN, "Fire"): 0.5,
                  (Weather.SUN, "Fire"): 1.5, (Weather.SUN, "Water"): 0.5}


@dataclass
class BattleState:
    player: FighterState = field(default_factory=FighterState)
    boss: FighterState = field(default_factory=FighterState)
    player_side: FieldSide = field(default_factory=FieldSide)
    boss_side: FieldSide = field(default_factory=FieldSide)
    player_party: list[FighterState] = field(default_factory=list)
    boss_party: list[FighterState] = field(default_factory=list)
    weather: Weather = Weather.NONE
    weather_turns: int = 0         # 0 = until something changes it
    turn: int = 0                  # 1 on the first turn
    doubles: bool = False
    acted_first: FighterState | None = None   # who has already moved this turn
    dragged: FighterState | None = None       # hit by Roar or Whirlwind
    passing: FighterState | None = None       # used Baton Pass
    trick_room_turns: int = 0
    gravity_turns: int = 0
    pending: dict = field(default_factory=dict)   # id of each mon still to move -> its move
    last_used: str = ""                           # last move used by anybody, for Copycat
    retreating: FighterState | None = None    # hit with U-turn
    fleeing: FighterState | None = None       # being switched out, for Pursuit
    # moves of a mon against an opponent; by default, the ones it holds
    find_moves: Callable = lambda fighter, foe: fighter.moves

    # -- Who is who ---------------------------------------------------------

    def opponent(self, fighter: FighterState) -> FighterState:
        if fighter is self.player or fighter is self.boss:
            return self.boss if fighter is self.player else self.player
        return self.player if fighter.is_boss else self.boss

    def on_field(self) -> list[FighterState]:
        return [self.player, self.boss]

    def foes(self, fighter: FighterState) -> list[FighterState]:
        """Every mon on the other side of the field."""
        return [self.opponent(fighter)]

    def ally(self, fighter: FighterState) -> FighterState | None:
        return None

    def is_last(self, fighter: FighterState) -> bool:
        """Whether everybody else has already moved this turn."""
        return self.acted_first is not None and self.acted_first is not fighter

    def slot_of(self, fighter: FighterState) -> FieldSide:
        """Where Wish and Future Sight wait: one place per mon on the field."""
        return self.side_of(fighter)

    # Who decides now, for the trainer AIs
    @property
    def ai_user(self) -> FighterState:
        return self.boss

    @property
    def ai_target(self) -> FighterState:
        return self.player

    def side_of(self, fighter: FighterState) -> FieldSide:
        return self.player_side if fighter is self.player else self.boss_side

    def safeguarded(self, target: FighterState) -> bool:
        """Safeguard, unless the opponent goes through it."""
        return bool(self.side_of(target).safeguard_turns) and not (
            GEN.generation >= 5 and gen5.goes_through(self.opponent(target)))

    def party_of(self, fighter: FighterState) -> list[FighterState]:
        return (self.player_party if fighter is self.player else self.boss_party) or [fighter]

    def others(self, fighter: FighterState) -> list[FighterState]:
        """Mons of the same party that could come in."""
        return [m for m in self.party_of(fighter) if m is not fighter and m.alive]

    def moves_of(self, mon: FighterState) -> list[dict]:
        """Moves of a mon, active or not, with their damage to the opponent on the field."""
        return self.moves_against(mon, self.player if mon.is_boss else self.boss)

    def moves_against(self, mon: FighterState, foe: FighterState) -> list[dict]:
        moves = self.find_moves(mon, foe)
        if not (mon.altered or foe.altered or mon.moveset):
            return moves
        own = {m["name"]: m for m in moves}
        redo = mon.altered or foe.altered
        return [own[name] if name in own and not redo else move_data.make_move(self, name, mon, foe)
                for name in mon.moveset or own]

    def can_choose(self, fighter: FighterState, move: dict) -> bool:
        """Whether the game lets the mon select the move."""
        name = move["name"]
        if fighter.encored_move and fighter.encored_move["name"] != name:
            return False
        if fighter.choice_move and fighter.choice_move != name:
            return False
        if any(foe.imprisoning and name in move_data.known_moves(self, foe) for foe in self.foes(fighter)):
            return False
        if fighter.tormented and fighter.last_move and fighter.last_move["name"] == name:
            return False
        if gen4.is_barred(self, fighter, move):
            return False
        return (fighter.pp_left(move) > 0 and name != fighter.disabled_move
                and not (fighter.taunt_turns and not move["power"]))

    def struggle(self, fighter: FighterState) -> dict:
        """The move of a mon that cannot use any other."""
        foe = self.opponent(fighter)
        low, high = GEN.calc_damage(fighter.level, 50, self.stat(fighter, "atk"), self.stat(foe, "def"))
        return {"name": "Struggle", "effect": "EFFECT_RECOIL" if GEN.generation <= 3 else "EFFECT_STRUGGLE", "ai_effect": "EFFECT_RECOIL_HIT", "power": 50,
                "type": "", "category": "Physical", "damage_min": low, "damage_max": high, "pp": 1,
                "accuracy": 0, "priority": 0, "secondary_chance": 0, "hits": 1, "contact": True,
                "target": "SELECTED", "flags": ()}

    @property
    def active_weather(self) -> Weather:
        if self.weather != Weather.NONE and GEN.has_abilities and any(
                f.alive and f.ability in ("Cloud Nine", "Air Lock") for f in self.on_field()):
            return Weather.NONE
        return self.weather

    @staticmethod
    def charging_name(fighter: FighterState) -> str:
        return (fighter.charging_move or {}).get("name", "")

    def send_out(self, fighter: FighterState, mid_turn: bool = False):
        """Put a mon on the field and hurt it with the hazards there.

        *mid_turn* when it replaces another instead of moving.
        """
        previous = self._leaving(fighter)
        if previous is not fighter and previous.alive:
            if GEN.has_abilities and previous.ability == "Natural Cure":
                effects.cure_status(previous)
        if previous is not fighter and GEN.generation >= 5:
            gen5.leaves(previous)
        passed = {k: getattr(previous, k) for k in _PASSED} if self.passing is previous else {}
        self.passing = None
        previous.reset_volatile()
        fighter.reset_volatile()
        fighter.__dict__.update(passed)
        fighter.just_arrived = mid_turn
        self._place(fighter, previous)
        for foe in self.foes(fighter):
            if foe.held_by in (None, previous):
                foe.trap_turns, foe.held_by = 0, None
                foe.trapped = foe.infatuated = False
        if not passed:
            fighter.trapped = False
        field_effects.apply_spikes(self, fighter)
        if GEN.generation >= 4 and fighter.alive:
            gen4.hazards(self, fighter, field_effects._hurt)

    def _leaving(self, fighter: FighterState) -> FighterState:
        """The mon whose place *fighter* takes."""
        return self.boss if fighter.is_boss else self.player

    def _place(self, fighter: FighterState, previous: FighterState):
        if fighter.is_boss:
            self.boss = fighter
        else:
            self.player = fighter

    def entry_abilities(self, *fighters: FighterState):
        for fighter in sorted(fighters, key=self.speed_rank, reverse=True):
            field_effects.entry_ability(self, fighter)

    # -- Stats --------------------------------------------------------------

    @staticmethod
    def stat_multiplier(stage: int) -> float:
        return GEN.stat_stage_mult(stage)

    def stat(self, fighter: FighterState, name: str) -> int:
        """Real stat, without stages."""
        if not fighter.stats:
            fighter.stats = effects.stats_from_species(fighter.species, fighter.level)
        return fighter.stats[name]

    def apply_stat_change(self, fighter: FighterState, stat: str, amount: int,
                          source: FighterState | None = None) -> int:
        """Move a stage by *amount*. Returns the real change."""
        if amount < 0 and source is not fighter and not self._can_lower(fighter, stat):
            return 0
        old = fighter.stages[stat]
        new = fighter.stages[stat] = max(-6, min(6, old + amount))
        if new < old and held(fighter) == "whiteherb":
            fighter.stages = {s: max(0, n) for s, n in fighter.stages.items()}
            effects.use_up_item(fighter)
        if new < old and GEN.generation >= 5 and source is not fighter:
            gen5.lowered(self, fighter, source)
        return new - old

    def _can_lower(self, fighter: FighterState, stat: str) -> bool:
        if fighter.substitute_hp or self.side_of(fighter).mist_turns:
            return False
        if GEN.has_abilities:
            ability = fighter.ability
            if ability in ("Clear Body", "White Smoke") or (ability, stat) in (
                    ("Hyper Cutter", "atk"), ("Keen Eye", "accuracy"), ("Big Pecks", "def")):
                fighter.ability_known = True
                return False
        return True

    def speed_of(self, fighter: FighterState) -> int:
        """Speed as compared to decide who moves first."""
        speed = self.stat(fighter, "spe")
        if self.weather != Weather.NONE and GEN.has_abilities and (fighter.ability, self.active_weather) in (
                ("Swift Swim", Weather.RAIN), ("Chlorophyll", Weather.SUN), ("Sand Rush", Weather.SANDSTORM)):
            speed *= 2
        if fighter.stages["spe"]:
            speed = int(speed * GEN.stat_stage_mult(fighter.stages["spe"]))
        if fighter.item and held(fighter) == "machobrace" and GEN.has_abilities:
            speed //= 2
        if fighter.status == Status.PARALYSIS:
            speed //= GEN.paralysis_speed_divisor
        return speed if GEN.generation <= 3 else int(speed * gen4.speed_factor(self, fighter))

    def speed_rank(self, fighter: FighterState) -> tuple[int, int]:
        """What decides who moves first between moves of the same priority: the highest."""
        speed = self.speed_of(fighter)
        if GEN.generation <= 3:
            return 0, speed
        slow = -2 if held(fighter) in ("laggingtail", "fullincense") else -(fighter.ability == "Stall")
        return slow, -speed if slow or self.trick_room_turns else speed

    _effective_speed = speed_of

    # -- Damage -------------------------------------------------------------

    def modified_damage(self, attacker: FighterState, defender: FighterState, move: dict,
                        base: float, is_crit: bool = False) -> int:
        """Damage once stages, status, screens, weather and abilities count.

        *base* is the damage with none of them, as the calculator gives it.
        """
        if base <= 0:
            return 0
        effect, move_type = move["effect"], move["type"]
        if effect in FIXED_DAMAGE:
            return int(base)
        physical = move["category"] == "Physical"
        up = attacker.stages["atk" if physical else "spa"]
        down = defender.stages["def" if physical else "spd"]
        if GEN.generation >= 4:
            up = 0 if defender.ability == "Unaware" else 2 * up if attacker.ability == "Simple" else up
            down = 0 if attacker.ability == "Unaware" else 2 * down if defender.ability == "Simple" else down
        if GEN.generation >= 5:
            up, down = gen5.stages(attacker, defender, move, up, down)
        side = self.side_of(defender)
        screen = side.reflect_turns if physical else side.light_screen_turns
        if GEN.generation >= 5 and gen5.goes_through(attacker):
            screen = 0
        if is_crit:
            if GEN.generation <= 2:
                # Both stages and the screen count, or none of them do
                if up <= down:
                    up = down = screen = 0
            else:
                up, down, screen = max(0, up), min(0, down), 0
        damage = base
        if up or down:
            damage *= GEN.stat_stage_mult(up) / GEN.stat_stage_mult(down)
        if is_crit:
            damage *= 3 if attacker.ability == "Sniper" and GEN.has_abilities else GEN.crit_damage_mult
        if screen:
            damage *= self._screen_factor(defender)

        abilities = GEN.has_abilities
        if physical and attacker.status == Status.BURN and not (abilities and attacker.ability == "Guts"):
            damage *= 0.5
        weather = self.active_weather
        if weather != Weather.NONE:
            damage *= _WEATHER_BOOST.get((weather, move_type), 1)
            if effect == "EFFECT_SOLAR_BEAM" and weather != Weather.SUN and (
                    abilities or weather == Weather.RAIN):
                damage *= 0.5
        if abilities:
            if attacker.ability == "Guts" and physical and attacker.status != Status.NONE:
                damage *= 1.5
            if attacker.hp <= attacker.max_hp // 3 and PINCH.get(attacker.ability) == move_type:
                damage *= 1.5
            if defender.ability == "Marvel Scale" and physical and defender.status != Status.NONE:
                damage /= 1.5
            if attacker.flash_fire and move_type == "Fire":
                damage *= 1.5
            if move_type == "Electric":
                damage *= (2 if attacker.charged else 1) * (0.5 if attacker.mud_sport or defender.mud_sport else 1)
            elif move_type == "Fire" and (attacker.water_sport or defender.water_sport):
                damage *= 0.5
        if GEN.generation >= 4:
            damage *= gen4.damage_factor(self, attacker, defender, move, physical)
        if GEN.generation >= 5:
            damage *= gen5.damage_factor(self, attacker, defender, move)
        if self.doubles:
            damage *= self._spread_factor(defender, move) * (1.5 if attacker.helped else 1)
        return max(1, int(damage * attacker.damage_mult))

    def _screen_factor(self, defender: FighterState) -> float:
        return 0.5

    def _spread_factor(self, defender: FighterState, move: dict) -> float:
        return 1.0

    def power_factor(self, attacker: FighterState, defender: FighterState, move: dict,
                     roll: bool = True) -> float:
        """Real power of this use of the move over the one the calculator took.

        Without *roll*, moves of random power count as average.
        """
        effect, name = move.get("effect", ""), move.get("name", "")
        if effect == "EFFECT_FLAIL":
            left = attacker.hp * 48 // attacker.max_hp
            return next(p for limit, p in ((1, 200), (4, 150), (9, 100), (16, 80), (32, 40), (48, 20))
                        if left <= limit) / 80
        if effect == "EFFECT_ERUPTION":
            return max(1 / 150, attacker.hp / attacker.max_hp)
        factor = 1.0
        if effect == "EFFECT_ROLLOUT":
            factor = 2 ** (attacker.chain + attacker.defense_curl)
        elif effect == "EFFECT_FURY_CUTTER":
            factor = 2 ** min(attacker.chain, 4)
        elif effect == "EFFECT_SPIT_UP":
            factor = attacker.stockpile
        elif effect == "EFFECT_MAGNITUDE" and roll:
            factor = random.choices((10, 30, 50, 70, 90, 110, 150), (5, 10, 20, 30, 20, 10, 5))[0] / 71
        elif effect == "EFFECT_PRESENT" and roll:
            factor = random.choices((40, 80, 120), (4, 3, 1))[0] / 52
        elif effect == "EFFECT_FACADE" and attacker.status not in (Status.NONE, Status.SLEEP, Status.FREEZE) \
                or effect == "EFFECT_SMELLINGSALT" and defender.status == Status.PARALYSIS \
                or effect == "EFFECT_REVENGE" and attacker.physical_taken + attacker.special_taken \
                or effect == "EFFECT_FLINCH_MINIMIZE_HIT" and defender.minimized:
            factor = 2.0
        if effect == "EFFECT_PURSUIT" and defender is self.fleeing:
            factor = 2.0
        elif effect == "EFFECT_RAGE" and not GEN.has_abilities:
            factor = max(1, attacker.rage)
        if defender.semi_invulnerable and name not in ("Thunder", "Sky Uppercut"):
            factor *= 2
        if GEN.generation >= 5:
            factor *= gen5.power_factor(self, attacker, defender, move)
        return factor if GEN.generation <= 3 else factor * gen4.power_factor(self, attacker, defender, move)

    def calc_damage(self, attacker: FighterState, defender: FighterState,
                    move: dict, is_crit: bool = False) -> int:
        """Roll the damage of one hit."""
        effect = move.get("effect", "")
        if effect == "EFFECT_COUNTER":
            return attacker.physical_taken * 2
        if effect == "EFFECT_MIRROR_COAT":
            return attacker.special_taken * 2
        if effect == "EFFECT_FINAL_GAMBIT":
            return attacker.hp
        if effect == "EFFECT_SUPER_FANG":
            return max(1, defender.hp // 2)
        if effect == "EFFECT_ENDEAVOR":
            return max(0, defender.hp - attacker.hp)
        if effect == "EFFECT_PSYWAVE":
            return max(1, int(attacker.level * random.uniform(0.5, 1.5)))
        high = move.get("damage_max", 0)
        if high <= 0:
            return 0
        low, hits = move.get("damage_min", 0), move.get("hits", 1)
        base = random.uniform(low, high + 0.999) // 1 / hits if low < high else high / hits
        return self.modified_damage(attacker, defender, move,
                                    base * self.power_factor(attacker, defender, move), is_crit)

    def confusion_damage(self, fighter: FighterState) -> int:
        """A 40 power physical hit on itself, with no type."""
        attack = self.stat(fighter, "atk") * GEN.stat_stage_mult(fighter.stages["atk"])
        defense = self.stat(fighter, "def") * GEN.stat_stage_mult(fighter.stages["def"])
        damage = int((2 * fighter.level // 5 + 2) * 40 * attack / max(1, defense)) // 50
        if fighter.status == Status.BURN and fighter.ability != "Guts":
            damage //= 2
        return damage + 2

    def hit(self, defender: FighterState, damage: int) -> int:
        """Take HP away, from its Substitute if it has one. Returns the HP taken."""
        if defender.substitute_hp:
            taken = min(damage, defender.substitute_hp)
            defender.substitute_hp -= taken
            return taken
        if damage >= defender.hp:
            item = held(defender)
            survives = defender.endure or GEN.generation >= 5 and gen5.survives(defender)
            if item == "focusband" and random.random() < (0.12 if GEN.generation <= 2 else 0.1):
                survives = defender.item_known = True
            elif item == "focussash" and defender.hp == defender.max_hp and not survives:
                survives = defender.item_known = True
                effects.use_up_item(defender)
            if survives:
                damage = defender.hp - 1
        taken = min(damage, defender.hp)
        defender.hp -= taken
        return taken

    # -- Chances ------------------------------------------------------------

    def crit_chance(self, attacker: FighterState, defender: FighterState, move: dict) -> float:
        if not move.get("power") or move.get("effect") in FIXED_DAMAGE:
            return 0.0
        if GEN.has_abilities and defender.ability in ("Battle Armor", "Shell Armor"):
            return 0.0
        if self.side_of(defender).lucky_chant_turns:
            return 0.0
        if move.get("effect") == "EFFECT_ALWAYS_CRITICAL":
            return 1.0
        gen2, item = GEN.generation <= 2, held(attacker)
        stage = 2 * ((item == "luckypunch" and attacker.species == "Chansey")
                     or (item == "stick" and attacker.species.startswith("Farfetch")))
        if not (gen2 and stage):
            stage += (1 if gen2 else 2) * attacker.focus_energy
            stage += (2 if gen2 else 1) * (move.get("effect") in HIGH_CRIT)
            stage += item in ("scopelens", "razorclaw")
        stage += attacker.ability == "Super Luck" and GEN.has_abilities
        return GEN.crit_rate(stage)

    def check_crit(self, attacker: FighterState, move: dict, defender: FighterState) -> bool:
        return random.random() < self.crit_chance(attacker, defender, move)

    @staticmethod
    def roll_hits(move: dict, skilled: bool = False) -> int:
        """How many times a multi-hit move hits."""
        effect = move.get("effect", "")
        if effect == "EFFECT_MULTI_HIT":
            if skilled:
                return 5
            if GEN.generation >= 5:
                return gen5.roll_hits()
            return random.choice((2, 2, 2, 3, 3, 3, 4, 5))
        if effect == "EFFECT_TRIPLE_KICK":
            return 3 if GEN.has_abilities else random.randint(1, 3)
        return 2 if effect in MULTI_HIT else 1

    def _reaches(self, defender: FighterState, move: dict) -> bool:
        """Whether a mon in the air, underground or underwater can be hit."""
        if not defender.semi_invulnerable:
            return True
        reach = {"Fly": HITS_FLYING, "Bounce": HITS_FLYING, "Dig": HITS_UNDERGROUND, "Dive": HITS_UNDERWATER}
        return move.get("name") in reach.get(self.charging_name(defender), ())

    def hit_chance(self, attacker: FighterState, defender: FighterState, move: dict) -> float:
        """Chance of passing the accuracy check, 0 to 1."""
        if defender.lock_on or GEN.has_abilities and "No Guard" in (attacker.ability, defender.ability):
            return 1.0
        if not self._reaches(defender, move):
            return 0.0
        accuracy = move.get("accuracy", 100)
        weather, abilities = self.active_weather, GEN.has_abilities
        if move.get("effect") in ("EFFECT_THUNDER", "EFFECT_HURRICANE"):
            if weather == Weather.RAIN:
                return 1.0
            if weather == Weather.SUN:
                accuracy = 50
        if weather == Weather.HAIL and move.get("name") == "Blizzard" and GEN.generation >= 4:
            return 1.0
        if not accuracy:
            return 1.0
        up, down = attacker.stages["accuracy"], defender.stages["evasion"]
        if GEN.generation >= 4:
            up = 0 if defender.ability == "Unaware" else 2 * up if attacker.ability == "Simple" else up
            down = 0 if attacker.ability == "Unaware" else 2 * down if defender.ability == "Simple" else down
            down = min(0, down) if defender.miracle_eye else down
        if move.get("effect") == "EFFECT_IGNORE_STAGES":
            down = 0
        if defender.foresight:
            down = 0 if abilities else min(0, down)
        if abilities:
            chance = accuracy * GEN.acc_eva_mult(up - down)
            if attacker.ability in ("Compoundeyes", "Compound Eyes"):
                chance *= 1.3
            if attacker.ability == "Hustle" and move.get("category") == "Physical":
                chance *= 0.8
            if defender.ability == "Sand Veil" and weather == Weather.SANDSTORM:
                chance *= 0.8
            chance *= {"brightpowder": 0.9, "laxincense": 0.95 if GEN.generation <= 3 else 0.9}.get(held(defender), 1)
            if GEN.generation >= 4:
                chance *= gen4.accuracy_factor(self, attacker, defender)
            if GEN.generation >= 5:
                chance *= gen5.accuracy_factor(self, attacker, defender, move)
        else:
            chance = accuracy * GEN.acc_eva_mult(up) * GEN.acc_eva_mult(-down)
            if held(defender) == "brightpowder":
                chance -= 100 * 20 / 256
        return min(1.0, math.floor(chance) / 100)

    # -- Using a move -------------------------------------------------------

    def check_can_move(self, fighter: FighterState, move: dict | None = None) -> bool:
        return effects.check_can_move(self, fighter, move)

    def take_turn(self, attacker: FighterState, move: dict) -> bool:
        """*attacker* uses *move*. False if it could not act."""
        defender = self.opponent(attacker)
        self.pending.pop(id(attacker), None)
        attacker.destiny_bond = attacker.grudge = False
        attacker.first_turn, first_turn = False, attacker.first_turn
        attacker.turns_out += 1
        locked = attacker.charging_move or attacker.locked_move
        move = self._against_current(attacker, locked or move)
        if not self.check_can_move(attacker, move):
            return False
        released = attacker.charging_move is not None
        attacker.charging_move = None
        attacker.semi_invulnerable = False
        name, effect = move.get("name", ""), move.get("effect", "")
        if not locked:
            cost = 2 if GEN.has_abilities and defender.ability == "Pressure" else 1
            attacker.pp[name] = max(0, attacker.pp_left(move) - cost)
        attacker.used_moves[name] = move
        attacker.moves_used |= {name}
        if held(attacker) in ("choiceband", "choicescarf", "choicespecs") and not attacker.choice_move:
            attacker.choice_move = name
        if effect not in ("EFFECT_FURY_CUTTER", "EFFECT_ROLLOUT", "EFFECT_ECHOED_VOICE"):
            attacker.chain = 0
        if effect != "EFFECT_RAGE":
            attacker.rage = 0

        called = None if released else move_data.called_move(self, move, attacker, defender)
        if called is None and not released:
            attacker.interrupt()
        elif not self._starts_charge(attacker, called or move, released):
            self._use(attacker, defender, called or move, first_turn)
        attacker.last_move = move
        self.last_used = (called or move).get("name", "")
        return True

    def _use(self, attacker: FighterState, defender: FighterState, move: dict, first_turn: bool):
        """Carry out the move against every mon it reaches."""
        flags = move.get("flags", ())
        if "SNATCH" in flags:
            thief = next((f for f in self.on_field() if f.snatching and f.alive and f is not attacker), None)
            if thief:
                thief.snatching = False
                attacker, defender = thief, self.opponent(thief)
        elif "MAGIC_COAT" in flags and defender.bouncing:
            defender.bouncing = False
            attacker, defender = defender, attacker
        self._carry_out(attacker, defender, move, first_turn)

    def _against_current(self, attacker: FighterState, move: dict) -> dict:
        """The same move with its damage to whoever is on the field now."""
        return next((m for m in self.moves_of(attacker) if m["name"] == move["name"]), move)

    def _starts_charge(self, attacker: FighterState, move: dict, released: bool) -> bool:
        effect = move.get("effect", "")
        if released or not (effect in CHARGE_EFFECTS or effect == "EFFECT_SEMI_INVULNERABLE"):
            return False
        if effect == "EFFECT_SOLAR_BEAM" and self.active_weather == Weather.SUN:
            return False
        if held(attacker) == "powerherb":
            effects.use_up_item(attacker)
            if effect == "EFFECT_SKULL_BASH":
                self.apply_stat_change(attacker, "def", 1, source=attacker)
            return False
        attacker.charging_move = move
        attacker.semi_invulnerable = effect == "EFFECT_SEMI_INVULNERABLE"
        if effect == "EFFECT_SKULL_BASH":
            self.apply_stat_change(attacker, "def", 1, source=attacker)
        return True

    def _fails(self, attacker: FighterState, defender: FighterState, move: dict, first_turn: bool) -> bool:
        """Moves with a condition of their own, checked before accuracy."""
        effect = move.get("effect", "")
        return (effect == "EFFECT_DREAM_EATER" and defender.status != Status.SLEEP
                or effect == "EFFECT_SNORE" and attacker.status != Status.SLEEP
                or effect == "EFFECT_SPIT_UP" and not attacker.stockpile
                or effect == "EFFECT_FAKE_OUT" and not first_turn
                or effect == "EFFECT_FOCUS_PUNCH" and attacker.physical_taken + attacker.special_taken > 0
                or effect == "EFFECT_EXPLOSION" and GEN.has_abilities
                and "Damp" in (attacker.ability, defender.ability)
                or GEN.has_abilities and defender.ability == "Soundproof" and move.get("name") in SOUND_MOVES
                and effect not in effects.SELF_EFFECTS
                or GEN.generation >= 4 and gen4.fails(self, attacker, defender, move)
                or GEN.generation >= 5 and gen5.fails(self, attacker, defender, move))

    def _blocked_by_ability(self, defender: FighterState, move: dict) -> bool:
        """Abilities that take the move, and what they get out of it."""
        if not GEN.has_abilities:
            return False
        ability, move_type = defender.ability, move.get("type", "")
        if GEN.generation >= 5 and gen5.draws_in(self, defender, move):
            defender.ability_known = True
            return True
        if ABSORBING.get(ability) == move_type and move.get("power"):
            defender.hp = min(defender.max_hp, defender.hp + max(1, defender.max_hp // 4))
        elif ability == "Flash Fire" and move_type == "Fire" and defender.status != Status.FREEZE:
            defender.flash_fire = True
        elif ability == "Dry Skin" and move_type == "Water" and move.get("power"):
            defender.hp = min(defender.max_hp, defender.hp + max(1, defender.max_hp // 4))
        elif ability == "Motor Drive" and move_type == "Electric":
            self.apply_stat_change(defender, "spe", 1, source=defender)
        elif move_type == "Ground" and move.get("power") and GEN.generation >= 4:
            if gen4.grounded(self, defender) or "Flying" in defender.types:
                return False
        elif not (ability == "Levitate" and move_type == "Ground" and move.get("power")):
            return False
        defender.ability_known = True
        return True

    def _carry_out(self, attacker: FighterState, defender: FighterState, move: dict, first_turn: bool):
        """One move against one mon."""
        breaks = attacker.ability in gen5.MOLD_BREAKERS
        hidden = breaks and defender.ability in gen5.MOLD_BROKEN and defender.ability
        if hidden:
            defender.ability = ""
        self._perform(attacker, defender, move, first_turn)
        if hidden and not defender.ability and not defender.ability_suppressed:
            defender.ability = hidden
        if GEN.generation >= 4:
            for fighter in (defender, attacker):
                gen4.eat_when_hurt(self, fighter)

    def _perform(self, attacker: FighterState, defender: FighterState, move: dict, first_turn: bool):
        effect = move.get("effect", "")
        if effect in effects.SELF_EFFECTS or (effect == "EFFECT_CURSE" and "Ghost" not in attacker.types):
            effects.apply_move_effects(self, attacker, defender, move, 0)
            return
        if effect == "EFFECT_EXPLOSION" and not self._fails(attacker, defender, move, first_turn):
            attacker.hp = 0  # it faints even if the move misses
        if self._fails(attacker, defender, move, first_turn) or not defender.alive:
            attacker.interrupt()
            return
        if effect == "EFFECT_BIDE":
            self._bide(attacker, defender, move)
            return
        defender_blocks = defender.protect and effect not in (
            "EFFECT_FORESIGHT", "EFFECT_FUTURE_SIGHT", "EFFECT_TRANSFORM", "EFFECT_ROLE_PLAY",
            "EFFECT_REMOVE_PROTECT") and move.get("name") != "Shadow Force"
        if defender_blocks or not self._lands(attacker, defender, move):
            if effect == "EFFECT_RECOIL_IF_MISS" and move.get("damage_max"):
                crash = self.calc_damage(attacker, defender, move) // (2 if GEN.has_abilities else 8)
                attacker.hp = max(0, attacker.hp - max(1, crash))
            attacker.interrupt()
            return
        if self._blocked_by_ability(defender, move):
            return
        defender.last_landed, defender.hit_by = move, attacker
        if effect == "EFFECT_OHKO":
            self.hit(defender, defender.max_hp)
        elif effect == "EFFECT_FUTURE_SIGHT":
            side = self.slot_of(defender)
            if not side.future_sight[0]:
                side.future_sight = (3, self.calc_damage(attacker, defender, move))
        elif move.get("power"):
            self._deal(attacker, defender, move)
        elif not (effect == "EFFECT_PARALYZE" and move.get("immune")):
            effects.apply_move_effects(self, attacker, defender, move, 0)

    def _lands(self, attacker: FighterState, defender: FighterState, move: dict) -> bool:
        effect = move.get("effect", "")
        if effect == "EFFECT_OHKO":
            gap = attacker.level - defender.level
            if gap < 0 or move.get("immune") or not self._reaches(defender, move) or (
                    GEN.has_abilities and defender.ability == "Sturdy"):
                return False
            odds = 30 + gap if GEN.has_abilities else (76 + 2 * gap) * 100 / 256
            return random.random() * 100 < odds
        if random.random() >= self.hit_chance(attacker, defender, move):
            return False
        return not (GEN.generation <= 2 and attacker is self.boss and effect in _GEN2_UNRELIABLE
                    and random.random() < 0.25)

    def _bide(self, attacker: FighterState, defender: FighterState, move: dict):
        if attacker.locked_move is None:
            attacker.locked_move, attacker.bide_damage = move, 0
            attacker.bide_turns = 2 if GEN.has_abilities else random.randint(2, 3)
            return
        attacker.bide_turns -= 1
        if attacker.bide_turns <= 0:
            attacker.locked_move = None
            if attacker.bide_damage and not move.get("immune"):
                self.hit(defender, attacker.bide_damage * 2)

    def _deal(self, attacker: FighterState, defender: FighterState, move: dict):
        """Damage of every hit, and the effects that come with it."""
        effect, move_type = move.get("effect", ""), move.get("type", "")
        fixed = effect in ("EFFECT_COUNTER", "EFFECT_MIRROR_COAT", "EFFECT_SUPER_FANG",
                           "EFFECT_ENDEAVOR", "EFFECT_PSYWAVE", "EFFECT_FINAL_GAMBIT")
        if move.get("immune") or (not fixed and move.get("damage_max", 0) <= 0):
            attacker.interrupt()
            return
        if effect == "EFFECT_BRICK_BREAK":  # the screens fall before the damage
            effects.apply_move_effects(self, attacker, defender, move, 0)
        total = 0
        beat_up = self._beat_up(attacker, defender, move) if effect == "EFFECT_BEAT_UP" else None
        for i in range(self.roll_hits(move, attacker.ability == "Skill Link") if beat_up is None else len(beat_up)):
            crit = self.check_crit(attacker, move, defender)
            damage = beat_up[i] * (1 + crit) if beat_up else self.calc_damage(attacker, defender, move, crit)
            if not damage:
                break
            had_substitute = defender.substitute_hp > 0
            if effect == "EFFECT_FALSE_SWIPE" and not had_substitute:
                damage = min(damage, defender.hp - 1)
            taken = self.hit(defender, damage)
            total += taken
            if not had_substitute:
                self._on_damage(attacker, defender, move, taken)
                if GEN.generation >= 4:
                    gen4.after_hit(self, attacker, defender, move, crit)
                if GEN.generation >= 5:
                    gen5.after_hit(self, attacker, defender, move)
            if not defender.alive:
                break
        if total and move_type == "Fire" and defender.status == Status.FREEZE:
            effects.cure_status(defender)
        if attacker.alive or effect == "EFFECT_EXPLOSION":
            effects.apply_move_effects(self, attacker, defender, move, total)
        if not defender.alive and defender.destiny_bond:
            attacker.hp = 0
        if not defender.alive and defender.grudge:
            attacker.pp[move["name"]] = 0
        self._after_hitting(attacker, move)
        if GEN.has_abilities:
            gen4.after_move(attacker, total, move)
        if GEN.generation >= 5 and total:
            gen5.spends_gem(attacker, move)
            gen5.after_move(self, attacker, defender, total)
        if total and attacker.alive and defender.alive and held(attacker) == "kingsrock" \
                and effect == "EFFECT_HIT" and random.random() < (0.12 if GEN.generation <= 2 else 0.1):
            defender.flinch = True

    def _beat_up(self, attacker: FighterState, defender: FighterState, move: dict) -> list[int]:
        """A hit from every healthy mon of the party, with its base Attack and no type."""
        base = effects.base_stats
        return [int(move["power"] * (m.level * 2 // 5 + 2) * base(m.species)[1]
                    / base(defender.species)[2] / 50) + 2
                for m in self.party_of(attacker) if m.alive and m.status == Status.NONE]

    def _on_damage(self, attacker: FighterState, defender: FighterState, move: dict, taken: int):
        if move.get("category", "Physical") == "Physical":
            defender.physical_taken = taken
        else:
            defender.special_taken = taken
        if defender.locked_move and defender.bide_turns:
            defender.bide_damage += taken
        if defender.rage and defender.alive:
            defender.rage += 1
            if GEN.has_abilities:
                self.apply_stat_change(defender, "atk", 1, source=defender)
        if GEN.has_abilities and move.get("contact"):
            self._contact(attacker, defender)

    def _contact(self, attacker: FighterState, defender: FighterState):
        ability = defender.ability
        new = GEN.generation >= 4
        if ability in ("Rough Skin", "Iron Barbs"):
            if attacker.ability != "Magic Guard":
                attacker.hp = max(0, attacker.hp - max(1, attacker.max_hp // (8 if new else 16)))
        elif ability == "Effect Spore" and random.random() < (0.3 if new else 0.1):
            effects.try_inflict_status(self, attacker,
                                       random.choice((Status.SLEEP, Status.POISON, Status.PARALYSIS)))
        elif ability in ("Static", "Flame Body", "Poison Point") and random.random() < (0.3 if new else 1 / 3):
            effects.try_inflict_status(self, attacker, {
                "Static": Status.PARALYSIS, "Flame Body": Status.BURN}.get(ability, Status.POISON))
        elif ability == "Cute Charm" and random.random() < (0.3 if new else 1 / 3):
            effects.EFFECTS["EFFECT_ATTRACT"](self, defender, attacker, 0)

    def _after_hitting(self, attacker: FighterState, move: dict):
        effect = move.get("effect", "")
        if effect == "EFFECT_RECHARGE":
            attacker.recharging = True
        elif effect == "EFFECT_RAMPAGE" and not attacker.rampage_turns:
            attacker.locked_move = move
            attacker.rampage_turns = random.randint(*GEN.rampage_turns)
        elif effect == "EFFECT_UPROAR" and not attacker.uproar_turns:
            attacker.locked_move = move
            attacker.uproar_turns = random.randint(2, 5) if GEN.generation <= 3 else random.randint(3, 6)
            for fighter in self.on_field():
                if fighter.status == Status.SLEEP and fighter.ability != "Soundproof":
                    effects.cure_status(fighter)
        elif effect == "EFFECT_SPIT_UP":
            effects.release_stockpile(self, attacker)
        elif effect == "EFFECT_FURY_CUTTER":
            attacker.chain += 1
        elif effect == "EFFECT_ROLLOUT":
            attacker.chain += 1
            attacker.locked_move = move if attacker.chain < 5 else None
            attacker.chain %= 5

    # -- Turns --------------------------------------------------------------

    @staticmethod
    def priority(fighter: FighterState, move: dict) -> int:
        return gen5.priority(fighter, move) if GEN.generation >= 5 else move.get("priority", 0)

    def turn_order(self, player_move: dict, boss_move: dict) -> list[str]:
        """Who moves first: ["player", "boss"] or the other way round."""
        p_move = self.player.charging_move or self.player.locked_move or player_move
        b_move = self.boss.charging_move or self.boss.locked_move or boss_move
        gap = self.priority(self.player, p_move) - self.priority(self.boss, b_move)
        if not gap:
            claw = 60 / 256 if GEN.generation <= 2 else 0.2
            speeds = [(1, 0) if held(f) == "quickclaw" and random.random() < claw else self.speed_rank(f)
                      for f in (self.player, self.boss)]
            gap = (speeds[0] > speeds[1]) - (speeds[0] < speeds[1]) or random.choice((1, -1))
        return ["player", "boss"] if gap > 0 else ["boss", "player"]

    def after_action(self, fighter: FighterState):
        """Crystal's poison, burn, Leech Seed... come right after each mon's move."""
        if GEN.generation <= 2 and fighter.alive and self.opponent(fighter).alive:
            field_effects.residual_damage(self, fighter)

    def process_end_of_turn(self):
        field_effects.end_of_turn(self)
        for fighter in self.on_field():
            fighter.first_turn = fighter.first_turn and fighter.just_arrived
            fighter.just_arrived = False
        self.acted_first = self.fleeing = None
        self.pending = {}
