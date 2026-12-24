# Nuzlocke Helper

A planning assistant for hardcore Nuzlocke runs: it reads your actual save file, works out which
encounters are still available to you, and tells you whether your current team can survive the
next boss, with the damage maths done properly rather than guessed.

Python core with curated encounter and trainer data for nine Pokémon games, a Flask dashboard
and a CLI.

**[Design](#the-design-decision-worth-explaining) · [What it does](#what-it-does) · [Run it](#setup) · [Layout](#layout) · [Limitations](#limitations)**

---

## The design decision worth explaining

Two parts of this problem are already solved better than I could solve them, by people who have
been at it for years:

- **Save file parsing.** Save formats differ across generations, with checksums, block rotation
  and encryption. [PKHeX](https://github.com/kwsch/PKHeX) has handled every one of them for a
  decade.
- **Damage calculation.** The competitive damage formula is a thicket of type effectiveness,
  abilities, items, weather, stat stages and generation-specific rounding.
  [`@smogon/calc`](https://github.com/smogon/damage-calc) is the reference implementation.

Reimplementing either in Python would have meant a worse version of a solved problem, and every
bug would have been mine. So this project **bridges out to both instead**:

```
 .sav file
     │
     ├─ bridge/pkhex_bridge.py ──> PKHeX (C#)          save parsing
     │  └─ fallback: core/save/gen3.py                 pure-Python Gen 3 reader
     │
     ├─ core/game_registry.py ───> data/{game}/*.json  encounters, bosses, items, learnsets
     │
     ├─ analysis (battle/, encounter_tracker.py, e4_prep.py)
     │      └─ bridge/smogon_bridge.js ──> @smogon/calc (Node)   damage numbers
     │
     └─ web/routes.py (Flask + vanilla JS)  ·  cli/repl.py
```

Three runtimes (Python, C#, Node), each doing the part it is best at. The cost is process
boundaries and serialisation on every call, which is why there is a **pure-Python Gen 3 parser as
a fallback**: if the C# bridge is unavailable, the older games still work rather than the whole
tool failing.

That fallback is the part I would point at in a review. Bridging to a better library is easy;
deciding what happens when the bridge is down is the actual engineering.

---

## What it does

- **Reads your real save**: party, box, badges, items, met locations, current position.
- **Tracks encounters** under Nuzlocke rules: one per route, dupes clause, which routes you still
  have available and what you can legally catch there.
- **Plans boss fights**: runs the full matchup through the Smogon calculator and reports what
  survives, what two-shots you, and which of your team members actually contribute.
- **Optimises the team** against what is coming, not against a generic tier list.
- **Nine games**: Ruby/Sapphire, Emerald, FireRed/LeafGreen, Diamond/Pearl, Platinum,
  HeartGold/SoulSilver, Black/White, Black 2/White 2, Crystal.

Web dashboard or terminal, same core:

```bash
python app.py            # Flask dashboard on :5000
python app.py --cli      # interactive REPL
python -m pytest tests -q
```

---

## Layout

```
core/          save parsing, game registry, game data facade
bridge/        pkhex_bridge.py (C#) · smogon_bridge.js (Node) · dspre, hma
battle/        matchup analysis, damage aggregation
analysis/      encounter routing, Elite Four prep, team optimisation
web/           Flask routes + vanilla JS dashboard
cli/           REPL and terminal formatting
data/{game}/   curated per-game JSON: encounters, bosses, items, learnsets
scripts/       data extraction from Showdown, pret, PKHeX, HexManiac; dev utilities
docs/          ARCHITECTURE · API_REFERENCE · DATA_FORMAT · GETTING_STARTED · TESTING
```

Start with [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md); the data file schemas are in
[`docs/DATA_FORMAT.md`](docs/DATA_FORMAT.md).

---

## Setup

```bash
pip install -r requirements.txt
npm install          # for the Smogon damage-calc bridge
```

Point `config.py` at your own save file. The repository ships **no ROMs and no save files**; you
supply your own, from your own cartridge or your own legally obtained copy. Seven of the tests
depend on a local save and skip automatically when one is not present, which is why the suite
reports skips rather than failures.

---

## Limitations

- **Data is curated per game and is not uniformly complete.** Coverage is deepest for the games
  actually played against. Crystal and FireRed/LeafGreen have the most thorough encounter and
  boss data; the later generations are thinner.
- **Damage numbers are only as good as the bridge call.** Edge cases the Smogon calculator models
  through UI state (specific field conditions, some ability interactions) may not be passed
  correctly from this side.
- **The Gen 3 fallback parser is narrower than PKHeX.** It reads what this tool needs, not
  everything a save contains.
- **Unaffiliated with Nintendo, Game Freak or The Pokémon Company.** This is a personal project;
  all game data belongs to its owners.

---

**Francisco Merchán Cordero**: [pacomerchanc@gmail.com](mailto:pacomerchanc@gmail.com)
