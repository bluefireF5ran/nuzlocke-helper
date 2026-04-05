/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Global Configuration & Constants
   ═══════════════════════════════════════════════════════════════════ */

// Mutable paths — updated on dashboard load
export const paths = {
  spriteBase: "/sprites/pokemon/firered-leafgreen/normal/",
  badgeBase:  "/sprites/badges/kanto/",
  allBadges: [
    "boulder", "cascade", "thunder", "rainbow",
    "marsh", "soul", "volcano", "earth"
  ],
};

// Type colours (match CSS)
export const TYPE_COLORS = {
  Normal:   "#a8a878", Fire:     "#f08030", Water:   "#6890f0",
  Electric: "#f8d030", Grass:    "#78c850", Ice:     "#98d8d8",
  Fighting: "#c03028", Poison:   "#a040a0", Ground:  "#e0c068",
  Flying:   "#a890f0", Psychic:  "#f85888", Bug:     "#a8b820",
  Rock:     "#b8a038", Ghost:    "#705898", Dragon:  "#7038f8",
  Dark:     "#705848", Steel:    "#b8b8d0",
};

// Difficulty colours for deep encounter analysis
export const DIFFICULTY_COLORS = {
  easy: "#4caf50", moderate: "#ff9800", hard: "#f44336", dangerous: "#b71c1c"
};
export const DIFFICULTY_LABELS = {
  easy: "Easy", moderate: "Moderate", hard: "Hard", dangerous: "Dangerous"
};

// Nature modifiers
export const NATURE_MODS = {
  Lonely:"+Atk/-Def",Brave:"+Atk/-Spd",Adamant:"+Atk/-SpA",Naughty:"+Atk/-SpD",
  Bold:"+Def/-Atk",Relaxed:"+Def/-Spd",Impish:"+Def/-SpA",Lax:"+Def/-SpD",
  Timid:"+Spd/-Atk",Hasty:"+Spd/-Def",Jolly:"+Spd/-SpA",Naive:"+Spd/-SpD",
  Modest:"+SpA/-Atk",Mild:"+SpA/-Def",Quiet:"+SpA/-Spd",Rash:"+SpA/-SpD",
  Calm:"+SpD/-Atk",Gentle:"+SpD/-Def",Sassy:"+SpD/-Spd",Careful:"+SpD/-SpA"
};
