# Pokemon Hardcore Nuzlocke Helper

This workspace contains a multi-game Nuzlocke analysis tool with a web dashboard, battle planner, encounter tracker, and save file parser.

## Architecture

- `data/` — Game data as JSON files (`shared/` for cross-game, `frlg/` for FireRed/LeafGreen)
- `core/` — Game-agnostic engine: registry, mechanics, data loader, save parsers
- `analysis/` — Battle planning, coverage analysis, encounter routing, exp advisor
- `bridge/` — Smogon damage calculator integration (Node.js)
- `web/` — Flask web dashboard (primary interface)
- `display/` — Terminal formatting (CLI interface)

## Key Rules Summary (Quick Reference)

1. **First encounter only** per route (defined by "Met on:" text)
2. **Permadeath** — fainted Pokémon are permanently boxed
3. **Set mode** — no free switches after KOs
4. **No bag items in battle** — held items are fine
5. **Level cap** — cannot exceed the next gym leader's ace level
6. **Species/Dupes clause** — can reroll if encounter is a duplicate evolutionary line
7. **White out = run over** — even with PC Pokémon remaining
