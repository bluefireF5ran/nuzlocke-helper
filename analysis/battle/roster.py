"""Boss fight orchestration, roster selection, and status threat detection.

Top-level entry point: analyze_boss_fight() coordinates Smogon bridge calls,
roster picking, plan search, threat analysis, and Monte Carlo simulation.
"""

import logging

from analysis.types import BossFightResult
from bridge.smogon_bridge_client import (
    build_smogon_party, build_smogon_boss_team, call_smogon_bridge,
)
from analysis.battle.partner import add_partner, set_owners
from analysis.battle.planner import find_best_plan
from analysis.battle.planner.plan_helpers import get_available_stone_evolutions
from analysis.battle.matchup import get_matchup, is_immune_to_boss, get_hp
from analysis.battle.simulator import BattleSimulator
from core.boss_team import ai_flags, boss_key as make_boss_key, mon_key
from core.gen_mechanics import GEN
from core.pokemon_data import SPECIES_DATA

_log = logging.getLogger(__name__)


def _filter_pc_by_tier(pc_projected: list, boss_name: str) -> list:
    """Remove F-tier PC mons from bridge evaluation using pre-computed cache."""
    try:
        from core.game_logic import BOSS_MATCHUP_CACHE
        boss_cache = BOSS_MATCHUP_CACHE.get("bosses", {}).get(boss_name, {})
        if not boss_cache:
            return pc_projected
        f_tier = {e["evolved"] for e in boss_cache.get("rankings", [])
                  if e.get("tier") == "F"}
        if not f_tier:
            return pc_projected
        return [p for p in pc_projected if p["species"] not in f_tier]
    except Exception:
        return pc_projected


def analyze_boss_fight(party: list, boss_name: str, boss_data: dict,
                       player_starter: str = "", pc: list = None,
                       badge_count: int = 99) -> BossFightResult:
    """Full analysis of a boss fight using Smogon calc.
    badge_count: current badge count for gating item/strategy availability.
    """
    level_cap = boss_data["level_cap"]

    smogon_party = build_smogon_party(party, level_cap)
    if pc:
        pc_projected = build_smogon_party(pc, level_cap)
        for p in pc_projected:
            p["from_pc"] = True
        # Filter out F-tier PC mons using pre-computed cache
        pc_projected = _filter_pc_by_tier(pc_projected, boss_name)
        smogon_party = smogon_party + pc_projected
    smogon_boss = build_smogon_boss_team(boss_data, player_starter)

    if not smogon_party:
        return {"error": "No valid party Pokemon found"}
    if not smogon_boss:
        return {"error": "No boss Pokemon determined"}

    # ── Virtual evolved mons from available evolution stones ──────────────
    stone_evos = []
    try:
        stone_evos = get_available_stone_evolutions(party, badge_count=badge_count)
    except Exception:
        pass
    for evo in stone_evos:
        if not evo.get("safe"):
            continue
        base_sp = evo["mon_species"]
        evolved_sp = evo["evolved_species"]
        # Skip if the evolved form is already in the party
        if any(p["species"] == evolved_sp for p in smogon_party):
            continue
        # Find the base mon in smogon_party to clone its stats
        base_mon = next((p for p in smogon_party if p["species"] == base_sp), None)
        if not base_mon:
            continue
        sp_data = SPECIES_DATA.get(evolved_sp)
        if not sp_data:
            continue
        types = sp_data[0] if isinstance(sp_data[0], (list, tuple)) else [sp_data[0]]
        virtual_mon = dict(base_mon)
        virtual_mon["species"] = evolved_sp
        virtual_mon["original"] = base_sp
        virtual_mon["types"] = types
        virtual_mon["evolved"] = True
        virtual_mon["_stone_evo_from"] = base_sp
        virtual_mon["_stone_name"] = evo["stone"]
        smogon_party.append(virtual_mon)

    result = call_smogon_bridge({
        "mode": "batch",
        "party": smogon_party,
        "boss_team": smogon_boss,
        "doubles": bool(boss_data.get("doubles")),
    })

    if "error" in result:
        return result

    roster_ranked = recommend_roster(smogon_party, smogon_boss, result)
    roster_species = {sp for sp, _score in roster_ranked}
    # Build roster party ordered by recommendation score (best first)
    species_order = {sp: i for i, (sp, _score) in enumerate(roster_ranked)}
    roster_party = sorted(
        [p for p in smogon_party if p["species"] in roster_species],
        key=lambda p: species_order.get(p["species"], 999),
    )
    bench = [p for p in smogon_party if p["species"] not in roster_species]

    is_doubles = bool(boss_data.get("doubles"))
    plan = find_best_plan(roster_party, smogon_boss, result,
                          all_mons=smogon_party, doubles=is_doubles,
                          badge_count=badge_count, stone_evos=stone_evos)
    threats = find_status_threats(smogon_boss, result.get("matchups"))

    # Reorder roster using best plan: lead first, then fight order, sacks last
    if plan:
        roster_party = _reorder_by_plan(roster_party, plan[0])

    # Monte Carlo simulation
    mc_results = _run_monte_carlo(
        roster_party, smogon_boss, result["matchups"], boss_data, plan,
        doubles=is_doubles, starter=player_starter,
    )

    return {
        "boss_name": boss_name,
        "level_cap": level_cap,
        "doubles": bool(boss_data.get("doubles")),
        "party": smogon_party,
        "roster": roster_party,
        "bench": bench,
        "boss_team": smogon_boss,
        "matchups": result["matchups"],
        "speed_tiers": result["speed_tiers"],
        "plan": plan,
        "status_threats": threats,
        "monte_carlo": mc_results,
    }


def _extract_plan_order(plan):
    """Extract the species send-in order from a plan's steps."""
    order = []
    for step in plan.get("steps", []):
        sp = step.get("player")
        if sp and sp not in order:
            order.append(sp)
    return order or None


def _run_monte_carlo(roster_party, smogon_boss, matchups, boss_data, plans,
                     doubles=False, starter=""):
    """Run Monte Carlo simulation for the top plans."""
    flags = ai_flags(boss_data, starter)
    trainer_items = boss_data.get("trainer_items", [])

    # Extract HP from matchup data for each mon
    player_mons = []
    for pm in roster_party:
        hp = _get_hp_from_matchups(matchups, pm["species"], smogon_boss, is_player=True)
        player_mons.append({
            "species": pm["species"],
            "types": pm.get("types", []),
            "hp": hp,
            "level": pm["level"],
            "ability": pm.get("ability", ""),
            "item": pm.get("item", ""),
        })

    boss_mons = []
    for bm in smogon_boss:
        hp = _get_hp_from_matchups(matchups, bm["species"], smogon_boss, is_player=False,
                                   boss_key=mon_key(bm))
        boss_mons.append({
            "species": bm["species"],
            "types": bm.get("types", []),
            "hp": hp,
            "level": bm["level"],
            "ability": bm.get("ability", ""),
            "item": bm.get("item", ""),
            "moves": bm.get("moves", []),
            "gender": bm.get("gender", ""),
        })

    set_owners(boss_mons, boss_data)
    if "partner_ai_flags" in boss_data:
        flags |= boss_data["partner_ai_flags"]

    # Validate the best plan (and attach MC results to each plan)
    best_result, done = None, {}
    for plan in (plans or [])[:3]:
        plan_order = _extract_plan_order(plan)
        same = done.get(tuple(plan_order or ()))
        if same:
            plan.update(same)
            continue
        try:
            side, side_matchups = add_partner(player_mons, smogon_boss, matchups, boss_data, plan_order, starter)
            mc = BattleSimulator.monte_carlo(
                side, boss_mons, side_matchups,
                ai_flags=flags,
                trainer_items=trainer_items,
                plan_order=plan_order,
                n_trials=500 if doubles else 1000,  # double battles take twice as long
                doubles=doubles,
            )
            result = {"mc_win_rate": round(mc.win_rate, 4), "mc_expected_deaths": round(mc.expected_deaths, 2)}
            plan.update(result)
            done[tuple(plan_order or ())] = result
            if best_result is None:
                best_result = mc.to_dict()
        except Exception:
            _log.exception("The simulation of plan %s failed", plan.get("name"))

    return best_result


def _get_hp_from_matchups(matchups, species, boss_team, is_player=True, boss_key=None):
    """Extract HP from bridge matchup data."""
    if is_player:
        pm = matchups.get(species, {})
        for bk, mu in pm.items():
            hp = mu.get("player_hp")
            if hp:
                return hp
    else:
        for ps, pm in matchups.items():
            mu = pm.get(boss_key)
            if mu:
                hp = mu.get("boss_hp")
                if hp:
                    return hp
    return 100  # fallback


def _reorder_by_plan(roster_party, best_plan):
    """Reorder roster by plan importance: lead first, fighters in order, sacks last."""
    step_order = []
    for step in best_plan.get("steps", []):
        sp = step.get("player")
        if sp and sp not in step_order:
            step_order.append(sp)

    if not step_order:
        return roster_party

    order_map = {sp: i for i, sp in enumerate(step_order)}
    # Mons not in plan go to the end (sack candidates)
    return sorted(roster_party,
                  key=lambda p: order_map.get(p["species"], 999))


def recommend_roster(all_mons: list, boss_team: list, matchup_data: dict) -> list:
    """Pick the best 6 mons for this boss fight, ordered by combat value.

    Returns a list of (species, score) tuples, best first.
    The last entries are pivot/sack candidates.
    """
    if len(all_mons) <= 6:
        # Score everyone anyway for ordering
        matchups = matchup_data["matchups"]
        ace_level = max(b["level"] for b in boss_team)
        ace_species = [b["species"] for b in boss_team if b["level"] == ace_level]
        scored = []
        for p in all_mons:
            sp = p["species"]
            score = _score_mon(sp, boss_team, matchups, ace_species)
            scored.append((sp, score))
        scored.sort(key=lambda x: -x[1])
        return scored

    matchups = matchup_data["matchups"]
    ace_level = max(b["level"] for b in boss_team)
    ace_species = [b["species"] for b in boss_team if b["level"] == ace_level]

    scored = []
    for p in all_mons:
        sp = p["species"]
        score = _score_mon(sp, boss_team, matchups, ace_species)
        scored.append((sp, score))

    scored.sort(key=lambda x: -x[1])
    return scored[:6]


def _score_mon(species, boss_team, matchups, ace_species):
    """Score a single mon against the boss team."""
    score = 0
    hp_bonus = 0
    handles_ace = False

    for b in boss_team:
        bk = mon_key(b)
        m = matchups.get(species, {}).get(bk)
        if not m:
            continue
        if m.get("can_solo_safely"):
            score += 3
            hp_bonus += m["hp_remaining"][0]
            if b["species"] in ace_species:
                handles_ace = True
        elif m.get("can_solo_risky"):
            score += 1
            if b["species"] in ace_species:
                handles_ace = True

    if handles_ace:
        score += 5
    score += hp_bonus / 500.0
    return score


def get_dangerous_status():
    """Build status threat dict with generation-appropriate descriptions."""
    sleep_range = f"{GEN.sleep_turns[0]}-{GEN.sleep_turns[1]} turns"
    para_pct = int(GEN.paralysis_skip_chance * 100)
    return {
        "Self-Destruct": ("CRITICAL", "OHKO potential — suicide move"),
        "Explosion": ("CRITICAL", "OHKO potential — suicide move, 2x damage of Self-Destruct"),
        "Horn Drill": ("CRITICAL", "OHKO move (30% acc) — instant kill if target is slower"),
        "Fissure": ("CRITICAL", "OHKO move (30% acc) — instant kill if target is slower"),
        "Guillotine": ("CRITICAL", "OHKO move (30% acc) — instant kill if target is slower"),
        "Sheer Cold": ("CRITICAL", "OHKO move (30% acc) — instant kill if target is slower"),
        "Counter": ("HIGH", "Reflects 2x physical damage — use Special moves instead"),
        "Mirror Coat": ("HIGH", "Reflects 2x special damage — use Physical moves instead"),
        "Hypnosis": ("HIGH", f"Sleep (60% acc, {sleep_range})"),
        "Sleep Powder": ("HIGH", f"Sleep (75% acc, {sleep_range})"),
        "Lovely Kiss": ("HIGH", f"Sleep (75% acc, {sleep_range})"),
        "Double Team": ("HIGH", "Evasion +1 - can spiral out of control"),
        "Minimize": ("HIGH", "Evasion +2 - extremely dangerous if set up"),
        "Thunder Wave": ("MEDIUM", f"Paralysis (halves Speed, {para_pct}% full para)"),
        "Stun Spore": ("MEDIUM", f"Paralysis (75% acc, halves Speed)"),
        "Toxic": ("MEDIUM", "Badly poisons (escalating damage)"),
        "Confuse Ray": ("MEDIUM", "Confusion (50% hit self per turn)"),
        "Calm Mind": ("MEDIUM", "+1 SpA, +1 SpD - sweeps if left unchecked"),
        "Bulk Up": ("MEDIUM", "+1 Atk, +1 Def"),
        "Swords Dance": ("MEDIUM", "+2 Atk"),
        "Recover": ("MEDIUM", "Heals 50% - stalls you out"),
        "Roar": ("LOW", "Forces switch (set mode = free hit on next mon)"),
        "Whirlwind": ("LOW", "Forces switch"),
        "Protect": ("LOW", "Blocks 1 turn"),
        "Reflect": ("LOW", f"Halves physical damage {GEN.screen_duration} turns"),
        "Light Screen": ("LOW", f"Halves special damage {GEN.screen_duration} turns"),
        "Curse": ("MEDIUM", "Ghost: -50% HP, target loses 25%/turn. Non-ghost: +Atk/Def -Spe"),
    }


def find_status_threats(boss_team, matchups=None):
    threats = []
    dangerous = get_dangerous_status()
    for boss in boss_team:
        boss_moves = boss.get("moves", [])
        for move in boss_moves:
            if move in dangerous:
                priority, desc = dangerous[move]
                entry = {
                    "boss": boss["species"],
                    "move": move,
                    "priority": priority,
                    "desc": desc,
                }
                # Explosion/Self-Destruct: check if it actually OHKOs any party mon
                if move in ("Self-Destruct", "Explosion") and matchups:
                    ohko_mons = _check_explosion_ohko(
                        boss, move, matchups)
                    if ohko_mons:
                        entry["priority"] = "CRITICAL"
                        entry["ohko_targets"] = ohko_mons
                        entry["desc"] = (
                            f"OHKO potential — can kill "
                            f"{', '.join(ohko_mons[:3])}"
                            f"{' and others' if len(ohko_mons) > 3 else ''}"
                            f" in one hit"
                        )
                threats.append(entry)
    return threats


def _check_explosion_ohko(boss, move_name, matchups):
    """Check which party mons get OHKO'd by boss's Explosion/Self-Destruct.

    Returns list of species names that would die from the move.
    """
    boss_species = boss["species"]
    boss_level = boss.get("level", 50)
    boss_key = make_boss_key(boss_species, boss_level)
    ohko_targets = []

    for player_species, player_matchups in matchups.items():
        mu = player_matchups.get(boss_key)
        if not mu:
            continue
        player_hp = mu.get("player_hp", 0)
        if player_hp <= 0:
            continue
        # Find the Explosion/Self-Destruct damage in incoming moves
        for inc in mu.get("incoming", []):
            if inc.get("error"):
                continue
            if inc.get("move") == move_name:
                dmg_max = inc.get("damage_range", [0, 0])[1]
                if dmg_max >= player_hp:
                    ohko_targets.append(player_species)
                break  # Only one entry per move

    return ohko_targets
