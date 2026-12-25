"""Run-wide encounter planning: which route to claim, when, and why.

A route gives one *random* encounter, so routes are ranked by expected help:
each species the player could meet is weighted by its chance, and "help" is how
much it improves the team's answers to the next bosses (Smogon damage calc).
Catches that only become possible later count only for the bosses still ahead
by then; anything opening after the planned bosses is listed, not valued.
"""
from __future__ import annotations

import re

from analysis.encounter_evaluator import _get_special_evolutions
from analysis.death_recovery import living_state
from analysis.encounter_tracker import (
    _build_boss_badge_groups, _build_evo_families, build_encounter_tracker,
    calc_species_name, key_item_stages, resolve_species,
)
from analysis.matchup_eval import (
    boss_key, build_payload, clean_moves, duel, duel_value, fetch_matchups,
    roster_entries,
)
from analysis.moveset_utils import UNUSABLE_MOVES, candidate_moves
from core.game_logic import (
    BOSSES, ENCOUNTERS, HM_MOVES, LEARNSETS, METHOD_ITEMS, ROUTE_ACCESS_REQUIREMENTS,
    ROUTE_PROGRESSION, SURF_ONLY_ROUTES, TMS, WATER_ENCOUNTERS, WATER_GATES, version_gifts,
)
from core.game_registry import registry
from core.mechanics import project_evolution
from core.pokemon_data import MOVE_DATA, SPECIES_DATA

HORIZON = 3            # bosses the ranking looks at
BACKUP_WEIGHT = 0.35   # value of a second good answer to the same boss mon
USEFUL = 3.0           # score (0-100) from which an encounter is worth having
FAIR_CHANCE = 0.2      # odds from which a unique answer justifies a route
WAIT_FACTOR = 1.25     # a later option must beat today's by this much
MOVES_PER_TYPE = 3     # strongest attacks per type sent to the damage calc
NO_ROUTE = 10 ** 6     # stage for "the data does not say when"

METHOD_LABELS = {
    "wild": "Grass / cave", "surf": "Surf", "old_rod": "Old Rod",
    "good_rod": "Good Rod", "super_rod": "Super Rod",
    "rock_smash": "Rock Smash", "headbutt": "Headbutt", "gift": "Gift",
    "static": "Static", "dark_grass": "Dark grass", "shaking": "Shaking spot (grass, dust or shadow)",
    "rippling": "Surf on rippling water", "rippling_rod": "Super Rod on rippling water",
}
WATER_METHODS = ("dark_grass", "shaking", "surf", "old_rod", "good_rod", "super_rod", "rock_smash",
                 "rippling", "rippling_rod")


# ─── Team and candidate strength ─────────────────────────────────────────────

def _teachable(badges, stage):
    """(renewable TM moves, HM moves) usable at this point of the game."""
    renewable = {t["move"]: key for key, t in TMS.items()
                 if t.get("renewable") and not key.startswith("HM")
                 and t.get("badge_req", 99) <= badges}
    items = {re.sub(r"[^a-z]", "", item) for item, at in key_item_stages().items()
             if at <= stage}
    hms = {m for m in HM_MOVES if re.sub(r"[^a-z]", "", m.lower()) in items}
    return renewable, hms


def _attacks(species, cap, renewable, hms):
    pool = candidate_moves(species, [], cap, renewable, {}, {}, available_hms=hms)
    by_type = {}
    for move in sorted(pool):
        kind, power, accuracy = MOVE_DATA.get(move) or ("", 0, 0)
        if power and move not in UNUSABLE_MOVES:
            by_type.setdefault(kind, []).append((power * (accuracy or 100), move))
    return sorted(m for rows in by_type.values()
                  for _, m in sorted(rows, reverse=True)[:MOVES_PER_TYPE])


def _values(matchups, boss_team, moves):
    """Duel value against each boss mon with the best four of *moves*."""
    rows = {}
    for move in moves:
        rows[move] = [duel_value(mu, duel(mu, move)) if mu else 0.0
                      for mu in (matchups.get(boss_key(b)) for b in boss_team)]
    best = [0.0] * len(boss_team)
    for _ in range(4):
        gains = {m: sum(max(0, v - b) for v, b in zip(row, best)) for m, row in rows.items()}
        pick = max(gains, key=gains.get, default=None)
        if pick is None or gains[pick] <= 0:
            break
        best = [max(v, b) for v, b in zip(rows.pop(pick), best)]
    return best


class _Evaluator:
    """Scores species by how much they add to the current team."""

    def __init__(self, party, pc, bosses, starter, badges, stage):
        self.bosses, self.badges, self.starter = bosses, badges, starter
        self.renewable, self.hms = _teachable(badges, stage)
        self.team, self.excluded, self.unknown = [], [], []
        self.key_mon = None
        self._cache, self._lineups, self._entries = {}, {}, []
        cap = BOSSES[bosses[0]]["level_cap"]
        for entry in roster_entries(party, pc):
            mon = dict(entry["mon"], species=resolve_species(entry["mon"]["species"]))
            if mon["species"] not in SPECIES_DATA:
                self.unknown.append(mon["species"])
            elif mon.get("level", 0) > cap:
                self.excluded.append({"species": mon["species"], "level": mon["level"]})
            else:
                self._entries.append({**entry, "mon": mon})

    def _team_payload(self, entry, cap):
        mon = entry["mon"]
        payload = build_payload(entry, cap)
        chain = {mon["species"], payload["species"]}
        later = {m for sp in chain for lvl, m in LEARNSETS.get(sp, [])
                 if mon.get("level", 0) < lvl <= cap}
        learnable = [m for m in _attacks(payload["species"], cap, self.renewable, self.hms)
                     if m in self.renewable or m in self.hms or m in later]
        payload["moves"] = list(dict.fromkeys(clean_moves(mon.get("moves")) + learnable))
        payload["species"] = calc_species_name(payload["species"])
        payload["key"] = "team:" + entry["key"]
        return payload

    def _catch_payload(self, form, cap):
        types, _, abilities = SPECIES_DATA[form]
        stats = ("HP", "Atk", "Def", "SpA", "SpD", "Spd")
        return {
            "species": calc_species_name(form), "key": "new:" + form, "level": cap,
            "nature": "Hardy", "ability": abilities[0] if abilities else "",
            "item": "", "ivs": dict.fromkeys(stats, 15), "evs": dict.fromkeys(stats, 0),
            "types": list(types), "moves": _attacks(form, cap, self.renewable, self.hms),
        }

    def prepare(self, species_list):
        """Compute team and candidate matchups with one batch per boss."""
        self._forms = {sp: self._list_forms(sp) for sp in species_list}
        self._found = {sp: {target: [] for target, _ in forms}
                       for sp, forms in self._forms.items()}
        team = {e["key"]: [] for e in self._entries}
        for boss in self.bosses:
            cap = BOSSES[boss]["level_cap"]
            payloads = [self._team_payload(e, cap) for e in self._entries]
            shape = {(sp, target): target or project_evolution(resolve_species(sp), cap)
                     for sp, forms in self._forms.items() for target, _ in forms}
            payloads += [self._catch_payload(form, cap)
                         for form in dict.fromkeys(shape.values()) if form in SPECIES_DATA]
            boss_team, matchups = fetch_matchups(payloads, BOSSES[boss], self.starter)
            self._lineups[boss] = boss_team
            values = {p["key"]: _values(matchups.get(p["key"], {}), boss_team, p["moves"])
                      for p in payloads}
            for key in team:
                team[key] += values["team:" + key]
            for (sp, target), form in shape.items():
                self._found[sp][target] += values.get("new:" + form, [0.0] * len(boss_team))
        self.team = [{"key": e["key"], "species": e["mon"]["species"],
                      "values": team[e["key"]]} for e in self._entries]
        self.key_mon = self._most_important()

    def _list_forms(self, species):
        """[(forced evolution | None, how)]; trades are left out (need a partner)."""
        cap = BOSSES[self.bosses[0]]["level_cap"]
        return [(None, None)] + [
            (evo["target"], evo["detail"])
            for evo in _get_special_evolutions(species, cap, self.badges)
            if evo["method"] != "trade"]

    @staticmethod
    def _strength(vectors):
        total = 0.0
        for column in zip(*vectors):
            top = sorted(column, reverse=True)
            total += top[0] + (BACKUP_WEIGHT * top[1] if len(top) > 1 else 0)
        return total

    def _most_important(self):
        """Key of the mon whose death would hurt the most, if any."""
        full = self._strength([m["values"] for m in self.team])
        loss = {m["key"]: full - self._strength([o["values"] for o in self.team if o is not m])
                for m in self.team}
        key = max(loss, key=loss.get, default=None)
        return key if key and loss[key] > 0 else None

    def gain(self, species, without=None, skip=0):
        """{score 0-100, form, how, answers}: help added by one catch.

        *skip* is how many of the planned bosses are already past by the time
        the catch is possible.
        """
        cache_key = (species, without, skip)
        if cache_key not in self._cache:
            vectors = [m["values"] for m in self.team if m["key"] != without]
            base = self._strength(vectors)
            cap = BOSSES[self.bosses[0]]["level_cap"]
            best = {"score": 0.0, "form": None, "how": None, "answers": []}
            missed = sum(len(self._lineups[b]) for b in self.bosses[:skip])
            for target, how in self._forms.get(species, []):
                values = self._found[species][target]
                values = [0.0] * missed + values[missed:]
                if not values:
                    continue
                score = ((self._strength(vectors + [values]) - base)
                         / ((1 + BACKUP_WEIGHT) * len(values)) * 100)
                if best["form"] is None or score > best["score"] + 0.05:
                    best = {"score": score, "how": how,
                            "form": target or project_evolution(resolve_species(species), cap),
                            "answers": self._answers(values, vectors)}
            self._cache[cache_key] = best
        return self._cache[cache_key]

    def _answers(self, values, vectors):
        """Boss mons this species beats safely and nobody else in the team does."""
        slots = [(b, m["species"]) for b in self.bosses for m in self._lineups[b]]
        return [{"boss": b, "species": sp} for i, (b, sp) in enumerate(slots)
                if values[i] >= 0.7 and all(v[i] < 0.7 for v in vectors)]

    def open_problems(self):
        """Boss mons nobody in the usable team beats safely."""
        out, i = [], 0
        for boss in self.bosses:
            names = []
            for mon in self._lineups[boss]:
                if not any(m["values"][i] >= 0.7 for m in self.team):
                    names.append(mon["species"])
                i += 1
            out.append({"boss": boss, "level_cap": BOSSES[boss]["level_cap"],
                        "without_safe_answer": names, "team_size": len(self._lineups[boss])})
        return out


# ─── Encounter pools ─────────────────────────────────────────────────────────

def _version_lists(table, method):
    """Species of *method* plus the active version's exclusives."""
    from config import get_game_version
    suffixes = registry.get_version_include_suffixes(get_game_version())
    if method == "wild":
        keys = ["pokemon", *suffixes]
    else:
        keys = [method] + [k for s in suffixes for k in (f"{s}_{method}", f"{method}_{s}")]
    return list(dict.fromkeys(sp for key in keys for sp in table.get(key, [])))


def _area_of(location, areas):
    """Encounter area a gift's free-text location starts with, if any."""
    matches = [a for a in areas
               if re.match(re.escape(a.lower()) + r"(?![a-z0-9])", location.lower())]
    return max(matches, key=len, default=None)


def _gift_entries(stage_of):
    """Gifts, statics and trades from gifts.json, one entry per area."""
    from config import get_game_version
    areas = list(dict.fromkeys(list(ENCOUNTERS) + list(WATER_ENCOUNTERS)))
    out = []
    for gift in version_gifts():
        species = gift["pokemon"]
        if get_game_version() == "leafgreen" and gift.get("pokemon_lg"):
            species = gift["pokemon_lg"]
        location = gift["location"]
        wanted = re.search(r"\(trade (?:for )?([^)]+)\)", location)
        if gift.get("type") == "trade":
            kind = "trade"
        elif gift.get("type") == "static" or "(static" in location:
            kind = "static"
        else:
            kind = "gift"
        # The boss field can be too early: "Mirage Tower (after Norman)"
        after = [i + 1 for boss, i in stage_of.items()
                 if re.search(rf"\bafter {re.escape(boss)}\b", gift.get("notes", ""))]
        stage = max([stage_of.get(gift.get("when"), NO_ROUTE), *after])
        # " / " separates areas, except inside parentheses
        parts = re.split(r" / (?![^(]*\))", location)
        for part in parts if kind != "trade" else [location]:
            out.append({
                "species": species, "kind": kind, "location": location,
                "area": _area_of(part, areas) or part.split(" (")[0].strip(),
                "stage": stage,
                "gives": wanted.group(1).strip() if kind == "trade" and wanted else None,
                "note": gift.get("notes", ""),
            })
    return out


def _method_pools(route, gifts):
    """[{method, species, rates}] with wild tables only (no gifts/statics)."""
    enc = ENCOUNTERS.get(route, {})
    water = WATER_ENCOUNTERS.get(route, {})
    handled = {g["species"] for g in gifts if g["area"] == route}
    pools = []

    def add(method, species, rates, vary=()):
        species = [sp for sp in species if sp not in handled]
        if species:
            pools.append({"method": method, "species": species, "rates": rates or {},
                          "rates_vary": method in vary})

    def by_part(method, species, needs, rates, vary):
        """One more table per part of the place that opens later."""
        for item in [None, *dict.fromkeys(needs.values())]:
            before = len(pools)
            add(method, [sp for sp in species if needs.get(sp) in (None, item)], rates, vary)
            if item and len(pools) > before:
                pools[-1]["needs"] = item

    method = enc.get("method", "wild")
    if not enc.get("gift") and (method == "wild" or not _version_lists(water, method)):
        by_part(method, _version_lists(enc, "wild"), enc.get("needs", {}), enc.get("encounter_rates"),
                [method] if enc.get("rates_vary") else ())
    add("headbutt", _version_lists(enc, "headbutt"), None)
    for method in WATER_METHODS:
        by_part(method, _version_lists(water, method), water.get(f"{method}_needs", {}),
                water.get(f"{method}_rates"), water.get("rates_vary", []))
    return pools


def _headbutt_stage(stage_of):
    """Headbutt is listed as the boss *after* which it unlocks."""
    gate = stage_of.get(WATER_GATES.get("headbutt"))
    return NO_ROUTE if gate is None else gate + 1


def _method_stage(route, method, route_stage, item_stage, stage_of, needs=None):
    """Stage from which *method* works on *route* (in the part that takes the item *needs*)."""
    items = set(ROUTE_ACCESS_REQUIREMENTS.get(route, []))
    if needs:
        items.add(needs)
    if route in SURF_ONLY_ROUTES:
        items.add("surf")
    if method in WATER_METHODS and (item := METHOD_ITEMS.get(method, method)):
        items.add(item)
    stages = [route_stage] + [item_stage.get(item, NO_ROUTE) for item in items]
    if method == "headbutt":
        stages.append(_headbutt_stage(stage_of))
    return max(stages)


# ─── Expected value ──────────────────────────────────────────────────────────

class _Pools:
    """Expected value of encounter options given the families already owned."""

    def __init__(self, evaluator, families, owned, now):
        self.ev, self.families, self.owned, self.now = evaluator, families, owned, now
        self._family = {}

    def family(self, species):
        if species not in self._family:
            self._family[species] = self.families.get(species, species)
        return self._family[species]

    def odds(self, option, extra=None):
        """{species: chance} once owned families (and *extra*) are re-rolled."""
        fresh = [sp for sp in option["species"]
                 if self.family(sp) not in self.owned and self.family(sp) != extra]
        weights = {sp: option["rates"][sp] if option["rates_known"] and option["rates"] else 1
                   for sp in fresh}
        total = sum(weights.values())
        return {sp: w / total for sp, w in weights.items()} if total else {}

    def gain(self, option, species, without=None):
        """Help from getting *species* through *option*, given when it opens."""
        return self.ev.gain(species, without, max(0, option["stage"] - self.now))

    def value(self, option, extra=None, without=None):
        scores = {sp: (p, self.gain(option, sp, without)["score"])
                  for sp, p in self.odds(option, extra).items()}
        if option["choice"]:  # gifts and statics: the player picks
            return max((score for _, score in scores.values()), default=0.0)
        return sum(p * score for p, score in scores.values())

    def best(self, options, extra=None, without=None):
        """(value, option) of the best way to use a route."""
        scored = [(self.value(o, extra, without), o) for o in options if self.odds(o, extra)]
        return max(scored, key=lambda x: x[0], default=(0.0, None))

    def star(self, option, extra=None, without=None):
        """The most useful species the option can still give."""
        return max(self.odds(option, extra),
                   key=lambda sp: self.gain(option, sp, without)["score"])

    def reached(self, option):
        """False if the option opens after every planned boss."""
        return option["stage"] < self.now + len(self.ev.bosses)


def _boss_at(stage):
    return ROUTE_PROGRESSION[stage][0] if 0 <= stage < len(ROUTE_PROGRESSION) else None


def _label(option):
    label = METHOD_LABELS.get(option["method"], option["method"])
    if needs := option.get("needs"):
        label += " (after the league)" if needs == "postgame" else \
            f" (after {needs[6:].title()})" if needs.startswith("after_") else f" (with {needs.replace('_', ' ').title()})"
    return label


def _describe(option, pools, now):
    odds = pools.odds(option)
    reached = pools.reached(option)
    rows = []
    for sp in option["species"]:
        gain = pools.gain(option, sp)
        rows.append({
            "species": calc_species_name(sp), "chance": round(odds.get(sp, 0.0), 3),
            "duped": sp not in odds, "score": round(gain["score"], 1) if reached else None,
            "becomes": calc_species_name(gain["form"]) if gain["form"] else None,
            "how": gain["how"], "answers": gain["answers"],
        })
    rows.sort(key=lambda r: (r["duped"], -(r["score"] or 0), r["species"]))
    return {
        "method": option["method"], "label": _label(option),
        "available": option["stage"] <= now, "unlocks_before": _boss_at(option["stage"]),
        "rates_known": option["rates_known"], "choice": option["choice"],
        "rates_vary": option.get("rates_vary", False),
        "expected": round(pools.value(option), 1) if reached else None, "species": rows,
        "note": option.get("note", ""), "location": option.get("location", ""),
    }


def _used_areas(state, run_state):
    """{area: reason} for areas whose encounter is already spent."""
    used = {}
    # A dead mon may have been released, but it still spent its area
    owner = state.get("player_otid", 0)
    graves = [{"otid": owner, **g} for g in run_state.get("graveyard", []) if g.get("species")]
    state = {**state, "pc": (state.get("pc") or []) + graves}
    for route, mon in build_encounter_tracker(state)["route_status"].items():
        if mon:
            used[route] = f"caught {mon['species']}"
    starter = registry.starter_met()
    for mon in state.get("party", []) + state.get("pc", []):
        name = mon.get("met_location_name")
        if not name or mon.get("is_egg") or mon.get("otid", 0) != state.get("player_otid", 0):
            continue
        if starter and (mon.get("met_location"), mon.get("met_level")) == (
                starter.get("location_id"), starter.get("level")):
            continue  # the starter does not use up its town
        used.setdefault(name, f"caught {mon['species']}")
    for route, species in (run_state.get("claimed_encounters") or {}).items():
        used[route] = f"claimed {species}" if species else "skipped"
    return used


# ─── Advice ──────────────────────────────────────────────────────────────────

def _dupes_effect(item, others, pools):
    """(per-catch effects on other routes, expected benefit for them).

    The benefit counts better odds only: a route that was wanted for the same
    species loses value once you have it, but that is not a cost.
    """
    effects, benefit = [], 0.0
    odds = pools.odds(item["best"])
    if item["best"]["choice"]:
        odds = {pools.star(item["best"]): 1.0}
    for sp, chance in odds.items():
        family = pools.family(sp)
        for other in others:
            if other is item or not other["best"]:
                continue
            option_before = other["best"]
            after, option = pools.best(other["usable"], family)
            shares = [p * pools.gain(option_before, s)["score"]
                      for s, p in pools.odds(option_before).items()
                      if pools.family(s) == family]
            rest = 0.0 if option_before["choice"] and shares else other["value"] - sum(shares)
            benefit += chance * max(0.0, after - rest)
            if abs(after - other["value"]) < 1:
                continue
            wanted = pools.star(option, family) if option else None
            effects.append({
                "if_catch": calc_species_name(sp), "chance": round(chance, 3),
                "route": other["route"], "before": round(other["value"], 1),
                "after": round(after, 1), "change": round(after - other["value"], 1),
                "wanted": calc_species_name(wanted) if wanted else None,
                "wanted_before": round(pools.odds(option).get(wanted, 0), 3) if wanted else None,
                "wanted_after": round(pools.odds(option, family)[wanted], 3) if wanted else None,
            })
    effects.sort(key=lambda e: (-abs(e["change"]) * e["chance"], e["route"]))
    return effects, benefit


def _fills_a_hole(option, pools):
    """True with a fair chance at the only safe answer to some boss mon."""
    return any(pools.gain(option, sp)["answers"] and (option["choice"] or p >= FAIR_CHANCE)
               for sp, p in pools.odds(option).items())


def _explain_best(item, pools):
    option = item["best"]
    top = pools.star(option)
    gain = pools.gain(option, top)
    if gain["score"] < USEFUL:
        return
    chance = "guaranteed" if option["choice"] else f"{pools.odds(option)[top]:.0%} chance"
    if not option["rates_known"]:
        chance += " assuming equal odds"
    into = f" (as {calc_species_name(gain['form'])})" if gain["form"] != resolve_species(top) else ""
    top = calc_species_name(top)
    item["reasons"].append(f"Best result: {top}{into}, {chance}, via {_label(option)}.")
    if gain["answers"]:
        shown = ", ".join(f"{a['species']} ({a['boss']})" for a in gain["answers"][:4])
        item["reasons"].append(f"{top} would be your only safe answer to {shown}.")


def _advise(item, pools, now):
    """Set item['advice'] and item['reasons'] from the area's own options."""
    reasons, value, option = item["reasons"], item["value"], item["best"]
    if not item["options_now"]:
        item["advice"] = "locked"
        reasons.append(f"Opens before {_boss_at(item['stage'])}.")
        if option:
            _explain_best(item, pools)
        return
    if option is None:
        item["advice"] = "skip"
        reasons.append("Everything here belongs to families you already have.")
    else:
        worth = value >= USEFUL or _fills_a_hole(option, pools)
        item["advice"] = "claim_now" if worth else "skip"
        _explain_best(item, pools)
        if not worth:
            reasons.append("Little expected help against the next bosses.")

    later = [o for o in item["options"] if o["stage"] > now and pools.reached(o)]
    later_value, later_option = pools.best(later)
    if later_option and later_value >= max(USEFUL, value * WAIT_FACTOR, value + 2):
        item["advice"] = "save"
        reasons.insert(0, f"Wait for {_label(later_option)} (before "
                          f"{_boss_at(later_option['stage'])}): expected {later_value:.1f} "
                          f"instead of {value:.1f}.")
    unseen = sorted({(o["stage"], _label(o)) for o in item["options"]
                     if not pools.reached(o) and _boss_at(o["stage"])})
    if unseen and item["advice"] != "claim_now":
        reasons.append("Not compared, opens after these bosses: " + ", ".join(
            f"{label} (before {_boss_at(stage)})" for stage, label in unseen) + ".")

    key = pools.ev.key_mon
    if key and option:
        backup, backup_option = pools.best(item["options_now"], without=key)
        item["if_lost"] = {"mon": key, "expected": round(backup, 1)}
        if item["advice"] == "skip" and backup >= USEFUL:
            hero = calc_species_name(pools.star(backup_option, without=key))
            reasons.append(f"Insurance: if {key} dies, this route goes from {value:.1f} "
                           f"to {backup:.1f} (mainly {hero}).")
            item["advice"] = "save"


def _note_repeats(items, pools):
    """Point out routes wanted for the same species: one catch settles them all."""
    groups = {}
    for item in items:
        if item["advice"] == "claim_now":
            groups.setdefault(pools.family(pools.star(item["best"])), []).append(item)
    for group in groups.values():
        for item in group:
            item["same_target"] = [i["route"] for i in group if i is not item]
            if item["same_target"]:
                item["reasons"].append(
                    f"Also the best result on {', '.join(item['same_target'][:4])}: "
                    "recheck those once you have it.")


def _order_dependencies(items, pools):
    """Tell routes to wait when an earlier catch should improve their pool."""
    ranked = [i for i in items if i["options_now"] and i["best"]]
    for pos, item in enumerate(ranked):
        for first in ranked[:pos]:
            if first["advice"] != "claim_now" or first["best"]["choice"]:
                continue
            change = sum(
                chance * (pools.best(item["options_now"], pools.family(sp))[0] - item["value"])
                for sp, chance in pools.odds(first["best"]).items())
            if change >= max(1.0, 0.15 * item["value"]):
                item["do_after"] = {"route": first["route"], "expected_change": round(change, 1)}
                item["reasons"].append(f"Do {first['route']} first: its likely catches remove "
                                       f"dupes here (+{change:.1f} expected).")
                break


def _trades(entries, areas, pools, state, now):
    """NPC trades: they cost a mon, not an encounter."""
    owned = {resolve_species(m["species"]) for m in state.get("party", []) + state.get("pc", [])
             if not m.get("is_egg")}
    out = []
    for trade in entries:
        give = trade["gives"]
        have = bool(give) and resolve_species(give) in owned
        given_key = next((m["key"] for m in pools.ev.team
                          if have and m["species"] == resolve_species(give)), None)
        out.append({
            "receive": calc_species_name(trade["species"]), "give": give, "have_give": have,
            "give_found_on": [r for r, options in areas.items()
                              if any(give in o["species"] for o in options)][:4],
            "location": trade["location"], "available": trade["stage"] <= now,
            "unlocks_before": _boss_at(trade["stage"]),
            "duped": pools.family(trade["species"]) in pools.owned,
            "score": round(pools.gain(trade, trade["species"], given_key)["score"], 1)
            if pools.reached(trade) else None,
            "note": trade["note"],
        })
    out.sort(key=lambda t: (not t["available"], t["duped"], -(t["score"] or 0)))
    return out


def _collect_areas(gifts, stage_of, item_stage, used):
    """({area: options}, unranked statics, areas missing from the progression)."""
    route_stage = {}
    for i, (_, routes) in enumerate(ROUTE_PROGRESSION):
        for route in routes:
            route_stage.setdefault(route, i)
    gift_species = {g["species"] for g in gifts}
    starters = {s for fam in registry.starter_families().values() for s in fam}
    areas, statics, unplaced = {}, [], []
    for route in dict.fromkeys(list(ENCOUNTERS) + list(WATER_ENCOUNTERS)):
        statics += [{"species": sp, "route": route}
                    for sp in ENCOUNTERS.get(route, {}).get("static", [])
                    if sp not in gift_species]
        tables = _method_pools(route, gifts)
        if not tables or set(tables[0]["species"]) <= starters:
            continue
        if route not in route_stage:
            if route not in used:
                unplaced.append(route)
            continue
        areas[route] = [{
            **table, "choice": False,
            "rates_known": all(sp in table["rates"] for sp in table["species"]),
            "rates_vary": table["rates_vary"],
            "stage": _method_stage(route, table["method"], route_stage[route],
                                   item_stage, stage_of, table.get("needs")),
        } for table in tables]
    for gift in gifts:
        if gift["kind"] == "trade" or resolve_species(gift["species"]) not in SPECIES_DATA:
            continue
        options = areas.setdefault(gift["area"], [])
        same = next((o for o in options if o.get("location") == gift["location"]
                     and o["stage"] == gift["stage"]), None)
        if same:  # "pick one" gifts share a location
            same["species"].append(gift["species"])
        else:
            options.append({
                "method": gift["kind"], "species": [gift["species"]], "rates": {},
                "rates_known": True, "choice": True, "stage": gift["stage"],
                "note": gift["note"], "location": gift["location"],
            })
    return areas, statics, sorted(unplaced)


def plan_routes(state, run_state, boss_name, starter=None, horizon=HORIZON):
    """Full run-wide plan. *boss_name* must be a key of BOSSES."""
    run_state = run_state or {}
    order = list(BOSSES)
    stage_of = {b: i for i, (b, _) in enumerate(ROUTE_PROGRESSION)}
    if boss_name not in BOSSES or boss_name not in stage_of:
        raise ValueError(f"Unknown boss: {boss_name}")
    now = stage_of[boss_name]
    start = order.index(boss_name)
    badges = _build_boss_badge_groups().get(boss_name, 0)
    item_stage = key_item_stages()
    claimed = run_state.get("claimed_encounters") or {}
    mons = [m for m in state.get("party", []) + state.get("pc", []) if not m.get("is_egg")]

    gifts = _gift_entries(stage_of)
    used = _used_areas(state, run_state)
    areas, statics, unplaced = _collect_areas(gifts, stage_of, item_stage, used)
    trades = [g for g in gifts if g["kind"] == "trade"
              and resolve_species(g["species"]) in SPECIES_DATA]
    open_areas = {r: o for r, o in areas.items() if r not in used}

    # Dupes clause: anything ever owned counts, dead mons included
    families = _build_evo_families()
    history = [m["species"] for m in mons]
    history += [g["species"] for g in run_state.get("graveyard", [])]
    history += [sp for sp in claimed.values() if sp]
    owned = {families.get(sp, sp) for sp in history}

    end = now + len(order[start:start + horizon])
    candidates = {sp for options in open_areas.values() for o in options
                  if o["stage"] < end for sp in o["species"]}
    candidates |= {t["species"] for t in trades if t["stage"] < end}
    alive = living_state(state, run_state)
    evaluator = _Evaluator(alive["party"], alive["pc"],
                           order[start:start + horizon], starter, badges, now)
    evaluator.prepare(sorted(sp for sp in candidates if resolve_species(sp) in SPECIES_DATA))
    pools = _Pools(evaluator, families, owned, now)

    items = []
    for route, options in open_areas.items():
        stage = min(o["stage"] for o in options)
        if stage >= end:
            continue
        options_now = [o for o in options if o["stage"] <= now]
        usable = options_now or [o for o in options if o["stage"] == stage]
        value, best = pools.best(usable)
        items.append({"route": route, "options": options, "options_now": options_now, "usable": usable,
                      "stage": stage, "value": value, "best": best, "reasons": [],
                      "if_lost": None, "do_after": None, "same_target": [],
                      "effects": [], "change": 0.0})
    for item in items:
        _advise(item, pools, now)
        if item["best"] and item["options_now"]:
            item["effects"], item["change"] = _dupes_effect(item, items, pools)
        if item["change"] >= 1:
            item["reasons"].append("Its likely catches improve or free up other routes "
                                   f"(+{item['change']:.1f} expected).")
    rank = {"claim_now": 0, "save": 1, "skip": 2, "locked": 3}
    items.sort(key=lambda i: (rank[i["advice"]], -i["value"] - i["change"], i["route"]))
    _note_repeats(items, pools)
    _order_dependencies(items, pools)

    unlocks = []
    for method in (*WATER_METHODS, "headbutt"):
        item = METHOD_ITEMS.get(method, method)
        stage = (_headbutt_stage(stage_of) if method == "headbutt"
                 else item_stage.get(item, NO_ROUTE) if item else 0)
        routes = sorted(r for r, opts in open_areas.items()
                        if any(o["method"] == method for o in opts))
        if routes:
            unlocks.append({"method": method, "label": METHOD_LABELS[method],
                            "available": stage <= now, "unlocks_before": _boss_at(stage),
                            "open_routes": routes})

    notes = []
    tables = [o for i in items for o in i["options"]]
    missing = sum(not o["rates_known"] for o in tables)
    if missing:
        notes.append(f"{missing} of {len(tables)} encounter tables have no rates in the data; "
                     "their species are treated as equally likely.")
    if statics:
        notes.append("Statics with no unlock point in the data are listed but not ranked.")
    if unplaced:
        notes.append("Areas missing from the route progression are listed but not ranked.")
    if not evaluator.team:
        notes.append("No party or box mon under the level cap: every catch looks valuable.")
    unknown = sorted({sp for sp in candidates if resolve_species(sp) not in SPECIES_DATA}
                     | set(evaluator.unknown))
    if unknown:
        notes.append("Not in the species data, so ignored: " + ", ".join(unknown))

    return {
        "boss_name": boss_name, "badges": badges, "bosses": evaluator.open_problems(),
        "key_mon": evaluator.key_mon, "excluded_over_cap": evaluator.excluded,
        "queue": [{
            "route": i["route"], "advice": i["advice"], "open": bool(i["options_now"]),
            "opens_before": _boss_at(i["stage"]), "expected": round(i["value"], 1),
            "priority": round(i["value"] + i["change"], 1),
            "best_method": i["best"]["method"] if i["best"] else None,
            "rates_known": i["best"]["rates_known"] if i["best"] else None,
            "reasons": i["reasons"], "do_after": i["do_after"], "if_lost": i["if_lost"],
            "same_target": i["same_target"],
            "options": [_describe(o, pools, now)
                        for o in sorted(i["options"], key=lambda o: o["stage"])],
            "dupes_effects": i["effects"][:6],
        } for i in items],
        "trades": _trades(trades, areas, pools, state, now),
        "unlocks": unlocks,
        "used": [{"route": r, "why": why} for r, why in sorted(used.items())],
        "unranked_statics": statics, "unranked_areas": unplaced,
        "random_gifts": [
            {"name": g["species"], "location": g["location"], "note": g["note"],
             "unlocks_before": _boss_at(g["stage"])}
            for g in gifts if resolve_species(g["species"]) not in SPECIES_DATA
            and g["species"] != "Starter"],
        "notes": notes,
    }
