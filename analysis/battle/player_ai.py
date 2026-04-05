"""Nuzlocke-optimized player move selection and switching logic.

Safety-first tactical AI that evaluates ALL available player moves
(status, setup, screens, priority, damage) instead of always picking
the highest-damage attack.  Used by the Monte Carlo simulator to produce
realistic win rates for Nuzlocke runs.

Decision priority:
  1. KO the boss this turn (prefer priority moves for speed ties)
  2. Desperation — dying next turn, maximize damage or use priority
  3. Status infliction — Sleep > Paralysis > Toxic > Burn
  4. Setup sweeping — Swords Dance / Dragon Dance / Calm Mind if safe
  5. Screen support — Reflect / Light Screen if team benefits
  6. Best damage — move that KOs boss fastest
  7. Priority finisher — priority move if it finishes even when weaker
"""

from __future__ import annotations

from analysis.battle.battle_state import BattleState, FighterState, Status, Weather
from analysis.battle.ai_scripts import type_effectiveness, move_category

# ── Effect constants for classification ──────────────────────────────────────

# Status-inflicting effects
SLEEP_EFFECTS = frozenset([
    "EFFECT_SLEEP", "EFFECT_YAWN",
])
PARALYSIS_EFFECTS = frozenset([
    "EFFECT_PARALYSIS", "EFFECT_THUNDER_WAVE", "EFFECT_PARALYZE",
    "EFFECT_PARALYZE_HIT", "EFFECT_BODY_SLAM",
])
TOXIC_EFFECTS = frozenset([
    "EFFECT_TOXIC", "EFFECT_POISON",
])
BURN_EFFECTS = frozenset([
    "EFFECT_WILL_O_WISP", "EFFECT_BURN_HIT",
])
# Pure status moves (no damage, just inflict)
PURE_STATUS_EFFECTS = frozenset([
    "EFFECT_SLEEP", "EFFECT_YAWN", "EFFECT_PARALYSIS",
    "EFFECT_THUNDER_WAVE", "EFFECT_PARALYZE",
    "EFFECT_TOXIC", "EFFECT_POISON",
    "EFFECT_WILL_O_WISP", "EFFECT_CONFUSE",
    # Debuffs
    "EFFECT_ACCURACY_DOWN", "EFFECT_EVASION_DOWN",
    "EFFECT_ATTACK_DOWN", "EFFECT_ATTACK_DOWN_2",
    "EFFECT_DEFENSE_DOWN", "EFFECT_DEFENSE_DOWN_2",
    "EFFECT_SPEED_DOWN", "EFFECT_SPEED_DOWN_2",
    "EFFECT_SPECIAL_ATTACK_DOWN", "EFFECT_SPECIAL_DEFENSE_DOWN",
    # Other
    "EFFECT_ATTRACT",
    "EFFECT_FOCUS_ENERGY",
])

# Setup effects (boost own stats)
PHYSICAL_SETUP = frozenset([
    "EFFECT_ATTACK_UP", "EFFECT_ATTACK_UP_2",
    "EFFECT_SWORDS_DANCE", "EFFECT_BULK_UP",
    "EFFECT_DRAGON_DANCE", "EFFECT_BELLY_DRUM",
])
SPECIAL_SETUP = frozenset([
    "EFFECT_SPECIAL_ATTACK_UP", "EFFECT_SPECIAL_ATTACK_UP_2",
    "EFFECT_CALM_MIND", "EFFECT_NASTY_PLOT",
])
SPEED_SETUP = frozenset([
    "EFFECT_SPEED_UP", "EFFECT_SPEED_UP_2",
    "EFFECT_DRAGON_DANCE", "EFFECT_AGILITY",
])
DEFENSE_SETUP = frozenset([
    "EFFECT_DEFENSE_UP", "EFFECT_DEFENSE_UP_2",
    "EFFECT_SPECIAL_DEFENSE_UP", "EFFECT_SPECIAL_DEFENSE_UP_2",
    "EFFECT_BULK_UP", "EFFECT_CALM_MIND", "EFFECT_COSMIC_POWER",
])
ALL_SETUP = PHYSICAL_SETUP | SPECIAL_SETUP | SPEED_SETUP | DEFENSE_SETUP

# Debuff effects (lower opponent stats)
ACCURACY_DOWN_EFFECTS = frozenset([
    "EFFECT_ACCURACY_DOWN",
])
DEFENSE_DOWN_EFFECTS = frozenset([
    "EFFECT_DEFENSE_DOWN", "EFFECT_DEFENSE_DOWN_2",
])
ATTACK_DOWN_EFFECTS = frozenset([
    "EFFECT_ATTACK_DOWN", "EFFECT_ATTACK_DOWN_2",
])
SPEED_DOWN_EFFECTS = frozenset([
    "EFFECT_SPEED_DOWN", "EFFECT_SPEED_DOWN_2",
])
SPDEF_DOWN_EFFECTS = frozenset([
    "EFFECT_SPECIAL_DEFENSE_DOWN",
])
SPATK_DOWN_EFFECTS = frozenset([
    "EFFECT_SPECIAL_ATTACK_DOWN",
])

# Screen effects
SCREEN_EFFECTS = frozenset([
    "EFFECT_REFLECT", "EFFECT_LIGHT_SCREEN", "EFFECT_SAFEGUARD",
])

# Priority move effects
PRIORITY_EFFECTS = frozenset([
    "EFFECT_QUICK_ATTACK",
])

# Type immunities for status
_POISON_IMMUNE = frozenset(["Poison", "Steel"])
_BURN_IMMUNE = frozenset(["Fire"])
_PARA_IMMUNE = frozenset(["Electric"])  # Gen 3+ (actually Gen 6+, Gen 3 has no immunity)
_SLEEP_IMMUNE = frozenset()  # No type immunity to sleep


# ── Helpers ──────────────────────────────────────────────────────────────────

def _is_physical_attacker(moves: list[dict]) -> bool:
    """Check if the player mon's best damage comes from physical moves."""
    best_phys = 0
    best_spec = 0
    for m in moves:
        if m.get("damage_max", 0) <= 0:
            continue
        cat = m.get("category", move_category(m.get("type", "Normal")))
        if cat == "Physical":
            best_phys = max(best_phys, m["damage_max"])
        else:
            best_spec = max(best_spec, m["damage_max"])
    return best_phys >= best_spec


def _boss_is_physical(state: BattleState, boss_moves: list[dict]) -> bool:
    """Check if the boss's threatening moves are primarily physical."""
    phys_dmg = 0
    spec_dmg = 0
    for m in boss_moves:
        if m.get("damage_max", 0) <= 0:
            continue
        cat = m.get("category", move_category(m.get("type", "Normal")))
        if cat == "Physical":
            phys_dmg += m["damage_max"]
        else:
            spec_dmg += m["damage_max"]
    return phys_dmg > spec_dmg


def _worst_incoming_damage(boss_moves: list[dict]) -> int:
    """Maximum single-hit damage from any boss move."""
    return max((m.get("damage_max", 0) for m in boss_moves), default=0)


def _best_incoming_damage(boss_moves: list[dict]) -> int:
    """Minimum of the max damages — best case for which move boss picks."""
    dmg_vals = [m.get("damage_max", 0) for m in boss_moves if m.get("damage_max", 0) > 0]
    return min(dmg_vals) if dmg_vals else 0


def _avg_incoming_damage(boss_moves: list[dict]) -> int:
    """Average max damage across damaging boss moves."""
    dmg_vals = [m.get("damage_max", 0) for m in boss_moves if m.get("damage_max", 0) > 0]
    return int(sum(dmg_vals) / len(dmg_vals)) if dmg_vals else 0


def _can_ko(move: dict, boss_hp: int) -> bool:
    """Can this move KO the boss (minimum roll >= boss HP)?"""
    return move.get("damage_min", 0) >= boss_hp


def _can_ko_max(move: dict, boss_hp: int) -> bool:
    """Can this move KO the boss on max roll?"""
    return move.get("damage_max", 0) >= boss_hp


def _turns_to_survive(player_hp: int, worst_dmg: int) -> int:
    """How many boss attacks can the player survive?"""
    if worst_dmg <= 0:
        return 99
    return max(0, (player_hp - 1) // worst_dmg)


def _status_blocked(effect: str, defender: FighterState) -> bool:
    """Check if status infliction is blocked by type immunity."""
    dtypes = set(defender.types)
    if effect in SLEEP_EFFECTS:
        return bool(dtypes & _SLEEP_IMMUNE)
    if effect in PARALYSIS_EFFECTS:
        # Gen 3 has no Electric immunity to paralysis, but check Limber
        return defender.ability == "Limber"
    if effect in TOXIC_EFFECTS:
        return bool(dtypes & _POISON_IMMUNE)
    if effect in BURN_EFFECTS:
        return bool(dtypes & _BURN_IMMUNE) or defender.ability == "Water Veil"
    return False


def _setup_relevant(effect: str, player_moves: list[dict]) -> bool:
    """Check if a setup move is relevant for the player's attacking moves."""
    if effect in PHYSICAL_SETUP:
        return any(m.get("category") == "Physical" and m.get("damage_max", 0) > 0
                    for m in player_moves)
    if effect in SPECIAL_SETUP:
        return any(m.get("category") == "Special" and m.get("damage_max", 0) > 0
                    for m in player_moves)
    if effect in SPEED_SETUP:
        return True  # Speed is always relevant
    if effect in DEFENSE_SETUP:
        return True  # Defense is always relevant for survival
    return False


def _get_setup_multiplier(effect: str) -> float:
    """Damage multiplier from a single use of a setup move."""
    if effect in ("EFFECT_ATTACK_UP_2", "EFFECT_SWORDS_DANCE",
                   "EFFECT_SPECIAL_ATTACK_UP_2", "EFFECT_NASTY_PLOT"):
        return 2.0  # +2 stages: 4/2 = 2.0x
    if effect == "EFFECT_BELLY_DRUM":
        return 4.0  # +6 stages: 8/2 = 4.0x (costs 50% HP)
    if effect in ("EFFECT_DRAGON_DANCE", "EFFECT_BULK_UP", "EFFECT_CALM_MIND"):
        return 1.5  # +1 atk stage: 3/2 = 1.5x
    if effect in ("EFFECT_ATTACK_UP", "EFFECT_SPECIAL_ATTACK_UP"):
        return 1.5
    return 1.0


def _screen_already_active(effect: str, side: 'FieldSide') -> bool:
    """Check if the screen this move sets is already active."""
    if effect == "EFFECT_REFLECT":
        return side.has_reflect
    if effect == "EFFECT_LIGHT_SCREEN":
        return side.has_light_screen
    if effect == "EFFECT_SAFEGUARD":
        return side.safeguard_turns > 0
    return False


# ── Weather-aware damage estimation ──────────────────────────────────────────

def _weather_damage_range(move: dict, weather: Weather) -> tuple[int, int]:
    """Get weather-adjusted effective damage range for move scoring.

    Bridge pre-calculated damage doesn't include in-battle weather changes.
    This adjusts Fire/Water damage for rain/sun, and penalises Solar Beam
    outside sun (2-turn commitment halves effective DPS).
    """
    dmin = move.get("damage_min", 0)
    dmax = move.get("damage_max", 0)
    move_type = move.get("type", "")

    # Rain: Water 1.5x, Fire 0.5x
    if weather == Weather.RAIN:
        if move_type == "Water":
            dmin = int(dmin * 1.5)
            dmax = int(dmax * 1.5)
        elif move_type == "Fire":
            dmin = dmin // 2
            dmax = dmax // 2
    # Sun: Fire 1.5x, Water 0.5x
    elif weather == Weather.SUN:
        if move_type == "Fire":
            dmin = int(dmin * 1.5)
            dmax = int(dmax * 1.5)
        elif move_type == "Water":
            dmin = dmin // 2
            dmax = dmax // 2

    # Solar Beam takes 2 turns outside sun → halve effective DPS
    if move.get("name", "") == "Solar Beam" and weather != Weather.SUN:
        dmin = dmin // 2
        dmax = dmax // 2

    return (max(0, dmin), max(0, dmax))


# ── Main move selection ──────────────────────────────────────────────────────

def select_player_move(
    state: BattleState,
    player_moves: list[dict],
    boss_moves: list[dict],
    matchups: dict | None = None,
    player_mons: list[dict] | None = None,
    player_hp_map: dict | None = None,
) -> dict | None:
    """Select the best player move for the current situation.

    Parameters
    ----------
    state : BattleState with current player/boss fighters loaded
    player_moves : all available player moves (from _build_all_player_moves)
    boss_moves : boss moves for AI context (from _build_boss_moves)
    matchups : full bridge matchup dict (for switch evaluation)
    player_mons : full player team (for switch evaluation)
    player_hp_map : current HP of each player mon by index

    Returns
    -------
    Selected move dict, or None if no moves available
    """
    if not player_moves:
        return None

    # Encore: force last used move if active
    if state.player.encore_turns > 0 and state.player.last_move:
        encored = [m for m in player_moves
                   if m["name"] == state.player.last_move]
        if encored:
            return encored[0]

    # Taunt: filter out status moves (power == 0)
    if state.player.taunt_turns > 0:
        player_moves = [m for m in player_moves if m.get("power", 0) > 0]
        if not player_moves:
            return None

    dmg_moves = [m for m in player_moves if m.get("damage_max", 0) > 0]
    status_moves = [m for m in player_moves if m.get("effect", "") in PURE_STATUS_EFFECTS]
    setup_moves = [m for m in player_moves if m.get("effect", "") in ALL_SETUP]
    screen_moves = [m for m in player_moves if m.get("effect", "") in SCREEN_EFFECTS]

    # Weather-adjusted damage moves for accurate scoring
    weather = state.weather
    if weather != Weather.NONE:
        dmg_moves = [
            {**m, "damage_min": _weather_damage_range(m, weather)[0],
                    "damage_max": _weather_damage_range(m, weather)[1]}
            for m in dmg_moves
        ]
        # Filter out moves that became useless (e.g. Fire in heavy rain)
        dmg_moves = [m for m in dmg_moves if m.get("damage_max", 0) > 0]

    boss_hp = state.boss.hp
    player_hp = state.player.hp
    worst_boss_dmg = _worst_incoming_damage(boss_moves)
    avg_boss_dmg = _avg_incoming_damage(boss_moves)
    turns_alive = _turns_to_survive(player_hp, worst_boss_dmg)

    # ── Priority 1: KO the boss this turn ────────────────────────────
    # Prefer priority moves if boss could KO us first (speed tie / faster)
    ko_moves = [m for m in dmg_moves if _can_ko(m, boss_hp)]
    if ko_moves:
        # If boss can KO us, prefer priority moves to strike first
        priority_kos = [m for m in ko_moves if m.get("priority", 0) > 0]
        if priority_kos and worst_boss_dmg >= player_hp:
            return max(priority_kos, key=lambda m: m["damage_min"])
        # Otherwise pick safest (guaranteed) KO with highest min damage
        return max(ko_moves, key=lambda m: m["damage_min"])

    # Max-roll KOs: if a move can KO on max roll, prefer it over weaker guaranteed hits
    max_ko_moves = [m for m in dmg_moves if _can_ko_max(m, boss_hp)]

    # ── Priority 2: Desperation — dying next turn ────────────────────
    if turns_alive <= 0:
        # We're dead this turn if boss attacks first
        # Use priority if it exists, else highest damage
        priority_hits = [m for m in dmg_moves if m.get("priority", 0) > 0]
        if priority_hits:
            return max(priority_hits, key=lambda m: m["damage_max"])
        if dmg_moves:
            return max(dmg_moves, key=lambda m: m["damage_max"])
        return player_moves[0]  # Any move is better than nothing

    # ── Quick-KO check: skip status/setup if we can KO before dying ───
    # Relative check: if our hits_to_ko ≤ effective_turns, we win the race.
    # No point wasting turns on debuffs when we can just attack to win.
    # Speed advantage gives +1 effective turn (boss doesn't hit on kill turn).
    quick_ko = False
    if dmg_moves and boss_hp > 0:
        best_avg = max((m["damage_min"] + m["damage_max"]) / 2 for m in dmg_moves)
        hits_to_ko = boss_hp / best_avg if best_avg > 0 else 999
        player_faster = _is_player_faster(state)
        effective_turns = turns_alive + (1 if player_faster else 0)
        if hits_to_ko <= effective_turns and effective_turns > 0:
            quick_ko = True
        # Edge case: both will die, but we outspeed → we strike first
        elif player_faster and hits_to_ko <= 1 and turns_alive >= 0:
            quick_ko = True

    if not quick_ko:
        # ── Priority 3: Status infliction / debuffs ────────────────────
        if status_moves and turns_alive >= 1:
            # Compute damage context for dynamic threshold
            best_dmg_avg = 0
            if dmg_moves and boss_hp > 0:
                best_dmg_avg = max(
                    (m["damage_min"] + m["damage_max"]) / 2 for m in dmg_moves
                )
            best_status = _pick_status_move(
                status_moves, state, boss_moves, turns_alive,
                best_dmg_pct=best_dmg_avg / boss_hp if boss_hp > 0 else 0,
            )
            if best_status:
                return best_status

        # ── Priority 4: Setup sweeping ───────────────────────────────────
        if setup_moves and state.turn <= 2 and turns_alive >= 2:
            best_setup = _pick_setup_move(
                setup_moves, dmg_moves, state, boss_hp, worst_boss_dmg, turns_alive
            )
            if best_setup:
                return best_setup

        # ── Priority 5: Screen support ───────────────────────────────────
        if screen_moves and turns_alive >= 2:
            best_screen = _pick_screen_move(
                screen_moves, state, boss_moves
            )
            if best_screen:
                return best_screen

    # ── Priority 6: Best damage ──────────────────────────────────────
    # Prefer the move that KOs boss fastest: max_roll KOs first, then highest avg
    if max_ko_moves:
        return max(max_ko_moves, key=lambda m: m["damage_min"])

    if dmg_moves:
        # Pick the move with highest average damage
        return max(dmg_moves, key=lambda m: (m["damage_min"] + m["damage_max"]) / 2)

    # ── Fallback: any move ───────────────────────────────────────────
    return player_moves[0]


# ── Status move selection ────────────────────────────────────────────────────

def _pick_status_move(
    status_moves: list[dict],
    state: BattleState,
    boss_moves: list[dict],
    turns_alive: int,
    best_dmg_pct: float = 0.0,
) -> dict | None:
    """Pick the best status move to use, if any.

    best_dmg_pct: our best damage move as fraction of boss HP (0.0-1.0).
    Mons with decent damage output (>15%) should only use high-value
    status moves (sleep, para, burn), not low-value debuffs (Tail Whip).
    """
    boss = state.boss
    player = state.player

    candidates = []

    for m in status_moves:
        eff = m.get("effect", "")

        score = 0

        # ── Core statuses (only if boss isn't already statused) ──
        if eff in SLEEP_EFFECTS and boss.status == Status.NONE:
            if not _status_blocked(eff, boss):
                score = 100
                if eff == "EFFECT_YAWN":
                    score = 60
        elif eff in PARALYSIS_EFFECTS and boss.status == Status.NONE:
            if not _status_blocked(eff, boss):
                # Paralysis is always high value: 25% full para chance
                # + speed halved helps future switches too
                player_faster = _is_player_faster(state)
                score = 70 if not player_faster else 55
        elif eff in TOXIC_EFFECTS and boss.status == Status.NONE:
            if not _status_blocked(eff, boss):
                if turns_alive >= 3:
                    score = 55
        elif eff in BURN_EFFECTS and boss.status == Status.NONE:
            if not _status_blocked(eff, boss):
                if _boss_is_physical(state, boss_moves):
                    score = 65
                else:
                    score = 20
        elif eff == "EFFECT_CONFUSE":
            if boss.confusion_turns <= 0:
                score = 35

        # ── Debuffs (can stack, with diminishing returns) ──
        # Offensive debuffs (reduce boss threat) are MORE valuable than
        # defensive debuffs (lower boss defenses) for Nuzlocke survival.
        # Charm/atk-down and Sand Attack/acc-down directly reduce incoming
        # damage, while Leer/def-down only helps our damage output.
        # Scores diminish as stages stack so the AI naturally rotates
        # through different debuffs instead of spamming one.
        elif eff in ATTACK_DOWN_EFFECTS:
            cur = boss.stages.get("atk", 0)
            drop = 2 if "2" in eff else 1
            if cur > -4 and _boss_is_physical(state, boss_moves):
                # Diminishing: first 2 drops (0→-2) are most impactful
                if cur >= 0:
                    score = 60 if drop == 2 else 40
                elif cur >= -1:
                    score = 50 if drop == 2 else 30
                elif cur >= -2:
                    score = 30 if drop == 2 else 18
                else:
                    score = 15 if drop == 2 else 8
        elif eff in ACCURACY_DOWN_EFFECTS:
            cur = boss.stages.get("accuracy", 0)
            if cur > -4:
                if cur >= 0:
                    score = 55
                elif cur >= -1:
                    score = 40
                elif cur >= -2:
                    score = 25
                else:
                    score = 12
        elif eff in SPEED_DOWN_EFFECTS:
            if not _is_player_faster(state):
                drop = 2 if "2" in eff else 1
                score = 40 if drop == 2 else 25
        elif eff in DEFENSE_DOWN_EFFECTS:
            cur = boss.stages.get("def", 0)
            drop = 2 if "2" in eff else 1
            if cur > -4:
                # Diminishing: helps sweeper but less than atk-down
                if cur >= 0:
                    score = 35 if drop == 2 else 22
                elif cur >= -1:
                    score = 25 if drop == 2 else 15
                else:
                    score = 15 if drop == 2 else 8
        elif eff in SPATK_DOWN_EFFECTS:
            cur = boss.stages.get("spa", 0)
            if cur > -4 and not _boss_is_physical(state, boss_moves):
                score = 35 if cur >= 0 else 20
        elif eff in SPDEF_DOWN_EFFECTS:
            cur = boss.stages.get("spd", 0)
            if cur > -4 and not _boss_is_physical(state, boss_moves):
                score = 25 if cur >= 0 else 15

        # ── Attract ──
        elif eff == "EFFECT_ATTRACT":
            if not boss.infatuated:
                score = 40

        # ── Focus Energy ──
        elif eff == "EFFECT_FOCUS_ENERGY":
            if not player.focus_energy and turns_alive >= 3:
                score = 30

        if score > 0:
            acc = m.get("accuracy", 100) or 100
            # Compound Eyes boosts accuracy
            if player.ability == "Compound Eyes":
                acc = min(100, int(acc * 1.3))
            score = score * acc / 100

            # ── Scale by boss HP percentage ──────────────────────────
            # Debuffs/status are more valuable when boss has more HP
            # remaining (they affect more future turns).  At 100% boss
            # HP a debuff is full value; at 20% it's nearly worthless
            # because the boss will die in 1-2 hits anyway.
            if boss.max_hp > 0:
                boss_hp_pct = boss.hp / boss.max_hp
                # Linear scale with floor at 10% so we don't completely
                # zero out situational uses
                hp_scale = max(0.10, boss_hp_pct)
                score = score * hp_scale

            candidates.append((m, score))

    if not candidates:
        return None

    candidates.sort(key=lambda x: -x[1])

    # Dynamic minimum score: if we have decent damage output, skip
    # low-value debuffs.  A mon doing 30%+ per hit shouldn't waste a
    # turn on Tail Whip (score ~20) when attacking is better.
    # But a pivot doing 5% per hit should use any debuff available.
    if best_dmg_pct > 0.30:
        min_score = 40   # Only high-value: sleep, para, burn, atk-down-2
    elif best_dmg_pct > 0.15:
        min_score = 30   # Medium: also allow atk-down-1, acc-down
    else:
        min_score = 0    # Pivot: any debuff is worth using

    if candidates[0][1] < min_score:
        return None

    return candidates[0][0]


def _is_player_faster(state: BattleState) -> bool:
    """Quick speed comparison using stat stages."""
    # This is approximate — real speed calc needs base stats
    # But stat stages give us a reasonable estimate
    p_stage = state.player.stages.get("spe", 0)
    b_stage = state.boss.stages.get("spe", 0)
    if state.boss.status == Status.PARALYSIS:
        b_stage -= 4  # Paralysis ~ quartering speed
    if state.player.status == Status.PARALYSIS:
        p_stage -= 4
    return p_stage >= b_stage  # Approximate: higher stage = faster


# ── Setup move selection ─────────────────────────────────────────────────────

def _pick_setup_move(
    setup_moves: list[dict],
    dmg_moves: list[dict],
    state: BattleState,
    boss_hp: int,
    worst_boss_dmg: int,
    turns_alive: int,
) -> dict | None:
    """Pick a setup move if it meaningfully improves our matchup."""
    if not dmg_moves:
        return None

    best_dmg_move = max(dmg_moves, key=lambda m: (m["damage_min"] + m["damage_max"]) / 2)
    avg_dmg = (best_dmg_move["damage_min"] + best_dmg_move["damage_max"]) / 2

    # Current turns to KO boss
    if avg_dmg <= 0:
        return None
    current_tko = max(1, -(-boss_hp // int(avg_dmg)))  # ceil division

    best_setup = None
    best_improvement = 0

    for m in setup_moves:
        eff = m.get("effect", "")

        # Skip if already maxed out
        if eff in PHYSICAL_SETUP and state.player.stages.get("atk", 0) >= 4:
            continue
        if eff in SPECIAL_SETUP and state.player.stages.get("spa", 0) >= 4:
            continue
        if eff in SPEED_SETUP and state.player.stages.get("spe", 0) >= 4:
            continue

        # Is this setup relevant for our best damage type?
        if not _setup_relevant(eff, dmg_moves):
            continue

        # Belly Drum special: only if we have >50% HP and survive the cut
        if eff == "EFFECT_BELLY_DRUM":
            if state.player.hp <= state.player.max_hp // 2 + 1:
                continue
            # After belly drum, check if worst boss hit kills us
            hp_after = state.player.hp - state.player.max_hp // 2
            if worst_boss_dmg >= hp_after:
                continue

        mult = _get_setup_multiplier(eff)
        boosted_dmg = avg_dmg * mult
        boosted_tko = max(1, -(-boss_hp // int(boosted_dmg)))

        # Improvement: turns saved vs 1 turn spent setting up
        turns_saved = current_tko - boosted_tko
        # Need to save at least 1 turn to be worth the setup turn
        # (and we need to survive long enough to benefit)
        min_benefit = 1
        if turns_alive <= 2:
            min_benefit = 2  # Must save extra if we're in danger

        if turns_saved >= min_benefit:
            # Weight: more turns saved = better, but also consider
            # how many boosted turns we actually get
            remaining_turns = turns_alive - 1  # minus setup turn
            effective_saves = min(turns_saved, remaining_turns)
            improvement = effective_saves * mult

            if improvement > best_improvement:
                best_improvement = improvement
                best_setup = m

    return best_setup


# ── Screen move selection ────────────────────────────────────────────────────

def _pick_screen_move(
    screen_moves: list[dict],
    state: BattleState,
    boss_moves: list[dict],
) -> dict | None:
    """Pick a screen move if it would meaningfully reduce incoming damage."""
    for m in screen_moves:
        eff = m.get("effect", "")

        # Skip if already active
        if _screen_already_active(eff, state.player_side):
            continue

        if eff == "EFFECT_REFLECT":
            # Reflect halves physical damage — valuable if boss is physical
            if _boss_is_physical(state, boss_moves):
                return m
        elif eff == "EFFECT_LIGHT_SCREEN":
            # Light Screen halves special damage
            if not _boss_is_physical(state, boss_moves):
                return m
        elif eff == "EFFECT_SAFEGUARD":
            # Safeguard prevents status — valuable if boss has status moves
            has_status_moves = any(
                m.get("effect", "") in (SLEEP_EFFECTS | PARALYSIS_EFFECTS |
                                         TOXIC_EFFECTS | BURN_EFFECTS)
                for m in boss_moves
            )
            if has_status_moves and state.player.status == Status.NONE:
                return m

    return None


# ── Smart switching ──────────────────────────────────────────────────────────

def should_switch(
    state: BattleState,
    boss_moves: list[dict],
    player_moves: list[dict],
    matchups: dict,
    boss_key: str,
    player_mons: list[dict],
    player_hp_map: dict,
    current_player_idx: int,
    player_order: list[int],
) -> int | None:
    """Determine if the player should switch to a different mon.

    Returns the index (in player_mons) of the mon to switch to, or None
    if staying in is better.
    """
    player_hp = state.player.hp
    raw_boss_dmg = _worst_incoming_damage(boss_moves)

    dmg_moves = [m for m in player_moves if m.get("damage_max", 0) > 0]

    # ── Never switch if we can KO the boss this turn ───────────────────
    if any(_can_ko(m, state.boss.hp) for m in dmg_moves):
        return None

    # ── Never switch if we win the damage race (hits_to_ko ≤ turns_alive)
    # If we outspeed and can kill before dying, always take the kill.
    # This is the most important Nuzlocke rule: secure the KO when possible.
    # Speed advantage: if player is faster, boss doesn't hit on the kill turn,
    # so effective_turns = turns_alive + 1.
    if dmg_moves and state.boss.hp > 0:
        best_avg = max((m["damage_min"] + m["damage_max"]) / 2 for m in dmg_moves)
        hits_to_ko = state.boss.hp / best_avg if best_avg > 0 else 999
        turns_alive = _turns_to_survive(player_hp, raw_boss_dmg)
        player_faster = _is_player_faster(state)
        effective_turns = turns_alive + (1 if player_faster else 0)
        if hits_to_ko <= effective_turns:
            return None  # We win the race — stay in and attack

    # ── Never switch if boss is in 2HKO range AND we're safe ────────
    if dmg_moves:
        best_avg = max((m["damage_min"] + m["damage_max"]) / 2 for m in dmg_moves)
        if best_avg * 2 >= state.boss.hp:
            # We can KO in 2 hits — but only stay in if a crit can't
            # kill us.  If a crit would KO, switch to a healthy teammate
            # who can also finish (safety-first for Nuzlocke).
            crit_kills = (raw_boss_dmg * 2) >= player_hp
            if not crit_kills:
                return None
            # Crit could kill us — see if a healthy teammate can finish
            healthy_switch = _find_healthy_switch(
                state, matchups, boss_key, player_mons,
                player_hp_map, current_player_idx, player_order,
            )
            if healthy_switch is not None:
                return healthy_switch
            # No healthy alternative — stay in and hope for the best
            return None

    # Raw turns_alive for safety checks (crits ignore debuffs in Gen 3)
    turns_alive = _turns_to_survive(player_hp, raw_boss_dmg)

    # ── Switch if low HP, a crit would KO, and a safe teammate exists ──
    # Extends the 2HKO crit-safety check to ALL situations where we're
    # at low HP and vulnerable to crits — not just when we can 2HKO.
    # In Nuzlocke, preserving a weakened mon by pivoting to a fresh
    # teammate that can solo safely is almost always correct.
    player_max_hp = state.player.max_hp
    if player_max_hp > 0 and raw_boss_dmg > 0:
        hp_pct = player_hp / player_max_hp
        crit_dmg = raw_boss_dmg * 2
        if hp_pct < 0.50 and crit_dmg >= player_hp:
            safe_switch = _find_better_switch(
                state, matchups, boss_key, player_mons,
                player_hp_map, current_player_idx, player_order,
                raw_boss_dmg,
                min_damage_ratio=0.10,  # target must do ≥10% boss HP per hit
            )
            if safe_switch is not None:
                return safe_switch

    # ── Switch if we're getting 2HKO'd and a teammate has a better matchup
    if turns_alive <= 1:
        return _find_better_switch(
            state, matchups, boss_key, player_mons,
            player_hp_map, current_player_idx, player_order,
            raw_boss_dmg,
        )

    # ── Switch if boss is setting up and we can't threaten it ────────
    boss_boosted = (state.boss.stages.get("atk", 0) > 0 or
                    state.boss.stages.get("spa", 0) > 0)
    if boss_boosted and turns_alive <= 2:
        # Boss is getting stronger and we're in danger
        return _find_better_switch(
            state, matchups, boss_key, player_mons,
            player_hp_map, current_player_idx, player_order,
            raw_boss_dmg,
        )

    # ── Switch if we have a very bad damage matchup ──────────────────
    # If our best damage move does very little but a teammate can do
    # much better (e.g. Squirtle vs Bulbasaur → switch to Charmander),
    # switch out even if we're not about to die — BUT only if we don't
    # have useful debuff/status moves to contribute first (e.g. Pikachu
    # should Charm + Thunder Wave before pivoting out).
    if dmg_moves:
        our_best_avg = max((m["damage_min"] + m["damage_max"]) / 2 for m in dmg_moves)
        boss_hp = state.boss.hp
        if boss_hp > 0:
            our_pct = our_best_avg / boss_hp
            # If our best move does < 15% of boss HP per turn, check teammates
            if our_pct < 0.15:
                # Don't switch if we have UNAPPLIED valuable debuff/status
                # moves and enough HP to use them — pivot-debuff strategy.
                # Offensive debuffs (atk down, accuracy down, sleep, para)
                # are more valuable than defensive ones (def down) but all
                # can justify staying in.  Once applied, switch out.
                #
                # Crit-safety: in Gen 3, crits deal ~2x damage and IGNORE
                # attack debuffs.  Don't stay in if a crit could KO us
                # right now — that's the signal to pivot out.
                # Crit check uses RAW damage (crits ignore atk debuffs in Gen 3)
                crit_dmg = raw_boss_dmg * 2
                crit_would_kill = crit_dmg >= player_hp

                unapplied_debuff = False
                # Attack-down (Charm etc.) — valuable until boss atk ≤ -2
                has_atk_down = any(
                    m.get("effect", "") in ATTACK_DOWN_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_atk_down and state.boss.stages.get("atk", 0) > -2:
                    unapplied_debuff = True
                # Accuracy-down (Sand Attack) — reduces boss hit chance
                has_acc_down = any(
                    m.get("effect", "") in ACCURACY_DOWN_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_acc_down and state.boss.stages.get("accuracy", 0) > -3:
                    unapplied_debuff = True
                # Paralysis — valuable if boss not yet statused
                has_para = any(
                    m.get("effect", "") in PARALYSIS_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_para and state.boss.status == Status.NONE:
                    unapplied_debuff = True
                # Sleep — extremely valuable if boss not statused
                has_sleep = any(
                    m.get("effect", "") in SLEEP_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_sleep and state.boss.status == Status.NONE:
                    unapplied_debuff = True
                # Burn — valuable if boss is physical and not statused
                has_burn = any(
                    m.get("effect", "") in BURN_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_burn and state.boss.status == Status.NONE and \
                   _boss_is_physical(state, boss_moves):
                    unapplied_debuff = True
                # Defense-down (Tail Whip/Leer) — helps next mon sweep
                has_def_down = any(
                    m.get("effect", "") in DEFENSE_DOWN_EFFECTS
                    and m.get("damage_max", 0) == 0
                    for m in player_moves
                )
                if has_def_down and state.boss.stages.get("def", 0) > -2:
                    unapplied_debuff = True

                # Compute adjusted turns_alive for pivot-debuff: account
                # for atk/spa debuffs already applied (bridge damage is at
                # stage 0, but after Charm ×2 actual damage is halved).
                boss_atk_mult = BattleState.stat_multiplier(
                    state.boss.stages.get("atk", 0))
                boss_spa_mult = BattleState.stat_multiplier(
                    state.boss.stages.get("spa", 0))
                adj_boss_dmg = 0
                for m in boss_moves:
                    d = m.get("damage_max", 0)
                    if d <= 0:
                        continue
                    cat = m.get("category", "Physical")
                    mult = boss_atk_mult if cat == "Physical" else boss_spa_mult
                    adj = max(1, int(d * mult))
                    if adj > adj_boss_dmg:
                        adj_boss_dmg = adj
                adj_turns_alive = _turns_to_survive(
                    player_hp, adj_boss_dmg if adj_boss_dmg > 0 else raw_boss_dmg)

                # Stay in only if we have unapplied debuffs, survive 2+
                # turns at ADJUSTED damage, AND a crit can't KO us right now
                if unapplied_debuff and adj_turns_alive >= 2 and not crit_would_kill:
                    return None  # Let move selection handle the debuff
                better = _find_better_switch(
                    state, matchups, boss_key, player_mons,
                    player_hp_map, current_player_idx, player_order,
                    raw_boss_dmg,
                    min_damage_ratio=our_pct * 2.5,  # teammate must do 2.5x our damage
                )
                if better is not None:
                    return better

    # NOTE: Accuracy-aware switching was tested but caused regression
    # for short fights — the free switch-in hit costs more than the
    # accuracy penalty.  May be useful for longer fights (gym leaders).

    return None


def _find_healthy_switch(
    state: BattleState,
    matchups: dict,
    boss_key: str,
    player_mons: list[dict],
    player_hp_map: dict,
    current_idx: int,
    player_order: list[int],
) -> int | None:
    """Find a healthy teammate who can survive a hit and deal damage.

    Used when current mon is in crit-KO danger but could otherwise finish.
    Returns index of best healthy switch, or None if no safe option.
    """
    best_idx = None
    best_score = -1

    for i in player_order:
        if i == current_idx:
            continue
        hp = player_hp_map.get(i, 0)
        if hp <= 0:
            continue
        species = player_mons[i]["species"]
        mu = matchups.get(species, {}).get(boss_key)
        if not mu:
            continue

        # Must be healthy enough to survive a hit
        boss_dmg = max(
            (inc.get("damage_range", [0, 0])[1]
             for inc in mu.get("incoming", [])),
            default=0,
        )
        if boss_dmg >= hp:
            continue  # Would die too

        # Score by damage output
        best_out = 0
        for out in mu.get("outgoing", []):
            dr = out.get("damage_range", [0, 0])
            avg = (dr[0] + dr[1]) / 2
            if avg > best_out:
                best_out = avg

        # Prefer high HP + high damage
        score = hp + best_out * 3
        if score > best_score:
            best_score = score
            best_idx = i

    return best_idx


def _find_better_switch(
    state: BattleState,
    matchups: dict,
    boss_key: str,
    player_mons: list[dict],
    player_hp_map: dict,
    current_idx: int,
    player_order: list[int],
    worst_boss_dmg: int,
    min_damage_ratio: float = 0.0,
) -> int | None:
    """Find a teammate with a better matchup against the current boss.

    Parameters
    ----------
    min_damage_ratio : float
        If > 0, only consider teammates whose best damage move does at least
        this fraction of the boss's remaining HP per hit.  Used when switching
        out of a bad damage matchup (not just a survival emergency).
    """
    best_switch = None
    best_score = -999

    for pi in player_order:
        if pi == current_idx:
            continue
        hp = player_hp_map.get(pi, 0)
        if hp <= 0:
            continue

        pm = player_mons[pi]
        mu = matchups.get(pm["species"], {}).get(boss_key)
        if not mu:
            continue

        # Check if teammate would survive switch-in
        switch_dmg = mu.get("switch_in_damage", [0, 0])
        hp_after_switch = hp - switch_dmg[1]  # worst case
        if hp_after_switch <= 0:
            continue

        # Damage output — can they hurt the boss?
        best_out = mu.get("best_outgoing", {})
        out_avg = 0
        if best_out:
            dr = best_out.get("damage_range", [0, 0])
            out_avg = (dr[0] + dr[1]) / 2

        # If min_damage_ratio is set, skip teammates that don't meet the bar
        if min_damage_ratio > 0 and state.boss.hp > 0:
            if out_avg / state.boss.hp < min_damage_ratio:
                continue

        # Score: can they handle the boss?
        #   +20 if they can solo safely  (dominant — sure win)
        #   +8  if they can solo risky
        #   +freshness bonus (higher HP% = better)
        #   +survival turns
        #   -5  if they'd die in <2 turns
        #   +small damage output bonus (capped low so it can't override safety)
        score = 0
        if mu.get("can_solo_safely"):
            score += 20
        elif mu.get("can_solo_risky"):
            score += 8

        # How many hits can they take after switching in?
        worst_in = mu.get("worst_incoming", {})
        their_worst = worst_in.get("damage_range", [0, 0])[1] if worst_in else 0
        if their_worst > 0:
            their_survival = (hp_after_switch - 1) // their_worst
        else:
            their_survival = 99

        # Only switch if teammate survives at least 2 turns
        if their_survival < 2:
            score -= 5
        else:
            score += min(their_survival, 10)  # cap survival bonus

        # Freshness bonus: prefer mons at higher HP percentage.
        # A fresh (100% HP) mon gets +5, a damaged mon gets proportionally less.
        max_hp = player_mons[pi].get("hp", 1)
        if max_hp > 0:
            hp_pct = hp / max_hp
            score += min(5, hp_pct * 5)

        # Damage output bonus — higher weight when boss HP is high
        # (we need a mon that can actually FINISH the boss, not just survive)
        if out_avg > 0 and state.boss.hp > 0:
            dmg_ratio = out_avg / state.boss.hp
            # Scale: at 40%+ boss HP per hit → +8, at 20% → +4, at 10% → +2
            score += min(8, dmg_ratio * 20)

        # Attack-based resistance bonus: does the candidate resist the
        # boss's actual attacking move types?  This is more accurate than
        # checking type matchups alone — e.g. Kakuna (Bug/Poison) resists
        # Pidgey's Tackle (Normal) poorly by type, but the actual damage
        # ranges from the bridge already account for this.  Here we add a
        # small bonus for candidates that resist the boss's move TYPES,
        # which helps the planner prefer tanky chip leads.
        candidate_types = pm.get("types", [])
        if candidate_types and worst_boss_dmg > 0:
            # Infer boss attack types from the matchup's incoming moves
            resistance_bonus = 0
            for inc in mu.get("incoming", []):
                atk_type = inc.get("type", "Normal")
                eff = type_effectiveness(atk_type, candidate_types)
                if eff < 1.0:
                    resistance_bonus += 2  # Resists boss's attack type
                elif eff == 0.0:
                    resistance_bonus += 5  # Immune
            score += min(resistance_bonus, 6)  # Cap at +6

        if score > best_score:
            best_score = score
            best_switch = pi

    # Only switch if the switch target is significantly better
    if best_switch is not None and best_score >= 3:
        return best_switch

    return None
