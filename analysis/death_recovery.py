"""Death recovery — what a lost Pokemon leaves uncovered and who can cover it.

Works for a hypothetical loss ("what if I lose X"), a mon that just died, and
an old graveyard entry of which only species and level are known.

All battle numbers come from the local damage formula (no Smogon bridge), so
they are estimates: no critical hits, held items, weather or stat boosts.
"""

from __future__ import annotations

from functools import lru_cache

from core.game_logic import (
    BOSSES, ENCOUNTERS, ENCOUNTER_MET_IDS, GYM_LEADERS, HELD_ITEMS, HM_MOVES,
    KEY_ITEM_PROGRESSION, LEARNSETS, ROUTE_PROGRESSION, STARTER_FAMILIES, TMS,
    TM_COMPAT, WATER_ENCOUNTERS, detect_player_starter, get_next_boss,
    get_accessible_encounters, get_rival_starter,
)
from core.game_registry import registry
from core.mechanics import (
    calc_damage, get_ability_immunity, get_effectiveness, get_move_category,
    project_mon_to_cap,
)
from core.pokemon_data import MOVE_DATA, SPECIES_DATA
from core.run_state._core import mon_identity
from analysis.coverage import analyze_team_coverage
from analysis.encounter_evaluator import compute_team_gaps
from analysis.encounter_tracker import _build_evo_families
from analysis.moveset_utils import (
    STATUS_SCORES, TWO_TURN_MOVES, UNUSABLE_MOVES, evo_chain,
)

UPCOMING_BOSSES = 5
_BOSS_WEIGHTS = (1.0, 0.75, 0.55, 0.4, 0.3)
_DIFFICULTY_RANK = {"easy": 0, "moderate": 1, "hard": 2, "dangerous": 3}
_STAT_KEYS = ("HP", "Atk", "Def", "SpA", "SpD", "Spd")

# Moves whose listed power (0/1/per hit) is not what they really deal.
_FIXED_DAMAGE = {"sonicboom": 20, "dragonrage": 40}
_LEVEL_DAMAGE = {"seismictoss", "nightshade"}
_AVERAGE_POWER = {
    "magnitude": 71, "lowkick": 60, "doublekick": 60, "bonemerang": 100,
    "twineedle": 50, "furyattack": 45, "furyswipes": 54, "pinmissile": 42,
    "cometpunch": 54, "doubleslap": 45, "barrage": 45, "spikecannon": 60,
    "bulletseed": 30, "iciclespear": 30, "rockblast": 75, "bonerush": 75,
    "armthrust": 45, "triplekick": 60,
    # Depend on friendship or on conditions this estimate cannot assume
    "return": 70, "frustration": 0, "spitup": 0, "snore": 0, "fakeout": 0,
}
_SETUP_MOVES = {
    "swordsdance", "dragondance", "calmmind", "bulkup", "curse", "nastyplot",
    "agility", "bellydrum", "amnesia",
}
_STATUS_MOVES = {
    "sleeppowder", "spore", "hypnosis", "lovelykiss", "sing", "yawn",
    "thunderwave", "stunspore", "willowisp", "toxic", "leechseed",
}


class RecoveryError(ValueError):
    """The requested Pokemon or boss cannot be resolved."""


# ── Small helpers ────────────────────────────────────────────────────────────

def _norm(name):
    return "".join(c for c in str(name or "").lower() if c.isalnum())


@lru_cache(maxsize=4)
def _move_index(_game_id):
    return {_norm(name): name for name in MOVE_DATA}


def _move(name):
    """Canonical move name for this game's data ("Sand Attack" = "Sand-attack")."""
    name = str(name or "").split("(")[0].strip()
    if name in MOVE_DATA:
        return name
    return _move_index(registry.game_id).get(_norm(name))


def _clean_moves(raw):
    out = []
    for m in raw or []:
        mv = _move(m)
        if mv and mv not in out:
            out.append(mv)
    return out


def _tm_code(key):
    return str(key).split(" ")[0]


def _level_up_moves(species, low, high):
    """Moves learned by level-up in (low, high], through earlier stages too."""
    out = []
    for sp in evo_chain(species, high):
        for lvl, mv in LEARNSETS.get(sp, []):
            if low < lvl <= high and mv not in out:
                out.append(mv)
    return out


def _bag_teachables(state):
    """{move: TM code} for the TMs and HMs that are in the bag now."""
    by_code = {_tm_code(k): v["move"] for k, v in TMS.items()}
    out = {}
    for items in (state.get("bag") or {}).values():
        for name, qty in items:
            code = _tm_code(name)
            if qty and code in by_code:
                mv = _move(by_code[code])
                if mv:
                    out[mv] = code
    return out


# ── Battle estimate ──────────────────────────────────────────────────────────

def _ability(mon_ability, species):
    """The mon's ability; the species' one when it only has one option."""
    if mon_ability:
        return mon_ability
    if registry.generation < 3:
        return ""
    options = {a for a in SPECIES_DATA[species][2] if a}
    return options.pop() if len(options) == 1 else ""


def _multiplier(atk_type, target):
    if target["ability"] and get_ability_immunity(target["ability"], atk_type):
        # Wonder Guard reports immunity to all; only super-effective hits land
        if target["ability"] != "Wonder Guard":
            return 0.0
        eff = get_effectiveness(atk_type, target["types"])
        return eff if eff > 1 else 0.0
    return get_effectiveness(atk_type, target["types"])


def _damage(attacker, move, target, worst=False):
    """Damage per turn. Average roll times accuracy, or the max roll if *worst*."""
    mtype, power, acc = MOVE_DATA[move]
    key = _norm(move)
    eff = _multiplier(mtype, target)
    if not eff or move in UNUSABLE_MOVES:
        return 0
    if key in _FIXED_DAMAGE:
        dmg = low = _FIXED_DAMAGE[key]
    elif key in _LEVEL_DAMAGE:
        dmg = low = attacker["level"]
    else:
        power = _AVERAGE_POWER.get(key, power or 0)
        if power <= 1:
            return 0
        st, ts = attacker["stats"], target["stats"]
        if get_move_category(mtype, move) == "Physical":
            a, d = st["Atk"], ts["Def"]
        else:
            a, d = st["SpA"], ts["SpD"]
        low, dmg = calc_damage(attacker["level"], power, a, d,
                               stab=mtype in attacker["types"], effectiveness=eff)
    if worst:
        return dmg
    hit = (acc or 100) / 100
    turns = 2 if move in TWO_TURN_MOVES else 1
    return (low + dmg) / 2 * hit / turns


def _best_hit(attacker, target, worst=False):
    best = (0, None)
    for mv in attacker["moves"]:
        dmg = _damage(attacker, mv, target, worst)
        if dmg > best[0]:
            best = (dmg, mv)
    return best


def _duel(mon, foe):
    """Estimate a 1v1 from full HP. value: 1 safe win, 0.7 win, less = loses."""
    ours, move = _best_hit(mon, foe)
    theirs, foe_move = _best_hit(foe, mon, worst=True)
    hp, foe_hp = mon["stats"]["HP"], foe["stats"]["HP"]
    faster = mon["stats"]["Spe"] > foe["stats"]["Spe"]
    out = {"move": move, "foe_move": foe_move, "faster": faster}
    if ours <= 0:
        return {**out, "result": "no damage", "value": 0.0}
    turns = max(1, -(-foe_hp // max(1, int(ours))))
    taken = theirs * (turns - 1 if faster else turns)
    if taken < hp:
        safe = taken <= hp / 2
        return {**out, "result": "safe" if safe else "wins",
                "value": 1.0 if safe else 0.7}
    survived = max(0, -(-hp // max(1, int(theirs))) - (0 if faster else 1))
    return {**out, "result": "loses",
            "value": round(0.4 * min(1.0, ours * survived / foe_hp), 2)}


def _profile(mon, cap, extra_moves=()):
    """Project a save-shaped mon to *cap*, with every move it could use by then."""
    base = {**mon,
            "ivs": {**dict.fromkeys(_STAT_KEYS, _average_iv()), **(mon.get("ivs") or {})},
            "evs": {**dict.fromkeys(_STAT_KEYS, 0), **(mon.get("evs") or {})},
            "nature": mon.get("nature") or "Hardy", "moves": mon.get("moves") or []}
    proj = project_mon_to_cap(base, cap)
    if not proj:
        return None
    species = proj["species"]
    moves = _clean_moves(base["moves"])
    for mv in _level_up_moves(species, mon.get("level", cap), cap):
        mv = _move(mv)
        if mv and mv not in moves:
            moves.append(mv)
    for mv in extra_moves:
        if mv not in moves:
            moves.append(mv)
    return {
        "species": species, "original": mon["species"], "level": cap,
        "types": list(proj["types"]), "stats": proj["stats"], "moves": moves,
        # An evolution can change the ability; keep only what is certain
        "ability": _ability("" if proj["evolved"] else mon.get("ability", ""), species),
    }


def _average_iv():
    return 7 if registry.generation < 3 else 15


def _boss_mons(boss_data, starter):
    """Boss team as battle profiles, keeping only the rival's real starter."""
    rival = get_rival_starter(starter) if starter else None
    out, raw = [], []
    for p in boss_data.get("pokemon", []):
        note = p.get("notes") or ""
        skip = False
        for s in STARTER_FAMILIES:
            if f"Rival starter: {s}" in note:
                skip = s != rival
                break
            if any(f"{t} {s}" in note for t in ("If player chose", "If you picked",
                                                "Ace if you picked")):
                skip = s != starter
                break
        name = p.get("name") or p.get("species")
        if skip or name not in SPECIES_DATA:
            continue
        raw.append({**p, "name": name, "notes": ""})
        iv_raw = p.get("iv") if p.get("iv") is not None else p.get("iv_scale")
        top = 15 if registry.generation < 3 else 31
        iv = top if iv_raw is None else min(top, iv_raw * top // 255)
        prof = _profile({"species": name, "level": p["level"], "moves": p.get("moves", []),
                         "ability": p.get("ability", ""),
                         "ivs": dict.fromkeys(_STAT_KEYS, iv)}, p["level"])
        # A boss mon is exactly the listed species, never an evolution of it
        if prof["species"] != name:
            prof = _exact_profile(name, p, iv)
        if not p.get("moves"):
            prof["moves"] = _clean_moves(
                _level_up_moves(name, 0, p["level"])[-4:])
        out.append(prof)
    return out, {**boss_data, "pokemon": raw}


def _exact_profile(name, entry, iv):
    from core.mechanics import calc_stat
    types, base, _ = SPECIES_DATA[name]
    keys = ("HP", "Atk", "Def", "SpA", "SpD", "Spe")
    return {
        "species": name, "original": name, "level": entry["level"],
        "types": list(types), "moves": _clean_moves(entry.get("moves")),
        "ability": _ability(entry.get("ability", ""), name),
        "stats": {k: calc_stat(b, iv, 0, entry["level"], is_hp=k == "HP")
                  for k, b in zip(keys, base)},
    }


# ── Run position ─────────────────────────────────────────────────────────────

def _next_boss_index(state, defeated=()):
    """Index in BOSSES of the next fight, the same one every other panel uses."""
    names = list(BOSSES)
    top = max((m.get("level", 0) for m in state.get("party", [])
               if not m.get("is_egg")), default=0)
    badges = state.get("badges", 0) or 0
    boss_name, _data = get_next_boss(top, badges, defeated)
    if boss_name:
        return names.index(boss_name)
    # Over every cap that is left: first fight not known to be over
    leaders = [names.index(g) for g in GYM_LEADERS if g in names]
    start = max(leaders[:min(badges, len(leaders))], default=-1) + 1
    return next((i for i in range(start, len(names)) if names[i] not in defeated),
                len(names) - 1)


def _open_stage(boss_index):
    """(routes, key items) reachable before the boss at *boss_index*.

    Route progression repeats some rival names, so it is matched by position
    when both lists have the same length.
    """
    if len(ROUTE_PROGRESSION) == len(BOSSES):
        stages = ROUTE_PROGRESSION[:boss_index + 1]
    else:
        reached = set(list(BOSSES)[:boss_index + 1])
        last = max((i for i, (b, _) in enumerate(ROUTE_PROGRESSION) if b in reached),
                   default=-1)
        stages = ROUTE_PROGRESSION[:last + 1]
    names = {b for b, _ in stages}
    routes = list(dict.fromkeys(r for _, rs in stages for r in rs))
    return routes, {i for i, b in KEY_ITEM_PROGRESSION.items() if b in names}


# ── Who is dead ──────────────────────────────────────────────────────────────

def _find_in_save(mons, entry, taken=()):
    """Mon in the save that a graveyard entry refers to, or None."""
    if entry.get("pid") or entry.get("ivs"):
        key = mon_identity(entry)
        return next((m for m in mons if id(m) not in taken
                     and mon_identity(m) == key), None)
    return next((m for m in mons if id(m) not in taken
                 and m["species"] == entry.get("species")
                 and entry.get("level") in (None, m.get("level"))), None)


def _split_dead(state, run_state):
    """Return (all mons, ids of the dead ones, {grave index: save mon})."""
    mons = [m for m in state.get("party", []) + (state.get("pc") or [])
            if m.get("species") and not m.get("is_egg")]
    dead, by_grave = set(), {}
    for i, entry in enumerate(run_state.get("graveyard", [])):
        found = _find_in_save(mons, entry, dead)
        if found is not None:
            dead.add(id(found))
            by_grave[i] = found
    return mons, dead, by_grave


def living_state(state, run_state):
    """Copy of *state* without the mons recorded as dead (often kept in a box)."""
    _mons, dead, _graves = _split_dead(state, run_state or {})
    return {**state, "party": [m for m in state.get("party", []) if id(m) not in dead],
            "pc": [m for m in state.get("pc") or [] if id(m) not in dead]}


def _resolve_dead(mons, dead_ids, by_grave, graveyard, species, level, pid, grave_index):
    """Return (mon-shaped dict, mode, save mon or None, moves_known)."""
    if grave_index is not None:
        if not 0 <= grave_index < len(graveyard):
            raise RecoveryError("Unknown graveyard entry")
        entry, found = graveyard[grave_index], by_grave.get(grave_index)
        mon = dict(found or entry)
        if not found and mon.get("species") not in SPECIES_DATA:
            raise RecoveryError(f"Unknown species: {mon.get('species')}")
        return mon, "graveyard", found, bool(mon.get("moves"))
    options = [m for m in mons if id(m) not in dead_ids
               and (not species or m["species"] == species)
               and (not pid or m.get("pid") == pid)
               and (level is None or m.get("level") == level)]
    if (species or pid) and options:
        return options[0], "what_if", options[0], bool(options[0].get("moves"))
    for i in range(len(graveyard) - 1, -1, -1):
        if species and graveyard[i].get("species") == species:
            return _resolve_dead(mons, dead_ids, by_grave, graveyard,
                                 None, None, None, i)
    raise RecoveryError(f"{species or 'That Pokemon'} is not in the party, "
                        "the PC or the graveyard")


# ── Gap analysis ─────────────────────────────────────────────────────────────

def _roles(prof):
    """Coarse roles from projected stats and moves."""
    st = prof["stats"]
    keys = {_norm(m) for m in prof["moves"]}
    others = sum(st[k] for k in ("Atk", "Def", "SpA", "SpD", "Spe")) / 5
    roles = []
    has = {get_move_category(MOVE_DATA[m][0], m) for m in prof["moves"]
           if (MOVE_DATA[m][1] or 0) > 1}
    if "Physical" in has and st["Atk"] >= max(st["SpA"], others):
        roles.append("physical attacker")
    if "Special" in has and st["SpA"] >= max(st["Atk"], others):
        roles.append("special attacker")
    if st["Def"] >= others * 1.15:
        roles.append("physical wall")
    if st["SpD"] >= others * 1.15:
        roles.append("special wall")
    if keys & _SETUP_MOVES:
        roles.append("setup")
    if keys & _STATUS_MOVES:
        roles.append("status support")
    return roles


def _hit_types(prof):
    """Types of the damaging moves this mon can really use."""
    return {MOVE_DATA[m][0] for m in prof["moves"] if m not in UNUSABLE_MOVES
            and _AVERAGE_POWER.get(_norm(m), MOVE_DATA[m][1] or 0) > 1}


def _boss_attack_types(bosses):
    """{attack type: [boss mons that use it]} over the upcoming fights."""
    out = {}
    for b in bosses:
        for foe in b["mons"]:
            for t in _hit_types(foe):
                out.setdefault(t, []).append(f"{foe['species']} ({b['name']})")
    return out


def _analyze_gap(dead, team, bosses):
    """What *dead* gave the team that nobody in *team* still gives."""
    demand = _boss_attack_types(bosses)
    all_types = [t for t in registry.type_chart() if t in demand]

    defensive = []
    for t in all_types:
        mult = _multiplier(t, dead)
        if mult >= 1 or any(_multiplier(t, m) < 1 for m in team):
            continue
        defensive.append({"type": t, "was": "immune" if mult == 0 else "resisted",
                          "threats": len(demand[t]), "used_by": demand[t][:4]})
    defensive.sort(key=lambda g: -g["threats"])

    # Boss mons that the dead mon hit super-effectively and nobody else can
    foes = [(b["name"], f) for b in bosses for f in b["mons"]]
    team_types = [_hit_types(m) for m in team]
    offensive = {}
    for name, foe in foes:
        ours = {t for t in _hit_types(dead) if _multiplier(t, foe) > 1}
        if ours and not any(_multiplier(t, foe) > 1 for ts in team_types for t in ts):
            for t in ours:
                offensive.setdefault(t, []).append(f"{foe['species']} ({name})")
    offensive = [{"type": t, "targets": len(v), "examples": v[:4]}
                 for t, v in sorted(offensive.items(), key=lambda kv: -len(kv[1]))]

    speed = dead["stats"]["Spe"]
    left = max((m["stats"]["Spe"] for m in team), default=0)
    outsped = [f"{f['species']} ({n})" for n, f in foes
               if left <= f["stats"]["Spe"] < speed]

    kept = {r for m in team for r in _roles(m)}
    roles = _roles(dead)
    return {
        "defensive": defensive, "offensive": offensive,
        "speed": {"dead": speed, "fastest_left": left, "no_longer_outsped": outsped},
        "roles": {"had": roles, "lost": [r for r in roles if r not in kept]},
    }


def _matchups(prof, bosses):
    return [[_duel(prof, foe) for foe in b["mons"]] for b in bosses]


def _boss_impact(dead_mon, team_mons, dead_prof, team_profs, bosses, badges):
    """Before/after estimate per boss, with the matchups only the dead one won."""
    names = [b["name"] for b in bosses]
    data = {b["name"]: b["data"] for b in bosses}
    before = compute_team_gaps(team_mons + [dead_mon], [], names, data, "", badges)
    after = compute_team_gaps(team_mons, [], names, data, "", badges)
    dead_mu = _matchups(dead_prof, bosses)
    team_mu = [_matchups(p, bosses) for p in team_profs]
    out = []
    for i, b in enumerate(bosses):
        x, y = before[b["name"]], dict(after[b["name"]])
        # The greedy estimate can "lose fewer" with a smaller team simply
        # because fewer mons are left. Losing an option never helps.
        y["deaths"] = max(x["deaths"], y["deaths"])
        y["difficulty"] = max(x["difficulty"], y["difficulty"], key=_DIFFICULTY_RANK.get)
        lost = []
        for j, foe in enumerate(b["mons"]):
            mine = dead_mu[i][j]
            rest = max((t[i][j]["value"] for t in team_mu), default=0.0)
            if mine["value"] >= 0.7 and rest < 0.7:
                lost.append({"species": foe["species"], "level": foe["level"],
                             "dead_used": mine["move"]})
        worse = (not team_mons
                 or _DIFFICULTY_RANK[y["difficulty"]] > _DIFFICULTY_RANK[x["difficulty"]]
                 or y["deaths"] > x["deaths"] or len(y["unhandled"]) > len(x["unhandled"]))
        out.append({
            "boss": b["name"], "level_cap": b["cap"],
            "before": x["difficulty"], "after": y["difficulty"],
            "expected_losses_before": x["deaths"], "expected_losses_after": y["deaths"],
            "harder": bool(worse or lost), "unanswered": lost,
        })
    return out, dead_mu, team_mu


# ── Candidates ───────────────────────────────────────────────────────────────

def _pick_moves(prof, bosses, known, teach):
    """Reduce the move pool to four, by damage dealt to the upcoming bosses.

    Returns (moves, [{tm, move}]): a TM is only used when it clearly helps.
    """
    foes = [(w, foe) for b, w in zip(bosses, _BOSS_WEIGHTS) for foe in b["mons"]]
    table = {}
    for mv in prof["moves"]:
        row = [w * min(1.0, _damage(prof, mv, foe) / foe["stats"]["HP"])
               for w, foe in foes]
        if any(row):
            table[mv] = row
    chosen, best = [], [0.0] * len(foes)
    while table and len(chosen) < 4:
        def gain(mv):
            raw = sum(max(0.0, v - b) for v, b in zip(table[mv], best))
            if mv in teach and mv not in known:
                return raw * 0.75 if raw >= 0.15 else 0.0
            return raw
        top = max(table, key=gain)
        if gain(top) < 0.05:
            break
        best = [max(v, b) for v, b in zip(table.pop(top), best)]
        chosen.append(top)
    status = sorted((m for m in prof["moves"] if m not in chosen
                     and (m in known or m not in teach) and STATUS_SCORES.get(m, 0) >= 60),
                    key=lambda m: -STATUS_SCORES[m])
    chosen += status[:4 - len(chosen)]
    tms = [{"tm": teach[m], "move": m} for m in chosen if m in teach and m not in known]
    return chosen, tms


def _score(prof, gap, bosses, team_mu, dead_mu, relative=True):
    """0-100 score plus the concrete things this candidate covers."""
    mu = _matchups(prof, bosses)
    total = weights = 0.0
    answers, regained = [], []
    for i, (b, w) in enumerate(zip(bosses, _BOSS_WEIGHTS)):
        for j, foe in enumerate(b["mons"]):
            mine = mu[i][j]
            rest = max((t[i][j]["value"] for t in team_mu), default=0.0) if relative else 0.0
            share = w / max(1, len(b["mons"]))
            total += share * (0.4 * mine["value"] + 0.6 * max(0.0, mine["value"] - rest))
            weights += share
            if mine["value"] >= 0.7:
                item = {"boss": b["name"], "species": foe["species"],
                        "move": mine["move"], "result": mine["result"]}
                answers.append(item)
                if dead_mu[i][j]["value"] >= 0.7 and rest < 0.7:
                    regained.append(item)
    fight = total / weights if weights else 0.0

    resists = [g for g in gap["defensive"] if _multiplier(g["type"], prof) < 1]
    foes = {f"{f['species']} ({b['name']})": f for b in bosses for f in b["mons"]}
    mine_types = _hit_types(prof)
    hits = [g for g in gap["offensive"]
            if any(_multiplier(t, foes[e]) > 1 for e in g["examples"] for t in mine_types)]
    roles = [r for r in _roles(prof) if r in gap["roles"]["lost"]]
    wanted = (sum(g["threats"] for g in gap["defensive"])
              + sum(g["targets"] for g in gap["offensive"]))
    got = sum(g["threats"] for g in resists) + sum(g["targets"] for g in hits)
    # A single uncovered threat should not outweigh winning fights
    cover = got / max(wanted, 6)
    lost_speed = gap["speed"]["no_longer_outsped"]
    fast = bool(lost_speed) and prof["stats"]["Spe"] >= gap["speed"]["dead"] * 0.9

    score = 60 * fight + 28 * cover + min(8, 4 * len(roles)) + (4 if fast else 0)
    reasons = []
    if regained:
        lead = ("Beats what only the lost mon beat: " if relative
                else "Also beats what the lost mon beat: ")
        reasons.append(lead + ", ".join(list(dict.fromkeys(
            f"{r['species']} ({r['boss']}) with {r['move']}" for r in regained))[:3]))
    if resists:
        reasons.append("Restores resistance to " + ", ".join(g["type"] for g in resists))
    if hits:
        reasons.append("Restores super-effective hits on "
                       + ", ".join(dict.fromkeys(e for g in hits for e in g["examples"][:2]
                                                 if any(_multiplier(t, foes[e]) > 1
                                                        for t in mine_types))))
    if roles:
        reasons.append("Fills the lost role: " + ", ".join(roles))
    if fast:
        reasons.append("Fast enough to replace the lost speed")
    nxt = [a for a in answers if a["boss"] == bosses[0]["name"]]
    if nxt:
        reasons.append(f"Wins 1v1 vs {len(nxt)}/{len(bosses[0]['mons'])} of {bosses[0]['name']}: "
                       + ", ".join(list(dict.fromkeys(
                           f"{a['species']} ({a['move']})" for a in nxt))[:3]))
    return score, {
        "reasons": reasons, "regained": regained, "answers": len(answers),
        "covers": {"resists": [g["type"] for g in resists],
                   "hits": [g["type"] for g in hits], "roles": roles, "speed": fast},
    }


def _candidate(mon, source, cap, bosses, gap, team_mu, dead_mu, bag, relative=True):
    projected = _profile(mon, cap)
    if not projected:
        return None
    compat = {_move(m) for m in TM_COMPAT.get(projected["species"], [])}
    teach = {mv: code for mv, code in bag.items() if mv in compat}
    known = set(projected["moves"])
    projected["moves"] += [mv for mv in teach if mv not in known]
    pool = projected["moves"]
    projected["moves"], tms = _pick_moves(projected, bosses, known, teach)
    score, info = _score(projected, gap, bosses, team_mu, dead_mu, relative)
    return {
        "species": mon["species"], "becomes": projected["species"], "source": source,
        "level": mon.get("level"), "target_level": cap, "types": projected["types"],
        "moves": projected["moves"], "teach": tms, "score": score,
        "speed": projected["stats"]["Spe"], "warnings": [], **info,
        "_hms": sorted({_move(h) for h in HM_MOVES} & (set(pool) | compat)),
    }


def _owned_candidates(mons, party_ids, cap, *args):
    """Rank living mons. Those over the level cap are shown but not usable."""
    party, box = [], []
    for m in mons:
        in_party = id(m) in party_ids
        c = _candidate(m, "party" if in_party else "box", cap, *args,
                       relative=not in_party)
        if not c:
            continue
        over = m.get("level", 0) > cap
        levels = max(0, cap - m.get("level", 0))
        c.update(usable=not over, levels_needed=levels, pid=m.get("pid") or None,
                 box=m.get("box"))
        if over:
            c["warnings"].append(f"Lv {m['level']} is over the level cap ({cap})")
            c["score"] *= 0.3
        else:
            c["score"] -= min(10, levels * 0.5)
        if levels:
            c["reasons"].append(f"Needs {levels} level{'s' if levels != 1 else ''} to reach the cap")
        (party if in_party else box).append(c)
    key = lambda c: (not c["usable"], -c["score"])  # noqa: E731
    return sorted(party, key=key), sorted(box, key=key)


def _used_routes(state, run_state):
    """{route: reason} for areas whose encounter is already spent."""
    used = {r: (f"claimed: {sp}" if sp else "skipped")
            for r, sp in run_state.get("claimed_encounters", {}).items()}
    otid = state.get("player_otid", 0)
    start = registry.starter_met()
    starters = {s for fam in STARTER_FAMILIES.values() for s in fam}
    by_id, by_name = {}, {}
    everyone = state.get("party", []) + (state.get("pc") or []) + run_state.get("graveyard", [])
    for m in everyone:
        if m.get("is_egg") or m.get("otid", otid) != otid:
            continue  # NPC trades do not spend the area's encounter
        loc = m.get("met_location")
        if (loc == start.get("location_id") and m.get("met_level") == start.get("level", 5)
                and m.get("species") in starters):
            continue
        if loc is not None:
            by_id.setdefault(loc, m["species"])
        if m.get("met_location_name"):
            by_name.setdefault(m["met_location_name"], m["species"])
    for route in {**ENCOUNTERS, **WATER_ENCOUNTERS}:
        sp = next((by_id[i] for i in ENCOUNTER_MET_IDS.get(route, []) if i in by_id),
                  by_name.get(route))
        if sp and route not in used:
            used[route] = f"caught: {sp}"
    return used


def _chances(route, grass, water, allowed):
    """{species: (chance, method, exact)} once duped species are re-rolled."""
    pools, vary = {}, set()  # vary: averages over several maps or times of day
    if grass:
        rates = ENCOUNTERS.get(route, {}).get("encounter_rates") or {}
        pools["grass"] = (list(dict.fromkeys(grass)), rates)
        vary = {"grass"} if ENCOUNTERS[route].get("rates_vary") else set()
    for sp, method in water:
        rates = WATER_ENCOUNTERS.get(route, {}).get(f"{method}_rates") or {}
        pools.setdefault(method, ([], rates))[0].append(sp)
        if method in WATER_ENCOUNTERS.get(route, {}).get("rates_vary", []):
            vary.add(method)
    statics = set(ENCOUNTERS.get(route, {}).get("static", []))
    out = {}
    for method, (species, rates) in pools.items():
        for sp in species:
            if sp in statics and sp in allowed:
                out[sp] = (1.0, "static", True)
        wild = [s for s in species if s in allowed and s not in statics]
        known = bool(wild) and all(s in rates for s in wild)
        exact = known and method not in vary
        total = sum(rates[s] for s in wild) if known else len(wild)
        for sp in wild:
            chance = (rates[sp] if known else 1) / total if total else 0
            if sp not in out or chance > out[sp][0]:
                out[sp] = (chance, method, exact)
    return out


def _static_is_open(species, boss_index):
    """True only if the gift list says this static mon is available by then."""
    names = list(BOSSES)
    return any(g.get("pokemon") == species and g.get("when") in names
               and names.index(g["when"]) <= boss_index for g in registry.gifts() or [])


def _wild_candidates(state, run_state, boss_index, owned, cap, *args):
    """Best family per open route, honouring dupes, versions and key items."""
    routes, items = _open_stage(boss_index)
    used = _used_routes(state, run_state)
    families = _build_evo_families()
    owned_families = {families.get(sp, sp) for sp in owned}
    met_names = set(registry.met_locations().values())
    starters = {s for fam in STARTER_FAMILIES.values() for s in fam}
    scored, best, open_routes = {}, {}, []
    for route in routes:
        if route in used:
            continue
        grass, water, _methods = get_accessible_encounters(route, items)
        locked = {sp for sp in ENCOUNTERS.get(route, {}).get("static", [])
                  if not _static_is_open(sp, boss_index)}
        grass = [sp for sp in grass if sp not in locked]
        pool = dict.fromkeys(list(grass) + [sp for sp, _ in water])
        if not pool or set(pool) <= starters:
            continue  # Nothing to catch, or the entry is the starter choice
        allowed = {sp for sp in pool if sp in SPECIES_DATA
                   and families.get(sp, sp) not in owned_families}
        verified = bool(ENCOUNTER_MET_IDS.get(route)) or route in met_names
        open_routes.append({"route": route, "new_species": sorted(allowed),
                            "duped": sorted(set(pool) - allowed), "verified": verified})
        for sp, (chance, method, exact) in _chances(route, grass, water, allowed).items():
            if sp not in scored:
                scored[sp] = _candidate(
                    {"species": sp, "level": 0, "moves": []}, "wild", cap, *args)
            if not scored[sp]:
                continue
            c = {**scored[sp], "warnings": [], "reasons": list(scored[sp]["reasons"]),
                 "route": route, "method": method, "chance": round(chance, 3),
                 "chance_exact": exact, "usable": True, "level": None,
                 "levels_needed": None}
            # A likely encounter is worth more than a long shot
            c["score"] = c["score"] * (0.55 + 0.45 * chance) - 5
            c["reasons"].append(
                f"{route} is unclaimed: " + (
                    "static encounter" if method == "static" else
                    f"{'' if exact else 'about '}{chance:.0%} by "
                    f"{method.replace('_', ' ')} once dupes are skipped"))
            if not verified:
                c["warnings"].append("The save cannot confirm that this route is unused")
            root = families.get(sp, sp)
            if root not in best or c["score"] > best[root]["score"]:
                best[root] = c
    return sorted(best.values(), key=lambda c: -c["score"]), open_routes


# ── Resources and plan ───────────────────────────────────────────────────────

def _lost_resources(dead, save_mon, moves_known, run_state, bag, team, others):
    """TMs spent on the dead mon, its item, and HM moves nobody else knows."""
    species, level = dead["species"], dead.get("level") or 100
    info_by_code = {_tm_code(k): v for k, v in TMS.items()}
    code_by_move = {_move(v["move"]): _tm_code(k) for k, v in TMS.items()}
    known = _clean_moves(dead.get("moves"))
    natural = {_move(m) for m in _level_up_moves(species, 0, level)}
    spent = {_tm_code(tm): "recorded" for tm, who in run_state.get("used_tms", {}).items()
             if who == species and _tm_code(tm) in info_by_code}
    for mv in known:
        if mv not in natural and mv in code_by_move:
            spent.setdefault(code_by_move[mv], "inferred")
    tms = []
    for code, how in sorted(spent.items()):
        if code.startswith("HM"):
            continue
        info = info_by_code[code]
        in_bag = _move(info["move"]) in bag
        tms.append({"tm": code, "move": info["move"], "evidence": how,
                    "in_bag": in_bag, "renewable": bool(info.get("renewable")),
                    "replaceable": in_bag or bool(info.get("renewable")),
                    "location": info.get("location", "")})

    item, item_out = dead.get("item") or dead.get("held_item") or "", None
    if item and item != "(none)":
        item_out = {"item": item, "recoverable": save_mon is not None,
                    **_item_target(item, team)}
    hms = []
    for mv in known:
        if mv in {_move(h) for h in HM_MOVES} and not any(
                mv in _clean_moves(m.get("moves")) for m in others):
            hms.append({"move": mv, "hm_in_bag": mv in bag})
    return {"tms": tms, "item": item_out, "hms": hms, "moves_known": moves_known}


def _item_target(item, team):
    """Who should hold the reclaimed item, from its data-driven hold effect."""
    hold = (HELD_ITEMS.get(item) or {}).get("hold_effect") or {}
    if hold.get("category") == "type_boost":
        t = hold.get("boost_type")
        users = [m for m in team if t in _hit_types(m)]
        if not users:
            return {"give_to": None, "reason": f"Nobody left uses {t} moves"}
        stat = "Atk" if get_move_category(t) == "Physical" else "SpA"
        who = max(users, key=lambda m: (t in m["types"], m["stats"][stat]))
        return {"give_to": who["original"], "reason": f"Boosts its {t} moves"}
    if hold.get("category") == "species_boost":
        who = next((m for m in team if m["species"] in hold.get("species", [])), None)
        return {"give_to": who["original"] if who else None,
                "reason": "Only works on " + ", ".join(hold.get("species", []))}
    who = max(team, key=lambda m: m["stats"]["HP"] * min(m["stats"]["Def"], m["stats"]["SpD"]),
              default=None)
    return {"give_to": who["original"] if who else None,
            "reason": "No specific user known; suggested for your bulkiest mon"}


def _build_plan(dead, mode, save_mon, in_party, gap, impact, party, box, wild,
                resources, cap, party_size):
    """Ordered steps: free actions first, then the replacement, then open risks."""
    steps = []

    def add(kind, text, **extra):
        steps.append({"step": len(steps) + 1, "kind": kind, "text": text, **extra})

    name = dead["species"]
    item = resources["item"]
    if item and item["recoverable"]:
        to = f" and give it to {item['give_to']}" if item["give_to"] else ""
        add("item", f"Take {item['item']} from {name}{to}. {item['reason']}.")
    if save_mon is not None:
        where = "Box" if in_party else "Keep"
        add("retire", f"{where} {name} for good: it no longer counts as available."
            if mode == "graveyard" else
            f"If {name} dies, record the death and box it for good.")

    usable = [c for c in box if c["usable"] and c["score"] > 0]
    pick = usable[0] if usable else None
    catch = wild[0] if wild else None
    needs_slot = party_size < 6

    def bring(c, prefix):
        evo = f" (becomes {c['becomes']})" if c["becomes"] != c["species"] else ""
        add("replace", f"{prefix} {c['species']} from the box{evo}. "
            + ". ".join(c["reasons"][:2]), species=c["species"])
        for t in c["teach"]:
            add("teach", f"Teach {t['tm']} {t['move']} to {c['species']}.",
                species=c["species"])
        if c["levels_needed"]:
            add("level", f"Train {c['species']} from Lv {c['level']} to the cap, Lv {cap}.",
                species=c["species"])

    def hunt(c, prefix):
        evo = f" (becomes {c['becomes']})" if c["becomes"] != c["species"] else ""
        approx = "" if c["chance_exact"] else "about "
        odds = ("static encounter" if c["method"] == "static" else
                f"{approx}{c['chance']:.0%} by {c['method'].replace('_', ' ')}")
        add("catch", f"{prefix} {c['route']} for {c['species']}{evo}: {odds}. "
            + ". ".join(c["reasons"][:1]), species=c["species"], route=c["route"])

    chosen = None  # What the remaining risks are measured against
    if needs_slot:
        if pick and (not catch or pick["score"] >= catch["score"]):
            chosen = pick
            bring(pick, "Bring")
            if catch and catch["score"] > 15:
                hunt(catch, "As a backup, use")
        elif catch:
            chosen = catch
            hunt(catch, "Use")
            if pick:
                bring(pick, "If you get something else, bring")
        else:
            add("warning", "No usable box mon or open route can fill the slot.")
    elif pick and pick["regained"]:
        bring(pick, "The party is full, but consider swapping in")

    for hm in resources["hms"]:
        able = [c["species"] for c in party + usable if hm["move"] in c["_hms"]]
        if able:
            add("hm", f"{hm['move']} is lost for travel. Can learn it: "
                + ", ".join(able[:4]) + ".")
        else:
            add("warning", f"{hm['move']} is lost for travel and no living mon can learn it.")
    for tm in resources["tms"]:
        if tm["in_bag"]:
            add("tm", f"{tm['tm']} {tm['move']} died with it, but the bag has another copy.")
        elif tm["renewable"]:
            add("tm", f"Buy {tm['tm']} {tm['move']} again: {tm['location']}.")

    covers = chosen["covers"]["resists"] if chosen else []
    after = f"Even with {chosen['species']}, there is" if chosen else "There is"
    left = [g["type"] for g in gap["defensive"] if g["type"] not in covers]
    if left:
        add("risk", f"{after} no resistance to {', '.join(left)}. Plan around it.")
    fixed = {(r["boss"], r["species"]) for r in (chosen or {}).get("regained", [])}
    for b in impact:
        names = dict.fromkeys(u["species"] for u in b["unanswered"]
                              if (b["boss"], u["species"]) not in fixed)
        if names:
            also = f" even with {chosen['species']}" if chosen else ""
            add("risk", f"{b['boss']}: nobody wins a 1v1 against {', '.join(names)}{also}. "
                "Prepare that fight first.", boss=b["boss"])
            break
    return steps


# ── Entry points ─────────────────────────────────────────────────────────────

def list_recovery_options(state, run_state):
    """Living mons and graveyard entries that can be analysed."""
    mons, dead_ids, by_grave = _split_dead(state, run_state)
    party_ids = {id(m) for m in state.get("party", [])}
    return {
        "alive": [{"species": m["species"], "level": m.get("level"),
                   "pid": m.get("pid") or None, "nickname": m.get("nickname", ""),
                   "location": "party" if id(m) in party_ids else "box"}
                  for m in mons if id(m) not in dead_ids],
        "graveyard": [{"grave": i, "species": g.get("species"), "level": g.get("level"),
                       "cause": g.get("cause") or "", "in_save": i in by_grave}
                      for i, g in enumerate(run_state.get("graveyard", []))],
    }


def compute_death_recovery(state, run_state, species=None, level=None, pid=None,
                           grave_index=None, boss_name=None, limit=8):
    """Analyse the loss of one Pokemon and how to recover from it.

    Pass *grave_index* for a recorded death, or species (with level/pid to tell
    twins apart) for a living mon. Raises RecoveryError if it is not found.
    """
    run_state = run_state or {}
    graveyard = run_state.get("graveyard", [])
    mons, dead_ids, by_grave = _split_dead(state, run_state)
    dead, mode, save_mon, moves_known = _resolve_dead(
        mons, dead_ids, by_grave, graveyard, species, level, pid, grave_index)
    if save_mon is not None:
        dead_ids.add(id(save_mon))
    alive = [m for m in mons if id(m) not in dead_ids]
    party_ids = {id(m) for m in state.get("party", [])}
    team = [m for m in alive if id(m) in party_ids]

    names = list(BOSSES)
    defeated = set(run_state.get("defeated_trainers") or ()) - {boss_name}
    if boss_name:
        if boss_name not in BOSSES:
            raise RecoveryError(f"Unknown boss: {boss_name}")
        first = names.index(boss_name)
    else:
        first = _next_boss_index(state, defeated)
    starter = detect_player_starter(
        {"party": mons, "pc": graveyard + (state.get("pc") or [])})
    bosses = []
    upcoming = [n for n in names[first:] if n not in defeated] or names[first:]
    for n in upcoming[:UPCOMING_BOSSES]:
        foes, data = _boss_mons(BOSSES[n], starter)
        if foes:
            bosses.append({"name": n, "cap": BOSSES[n]["level_cap"], "mons": foes,
                           "data": data})
    if not bosses:
        raise RecoveryError("No boss data for this point of the run")
    cap = bosses[0]["cap"]

    dead = {**dead, "level": dead.get("level") or cap}
    if not moves_known:
        # Old entries store no moves: assume the last four learned by level-up
        dead["moves"] = _clean_moves(_level_up_moves(dead["species"], 0, dead["level"]))[-4:]
    dead = {**dead, "ivs": {**dict.fromkeys(_STAT_KEYS, _average_iv()), **(dead.get("ivs") or {})},
            "evs": {**dict.fromkeys(_STAT_KEYS, 0), **(dead.get("evs") or {})},
            "nature": dead.get("nature") or "Hardy"}
    dead_prof = _profile(dead, cap)
    team_profs = [p for p in (_profile(m, cap) for m in team) if p]

    gap = _analyze_gap(dead_prof, team_profs, bosses)
    impact, dead_mu, team_mu = _boss_impact(
        dead, team, dead_prof, team_profs, bosses, state.get("badges", 0))
    bag = _bag_teachables(state)
    args = (bosses, gap, team_mu, dead_mu, bag)
    party, box = _owned_candidates(alive, party_ids, cap, *args)
    owned = [m["species"] for m in mons] + [g["species"] for g in graveyard if g.get("species")]
    wild, open_routes = _wild_candidates(state, run_state, first, owned, cap, *args)
    resources = _lost_resources(dead, save_mon, moves_known, run_state, bag,
                                team_profs, alive)
    plan = _build_plan(dead, mode, save_mon, save_mon is not None and id(save_mon) in party_ids,
                       gap, impact, party, box, wild, resources, cap, len(team))
    coverage = analyze_team_coverage(team) if team else {}

    notes = ["Fights are estimated with the local damage formula: no crits, held items or boosts.",
             "Wild and boxed mons are compared at the level cap, with TMs that are in the bag."]
    if not moves_known:
        notes.append("Its moves were not recorded, so its last level-up moves are assumed.")
    legacy = [g["species"] for g in graveyard if g.get("met_location") is None]
    if legacy:
        notes.append("No catch location is recorded for " + ", ".join(dict.fromkeys(legacy))
                     + ": its route may be listed as open.")
    over = [m["species"] for m in team if m.get("level", 0) > cap]
    if over:
        notes.append(f"Over the Lv {cap} cap, compared as if at the cap: "
                     + ", ".join(dict.fromkeys(over)))

    for c in party + box + wild:
        c["score"] = round(max(0.0, min(100.0, c["score"])), 1)
        c.pop("_hms")
    return {
        "mode": mode,
        "dead": {"species": dead["species"], "level": dead["level"],
                 "projected": dead_prof["species"], "types": dead_prof["types"],
                 "moves": dead["moves"], "moves_known": moves_known,
                 "cause": dead.get("cause") or "", "in_save": save_mon is not None},
        "next_boss": bosses[0]["name"], "level_cap": cap,
        "team_after": [m["species"] for m in team],
        "gap": gap, "bosses": impact,
        "coverage_after": {k: coverage.get(k, []) for k in
                           ("gaps_defensive", "uncovered_offensive", "double_weaknesses")},
        "party_cover": party, "box": box[:limit], "wild": wild[:limit],
        "open_routes": open_routes, "resources": resources, "plan": plan, "notes": notes,
    }
