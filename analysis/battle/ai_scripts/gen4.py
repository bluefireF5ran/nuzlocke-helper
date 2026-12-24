"""Runs the trainer AI scripts of Platinum, the same as HeartGold/SoulSilver's.

They work like Gen 3's (gen3.py), with new instructions and a few of the old
mistakes corrected.
"""

from __future__ import annotations

import random

from analysis.battle.ai_scripts import gen3
from analysis.battle.ai_scripts._core import expected_damage, hits_hard
from analysis.battle.battle_state import Status, Weather
from analysis.battle.battle_state.moves import known_moves, make_move
from analysis.battle.battle_state.types import item_id
from core.game_registry import registry

STAT = {"BATTLE_STAT_ATTACK": "atk", "BATTLE_STAT_DEFENSE": "def", "BATTLE_STAT_SPEED": "spe",
        "BATTLE_STAT_SP_ATTACK": "spa", "BATTLE_STAT_SP_DEFENSE": "spd", "BATTLE_STAT_ACCURACY": "accuracy",
        "BATTLE_STAT_EVASION": "evasion"}
_POISONS = {Status.POISON, Status.TOXIC}
STATUS = {"SLEEP": {Status.SLEEP}, "BURN": {Status.BURN}, "PARALYSIS": {Status.PARALYSIS}, "TOXIC": {Status.TOXIC},
          "ANY_POISON": _POISONS, "FACADE_BOOST": _POISONS | {Status.BURN, Status.PARALYSIS},
          "ANY": set(Status) - {Status.NONE}}
STATUS = {f"MON_CONDITION_{k}": v for k, v in STATUS.items()}
VOLATILE = {
    "VOLATILE_CONDITION_CONFUSION": lambda f: f.confusion_turns > 0,
    "VOLATILE_CONDITION_ATTRACT": lambda f: f.infatuated,
    "VOLATILE_CONDITION_FOCUS_ENERGY": lambda f: f.focus_energy,
    "VOLATILE_CONDITION_SUBSTITUTE": lambda f: f.substitute_hp > 0,
    "VOLATILE_CONDITION_MEAN_LOOK": lambda f: f.trapped, "VOLATILE_CONDITION_BIND": lambda f: f.trap_turns > 0,
    "VOLATILE_CONDITION_NIGHTMARE": lambda f: f.nightmare, "VOLATILE_CONDITION_CURSE": lambda f: f.cursed,
    "VOLATILE_CONDITION_FORESIGHT": lambda f: f.foresight, "VOLATILE_CONDITION_TORMENT": lambda f: f.tormented,
    "MOVE_EFFECT_LEECH_SEED": lambda f: f.seeded, "MOVE_EFFECT_LOCK_ON": lambda f: f.lock_on > 0,
    "MOVE_EFFECT_PERISH_SONG": lambda f: f.perish_count >= 0, "MOVE_EFFECT_INGRAIN": lambda f: f.rooted,
    "MOVE_EFFECT_YAWN": lambda f: f.yawn_turns > 0, "MOVE_EFFECT_MUD_SPORT": lambda f: f.mud_sport,
    "MOVE_EFFECT_WATER_SPORT": lambda f: f.water_sport, "MOVE_EFFECT_IMPRISON": lambda f: f.imprisoning,
    "MOVE_EFFECT_CAMOUFLAGE": lambda f: f.altered and f.types != f.innate[1],
    "MOVE_EFFECT_ABILITY_SUPPRESSED": lambda f: f.ability_suppressed,
    "MOVE_EFFECT_AQUA_RING": lambda f: f.aqua_ring, "MOVE_EFFECT_EMBARGO": lambda f: f.embargo_turns > 0,
    "MOVE_EFFECT_HEAL_BLOCK": lambda f: f.heal_block_turns > 0,
    "MOVE_EFFECT_MAGNET_RISE": lambda f: f.magnet_rise_turns > 0,
    "MOVE_EFFECT_MIRACLE_EYE": lambda f: f.miracle_eye, "MOVE_EFFECT_POWER_TRICK": lambda f: f.power_trick,
}
SIDE = {
    "REFLECT": lambda s: s.reflect_turns, "LIGHT_SCREEN": lambda s: s.light_screen_turns,
    "SAFEGUARD": lambda s: s.safeguard_turns, "MIST": lambda s: s.mist_turns, "SPIKES": lambda s: s.spikes,
    "TOXIC_SPIKES": lambda s: s.toxic_spikes, "STEALTH_ROCK": lambda s: s.stealth_rock,
    "TAILWIND": lambda s: s.tailwind_turns, "LUCKY_CHANT": lambda s: s.lucky_chant_turns,
    "FUTURE_SIGHT": lambda s: s.future_sight[0],
}
SIDE = {f"SIDE_CONDITION_{k}": v for k, v in SIDE.items()}
WEATHER = {Weather.RAIN: "AI_WEATHER_RAINING", Weather.SUN: "AI_WEATHER_SUNNY",
           Weather.SANDSTORM: "AI_WEATHER_SANDSTORM", Weather.HAIL: "AI_WEATHER_HAILING"}
# Left out when the AI ranks its moves by damage
NOT_RANKED = frozenset("EFFECT_" + e for e in (
    "EXPLOSION DREAM_EATER RAZOR_WIND SKY_ATTACK RECHARGE SKULL_BASH SOLAR_BEAM SPIT_UP FOCUS_PUNCH "
    "SUPERPOWER ERUPTION HIT_FIRST_IF_TARGET_ATTACKING RECOIL_HALF").split())
# Ranked even though their table entry has no real power
OWN_POWER = frozenset("EFFECT_" + e for e in (
    "HIDDEN_POWER POWER_BASED_ON_LOW_SPEED NATURAL_GIFT JUDGMENT DRAGON_RAGE LEVEL_DAMAGE PSYWAVE RETURN "
    "FRUSTRATION SONICBOOM LOW_KICK").split())
UNNAMED = -1
HIGHEST, NOT_HIGHEST, NOT_COMPARED = "AI_MOVE_IS_HIGHEST_DAMAGE", "AI_NOT_HIGHEST_DAMAGE", "AI_NO_COMPARISON_MADE"


def is_ranked(move) -> bool:
    return move["ai_effect"] in OWN_POWER or (move["power"] > 1 and move["ai_effect"] not in NOT_RANKED)


class Turn(gen3.Turn):
    def who(self, token):
        if token == "AI_BATTLER_ATTACKER":
            return self.user
        if token == "AI_BATTLER_DEFENDER":
            return self.target
        return self.state.ally(self.user if token == "AI_BATTLER_ATTACKER_PARTNER" else self.target) or gen3.NOBODY

    def damage(self, slot):
        """At the highest roll: the scripts never ask for a random one."""
        if self.damages[slot] is None:
            move = self.moves[slot]
            self.damages[slot] = expected_damage(self.state, self.user, self.target, move) if is_ranked(move) else 0
        return self.damages[slot]


def _op_rank(t, _roll):
    if not is_ranked(t.move):
        t.result = NOT_COMPARED
        return
    mine = t.damage(t.slot)
    t.result = NOT_HIGHEST if any(t.damage(i) > mine for i in range(len(t.moves))) else HIGHEST


def _op_rank_with_partner(t, roll):
    _op_rank(t, roll)
    ally = t.state.ally(t.user)
    if t.result == HIGHEST and ally and ally.alive:
        mine = t.damage(t.slot)
        if any(is_ranked(m) and expected_damage(t.state, ally, t.target, m) > mine
               for m in t.state.moves_against(ally, t.target)):
            t.result = NOT_HIGHEST


def _op_kills(t, _roll):
    return is_ranked(t.move) and t.target.hp <= t.damage(t.slot)


def _best_damage(t, user, names=None):
    moves = t.moves if names is None else [make_move(t.state, n, user, t.target) for n in names]
    return max((expected_damage(t.state, user, t.target, m) for m in moves if is_ranked(m)), default=0)


def _op_party_hits_harder(t, _roll):
    """Whether a mon in reserve has a better move, worked out with the stats of the one on the field."""
    mine = max(t.damage(i) for i in range(len(t.moves)))
    return any(_best_damage(t, t.user, known_moves(t.state, mon)) > mine for mon in t.state.others(t.user))


def _op_hits_harder(t, who, _roll):
    """Compares with the last move of the target, but against the target itself: a mistake of the game."""
    fighter = t.who(who)
    last = fighter.last_move
    if not last or last["name"] == "Struggle":
        return False
    return _best_damage(t, fighter, [last["name"]]) > max(t.damage(i) for i in range(len(t.moves)))


def _op_condition(t, who, flag):
    fighter = t.who(who)
    if flag == "MOVE_EFFECT_IMPRISONED":
        return any(foe.imprisoning for foe in t.state.foes(fighter))
    return VOLATILE[flag](fighter)


def _op_status(t, who, wanted):
    return t.who(who).status in STATUS[wanted]


def _seen(t, who):
    """Moves of a mon: all if it is the AI's, the ones it has used if not."""
    fighter = t.who(who)
    if fighter is t.user:
        return t.moves
    if fighter.is_boss == t.user.is_boss:
        return t.state.moves_against(fighter, t.target) if fighter.alive else []
    return fighter.used_moves.values()


def _op_has_effect(t, who, effect):
    return any(m["ai_effect"] == effect for m in _seen(t, who))


def _op_has_move(t, who, name):
    return any(m["name"] == name for m in _seen(t, who))


def _known(t, fighter):
    return fighter.is_boss == t.user.is_boss or fighter.ability_known or fighter.ability in gen3.TRAPPING_ABILITIES


def _op_check_ability(t, who, ability):
    fighter = t.who(who)
    if fighter.ability_suppressed:
        t.result = "AI_UNKNOWN"
        return
    options = [fighter.ability] if _known(t, fighter) else (
        gen3.possible_abilities(fighter.species) or [fighter.ability])
    if ability not in options:
        t.result = "AI_NOT_HAVE"
    else:
        t.result = "AI_HAVE" if len(options) == 1 else "AI_UNKNOWN"


def _op_hold_effect(t, who):
    fighter = t.who(who)
    known = fighter is t.user or fighter.item_known
    t.result = t.script.hold_effects.get(item_id(fighter.item), 0) if known else 0


def _op_holds(t, who, item):
    fighter = t.who(who)
    return (fighter.is_boss == t.user.is_boss or fighter.item_known) and item_id(fighter.item) == item


def _loaded_move(t, key, nothing):
    move = registry.battle_moves().get(t.result) if t.result else None
    return move[key] if move else nothing


def _last_class(t):
    last = t.target.last_move
    return "CLASS_" + last["category"].upper() if last else "CLASS_PHYSICAL"


def _type_from(t, token):
    if token == "LOAD_MOVE_TYPE":
        return t.move["type"]
    who, slot = token[5:].rsplit("_TYPE_", 1)
    return gen3._type_of(t.who("AI_BATTLER_" + who), int(slot) - 1)


def _speed_order(t, who):
    order = sorted(t.state.on_field(), key=lambda f: (f.alive, t.state.speed_rank(f)), reverse=True)
    fighter = t.who(who)
    return order.index(fighter) if fighter in order else len(order)


def _op_speed(t, wanted):
    mine, other = t.state.speed_rank(t.user), t.state.speed_rank(t.target)
    if mine == other:
        found = "FASTER" if random.random() < 0.5 else "TIE"
    else:
        found = "FASTER" if mine > other else "SLOWER"
    return wanted == "COMPARE_SPEED_" + found


def _op_hp(compare):
    def op(t, who, value):
        fighter = t.who(who)
        return compare(100 * fighter.hp // fighter.max_hp, value)
    return op


def _op_stage(compare):
    return lambda t, who, stat, value: compare(t.who(who).stages[STAT[stat]] + 6, value)


def _last_resort(t, who):
    fighter, known = t.who(who), len(t.moves)
    return known > 1 and len(fighter.moves_used) >= known - 1


_value = gen3._value

OPS = {
    "AddToMoveScore": gen3._op_score,
    "FlagMoveDamageScore": _op_rank,
    "CheckIfHighestDamageWithPartner": _op_rank_with_partner,
    "IfCurrentMoveKills": _op_kills,
    "IfPartyMemberDealsMoreDamage": _op_party_hits_harder,
    "IfBattlerDealsMoreDamage": _op_hits_harder,
    "IfHasSuperEffectiveMove": lambda t: any(hits_hard(t.state, t.user, f) for f in t.state.foes(t.user) if f.alive),
    "IfMoveEffectivenessEquals": lambda t, value: t.script.effectiveness(t.state, t.user, t.target, t.move) == value,
    "IfRandomLessThan": lambda t, value: random.randrange(256) < value,
    "IfLoadedEqualTo": lambda t, value: t.result == value,
    "IfTempEqualTo": lambda t, value: t.result == value,
    "IfLoadedNotEqualTo": lambda t, value: t.result != value,
    "IfLoadedGreaterThan": lambda t, value: t.result > value,
    "IfLoadedLessThan": lambda t, value: t.result < value,
    "IfLoadedInTable": lambda t, table: t.result in t.script.tables[table],
    "IfLoadedNotInTable": lambda t, table: t.result not in t.script.tables[table],
    "IfLoadedMask": lambda t, flag: flag in t.result,
    "IfLoadedNotMask": lambda t, flag: flag not in t.result,
    "LoadBattleType": _value(lambda t: ("BATTLE_TYPE_DOUBLES",) if t.state.doubles else ()),
    "IfStatus": _op_status,
    "IfNotStatus": lambda t, who, wanted: not _op_status(t, who, wanted),
    "IfPartyMemberStatus": lambda t, who, wanted: any(
        m.status in STATUS[wanted] for m in t.state.others(t.who(who))),
    "IfVolatileStatus": _op_condition,
    "IfNotVolatileStatus": lambda t, who, flag: not _op_condition(t, who, flag),
    "IfSideCondition": lambda t, who, flag: SIDE[flag](t.state.side_of(t.who(who))) > 0,
    "LoadSpikesLayers": _value(lambda t, who, flag: SIDE[flag](t.state.side_of(t.who(who)))),
    "IfFieldConditionsMask": lambda t, flag: bool(
        t.state.gravity_turns if flag == "FIELD_CONDITION_GRAVITY" else t.state.trick_room_turns),
    "IfHPPercentLessThan": _op_hp(lambda hp, value: hp < value),
    "IfHPPercentGreaterThan": _op_hp(lambda hp, value: hp > value),
    "IfHPPercentEqualTo": _op_hp(lambda hp, value: hp == value),
    "IfHPPercentNotEqualTo": _op_hp(lambda hp, value: hp != value),
    "IfStatStageLessThan": _op_stage(lambda stage, value: stage < value),
    "IfStatStageGreaterThan": _op_stage(lambda stage, value: stage > value),
    "IfStatStageEqualTo": _op_stage(lambda stage, value: stage == value),
    "IfStatStageNotEqualTo": _op_stage(lambda stage, value: stage != value),
    "DiffStatStages": _value(lambda t, who, stat: t.who(who).stages[STAT[stat]] - t.user.stages[STAT[stat]]),
    "SumPositiveStatStages": _value(lambda t, who: sum(n for n in t.who(who).stages.values() if n > 0)),
    "IfLevel": lambda t, kind: t.user.level < t.target.level,  # the only comparison in use
    "IfSpeedCompareEqualTo": _op_speed,
    "LoadBattlerSpeedRank": _value(_speed_order),
    "IfMoveEffectKnown": _op_has_effect,
    "IfMoveEffectNotKnown": lambda t, who, effect: not _op_has_effect(t, who, effect),
    "IfMoveKnown": _op_has_move,
    "IfMoveNotKnown": lambda t, who, name: not _op_has_move(t, who, name),
    "IfAttackerHasNoDamagingMoves": lambda t: not any(m["power"] for m in t.moves),
    "IfBattlerUnderEffect": lambda t, who, check: bool(
        t.who(who).disabled_move if check == "CHECK_DISABLE" else t.who(who).encored_move),
    "IfTargetIsNotTaunted": lambda t: not t.target.taunt_turns,
    "IfTargetIsPartner": lambda t: t.target.is_boss == t.user.is_boss,
    "IfBattlerFainted": lambda t, who: not t.who(who).alive,
    "IfActivatedFlashFire": lambda t, who: t.who(who).flash_fire,
    "IfHeldItemEqualTo": _op_holds,
    "IfAnyPartyMemberIsWounded": lambda t, who: any(
        m.hp != m.max_hp for m in t.state.party_of(t.who(who)) if m is not t.who(who)),
    "IfAnyPartyMemberUsedPP": lambda t, who: any(m.pp for m in t.state.party_of(t.who(who)) if m is not t.who(who)),
    "IfCanUseLastResort": _last_resort,
    "CheckBattlerAbility": _op_check_ability,
    "LoadBattlerAbility": _value(lambda t, who: t.ability(t.who(who))),
    "LoadAbility": _value(lambda t, who: t.who(who).ability),
    "FlagBattlerIsType": _value(lambda t, who, kind: "AI_HAVE" if kind in t.who(who).types else "AI_NOT_HAVE"),
    "LoadTypeFrom": _value(_type_from),
    "LoadHeldItem": _value(lambda t, who: item_id(t.who(who).item) or 0),
    "LoadHeldItemEffect": _op_hold_effect,
    "LoadFlingPower": _value(lambda t, who: t.script.data["fling"].get(item_id(t.who(who).item), 0)),
    "LoadRecycleItem": _value(lambda t, who: item_id(t.who(who).used_item) or 0),
    "LoadCurrentWeather": _value(lambda t: WEATHER.get(t.state.weather, "AI_WEATHER_CLEAR")),
    "LoadBattlerPreviousMove": _value(lambda t, who: (t.who(who).last_move or {}).get("name", 0)),
    "LoadPowerOfLoadedMove": _value(lambda t: _loaded_move(t, "power", 0)),
    "LoadEffectOfLoadedMove": _value(lambda t: _loaded_move(t, "ai_effect", "EFFECT_HIT")),
    "LoadDefenderLastUsedMoveClass": _value(_last_class),
    "LoadCurrentMoveEffect": _value(lambda t: t.move["ai_effect"]),
    "LoadCurrentMovePP": _value(lambda t: t.user.pp_left(t.move)),
    "LoadTurnCount": _value(lambda t: max(0, t.state.turn - 1)),
    "LoadBattlerTurnCount": _value(lambda t, who: t.who(who).turns_out),
    "LoadIsFirstTurnInBattle": _value(lambda t, who: int(t.who(who).first_turn)),
    "LoadProtectChain": _value(lambda t, who: t.who(who).protect_uses),
    "LoadStockpileCount": _value(lambda t, who: t.who(who).stockpile),
    "LoadGender": _value(lambda t, who: {"M": "GENDER_MALE", "F": "GENDER_FEMALE"}.get(t.who(who).gender, "")),
    "CountAlivePartyBattlers": _value(lambda t, who: len(t.state.others(t.who(who)))),
}
OPS["IfMoveEffect"], OPS["IfNotMoveEffect"] = OPS["IfVolatileStatus"], OPS["IfNotVolatileStatus"]


class Scripts(gen3.Scripts):
    ops, turn_class = OPS, Turn
    effect_key = "ai_effect"
    ends = ("PopOrEnd", "Escape")
    doubles_entry = "TagStrategy_Main"
    fixed = {"GoTo": lambda move: True,
             "IfCurrentMoveEffectEqualTo": lambda move, effect: move["ai_effect"] == effect,
             "IfMoveEqualTo": lambda move, name: move["name"] == name}

    def effectiveness(self, state, user, target, move):
        """How the AI rates a move: 40 is normal. It does see the target's real ability."""
        ability = "" if user.ability == "Mold Breaker" else target.ability
        kind = "Normal" if user.ability == "Normalize" else move["type"]
        grounded = state.gravity_turns or target.rooted or item_id(target.item) == "ironball"
        if kind == "Ground" and not grounded and (ability == "Levitate" or target.magnet_rise_turns):
            return 0
        types = [t for t in target.types if not (
            t == "Flying" and grounded and kind == "Ground"
            or t == "Dark" and target.miracle_eye and kind == "Psychic"
            or t == "Ghost" and kind in ("Normal", "Fighting") and (target.foresight or user.ability == "Scrappy"))]
        stab = kind in user.types
        value = self.type_calc(kind, user.types, types) if types else 60 if stab else 40
        # Filter, Expert Belt, Adaptability... leave numbers that the scripts may not ask for (UNNAMED)
        if value and move["power"]:
            if ability == "Wonder Guard" and value <= 60:
                return 0
            if value > 60 and item_id(user.item) == "expertbelt":
                return UNNAMED
            if value > 60 and ability in ("Filter", "Solid Rock"):
                return 80 if value == 160 and not stab else UNNAMED
            if value < 40 and user.ability == "Tinted Lens":
                return UNNAMED if stab and value == 20 else 20 if stab else value * 2
        if user.ability == "Adaptability" and stab:
            return 80 if value == 60 else value * 2
        return value
