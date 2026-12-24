"""Monte Carlo battle simulator for Nuzlocke analysis (moved from monte_carlo.py).

Runs N probabilistic battles using:
  - AI-predicted boss move selection (from ai_scripts.py)
  - Full status/weather/stat tracking (from battle_state.py)
  - Generation-aware mechanics via GEN (from gen_mechanics.py)
  - Random damage rolls, crits, accuracy, status procs
  - Trainer item usage (potions, full restores)

Produces aggregate statistics: win rate, expected deaths, death
distribution, turn timeline, and move frequency data.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from typing import Optional

from analysis.battle.battle_state import (
    BattleState, FieldSide, FighterState, Status, Weather,
    _SEMI_INVULN_MOVES, _RECHARGE_MOVES, _CHARGING_MOVES, _RAMPAGE_MOVES,
)
from analysis.battle.ai_scripts import (
    predict_move, type_effectiveness, move_category,
    AI_FLAG_CHECK_BAD_MOVE,
)
from analysis.battle.player_ai import select_player_move, should_switch
from core.boss_team import mon_key
from core.gen_mechanics import GEN

# Multi-hit effect set (moves that hit 2+ times)
_MULTI_HIT_EFFECTS = frozenset([
    "EFFECT_MULTI_HIT", "EFFECT_DOUBLE_HIT",
    "EFFECT_TRIPLE_KICK", "EFFECT_TWINEEDLE",
])

# Boss held items that modify damage output (NOT in bridge pre-calc for boss mons)
_BOOS_ITEM_DAMAGE_MULT = {
    "Choice Band":  {"category": "Physical", "mult": 1.5},
    "Choice Specs": {"category": "Special",  "mult": 1.5},
}

# Load move effects data once
_MOVE_DB: dict = {}


def _ensure_move_db():
    global _MOVE_DB
    if _MOVE_DB:
        return
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "move_effects.json")
    path = os.path.normpath(path)
    if os.path.exists(path):
        with open(path) as f:
            _MOVE_DB = json.load(f)


def _get_move_effect(move_name: str) -> str:
    """Look up the effect constant for a move name."""
    _ensure_move_db()
    moves = _MOVE_DB.get("moves", {})
    entry = moves.get(move_name)
    if entry:
        return entry.get("effect", "EFFECT_HIT")
    # Try title-case normalization
    norm = move_name.replace("-", " ").title()
    entry = moves.get(norm)
    if entry:
        return entry.get("effect", "EFFECT_HIT")
    return "EFFECT_HIT"


def _get_move_data(move_name: str) -> dict:
    """Look up full data for a move name from the effects DB."""
    _ensure_move_db()
    moves = _MOVE_DB.get("moves", {})
    entry = moves.get(move_name) or moves.get(move_name.replace("-", " ").title())
    return entry or {}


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
#  Build move dicts for the AI from bridge matchup data
# -------------------------------------------------------------------------

def _boss_item_damage_mult(boss_fighter: FighterState, move_cat: str) -> float:
    """Get damage multiplier from boss held item for a move category.

    The Smogon bridge pre-calc factors in held items for player mons,
    but boss incoming damage comes from matchup data that doesn't include
    boss item modifiers. This compensates for that gap.
    """
    item = boss_fighter.item
    if not item:
        return 1.0
    info = _BOOS_ITEM_DAMAGE_MULT.get(item)
    if info and info["category"] == move_cat:
        return info["mult"]
    return 1.0


def _apply_damage_with_hits(
    state: BattleState,
    attacker: FighterState,
    defender: FighterState,
    move: dict,
    is_crit: bool,
    is_boss: bool = False,
) -> int:
    """Apply damage for a move, handling multi-hit effects.

    For multi-hit moves, rolls hit count and applies each hit sequentially,
    stopping if the defender faints. Returns total damage dealt.
    """
    effect = move.get("effect", "")
    n_hits = state.roll_multi_hit(move) if effect in _MULTI_HIT_EFFECTS else 1

    total_dmg = 0
    for hit_i in range(n_hits):
        if not defender.alive:
            break
        dmg = state.calc_damage(attacker, defender, move, is_crit)

        # Boss item boost (Choice Band/Specs) — not in bridge pre-calc for bosses
        if is_boss:
            cat = move.get("category", "Physical")
            mult = _boss_item_damage_mult(attacker, cat)
            if mult != 1.0:
                dmg = int(dmg * mult)

        state.apply_damage(defender, dmg, move.get("type", ""), attacker=attacker)
        total_dmg += dmg

        # Track damage by category for Counter/Mirror Coat
        cat = move.get("category", "Physical")
        if cat == "Physical":
            defender.last_physical_damage_taken = dmg
        else:
            defender.last_special_damage_taken = dmg

        # Apply secondary effects only on the last hit (or first for non-multi)
        if hit_i == n_hits - 1 or n_hits == 1:
            state.apply_move_effects(attacker, defender, move, total_dmg)

    # Recharge moves: set recharge state
    move_name = move.get("name", "")
    if move_name in _RECHARGE_MOVES:
        attacker.charging_move = {"_recharging": True}

    return total_dmg


def _build_boss_moves(matchup: dict, boss_mon: dict) -> list[dict]:
    """Build move dicts for AI prediction from bridge incoming data."""
    moves = []
    for inc in matchup.get("incoming", []):
        if inc.get("error"):
            continue
        name = inc["move"]
        effect = _get_move_effect(name)
        mdata = _get_move_data(name)
        dmg = inc.get("damage_range", [0, 0])
        moves.append({
            "name": name,
            "effect": effect,
            "power": mdata.get("power", 0),
            "type": mdata.get("type", "Normal"),
            "category": move_category(mdata.get("type", "Normal")),
            "damage_min": dmg[0],
            "damage_max": dmg[1],
            "priority": mdata.get("priority", 0),
            "pp": mdata.get("pp", 10),
            "secondary_chance": mdata.get("secondary_chance", 0),
        })
    return moves


def _build_player_move(matchup: dict) -> Optional[dict]:
    """Get the best outgoing move for the player (legacy fallback)."""
    best = matchup.get("best_outgoing")
    if not best or best.get("damage_range", [0, 0])[1] <= 0:
        return None
    name = best["move"]
    mdata = _get_move_data(name)
    return {
        "name": name,
        "effect": _get_move_effect(name),
        "power": mdata.get("power", 0),
        "type": mdata.get("type", "Normal"),
        "category": move_category(mdata.get("type", "Normal")),
        "damage_min": best["damage_range"][0],
        "damage_max": best["damage_range"][1],
        "priority": mdata.get("priority", 0),
        "pp": 99,
        "secondary_chance": mdata.get("secondary_chance", 0),
    }


def _build_all_player_moves(matchup: dict) -> list[dict]:
    """Build move dicts for ALL outgoing player moves from bridge data."""
    moves = []
    for out in matchup.get("outgoing", []):
        if out.get("error"):
            continue
        name = out["move"]
        effect = _get_move_effect(name)
        mdata = _get_move_data(name)
        dmg = out.get("damage_range", [0, 0])
        moves.append({
            "name": name,
            "effect": effect,
            "power": mdata.get("power", 0),
            "type": mdata.get("type", "Normal"),
            "category": move_category(mdata.get("type", "Normal")),
            "damage_min": dmg[0],
            "damage_max": dmg[1],
            "priority": mdata.get("priority", 0),
            "pp": mdata.get("pp", 10),
            "secondary_chance": mdata.get("secondary_chance", 0),
            "accuracy": mdata.get("accuracy", 100),
        })
    return moves


# -------------------------------------------------------------------------
#  Mid-battle level-up
# -------------------------------------------------------------------------

def _apply_mid_battle_levelup(player: FighterState, boss_mon: dict):
    """After defeating a boss mon, award XP and handle level-up effects.

    Uses the edging assumption: player mon is at 1 XP below its current level.
    If XP from the defeated boss causes a level-up, scale damage_mult and HP.
    """
    from analysis.battle.planner.plan_helpers import (
        xp_from_defeat as _xp,
        would_level_up as _wlu,
    )

    sp = player.species
    current_level = player.level
    boss_sp = boss_mon.get("species", "")
    boss_lv = boss_mon.get("level", 1)

    xp = _xp(boss_sp, boss_lv)
    if xp <= 0:
        return

    did_level, new_level, new_moves = _wlu(sp, current_level, xp)
    if not did_level:
        return

    # Scale damage output by level ratio (approximation for stat increase)
    level_ratio = new_level / max(1, current_level)
    player.damage_mult *= level_ratio
    player.level = new_level

    # Scale max_hp and current HP proportionally
    old_max = player.max_hp
    new_max = max(old_max + 1, int(old_max * level_ratio))
    hp_pct = player.hp / old_max if old_max > 0 else 1.0
    player.max_hp = new_max
    player.hp = max(1, int(new_max * hp_pct))


# -------------------------------------------------------------------------
#  Single battle simulation
# -------------------------------------------------------------------------

def _simulate_one_battle(
    player_mons: list[dict],
    boss_mons: list[dict],
    matchups: dict,
    ai_flags: int,
    trainer_items: list[str],
    plan_order: Optional[list[str]] = None,
    doubles: bool = False,
    move_templates: Optional[dict] = None,
) -> dict:
    """Run one complete battle.  Returns dict with results.

    Parameters
    ----------
    player_mons : list of dicts with keys: species, types, hp, level, ability, item
    boss_mons :   list of dicts with keys: species, types, hp, level, ability, item, moves
    matchups :    bridge matchup data (matchups[player_species][boss_key])
    ai_flags :    trainer AI flags bitmap
    trainer_items: list of item names the trainer has
    plan_order :  optional ordered list of player species to send in
    """
    templates = {} if move_templates is None else move_templates

    def _moves_for(build, mu, *args):
        """Fresh copies (PP is mutated) of the move dicts for one matchup."""
        key = (build, id(mu))  # matchups outlives the cache, so ids are stable
        if key not in templates:
            templates[key] = build(mu, *args)
        return [dict(m) for m in templates[key]]

    state = BattleState(doubles=doubles)
    items_remaining = list(trainer_items)
    deaths = 0
    dead_mons: list[str] = []
    total_turns = 0
    move_log: dict[str, int] = {}
    boss_move_log: dict[str, dict[str, int]] = {}  # {boss_species: {move: count}}
    switch_log: dict[str, dict[str, int]] = {}  # {to_species: {boss_species: count}}
    turn_data: list[dict] = []
    # Persistent PP tracker for boss moves (rebuilt each turn from matchup data)
    boss_pp: dict[str, int] = {}

    # Initialize boss queue
    boss_queue = list(range(len(boss_mons)))
    boss_idx = 0

    # Initialize player queue
    if plan_order:
        player_order = []
        species_to_idx = {}
        for i, pm in enumerate(player_mons):
            species_to_idx.setdefault(pm["species"], []).append(i)
        for sp in plan_order:
            idxs = species_to_idx.get(sp, [])
            if idxs:
                player_order.append(idxs.pop(0))
        # Add remaining
        used = set(player_order)
        for i in range(len(player_mons)):
            if i not in used:
                player_order.append(i)
    else:
        player_order = list(range(len(player_mons)))

    player_idx = 0
    player_hp_map: dict[int, int] = {
        i: pm["hp"] for i, pm in enumerate(player_mons)
    }

    def _init_fighter(mon: dict, hp: int) -> FighterState:
        return FighterState(
            species=mon["species"],
            types=mon.get("types", []),
            max_hp=mon.get("hp", hp),
            hp=hp,
            level=mon.get("level", 50),
            ability=mon.get("ability", ""),
            item=mon.get("item", ""),
        )

    def _load_boss(bi: int):
        bm = boss_mons[bi]
        f = _init_fighter(bm, bm["hp"])
        state.boss = f
        f.reset_volatile()
        # Apply entry hazards on switch-in (preserve boss_side)
        state.apply_hazards_on_switch(f, state.boss_side)

    def _load_player(pi: int):
        pm = player_mons[pi]
        hp = player_hp_map[pi]
        if hp <= 0:
            return False
        f = _init_fighter(pm, hp)
        f.hp = hp
        state.player = f
        f.reset_volatile()
        # Apply entry hazards on switch-in (preserve player_side)
        state.apply_hazards_on_switch(f, state.player_side)
        player_hp_map[pi] = f.hp
        return f.hp > 0

    def _next_alive_player() -> int:
        """Find next alive player mon from the plan order."""
        for pi in player_order:
            if player_hp_map.get(pi, 0) > 0 and pi != player_idx:
                return pi
        return -1

    # Load initial combatants
    _load_boss(boss_queue[boss_idx])

    # Set initial weather from boss lead's ability (before turn 1)
    if GEN.has_abilities and state.boss.ability:
        weather_abilities = {
            "Drizzle": Weather.RAIN,
            "Drought": Weather.SUN,
            "Sand Stream": Weather.SANDSTORM,
            "Snow Warning": Weather.HAIL,
        }
        boss_weather = weather_abilities.get(state.boss.ability)
        if boss_weather:
            state.weather = boss_weather
            state.weather_turns = 0  # permanent from abilities

    if not _load_player(player_order[player_idx]):
        return {"deaths": len(player_mons), "turns": 0, "move_log": {},
                "turn_data": []}

    # Main battle loop
    max_turns = 200
    while boss_idx < len(boss_queue) and total_turns < max_turns:
        total_turns += 1
        state.turn = total_turns

        bm = boss_mons[boss_queue[boss_idx]]
        pm = player_mons[player_order[player_idx]]
        boss_key = mon_key(bm)
        mu = matchups.get(pm["species"], {}).get(boss_key)

        if not mu:
            # No matchup data — skip
            boss_idx += 1
            if boss_idx < len(boss_queue):
                _load_boss(boss_queue[boss_idx])
            continue

        # --- Trainer item check ---
        used_item = state.use_trainer_item(state.boss, items_remaining)
        if used_item:
            # Item turn: player gets a free hit — use best damage move
            p_move = _build_player_move(mu)
            if not p_move:
                # Try all moves for a damaging option
                all_pm = _build_all_player_moves(mu)
                dmg_pm = [m for m in all_pm if m.get("damage_max", 0) > 0]
                if dmg_pm:
                    p_move = max(dmg_pm, key=lambda m: m["damage_max"])
            if p_move:
                is_crit = state.check_crit(state.player, p_move)
                dmg = state.calc_damage(state.player, state.boss, p_move, is_crit)
                state.apply_damage(state.boss, dmg, p_move.get("type", ""), attacker=state.player)
                state.apply_move_effects(state.player, state.boss, p_move, dmg)

            # Record turn
            turn_data.append({
                "turn": total_turns,
                "player_hp": state.player.hp,
                "boss_hp": state.boss.hp,
                "boss_species": bm["species"],
                "player_species": pm["species"],
                "boss_action": f"Item: {used_item}",
            })

            if not state.boss.alive:
                boss_idx += 1
                if boss_idx < len(boss_queue):
                    _load_boss(boss_queue[boss_idx])
                continue
            state.process_end_of_turn()
            player_hp_map[player_order[player_idx]] = state.player.hp
            if not state.player.alive:
                deaths += 1
                dead_mons.append(pm["species"])
                npi = _next_alive_player()
                if npi < 0:
                    break
                player_idx = player_order.index(npi)
                _load_player(player_order[player_idx])
            continue

        # --- AI move selection ---
        boss_moves = _moves_for(_build_boss_moves, mu, bm)
        # Apply persistent PP tracking (moves are rebuilt each turn)
        for _bm in boss_moves:
            _bn = _bm["name"]
            if _bn not in boss_pp:
                boss_pp[_bn] = _bm.get("pp", 10)
            _bm["pp"] = boss_pp[_bn]
        if not boss_moves:
            boss_idx += 1
            if boss_idx < len(boss_queue):
                _load_boss(boss_queue[boss_idx])
            continue

        move_probs = predict_move(ai_flags, boss_moves, state)
        # Sample a move
        boss_move = _sample_move(move_probs)

        # --- Smart player move selection ---
        all_player_moves = _moves_for(_build_all_player_moves, mu)
        player_move = None
        if all_player_moves:
            player_move = select_player_move(
                state, all_player_moves, boss_moves,
                matchups=matchups,
                player_mons=player_mons,
                player_hp_map=player_hp_map,
            )
        if not player_move:
            # Fallback to best outgoing
            player_move = _build_player_move(mu)

        # --- Smart switching check ---
        if player_move and all_player_moves:
            switch_to = should_switch(
                state, boss_moves, all_player_moves, matchups,
                boss_key,
                player_mons, player_hp_map,
                player_order[player_idx], player_order,
            )
            if switch_to is not None:
                # Track switch target
                to_species = player_mons[switch_to]["species"]
                boss_sp = bm["species"]
                switch_log.setdefault(to_species, {})
                switch_log[to_species][boss_sp] = switch_log[to_species].get(boss_sp, 0) + 1

                # Save outgoing mon's HP (it safely returns to the ball)
                player_hp_map[player_order[player_idx]] = state.player.hp

                # Load the switch-in FIRST — boss attacks the incoming mon
                player_idx = player_order.index(switch_to)
                _load_player(player_order[player_idx])

                # Boss gets a free attack on the switch-in mon
                to_mu = matchups.get(to_species, {}).get(boss_key)
                free_dmg = 0
                if to_mu:
                    worst_inc = to_mu.get("worst_incoming", {})
                    if worst_inc:
                        dr = worst_inc.get("damage_range", [0, 0])
                        free_dmg = random.randint(dr[0], max(dr[0], dr[1]))
                state.player.hp = max(0, state.player.hp - free_dmg)
                player_hp_map[player_order[player_idx]] = state.player.hp

                if not state.player.alive:
                    deaths += 1
                    dead_mons.append(to_species)
                    npi = _next_alive_player()
                    if npi < 0:
                        break
                    player_idx = player_order.index(npi)
                    _load_player(player_order[player_idx])

                turn_data.append({
                    "turn": total_turns,
                    "player_hp": state.player.hp,
                    "boss_hp": state.boss.hp,
                    "boss_species": bm["species"],
                    "player_species": to_species,
                    "boss_move": "(switch)",
                })
                continue

        if not player_move:
            # Player truly can't do anything — forced switch
            deaths += 1
            dead_mons.append(pm["species"])
            npi = _next_alive_player()
            if npi < 0:
                break
            player_idx = player_order.index(npi)
            _load_player(player_order[player_idx])
            continue

        # --- Determine move order ---
        order = state.get_move_order(player_move, boss_move)

        boss_acted = False
        player_acted = False
        boss_move_name = boss_move["name"]
        move_log[boss_move_name] = move_log.get(boss_move_name, 0) + 1
        # Per-boss-mon tracking for revealed moves
        boss_sp = bm["species"]
        boss_move_log.setdefault(boss_sp, {})
        boss_move_log[boss_sp][boss_move_name] = boss_move_log[boss_sp].get(boss_move_name, 0) + 1

        for who in order:
            if who == "player" and not player_acted:
                player_acted = True
                if not state.player.alive:
                    continue
                # Recharge turn: skip action entirely
                if state.player.charging_move and \
                   state.player.charging_move.get("_recharging"):
                    state.player.charging_move = None
                    continue
                if not state.check_can_move(state.player):
                    continue
                if state.player.protect:
                    continue

                # Resolve the actual move for this turn
                p_act = player_move
                # Rampage lock: override chosen move with the locked rampage move
                if state.player.rampage_turns > 0 and state.player.rampage_move:
                    p_act = state.player.rampage_move
                if state.player.charging_move:
                    # Completing charge: execute the stored move
                    p_act = state.player.charging_move
                    state.player.charging_move = None
                    state.player.semi_invulnerable = False

                is_crit = state.check_crit(state.player, p_act)
                p_name = p_act.get("name", "")
                if state.boss.protect:
                    pass  # Blocked by Protect
                elif p_act.get("effect") == "EFFECT_OHKO":
                    # Player OHKO: special accuracy (30% base, fails if boss is faster)
                    a_spd = state._effective_speed(state.player)
                    d_spd = state._effective_speed(state.boss)
                    if d_spd < a_spd:
                        lv_diff = state.player.level - state.boss.level
                        ohko_acc = max(0, min(100, lv_diff + 30))
                        if random.randint(1, 100) <= ohko_acc:
                            state.boss.hp = 0
                elif state.check_hit(state.player, state.boss,
                                     p_act.get("accuracy", 100) or 100,
                                     p_name):
                    # Check if this is the START of a two-turn move
                    if p_name in _SEMI_INVULN_MOVES:
                        state.player.charging_move = p_act
                        state.player.semi_invulnerable = True
                    elif p_name in _CHARGING_MOVES:
                        # Solar Beam is instant in sun
                        if p_name == "Solar Beam" and \
                           state.weather == Weather.SUN:
                            dmg = state.calc_damage(state.player, state.boss,
                                                    p_act, is_crit)
                            state.apply_damage(state.boss, dmg, p_act.get("type", ""), attacker=state.player)
                            state.apply_move_effects(state.player, state.boss,
                                                     p_act, dmg)
                        else:
                            state.player.charging_move = p_act
                    else:
                        _apply_damage_with_hits(
                            state, state.player, state.boss,
                            p_act, is_crit, is_boss=False,
                        )
                state.player.last_move = p_act.get("name", "")
                # Rampage start: lock into this move for 2-3 turns
                if p_name in _RAMPAGE_MOVES and state.player.rampage_turns == 0:
                    state.player.rampage_turns = random.randint(*GEN.rampage_turns)
                    state.player.rampage_move = p_act
                # Decrement PP for the used move
                p_act["pp"] = max(0, p_act.get("pp", 1) - 1)

            elif who == "boss" and not boss_acted:
                boss_acted = True
                if not state.boss.alive:
                    continue
                # Recharge turn: skip action entirely
                if state.boss.charging_move and \
                   state.boss.charging_move.get("_recharging"):
                    state.boss.charging_move = None
                    continue
                if not state.check_can_move(state.boss):
                    continue
                if state.boss.protect:
                    continue

                # Resolve the actual move for this turn
                b_act = boss_move
                # Rampage lock: override chosen move with the locked rampage move
                if state.boss.rampage_turns > 0 and state.boss.rampage_move:
                    b_act = state.boss.rampage_move
                if state.boss.charging_move:
                    b_act = state.boss.charging_move
                    state.boss.charging_move = None
                    state.boss.semi_invulnerable = False

                is_crit = state.check_crit(state.boss, b_act)
                b_name = b_act.get("name", "")
                if state.player.protect:
                    pass  # Blocked
                elif b_act.get("effect") == "EFFECT_OHKO":
                    # OHKO: special accuracy (30% base, fails if target is faster)
                    a_spd = state._effective_speed(state.boss)
                    d_spd = state._effective_speed(state.player)
                    if d_spd < a_spd:
                        # Level-based accuracy in Gen 3: (atk_lv - def_lv + 30)%
                        lv_diff = state.boss.level - state.player.level
                        ohko_acc = max(0, min(100, lv_diff + 30))
                        if random.randint(1, 100) <= ohko_acc:
                            state.player.hp = 0
                elif state.check_hit(state.boss, state.player,
                                     b_act.get("accuracy", 100) or 100,
                                     b_name):
                    if b_name in _SEMI_INVULN_MOVES:
                        state.boss.charging_move = b_act
                        state.boss.semi_invulnerable = True
                    elif b_name in _CHARGING_MOVES:
                        if b_name == "Solar Beam" and \
                           state.weather == Weather.SUN:
                            dmg = state.calc_damage(state.boss, state.player,
                                                    b_act, is_crit)
                            state.apply_damage(state.player, dmg, b_act.get("type", ""), attacker=state.boss)
                            state.apply_move_effects(state.boss, state.player,
                                                     b_act, dmg)
                        else:
                            state.boss.charging_move = b_act
                    else:
                        _apply_damage_with_hits(
                            state, state.boss, state.player,
                            b_act, is_crit, is_boss=True,
                        )
                state.boss.last_move = b_act.get("name", "")
                # Rampage start: lock into this move for 2-3 turns
                if b_name in _RAMPAGE_MOVES and state.boss.rampage_turns == 0:
                    state.boss.rampage_turns = random.randint(*GEN.rampage_turns)
                    state.boss.rampage_move = b_act
                # Decrement PP for the used boss move (update tracker)
                _used_bn = b_act.get("name", "")
                if _used_bn in boss_pp:
                    boss_pp[_used_bn] = max(0, boss_pp[_used_bn] - 1)

        # --- End of turn ---
        state.process_end_of_turn()

        # Record turn data
        p_move_name = player_move.get("name", "?") if player_move else "?"
        turn_data.append({
            "turn": total_turns,
            "player_hp": state.player.hp,
            "player_max_hp": state.player.max_hp,
            "boss_hp": state.boss.hp,
            "boss_max_hp": state.boss.max_hp,
            "boss_species": bm["species"],
            "player_species": pm["species"],
            "boss_move": boss_move_name,
            "player_move": p_move_name,
        })

        # Update HP tracking
        player_hp_map[player_order[player_idx]] = state.player.hp

        # --- Check KOs ---
        if not state.boss.alive:
            # Mid-battle level-up: award XP, check if player mon levels up
            _apply_mid_battle_levelup(state.player, bm)

            boss_idx += 1
            if boss_idx < len(boss_queue):
                _load_boss(boss_queue[boss_idx])

        if not state.player.alive:
            deaths += 1
            dead_mons.append(pm["species"])
            npi = _next_alive_player()
            if npi < 0:
                if boss_idx < len(boss_queue):
                    break  # All player mons dead, boss still alive
            else:
                player_idx = player_order.index(npi)
                _load_player(player_order[player_idx])

    won = boss_idx >= len(boss_queue)
    return {
        "won": won,
        "deaths": deaths,
        "turns": total_turns,
        "move_log": move_log,
        "boss_move_log": boss_move_log,
        "switch_log": switch_log,
        "turn_data": turn_data,
        "dead_mons": dead_mons,
    }


def _sample_move(move_probs: list[tuple[dict, float]]) -> dict:
    """Sample a move from the probability distribution."""
    r = random.random()
    cumul = 0.0
    for move, prob in move_probs:
        cumul += prob
        if r < cumul:
            return move
    # Fallback: return last move with nonzero prob
    for move, prob in reversed(move_probs):
        if prob > 0:
            return move
    return move_probs[0][0]


# -------------------------------------------------------------------------
#  Main Monte Carlo entry point
# -------------------------------------------------------------------------

def simulate_battle(
    player_mons: list[dict],
    boss_mons: list[dict],
    matchups: dict,
    ai_flags: int = 7,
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
    ai_flags : int
        Trainer AI flag bitmap (default 7 = CBM|CV|TTF)
    trainer_items : list of str
        Trainer healing items
    plan_order : list of str
        Ordered player species to send in
    n_trials : int
        Number of simulations to run

    Returns
    -------
    BattleResults with aggregate statistics
    """
    if trainer_items is None:
        trainer_items = []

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

    move_templates: dict = {}
    for trial in range(n_trials):
        result = _simulate_one_battle(
            player_mons, boss_mons, matchups, ai_flags,
            trainer_items, plan_order, doubles=doubles,
            move_templates=move_templates,
        )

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
