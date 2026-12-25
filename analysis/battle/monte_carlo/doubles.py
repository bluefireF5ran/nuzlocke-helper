"""One double battle, against one trainer or against two with a partner beside the player."""

from __future__ import annotations

import random

from analysis.battle.ai_scripts import choose_with_target, next_mon, pick_item, wants_to_switch
from analysis.battle.battle_state.doubles import DoublesState
from analysis.battle.battle_state.types import held
from analysis.battle.monte_carlo._core import (
    _RECHARGE, _apply_mid_battle_levelup, _Battle, _use_trainer_item,
)
from analysis.battle.player_ai.doubles import choose_action, choose_switch


class _DoubleBattle(_Battle):

    def _new_state(self, player_party, boss_party):
        """Each side sends out two mons, one per trainer if there are two."""
        order = [player_party[i] for i in self.order]
        return DoublesState(find_moves=self._find_moves, player_party=player_party, boss_party=boss_party,
                            slots={False: self._first_two(order), True: self._first_two(boss_party)})

    @staticmethod
    def _first_two(party):
        second = next((m for m in party if m.owner == 1), None)
        return [party[0], second] if second else party[:2]

    # -- Decisions ----------------------------------------------------------

    def _by_trainer(self, user):
        """What an enemy, or the player's partner, does: (kind, choice, target)."""
        state = self.state
        state.focus(user, random.choice([f for f in state.foes(user) if f.alive]))
        mon = wants_to_switch(state)
        if mon:
            state.entering.append(mon)
            return "switch", mon, None
        if user.is_boss and not user.owner:
            item = pick_item(state, self.items)
            if item is not None:
                name, self.items[item] = self.items[item], None
                return "item", name, None
        if not any(state.can_choose(user, m) for m in state.moves_of(user)):
            return "move", state.struggle(user), state.ai_target
        return "move", *choose_with_target(self.ai, state, user)

    def _by_player(self, user, planned):
        state = self.state
        value, move, target, damage = choose_action(state, user, planned)
        mon = choose_switch(state, user, value)
        if mon:
            state.entering.append(mon)
            return "switch", mon, None
        for foe, amount in damage.items():
            planned[foe] = planned.get(foe, 0) + amount
        return "move", move, target

    def _decide(self) -> list:
        state, actions, planned = self.state, [], {}
        state.entering = []
        for user in state.on_field():
            if not user.alive:
                continue
            forced = self._forced(user)
            if forced:
                actions.append((user, "move", forced, self.aims.get(user) or state.opponent(user)))
            elif user.is_boss or user.owner:
                actions.append((user, *self._by_trainer(user)))
            else:
                actions.append((user, *self._by_player(user, planned)))
        state.focus()
        return actions

    # -- Turns --------------------------------------------------------------

    def _start(self):
        self.aims, self.counted = {}, set()
        self.state.focus()
        self.state.entry_abilities(*self.state.on_field())

    def _turn(self) -> bool:
        state = self.state
        state.count_standing()
        actions = self._decide()
        shown = [next((m for m in state.slots[side] if m.alive), state.slots[side][0]) for side in (False, True)]
        names = {side: "(none)" for side in (False, True)}
        for user, kind, choice, _ in actions:
            name = choice["name"] if kind == "move" else f"({kind})"
            if user in shown:
                names[user.is_boss] = name
            if user.is_boss and kind == "move" and choice is not _RECHARGE:
                self._log_boss_move(user.species, name)

        moves = [a for a in actions if a[1] == "move"]
        for user, kind, choice, _ in actions:
            if kind == "switch":
                self._switch(user, choice, moves)
            elif kind == "item":
                state.focus(user, state.opponent(user))
                _use_trainer_item(state, choice)

        moves.sort(key=self._turn_key)
        state.pending = {id(user): move for user, _, move, _ in moves}
        while moves:
            user, _, move, target = moves.pop(0)
            state.queue = moves
            if user.alive and user in state.on_field() and any(f.alive for f in state.foes(user)):
                self._move(user, move, self._now_in_place_of(target))
        state.process_end_of_turn()
        self._record(shown, names)
        return self._refill()

    def _turn_key(self, action):
        user, _, move, _ = action
        quick = held(user) == "quickclaw" and random.random() < 0.2
        tier, speed = (1, 0) if quick else self.state.speed_rank(user)
        return -self.state.priority(user, move), -tier, -speed, random.random()

    def _now_in_place_of(self, target):
        """Moves follow the place on the field, not the mon that was there."""
        while target in self.replaced:
            target = self.replaced[target]
        return target

    def _move(self, user, move, target):
        state = self.state
        if target is user or target not in state.on_field():
            target = state.opponent(user)
        if not target.alive and target.is_boss != user.is_boss:
            target = next(f for f in state.foes(user) if f.alive)
        self.aims[user] = target
        state.focus(user, target)
        state.take_turn(user, move)
        if state.passing:
            leaving = state.passing
            state.focus(leaving, state.opponent(leaving))
            self._swap(leaving, self._choose_next(leaving))
        if state.retreating:
            leaving, state.retreating = state.retreating, None
            entering = self._choose_next(leaving) if leaving.alive else None
            if entering:
                self._swap(leaving, entering)
        if state.dragged:
            dragged, state.dragged = state.dragged, None
            others = state.others(dragged)
            if others:
                self._swap(dragged, random.choice(others))
        state.focus()

    def _switch(self, user, choice, moves):
        state = self.state
        if not user.is_boss and not user.owner:
            log = self.switch_log.setdefault(choice.species, {})
            foe = state.opponent(user).species
            log[foe] = log.get(foe, 0) + 1
        for action in [a for a in moves if a[3] is user and a[2]["effect"] == "EFFECT_PURSUIT"]:
            if user.alive and action[0].alive:
                moves.remove(action)
                state.fleeing = user
                state.focus(action[0], user)
                state.take_turn(action[0], action[2])
        if user.alive:
            self._swap(user, choice)

    def _swap(self, leaving, entering):
        self.replaced[leaving] = entering
        self.replaced.pop(entering, None)
        self.state.swap(leaving, entering, mid_turn=True)
        self.state.entry_abilities(entering)

    # -- Fainted mons -------------------------------------------------------

    def _choose_next(self, fighter):
        """Who takes the place of a mon that fell or used Baton Pass."""
        state = self.state
        left = state.others(fighter)
        if not left:
            return None
        if fighter.is_boss or fighter.owner:
            foes = state.foes(fighter)
            state.focus(fighter, random.choice([f for f in foes if f.alive] or foes))
            return next_mon(state)
        return min(left, key=lambda m: self.order.index(m.index))

    def _refill(self) -> bool:
        """Replace the mons that fell. False when the battle is over."""
        state = self.state
        state.entering = []
        self.replaced = {}
        for mon in state.on_field():
            if mon.alive or mon in self.counted:
                continue
            self.counted.add(mon)
            if mon.is_boss:
                for winner in state.slots[False]:
                    if winner.alive and not winner.owner:
                        _apply_mid_battle_levelup(winner, mon)
            elif not mon.owner:
                self.dead_mons.append(mon.species)
        if not any(m.alive for m in state.boss_party) or not any(
                m.alive for m in state.player_party if not m.owner):
            return False
        changes = []
        for mon in state.on_field():
            if not mon.alive:
                entering = self._choose_next(mon)
                if entering:
                    state.entering.append(entering)
                    changes.append((mon, entering))
        for fallen, entering in changes:
            state.swap(fallen, entering)
        state.entry_abilities(*(m for _, m in changes))
        return self._refill() if any(not m.alive for _, m in changes) else True

    def _record(self, shown, names):
        player, boss = shown
        self.turn_data.append({
            "turn": self.state.turn, "player_hp": player.hp, "player_max_hp": player.max_hp,
            "boss_hp": boss.hp, "boss_max_hp": boss.max_hp, "boss_species": boss.species,
            "player_species": player.species, "boss_move": names[True], "player_move": names[False]})
