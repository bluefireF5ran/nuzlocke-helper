"""Boss teams as the games build them.

One place for the rules every tool needs: which rival team applies, the real
IVs/DVs of each mon, and a unique key per boss mon.
"""

import config
from core.game_registry import registry

STATS = ("HP", "Atk", "Def", "SpA", "SpD", "Spd")
_PLAYER_NOTES = ("Ace if you picked", "If you picked", "If player chose")


class BossSpecies(str):
    """Species name that remembers which team member it is.

    Bosses can carry the same species at the same level twice (Clair has three
    Dragonair), so species and level do not identify a mon by themselves.
    """

    key = ""


def boss_key(species, level):
    """Key of a boss mon in the damage tables."""
    return getattr(species, "key", "") or f"{species}_Lv{level}"


def mon_key(mon):
    return mon.get("key") or boss_key(mon.get("species") or mon.get("name", "?"), mon.get("level", ""))


def number_repeats(mons, field="species"):
    """Give the 2nd, 3rd... mon with the same species and level its own key."""
    seen = {}
    for mon in mons:
        plain = f"{mon[field]}_Lv{mon['level']}"
        seen[plain] = seen.get(plain, 0) + 1
        if seen[plain] > 1:
            name = BossSpecies(mon[field])
            name.key = f"{mon[field]} #{seen[plain]}_Lv{mon['level']}"
            mon[field] = name
            mon["key"] = name.key
    return mons


def applies(mon, starter, rival_starter):
    """False for the mons of a rival team the player will not face."""
    if mon.get("version"):  # N's dragon in Black and White
        return mon["version"] == (config.get_game_version() or "black")
    note = mon.get("notes") or ""
    for name in registry.starter_families() or {}:
        if f"Rival starter: {name}" in note:
            return name == rival_starter
        if any(f"{text} {name}" in note for text in _PLAYER_NOTES):
            return name == starter
    return True


def ai_flags(boss_data, starter=""):
    """AI flags of a Gen 3 boss, or the AI layers of a Gen 2 one."""
    usual = boss_data.get("ai_layers") or boss_data.get("ai_flags", 7)
    return boss_data.get("ai_flags_by_starter", {}).get(starter, usual)


def mon_ivs(mon, boss_data=None):
    """Real IVs on the 0-31 scale (Gen 2: DV * 2)."""
    dvs = mon.get("dvs") or (boss_data or {}).get("dvs")
    if dvs:
        hp = (dvs["atk"] & 1) << 3 | (dvs["def"] & 1) << 2 | (dvs["spe"] & 1) << 1 | dvs["spc"] & 1
        values = (hp, dvs["atk"], dvs["def"], dvs["spc"], dvs["spc"], dvs["spe"])
        return dict(zip(STATS, (v * 2 for v in values)))
    raw = mon.get("iv") if mon.get("iv") is not None else mon.get("iv_scale")
    return dict.fromkeys(STATS, 31 if raw is None else raw * 31 // 255)
