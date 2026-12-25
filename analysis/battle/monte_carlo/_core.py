"""Monte Carlo battle simulator for Nuzlocke analysis.

Plays N battles turn by turn. The enemy trainer decides like in the games
(ai_scripts), every move does what it does in them (battle_state) and the player
follows player_ai. Damage comes from the calculator's matchups.

Produces aggregate statistics: win rate, expected deaths, death
distribution, turn timeline, and move frequency data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from analysis.battle.ai_scripts import (
    next_mon, pick_item, predict_move, sample, type_effectiveness, wants_to_switch,
)
from analysis.battle.ai_scripts._core import cannot_leave
from analysis.battle.ai_scripts.trainer_gen3 import FIRST_TURN, HEALS
from analysis.battle.battle_state import BattleState, FighterState
from analysis.battle.battle_state.effects import cure_status
from analysis.battle.battle_state.moves import base_move
from analysis.battle.battle_state.types import item_id
from analysis.battle.player_ai import select_player_move, should_switch
from core.boss_team import mon_key
from core.game_registry import registry
from core.gen_mechanics import GEN
from core.move_names import canonical_move


# -------------------------------------------------------------------------
#  Data classes for results
# -------------------------------------------------------------------------

@dataclass
class TurnSnapshot:
    turn: int = 0
    player_hp_values: list[int] = field(default_factory=list)
    boss_hp_values: list[int] = field(default_factory=list)
    player_species: str = ""
    boss_species: str = ""
    player_moves: list[str] = field(default_factory=list)
    boss_moves: list[str] = field(default_factory=list)
    deaths_so_far: list[int] = field(default_factory=list)


@dataclass
class BattleResults:
    n_trials: int = 0
    win_rate: float = 0.0
    expected_deaths: float = 0.0
    death_distribution: dict[int, float] = field(default_factory=dict)
    avg_turns: float = 0.0
    turn_timeline: list[dict] = field(default_factory=list)
    move_frequency: dict[str, int] = field(default_factory=dict)
    mon_matchup_stats: dict = field(default_factory=dict)
    revealed_moves: dict[str, dict[str, float]] = field(default_factory=dict)
    mon_death_counts: dict[str, int] = field(default_factory=dict)
    switch_log: dict[str, dict[str, int]] = field(default_factory=dict)
    # {to_species: {boss_species: count}} — who AI switches to, per boss

    def to_dict(self) -> dict:
        return {
            "n_trials": self.n_trials,
            "win_rate": round(self.win_rate, 4),
            "expected_deaths": round(self.expected_deaths, 2),
            "death_distribution": {
                str(k): round(v, 4)
                for k, v in sorted(self.death_distribution.items())
            },
            "avg_turns": round(self.avg_turns, 1),
            "turn_timeline": self.turn_timeline,
            "move_frequency": dict(
                sorted(self.move_frequency.items(),
                       key=lambda x: -x[1])[:20]
            ),
            "revealed_moves": self.revealed_moves,
            "mon_death_counts": self.mon_death_counts,
            "switch_log": self.switch_log,
        }


# -------------------------------------------------------------------------
#  Fighters and moves from the bridge matchup data
# -------------------------------------------------------------------------

def _build_moves(entries: list[dict], target: FighterState) -> list[dict]:
    """Move dicts from the "outgoing" or "incoming" list of a matchup."""
    known, moves = registry.battle_moves(), []
    for entry in entries:
        if entry.get("error"):
            continue
        name = canonical_move(entry["move"])
        data = known.get(name, {})
        low, high = entry.get("damage_range", [0, 0])
        moves.append({
            **base_move(name),
            "power": data.get("power") or int(high > 0),
            "damage_min": low,
            "damage_max": high,
            "hits": entry.get("hits", 1),
            "calculated": True,
            "immune": type_effectiveness(data.get("type", "Normal"), target.types) == 0,
        })
    return moves


def _fighter(mon: dict, index: int, is_boss: bool, matchup: dict) -> FighterState:
    stats = matchup.get("boss_stats" if is_boss else "player_stats") or {}
    return FighterState(
        species=mon["species"], types=list(mon.get("types") or ["Normal"]),
        max_hp=mon["hp"], hp=mon["hp"], level=mon.get("level", 50),
        ability=mon.get("ability") or "", item=mon.get("item") or "", gender=mon.get("gender") or "",
        stats=stats, index=index, is_boss=is_boss, owner=mon.get("owner", 0),
    )


# -------------------------------------------------------------------------
#  Mid-battle level-up
# -------------------------------------------------------------------------

def _apply_mid_battle_levelup(player: FighterState, boss: FighterState):
    """After defeating a boss mon, award XP and handle level-up effects.

    Uses the edging assumption: player mon is at 1 XP below its current level.
    If XP from the defeated boss causes a level-up, scale its stats, damage and HP.
    """
    from analysis.battle.planner.plan_helpers import would_level_up, xp_from_defeat

    xp = xp_from_defeat(boss.species, boss.level)
    if xp <= 0:
        return
    did_level, new_level, _ = would_level_up(player.species, player.level, xp)
    if not did_level:
        return

    ratio = new_level / max(1, player.level)
    player.damage_mult *= ratio
    player.level = new_level
    player.stats = {name: int(value * ratio) for name, value in player.stats.items()}
    new_max = max(player.max_hp + 1, int(player.max_hp * ratio))
    player.hp = max(1, int(new_max * player.hp_fraction))
    player.max_hp = new_max


# -------------------------------------------------------------------------
#  Single battle simulation
# -------------------------------------------------------------------------

class _Battle:
    """One fight, from the first mons sent out until a side has none left."""

    MAX_TURNS = 200

    def __init__(self, player_mons, boss_mons, matchups, ai, trainer_items, plan_order, templates):
        self.player_mons, self.boss_mons, self.matchups = player_mons, boss_mons, matchups
        self.ai, self.items = ai, list(trainer_items)
        self.boss_keys = [mon_key(m) for m in boss_mons]
        self.player_keys = [mon_key(m) if m.get("key") else m["species"] for m in player_mons]
        self.templates = templates
        self.order = self._send_order(plan_order)
        self.state = self._new_state(
            [_fighter(m, i, False, self._any_matchup(self.player_keys[i])) for i, m in enumerate(player_mons)],
            [_fighter(m, i, True, self._any_boss_matchup(key))
             for i, (m, key) in enumerate(zip(boss_mons, self.boss_keys))])
        self.replaced: dict = {}
        self.dead_mons: list[str] = []
        self.move_log: dict[str, int] = {}
        self.boss_move_log: dict[str, dict[str, int]] = {}
        self.switch_log: dict[str, dict[str, int]] = {}
        self.turn_data: list[dict] = []

    # -- Setting up ---------------------------------------------------------

    def _new_state(self, player_party, boss_party):
        return BattleState(find_moves=self._find_moves, player_party=player_party, boss_party=boss_party)

    def _start(self):
        self._send_out(self.state.boss_party[0], self.state.player_party[self.order[0]])

    def _send_order(self, plan_order) -> list[int]:
        """Player mons in the order of the plan, then the ones it leaves out."""
        left = list(range(len(self.player_mons)))
        order = []
        for species in plan_order or ():
            index = next((i for i in left if self.player_mons[i]["species"] == species), None)
            if index is not None:
                order.append(index)
                left.remove(index)
        return order + left

    def _any_matchup(self, player_key) -> dict:
        found = self.matchups.get(player_key, {})
        return next((found[k] for k in self.boss_keys if k in found), {})

    def _any_boss_matchup(self, key) -> dict:
        return next((m[key] for m in self.matchups.values() if key in m), {})

    def _find_moves(self, fighter: FighterState, foe: FighterState) -> list[dict]:
        ours, theirs = (foe, fighter) if fighter.is_boss else (fighter, foe)
        key = (fighter.is_boss, ours.index, theirs.index)
        if key not in self.templates:
            matchup = self.matchups.get(self.player_keys[ours.index], {}).get(self.boss_keys[theirs.index], {})
            self.templates[key] = _build_moves(matchup.get("incoming" if fighter.is_boss else "outgoing", []), foe)
        return self.templates[key]

    # -- Decisions ----------------------------------------------------------

    @staticmethod
    def _forced(fighter: FighterState) -> dict | None:
        """The move of a mon that has no choice this turn."""
        return fighter.charging_move or fighter.locked_move or (_RECHARGE if fighter.recharging else None)

    def _boss_action(self):
        """("move", move), ("switch", mon) or ("item", position)."""
        state, boss = self.state, self.state.boss
        forced = self._forced(boss)
        if forced:
            return "move", forced
        mon = wants_to_switch(state)
        if mon:
            return "switch", mon
        item = pick_item(state, self.items)
        if item is not None:
            return "item", item
        moves = state.moves_of(boss)
        if not any(state.can_choose(boss, m) for m in moves):
            return "move", state.struggle(boss)
        return "move", sample(predict_move(self.ai, moves, state))

    def _player_action(self):
        state, player = self.state, self.state.player
        forced = self._forced(player)
        if forced:
            return "move", forced
        moves = [m for m in state.moves_of(player) if state.can_choose(player, m)]
        boss_moves = state.moves_of(state.boss)
        move = select_player_move(state, moves, boss_moves) or state.struggle(player)
        if not cannot_leave(state, player):
            to = should_switch(state, boss_moves, moves, self.matchups, self.boss_keys[state.boss.index],
                               self.player_mons, {m.index: m.hp for m in state.player_party},
                               player.index, self.order)
            if to is not None:
                return "switch", state.player_party[to]
        return "move", move

    # -- Changes of mon -----------------------------------------------------

    def _send_out(self, *mons: FighterState, mid_turn: bool = False):
        for mon in mons:
            self.state.send_out(mon, mid_turn)
        self.state.entry_abilities(*mons)

    def _next_player(self) -> FighterState | None:
        party = self.state.player_party
        return next((party[i] for i in self.order if party[i].alive and party[i] is not self.state.player), None)

    def _replace_fainted(self) -> bool:
        """Send out mons for the ones that fell. False when a side has none left."""
        state = self.state
        player_fell, boss_fell = not state.player.alive, not state.boss.alive
        if player_fell:
            self.dead_mons.append(state.player.species)
        elif boss_fell:
            _apply_mid_battle_levelup(state.player, state.boss)
        # Each side chooses against the mon that the other one has on the field
        entering = []
        if player_fell:
            entering.append(self._next_player())
        if boss_fell:
            entering.append(next_mon(state))
        if None in entering:
            return False
        self._send_out(*entering)
        return all(m.alive for m in entering) or self._replace_fainted()

    def _pass_or_drag(self):
        """Finish Baton Pass and Roar."""
        state = self.state
        if state.passing:
            mon = next_mon(state) if state.passing.is_boss else self._next_player()
            self._send_out(mon, mid_turn=True)
        if state.retreating:
            leaving, state.retreating = state.retreating, None
            mon = next_mon(state) if leaving.is_boss else self._next_player()
            if leaving.alive and mon:
                self._send_out(mon, mid_turn=True)
        if state.dragged:
            others, state.dragged = state.others(state.dragged), None
            if others:
                self._send_out(random.choice(others), mid_turn=True)

    # -- Turns --------------------------------------------------------------

    def run(self) -> dict:
        state = self.state
        self._start()
        fighting = True
        while fighting and state.turn < self.MAX_TURNS:
            state.turn += 1
            fighting = self._turn()
        return {
            "won": not any(m.alive for m in state.boss_party),
            "deaths": len(self.dead_mons),
            "turns": state.turn,
            "move_log": self.move_log,
            "boss_move_log": self.boss_move_log,
            "switch_log": self.switch_log,
            "turn_data": self.turn_data,
            "dead_mons": self.dead_mons,
        }

    def _turn(self) -> bool:
        state = self.state
        player, boss = state.player, state.boss
        (kind, choice), (boss_kind, boss_choice) = self._player_action(), self._boss_action()
        actions = {"player": choice if kind == "move" else None,
                   "boss": boss_choice if boss_kind == "move" else None}
        if actions["boss"] and actions["boss"] is not _RECHARGE:
            self._log_boss_move(boss.species, actions["boss"]["name"])

        if kind == "switch":
            log = self.switch_log.setdefault(choice.species, {})
            log[boss.species] = log.get(boss.species, 0) + 1
            if actions["boss"] and actions["boss"]["effect"] == "EFFECT_PURSUIT":
                state.fleeing = player
                state.take_turn(boss, actions["boss"])
                actions["boss"] = None
            if player.alive:
                self._send_out(choice, mid_turn=True)
        if boss_kind == "switch":
            self._send_out(boss_choice, mid_turn=True)
        elif boss_kind == "item":
            _use_trainer_item(state, self.items[boss_choice])
            self.items[boss_choice] = None

        fighting = True
        order = state.turn_order(*actions.values()) if all(actions.values()) else ["player", "boss"]
        state.pending = {id(getattr(state, who)): move for who, move in actions.items() if move}
        actors = {who: getattr(state, who) for who in order}
        for who in order:
            fighter = getattr(state, who)
            if not actions[who] or fighter is not actors[who]:
                continue  # sent away before its turn: whoever came in does not move
            if not (state.player.alive and state.boss.alive):
                # Crystal ends the turn here; in Gen 3 there is nobody left to hit
                break
            state.take_turn(fighter, actions[who])
            state.acted_first = state.acted_first or fighter
            self._pass_or_drag()
            state.after_action(getattr(state, who))
        if GEN.generation <= 2:
            fighting = self._check_faints()
        if fighting:
            state.process_end_of_turn()

        self.turn_data.append({
            "turn": state.turn,
            "player_hp": state.player.hp,
            "player_max_hp": state.player.max_hp,
            "boss_hp": state.boss.hp,
            "boss_max_hp": state.boss.max_hp,
            "boss_species": boss.species,
            "player_species": player.species,
            "boss_move": actions["boss"]["name"] if actions["boss"] else f"({boss_kind})",
            "player_move": actions["player"]["name"] if actions["player"] else f"({kind})",
        })
        return fighting and self._check_faints()

    def _check_faints(self) -> bool:
        if self.state.player.alive and self.state.boss.alive:
            return True
        return self._replace_fainted()

    def _log_boss_move(self, species: str, name: str):
        self.move_log[name] = self.move_log.get(name, 0) + 1
        log = self.boss_move_log.setdefault(species, {})
        log[name] = log.get(name, 0) + 1


# Stands for the turn a mon spends recharging
_RECHARGE = {"name": "(recharging)", "effect": "", "power": 0, "type": "", "priority": 0}


def _use_trainer_item(state: BattleState, name: str):
    boss, item = state.ai_user, item_id(name)
    if item in ("fullheal", "fullrestore"):
        cure_status(boss)
        boss.confusion_turns = 0
    if item == "fullrestore" or item in HEALS:
        amount = boss.max_hp if item in ("fullrestore", "maxpotion") else HEALS[item]
        boss.hp = min(boss.max_hp, boss.hp + amount)
    elif item == "guardspec":
        state.side_of(boss).mist_turns = 5
    elif item == "direhit":
        boss.focus_energy = True
    elif FIRST_TURN.get(item):
        state.apply_stat_change(boss, FIRST_TURN[item], 1, source=boss)
    boss.first_turn = False


def _simulate_one_battle(player_mons: list[dict], boss_mons: list[dict], matchups: dict, ai_flags,
                         trainer_items: list[str], plan_order: Optional[list[str]] = None,
                         doubles: bool = False, move_templates: Optional[dict] = None) -> dict:
    """Run one complete battle. *move_templates* is shared by the trials of a fight."""
    battle = _Battle
    if doubles and GEN.generation > 2:
        from analysis.battle.monte_carlo.doubles import _DoubleBattle as battle
    return battle(player_mons, boss_mons, matchups, ai_flags, trainer_items, plan_order,
                  {} if move_templates is None else move_templates).run()


# -------------------------------------------------------------------------
#  Main Monte Carlo entry point
# -------------------------------------------------------------------------

def simulate_battle(
    player_mons: list[dict],
    boss_mons: list[dict],
    matchups: dict,
    ai_flags: int | list[str] = 7,
    trainer_items: Optional[list[str]] = None,
    plan_order: Optional[list[str]] = None,
    n_trials: int = 1000,
    doubles: bool = False,
) -> BattleResults:
    """Run Monte Carlo battle simulation.

    Parameters
    ----------
    player_mons : list of dicts
        Each: {species, types, hp, level, ability, item, moves}
    boss_mons : list of dicts
        Each: {species, types, hp, level, ability, item, moves}
    matchups : dict
        Bridge matchup data: matchups[player_species][boss_key]
    ai_flags : int or list of str
        Trainer AI flag bitmap (default 7 = CBM|CV|TTF), or its layers in Crystal
    trainer_items : list of str
        Items of the trainer
    plan_order : list of str
        Ordered player species to send in
    n_trials : int
        Number of simulations to run

    Returns
    -------
    BattleResults with aggregate statistics
    """
    return simulate_battles([dict(
        player_mons=player_mons, boss_mons=boss_mons, matchups=matchups, ai_flags=ai_flags,
        trainer_items=trainer_items, plan_order=plan_order, n_trials=n_trials, doubles=doubles)])[0]


def simulate_battles(fights: list[dict]) -> list[BattleResults]:
    """simulate_battle for several fights at once (its arguments, one dict each)."""
    from analysis.battle.monte_carlo.pool import play_fights
    jobs = []
    for fight in fights:
        args = {"ai_flags": 7, **fight, "trainer_items": fight.get("trainer_items") or []}
        jobs.append((args, args.pop("n_trials", 1000)))
    return [_aggregate(played) for played in play_fights(jobs)]


def _aggregate(played: list[dict]) -> BattleResults:
    """Statistics of the trials of a fight."""
    n_trials = len(played)
    results = BattleResults(n_trials=n_trials)
    death_counts: dict[int, int] = {}
    total_deaths = 0
    total_turns = 0
    wins = 0
    all_move_freq: dict[str, int] = {}
    mon_death_counts: dict[str, int] = {}
    all_switch_log: dict[str, dict[str, int]] = {}

    # Per-turn aggregation
    max_turn_seen = 0
    turn_hp_player: dict[int, list[int]] = {}
    turn_hp_boss: dict[int, list[int]] = {}
    turn_deaths: dict[int, list[int]] = {}

    # Accumulate per-boss-mon move usage across all trials
    all_boss_move_freq: dict[str, dict[str, int]] = {}

    for result in played:
        d = result["deaths"]
        death_counts[d] = death_counts.get(d, 0) + 1
        total_deaths += d
        total_turns += result["turns"]
        if result.get("won", False):
            wins += 1

        # Track which mons died
        for sp in result.get("dead_mons", []):
            mon_death_counts[sp] = mon_death_counts.get(sp, 0) + 1

        for mv, cnt in result.get("move_log", {}).items():
            all_move_freq[mv] = all_move_freq.get(mv, 0) + cnt

        # Accumulate per-boss-mon revealed moves
        for bsp, mcounts in result.get("boss_move_log", {}).items():
            all_boss_move_freq.setdefault(bsp, {})
            for mn, mc in mcounts.items():
                all_boss_move_freq[bsp][mn] = all_boss_move_freq[bsp].get(mn, 0) + mc

        # Accumulate switch log
        for to_sp, boss_counts in result.get("switch_log", {}).items():
            all_switch_log.setdefault(to_sp, {})
            for bsp, cnt in boss_counts.items():
                all_switch_log[to_sp][bsp] = all_switch_log[to_sp].get(bsp, 0) + cnt

        # Aggregate turn data
        for td in result.get("turn_data", []):
            t = td["turn"]
            if t > max_turn_seen:
                max_turn_seen = t
            turn_hp_player.setdefault(t, []).append(td.get("player_hp", 0))
            turn_hp_boss.setdefault(t, []).append(td.get("boss_hp", 0))
            turn_deaths.setdefault(t, []).append(d)

    # Aggregate results
    results.win_rate = wins / n_trials if n_trials > 0 else 0
    results.expected_deaths = total_deaths / n_trials if n_trials > 0 else 0
    results.avg_turns = total_turns / n_trials if n_trials > 0 else 0
    results.death_distribution = {
        k: v / n_trials for k, v in death_counts.items()
    }
    results.move_frequency = all_move_freq

    # Compute revealed moves: per-boss-mon move usage as percentages
    revealed_moves: dict[str, dict[str, float]] = {}
    for bsp, mcounts in all_boss_move_freq.items():
        total_uses = sum(mcounts.values())
        if total_uses == 0:
            continue
        revealed_moves[bsp] = {
            mn: round(mc / total_uses * 100, 1)
            for mn, mc in sorted(mcounts.items(), key=lambda x: -x[1])
        }
    results.revealed_moves = revealed_moves
    results.mon_death_counts = mon_death_counts
    results.switch_log = all_switch_log

    # Build turn timeline (aggregate percentiles)
    timeline = []
    for t in range(1, min(max_turn_seen + 1, 101)):  # Cap at 100 turns
        php = turn_hp_player.get(t, [])
        bhp = turn_hp_boss.get(t, [])
        if not php:
            continue
        php_sorted = sorted(php)
        bhp_sorted = sorted(bhp)
        n = len(php_sorted)

        timeline.append({
            "turn": t,
            "player_hp_avg": sum(php) / n,
            "player_hp_p10": php_sorted[max(0, n // 10 - 1)],
            "player_hp_p90": php_sorted[min(n - 1, 9 * n // 10)],
            "boss_hp_avg": sum(bhp) / len(bhp) if bhp else 0,
            "boss_hp_p10": bhp_sorted[max(0, len(bhp) // 10 - 1)] if bhp else 0,
            "boss_hp_p90": bhp_sorted[min(len(bhp) - 1, 9 * len(bhp) // 10)] if bhp else 0,
        })
    results.turn_timeline = timeline

    return results
