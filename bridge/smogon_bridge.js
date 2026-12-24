/**
 * Smogon Damage Calc Bridge for Nuzlocke Helper.
 *
 * Accepts JSON via stdin, computes damage using @smogon/calc Gen 3 engine,
 * returns JSON via stdout.
 *
 * Input modes:
 *   1. "batch" — compute all matchups between a party and a boss team
 *   2. "single" — compute one attacker vs defender with a specific move
 *
 * Usage:
 *   echo '{"mode":"single", ...}' | node smogon_bridge.js
 *   echo '{"mode":"batch", ...}' | node smogon_bridge.js
 */

const calc = require('../../repos/damage-calc/calc/dist');

const { Stats } = require('../../repos/damage-calc/calc/dist/stats');

// The library gives every Gen 1-2 mon full stat experience. Trainer mons have
// none and the player's have what they earned, so "ev" is read here as the raw
// stat experience (0-65535).
const libraryStat = Stats.calcStat.bind(Stats);
Stats.calcStat = (g, stat, base, iv, ev, level, nature) => {
  if (g.num > 2) return libraryStat(g, stat, base, iv, ev, level, nature);
  const bonus = Math.floor(Math.min(255, Math.ceil(Math.sqrt(ev || 0))) / 4);
  const core = Math.floor(((base + Math.floor(iv / 2)) * 2 + bonus) * level / 100);
  return core + (stat === 'hp' ? level + 10 : 5);
};

// Badge boosts have to survive the copies the library makes before each calc.
const BasePokemon = Object.getPrototypeOf(calc.Pokemon.prototype);
const libraryClone = BasePokemon.clone;
BasePokemon.clone = function () {
  return applyBadges(libraryClone.call(this), this.badgeBoosts);
};

const BOOST_IDS = { Atk: 'atk', Def: 'def', SpA: 'spa', SpD: 'spd', Spd: 'spe' };

function applyBadges(mon, boosts) {
  if (!boosts) return mon;
  mon.badgeBoosts = boosts;
  for (const key of boosts.stats) {
    const stat = BOOST_IDS[key];
    // 110/100 in Gen 3; +1/8, up to 999, in Gen 2
    const value = gen.num > 2 ? Math.floor(mon.rawStats[stat] * 110 / 100)
      : Math.min(999, mon.rawStats[stat] + Math.floor(mon.rawStats[stat] / 8));
    mon.rawStats[stat] = value;
    mon.stats[stat] = value;
  }
  return mon;
}

// Generation is set per-request from the input JSON (default: 3)
let gen = calc.Generations.get(3);

function setGeneration(genNum) {
  gen = calc.Generations.get(genNum || 3);
}

// Saves write "TwistedSpoon" or "BrightPowder"; the library wants its own spelling.
function itemName(name) {
  if (!name) return undefined;
  const item = gen.items.get(moveId(name));
  return item ? item.name : name;
}

function buildPokemon(data) {
  const opts = {
    level: data.level || 50,
    nature: data.nature || undefined,
    item: itemName(data.item),
    ability: data.ability || undefined,
    // Only Rivalry looks at it, and does nothing when it is not known
    gender: data.gender || 'N',
    curHP: data.current_hp,
  };
  if (data.ivs) {
    opts.ivs = {
      hp: data.ivs.HP ?? 31,
      atk: data.ivs.Atk ?? 31,
      def: data.ivs.Def ?? 31,
      spa: data.ivs.SpA ?? 31,
      spd: data.ivs.SpD ?? 31,
      spe: data.ivs.Spd ?? data.ivs.Spe ?? 31,
    };
    // Gen 1-2: Special is unified — SpA and SpD IVs must match
    if (gen.num < 3) {
      const spc = opts.ivs.spa; // use SpA as the unified Special IV
      opts.ivs.spa = spc;
      opts.ivs.spd = spc;
    }
  }
  if (data.evs || gen.num < 3) {
    const evs = data.evs || {};
    opts.evs = {
      hp: evs.HP ?? 0,
      atk: evs.Atk ?? 0,
      def: evs.Def ?? 0,
      spa: evs.SpA ?? 0,
      spd: evs.SpD ?? 0,
      spe: evs.Spd ?? evs.Spe ?? 0,
    };
    // Gen 1-2: Special is unified — SpA and SpD EVs must match
    if (gen.num < 3) {
      const spcEV = opts.evs.spa; // use SpA as the unified Special EV
      opts.evs.spa = spcEV;
      opts.evs.spd = spcEV;
    }
  }
  return new calc.Pokemon(gen, data.species, opts);
}

// Variable-power moves: use average/expected base power for calc
const VARIABLE_BP_OVERRIDES = {
  'Magnitude':      71, // weighted avg of magnitudes 4-10
  'Present':        52, // weighted avg 40/80/120/heal
  'Flail':          80, // estimate mid-range
  'Reversal':       80,
  'Trump Card':     80,
};

// Self-KO moves the user should generally avoid as a plan recommendation
const SELF_KO_MOVES = new Set(['Self-Destruct', 'Explosion', 'Memento', 'Healing Wish']);

// Random/unusable moves that can't be meaningfully calculated
const SKIP_MOVES = new Set(['Metronome', 'Mirror Move', 'Assist', 'Sleep Talk']);

// Moves that cost 2 real turns (charge, semi-invulnerable, or recharge)
const TWO_TURN_MOVES = new Set([
  'Solar Beam', 'Razor Wind', 'Skull Bash', 'Sky Attack',        // charge
  'Fly', 'Dig', 'Dive', 'Bounce',                                // semi-invulnerable
  'Hyper Beam', 'Blast Burn', 'Frenzy Plant', 'Hydro Cannon',    // recharge
]);

// Game data spells some moves differently ("Solarbeam", "Selfdestruct"), so
// move sets are matched on a normalized id instead of the display name.
const moveId = name => String(name).toLowerCase().replace(/[^a-z0-9]/g, '');
const SELF_KO_IDS = new Set([...SELF_KO_MOVES].map(moveId));
const TWO_TURN_IDS = new Set([...TWO_TURN_MOVES].map(moveId));

function calcSingle(attacker, defender, moveName, field) {
  // Skip unpredictable moves — return 0 damage
  if (SKIP_MOVES.has(moveName)) {
    return {
      move: moveName,
      damage_range: [0, 0],
      damage_rolls: [0],
      pct_range: [0, 0],
      defender_hp: defender.maxHP(),
      nHKO_worst: null,
      nHKO_best: null,
      desc: `${moveName}: unpredictable`,
      is_ohko: false,
      guaranteed_ohko: false,
      self_ko: false,
      skip: true,
    };
  }

  let moveOpts = {};
  if (VARIABLE_BP_OVERRIDES[moveName]) {
    moveOpts.overrides = { basePower: VARIABLE_BP_OVERRIDES[moveName] };
  }

  let move;
  try {
    move = new calc.Move(gen, moveName, moveOpts);
  } catch (e) {
    return {
      move: moveName,
      error: `Unknown move: ${moveName}`,
      damage_range: [0, 0],
      damage_rolls: [],
      ko_chance: null,
      desc: '',
    };
  }

  let result;
  try {
    result = calc.calculate(gen, attacker, defender, move, field);
  } catch (e) {
    // Immunity or other calc error (e.g. 0 damage assertion)
    return {
      move: moveName,
      damage_range: [0, 0],
      damage_rolls: [0],
      pct_range: [0, 0],
      defender_hp: defender.maxHP(),
      nHKO_worst: null,
      nHKO_best: null,
      desc: `${moveName}: immune / 0 damage`,
      is_ohko: false,
      guaranteed_ohko: false,
    };
  }

  let min = 0, max = 0;
  try {
    [min, max] = result.range();
  } catch (e) {
    // range() can throw on 0-damage results
  }

  const defHP = defender.maxHP();

  // KO chance text
  let koChance = null;
  try {
    koChance = result.kpiChance?.text || result.fullDesc?.() || null;
  } catch (e) { /* ignore */ }

  // Determine n-HKO
  let nHKO = null;
  if (max > 0 && defHP > 0) {
    nHKO = Math.ceil(defHP / min); // worst case rolls
  }
  let nHKOBest = null;
  if (max > 0 && defHP > 0) {
    nHKOBest = Math.ceil(defHP / max); // best case rolls
  }

  // desc() can throw on 0-damage (immunity) results
  let descStr = '';
  try {
    descStr = result.desc();
  } catch (e) {
    descStr = `${moveName}: 0-0 (immune)`;
  }

  return {
    move: moveName,
    damage_range: [min, max],
    damage_rolls: Array.isArray(result.damage) ? (Array.isArray(result.damage[0]) ? result.damage[0] : result.damage) : [result.damage],
    pct_range: [
      defHP > 0 ? +(min / defHP * 100).toFixed(1) : 0,
      defHP > 0 ? +(max / defHP * 100).toFixed(1) : 0,
    ],
    defender_hp: defHP,
    nHKO_worst: nHKO,
    nHKO_best: nHKOBest,
    desc: descStr,
    is_ohko: max >= defHP,
    guaranteed_ohko: min >= defHP,
    self_ko: SELF_KO_IDS.has(moveId(moveName)),
    two_turn: TWO_TURN_IDS.has(moveId(moveName)),
    hits: result.move.hits || 1,  // damage_range adds up this many
    variable: moveName in VARIABLE_BP_OVERRIDES,  // damage range is only an average
  };
}

// Same species and level can appear twice in a team; those mons carry a key.
const foeKey = data => data.key || `${data.species}_Lv${data.level}`;

// Gen 2 badges also add 1/8 to the damage of moves of their type.
function boostByType(result, boosts) {
  if (!boosts || !boosts.types || !boosts.types.length || !result.damage_range[1]) return result;
  const move = gen.moves.get(moveId(result.move));
  if (!move || !boosts.types.includes(move.type)) return result;
  const up = n => n + Math.floor(n / 8);
  const hp = result.defender_hp;
  const [min, max] = result.damage_range.map(up);
  return {
    ...result,
    damage_range: [min, max],
    damage_rolls: result.damage_rolls.map(up),
    pct_range: [min, max].map(n => +(n / hp * 100).toFixed(1)),
    nHKO_worst: Math.ceil(hp / min),
    nHKO_best: Math.ceil(hp / max),
    is_ohko: max >= hp,
    guaranteed_ohko: min >= hp,
  };
}

function processSingle(input) {
  const attacker = buildPokemon(input.attacker);
  const defender = buildPokemon(input.defender);
  const moveName = input.move;
  const field = input.doubles
    ? new calc.Field({gameType: 'Doubles'})
    : undefined;
  return calcSingle(attacker, defender, moveName, field);
}

function processBatch(input) {
  const party = input.party.map(p => ({
    data: p,
    mon: buildPokemon(p),
  }));
  const bossTeam = input.boss_team.map(b => ({
    data: b,
    mon: buildPokemon(b),
  }));

  const results = {
    matchups: {},   // {playerSpecies: {bossSpecies: {incoming: [...], outgoing: [...], summary: {...}}}}
    speed_tiers: [],
    doubles: !!input.doubles,
  };

  // Build field for doubles if needed
  const field = input.doubles
    ? new calc.Field({gameType: 'Doubles'})
    : undefined;

  // Compute all matchups
  for (const p of party) {
    const pName = p.data.key || p.data.species; // key: tells two of a species apart
    results.matchups[pName] = {};

    for (const b of bossTeam) {
      const boosts = b.data.player_boosts;
      const player = applyBadges(p.mon.clone(), boosts);

      // Outgoing: player's moves → boss
      const outgoing = [];
      const playerMoves = p.data.moves || [];
      for (const moveName of playerMoves) {
        const cleaned = moveName.replace(/\s*\(.*?\)\s*$/, '').trim();
        if (!cleaned || cleaned === '---' || cleaned === '(none)') continue;
        outgoing.push(boostByType(calcSingle(player.clone(), b.mon.clone(), cleaned, field), boosts));
      }

      // Incoming: boss's moves → player
      const incoming = [];
      const bossMoves = b.data.moves || [];
      for (const moveName of bossMoves) {
        incoming.push(calcSingle(b.mon.clone(), player.clone(), moveName, field));
      }

      // Best outgoing (highest avg damage, excluding self-KO moves)
      // For two-turn moves, halve effective damage for DPS comparison
      const safeOutgoing = outgoing.filter(o => !o.error && o.damage_range[1] > 0 && !o.self_ko);
      const bestOut = safeOutgoing
        .sort((a, b) => {
          const aDPS = (a.damage_range[0] + a.damage_range[1]) / (a.two_turn ? 2 : 1);
          const bDPS = (b.damage_range[0] + b.damage_range[1]) / (b.two_turn ? 2 : 1);
          return bDPS - aDPS;
        })[0] || null;
      // Best self-KO move (for desperate/last-resort situations)
      const bestSelfKO = outgoing
        .filter(o => !o.error && o.damage_range[1] > 0 && o.self_ko)
        .sort((a, b) => (b.damage_range[0] + b.damage_range[1]) - (a.damage_range[0] + a.damage_range[1]))[0] || null;

      // Worst incoming (highest damage to player)
      const worstIn = incoming
        .filter(i => !i.error && i.damage_range[1] > 0)
        .sort((a, b) => b.damage_range[1] - a.damage_range[1])[0] || null;

      // Speed comparison
      const pSpeed = player.stats.spe;
      const bSpeed = b.mon.stats.spe;
      const playerFaster = pSpeed > bSpeed;

      // Compute turns to KO each other
      const playerHP = p.mon.maxHP();
      const bossHP = b.mon.maxHP();

      let turnsToKOBoss = 999;
      let turnsToKOBossBest = 999;
      if (bestOut) {
        // Two-turn moves need double the real turns (charge/recharge wastes a turn)
        const turnMult = bestOut.two_turn ? 2 : 1;
        turnsToKOBoss = bestOut.damage_range[0] > 0 ? Math.ceil(bossHP / bestOut.damage_range[0]) * turnMult : 999;
        turnsToKOBossBest = bestOut.damage_range[1] > 0 ? Math.ceil(bossHP / bestOut.damage_range[1]) * turnMult : 999;
      }

      let turnsToKillPlayer = 999;
      let turnsToKillPlayerBest = 999;
      if (worstIn) {
        turnsToKillPlayer = worstIn.damage_range[1] > 0 ? Math.ceil(playerHP / worstIn.damage_range[1]) : 999;
        turnsToKillPlayerBest = worstIn.damage_range[0] > 0 ? Math.ceil(playerHP / worstIn.damage_range[0]) : 999;
      }

      // Can player solo this boss mon safely?
      // Safe: player KOs boss before boss KOs player (worst case for both)
      let canSolo = false;
      let canSoloRisky = false;
      let hpRemainingWorst = 0;
      let hpRemainingBest = 0;

      if (bestOut && worstIn) {
        if (playerFaster) {
          // Player attacks first each turn
          // Worst case: player min rolls, boss max rolls
          const turnsNeeded = turnsToKOBoss; // worst case turns to KO boss
          const damageTaken = (turnsNeeded - 1) * worstIn.damage_range[1]; // boss attacks turnsNeeded-1 times (dies before last attack)
          hpRemainingWorst = playerHP - damageTaken;
          // Best case
          const turnsNeededBest = turnsToKOBossBest;
          const damageTakenBest = (turnsNeededBest - 1) * worstIn.damage_range[0];
          hpRemainingBest = playerHP - damageTakenBest;
          canSolo = hpRemainingWorst > 0;
          canSoloRisky = hpRemainingBest > 0 && !canSolo;
        } else {
          // Boss attacks first each turn
          const turnsNeeded = turnsToKOBoss;
          const damageTaken = turnsNeeded * worstIn.damage_range[1]; // boss attacks every turn
          hpRemainingWorst = playerHP - damageTaken;
          const turnsNeededBest = turnsToKOBossBest;
          const damageTakenBest = turnsNeededBest * worstIn.damage_range[0];
          hpRemainingBest = playerHP - damageTakenBest;
          canSolo = hpRemainingWorst > 0;
          canSoloRisky = hpRemainingBest > 0 && !canSolo;
        }
      } else if (bestOut && !worstIn) {
        // Boss has no damaging moves
        canSolo = true;
        hpRemainingWorst = playerHP;
        hpRemainingBest = playerHP;
      }

      // Switch-in damage (set mode: boss gets free hit)
      let switchInDmg = [0, 0];
      if (worstIn) {
        switchInDmg = worstIn.damage_range;
      }

      results.matchups[pName][foeKey(b.data)] = {
        outgoing: outgoing,
        incoming: incoming,
        best_outgoing: bestOut,
        best_self_ko: bestSelfKO,
        worst_incoming: worstIn,
        player_faster: playerFaster,
        player_speed: pSpeed,
        boss_speed: bSpeed,
        turns_to_ko_boss: [turnsToKOBossBest, turnsToKOBoss],
        boss_turns_to_ko_player: [turnsToKillPlayer, turnsToKillPlayerBest],
        can_solo_safely: canSolo,
        can_solo_risky: canSoloRisky,
        hp_remaining: [Math.max(0, hpRemainingWorst), Math.max(0, hpRemainingBest)],
        player_hp: playerHP,
        boss_hp: bossHP,
        player_stats: { ...player.stats },
        boss_stats: { ...b.mon.stats },
        switch_in_damage: switchInDmg,
        boss_types: b.data.types || [],
      };
    }
  }

  // Pivot damage: for each boss mon + move, damage to every player mon
  // Allows the planner to compute: "if boss chose Ember (for Ivysaur), how much does Ember do to Nidoking?"
  results.pivot_damage = {};  // {bossMon_LvN: {moveName: {playerSpecies: [min, max]}}}
  for (const b of bossTeam) {
    const bKey = foeKey(b.data);
    results.pivot_damage[bKey] = {};
    const bossMoves = b.data.moves || [];
    for (const moveName of bossMoves) {
      results.pivot_damage[bKey][moveName] = {};
      for (const p of party) {
        const player = applyBadges(p.mon.clone(), b.data.player_boosts);
        const res = calcSingle(b.mon.clone(), player, moveName, field);
        results.pivot_damage[bKey][moveName][p.data.key || p.data.species] = res.damage_range;
      }
    }
  }

  // Speed tiers
  const allMons = [
    ...party.map(p => ({ name: p.data.species, level: p.data.level, speed: p.mon.stats.spe, side: 'player' })),
    ...bossTeam.map(b => ({ name: b.data.species, level: b.data.level, speed: b.mon.stats.spe, side: 'boss' })),
  ];
  allMons.sort((a, b) => b.speed - a.speed);
  results.speed_tiers = allMons;

  return results;
}

// ─── Main: Read stdin, process, write stdout ──────────────────────────────

function handle(text) {
  try {
    const input = JSON.parse(text);
    setGeneration(input.generation);
    return input.mode === 'batch' ? processBatch(input) : processSingle(input);
  } catch (e) {
    return { error: e.message, stack: e.stack };
  }
}

if (process.argv.includes('--serve')) {
  // One JSON request per line in, one JSON response per line out.
  require('readline').createInterface({ input: process.stdin })
    .on('line', line => process.stdout.write(JSON.stringify(handle(line)) + '\n'));
} else {
  let inputData = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', chunk => { inputData += chunk; });
  process.stdin.on('end', () => process.stdout.write(JSON.stringify(handle(inputData))));
}
