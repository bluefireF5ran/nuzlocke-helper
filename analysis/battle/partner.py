"""Fights beside another trainer, against two (Steven at the Mossdeep Space Center)."""

from __future__ import annotations

from bridge.smogon_bridge_client import call_smogon_bridge
from core.boss_team import STATS, applies, mon_ivs
from core.pokemon_data import SPECIES_DATA


def partner_party(boss_data: dict, starter: str = "") -> list[dict]:
    """The partner's mons as the calculator wants them; [] when the player fights alone."""
    partner = boss_data.get("partner")
    if not partner:
        return []
    return [{
        "species": mon["name"], "level": mon["level"], "nature": mon["nature"], "ability": mon["ability"],
        "item": mon.get("item", ""), "ivs": mon_ivs(mon),
        "evs": {**dict.fromkeys(STATS, 0), **mon.get("evs", {})}, "moves": mon["moves"],
        "types": list(SPECIES_DATA[mon["name"]][0]),
    } for mon in partner["pokemon"] if applies(mon, starter, "")]


def set_owners(boss_mons: list[dict], boss_data: dict):
    """Say which of the two enemy trainers each mon belongs to."""
    first = boss_data.get("first_trainer_mons")
    for i, mon in enumerate(boss_mons):
        mon["owner"] = int(first is not None and i >= first)


def add_partner(player_mons: list[dict], boss_team: list[dict], matchups: dict, boss_data: dict,
                plan_order: list[str] | None = None, starter: str = "") -> tuple[list[dict], dict]:
    """The mons on the player's side and their matchups, partner included.

    The player only brings a few mons to these fights: the first of the plan.
    """
    party = partner_party(boss_data, starter)
    if not party:
        return player_mons, matchups
    order = {species: i for i, species in enumerate(plan_order or ())}
    own = sorted(player_mons, key=lambda m: order.get(m["species"], len(order)))[:boss_data["team_size"]]
    result = call_smogon_bridge({"mode": "batch", "party": party, "boss_team": boss_team, "doubles": True})
    if "error" in result:
        raise RuntimeError(result["error"])
    matchups, name = dict(matchups), boss_data["partner"]["name"]
    for mon in party:
        found = result["matchups"][mon["species"]]
        key = f"{name}'s {mon['species']}"  # the player may have the same species
        matchups[key] = found
        own.append({**mon, "key": key, "owner": 1, "hp": next(iter(found.values()))["player_hp"]})
    return own, matchups
