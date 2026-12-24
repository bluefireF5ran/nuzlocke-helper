"""The state of a double battle: two mons on each side of the field.

Moves are still carried out between a user and one target, so everything else in
battle_state works as in a single battle. `focus` says who they are; a move that
hits several mons is carried out against each of them.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from analysis.battle.battle_state.effects import SELF_EFFECTS
from analysis.battle.battle_state.moves import base_move, called_move, known_moves, with_damage
from analysis.battle.battle_state.state import BattleState
from analysis.battle.battle_state.types import FieldSide, FighterState
from core.gen_mechanics import GEN


@dataclass
class DoublesState(BattleState):
    doubles: bool = True
    # mons on the field by side (True for the enemy's); a fainted one stays until it is replaced
    slots: dict[bool, list[FighterState]] = field(default_factory=dict)
    queue: list = field(default_factory=list)       # mons still to move this turn
    entering: list = field(default_factory=list)    # chosen to come in this turn

    def __post_init__(self):
        self._pair: tuple = ()
        self._out: FighterState | None = None
        self._slot_sides = {side: [FieldSide(), FieldSide()] for side in (False, True)}
        self.count_standing()

    def count_standing(self):
        """Mons per side as the damage formula sees them: it is not updated during the turn."""
        self.standing = {side: sum(m.alive for m in mons) for side, mons in self.slots.items()}

    def focus(self, user: FighterState | None = None, target: FighterState | None = None):
        """From now on *user* acts against *target*. With no arguments, nobody does."""
        self._pair = (user, target) if user else ()
        for fighter in self._pair:
            if fighter.is_boss:
                self.boss = fighter
            else:
                self.player = fighter

    # -- Who is who ---------------------------------------------------------

    def on_field(self) -> list[FighterState]:
        return self.slots[False] + self.slots[True]

    def foes(self, fighter: FighterState) -> list[FighterState]:
        return self.slots[not fighter.is_boss]

    def ally(self, fighter: FighterState) -> FighterState | None:
        return next((m for m in self.slots[fighter.is_boss] if m is not fighter), None)

    def opponent(self, fighter: FighterState) -> FighterState:
        if self._pair:
            user, target = self._pair
            if fighter is user or fighter is target:
                return target if fighter is user else user
            for other in self._pair:
                if other.is_boss != fighter.is_boss:
                    return other
        foes = self.foes(fighter)
        return next((f for f in foes if f.alive), foes[0])

    @property
    def ai_user(self) -> FighterState:
        return self._pair[0]

    @property
    def ai_target(self) -> FighterState:
        return self._pair[1]

    def side_of(self, fighter: FighterState) -> FieldSide:
        return self.boss_side if fighter.is_boss else self.player_side

    def slot_of(self, fighter: FighterState) -> FieldSide:
        return self._slot_sides[fighter.is_boss][self.slots[fighter.is_boss].index(fighter)]

    def party_of(self, fighter: FighterState) -> list[FighterState]:
        return self.boss_party if fighter.is_boss else self.player_party

    def others(self, fighter: FighterState) -> list[FighterState]:
        out = self.slots[fighter.is_boss] + self.entering
        return [m for m in self.party_of(fighter) if m.alive and m.owner == fighter.owner and m not in out]

    def is_last(self, fighter: FighterState) -> bool:
        return not self.queue

    # -- Moves --------------------------------------------------------------

    def moves_of(self, mon: FighterState) -> list[dict]:
        return self.moves_against(mon, self.opponent(mon))

    def moves_against(self, mon: FighterState, foe: FighterState) -> list[dict]:
        if mon.is_boss != foe.is_boss:
            return super().moves_against(mon, foe)
        return [with_damage(self, base_move(name), mon, foe) for name in known_moves(self, mon)]

    def _aimed(self, move: dict, user: FighterState, target: FighterState) -> dict:
        """The same move with its damage to *target*."""
        if move["name"] == "Struggle":
            return self.struggle(user)
        own = next((m for m in self.moves_against(user, target) if m["name"] == move["name"]), None)
        aimed = own or with_damage(self, base_move(move["name"]), user, target)
        return called_move(self, aimed, user, target) if move["effect"] == "EFFECT_WEATHER_BALL" else aimed

    def _reached(self, user: FighterState, chosen: FighterState, move: dict) -> list[FighterState]:
        """Whom the move hits, now that it is used."""
        foes, ally = [f for f in self.foes(user) if f.alive], self.ally(user)
        kind = move.get("target", "SELECTED")
        if kind == "BOTH":
            return foes
        if kind == "FOES_AND_ALLY":
            return foes + ([ally] if ally and ally.alive else [])
        if kind == "DEPENDS":
            return [user.hit_by] if user.hit_by in foes else foes[:1]
        if chosen is ally:
            return [ally] if ally.alive else []
        follow = next((f for f in foes if f.follow_me), None)
        if kind in ("SELECTED", "RANDOM") and follow:
            return [follow]
        if kind == "RANDOM":
            return [random.choice(foes)] if foes else []
        target = chosen if chosen in foes else next(iter(foes), None)
        if kind == "SELECTED" and move["type"] == "Electric" and target and target.ability != "Lightning Rod":
            target = next((f for f in foes if f.ability == "Lightning Rod"), target)
        if kind == "SELECTED" and move["type"] == "Water" and target:
            target = next((f for f in foes if f.ability == "Storm Drain"), target)
        return [target] if target else []

    def _use(self, attacker, defender, move, first_turn):
        if move["effect"] in SELF_EFFECTS or move.get("target") in ("USER", "OPPONENTS_FIELD"):
            super()._use(attacker, defender, move, first_turn)
            return
        targets = self._reached(attacker, defender, move)
        if not targets:
            attacker.interrupt()
        for target in targets:
            self.focus(attacker, target)
            super()._use(attacker, target, self._aimed(move, attacker, target), first_turn)

    # -- Damage -------------------------------------------------------------

    def _screen_factor(self, defender: FighterState) -> float:
        return 2 / 3 if self.standing[defender.is_boss] == 2 else 0.5

    def _spread_factor(self, defender: FighterState, move: dict) -> float:
        """Moves that hit several mons are weaker while there are two to hit.

        The calculator always counts that; the moves worked out here never do.
        """
        gen3 = GEN.generation <= 3
        if move.get("target") not in (("BOTH",) if gen3 else ("BOTH", "FOES_AND_ALLY")):
            return 1.0
        share, two = 0.5 if gen3 else 0.75, self.standing[defender.is_boss] == 2
        if move.get("calculated"):
            return 1.0 if two else 1 / share
        return share if two else 1.0

    # -- Changes of mon -----------------------------------------------------

    def swap(self, previous: FighterState, fighter: FighterState, mid_turn: bool = False):
        self._out = previous
        self.send_out(fighter, mid_turn)

    def _leaving(self, fighter: FighterState) -> FighterState:
        return self._out or fighter

    def _place(self, fighter: FighterState, previous: FighterState):
        mons = self.slots[fighter.is_boss]
        mons[mons.index(previous)] = fighter
        self._out, self._pair = None, ()
        super()._place(fighter, previous)

    def process_end_of_turn(self):
        self.focus()
        super().process_end_of_turn()
