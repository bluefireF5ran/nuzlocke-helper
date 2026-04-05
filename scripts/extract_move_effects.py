"""Extract move effects and move data from the Gen 3 decompile."""
import json
import re
import os

DECOMPILE = r"f:\Personal_Fran\Juegos\Videogames\Pokemon\repos\pret\pokefirered"

# 1. Parse effect constants
effects_file = os.path.join(DECOMPILE, "include", "constants", "battle_move_effects.h")
effect_by_name = {}
effect_by_id = {}
with open(effects_file) as f:
    for line in f:
        m = re.match(r"#define\s+(EFFECT_\w+)\s+(\d+)", line)
        if m:
            name, eid = m.group(1), int(m.group(2))
            effect_by_name[name] = eid
            effect_by_id[eid] = name

# 2. Parse moves table
moves_file = os.path.join(DECOMPILE, "src", "data", "battle_moves.h")
with open(moves_file) as f:
    content = f.read()

# Parse each move block
moves = {}
# Match [MOVE_NAME] = { ... }
pattern = re.compile(
    r"\[MOVE_(\w+)\]\s*=\s*\{([^}]+)\}",
    re.DOTALL
)
for m in pattern.finditer(content):
    move_name = m.group(1)
    block = m.group(2)
    
    if move_name == "NONE":
        continue
    
    # Parse fields
    effect_m = re.search(r"\.effect\s*=\s*(\w+)", block)
    power_m = re.search(r"\.power\s*=\s*(\d+)", block)
    type_m = re.search(r"\.type\s*=\s*TYPE_(\w+)", block)
    acc_m = re.search(r"\.accuracy\s*=\s*(\d+)", block)
    pp_m = re.search(r"\.pp\s*=\s*(\d+)", block)
    sec_m = re.search(r"\.secondaryEffectChance\s*=\s*(\d+)", block)
    pri_m = re.search(r"\.priority\s*=\s*(-?\d+)", block)
    target_m = re.search(r"\.target\s*=\s*(\w+)", block)
    
    # Convert MOVE_NAME to readable name
    readable = move_name.replace("_", " ").title()
    
    effect_name = effect_m.group(1) if effect_m else "EFFECT_HIT"
    effect_id = effect_by_name.get(effect_name, 0)
    
    move_type = type_m.group(1).title() if type_m else "Normal"
    
    moves[readable] = {
        "effect": effect_name,
        "effect_id": effect_id,
        "power": int(power_m.group(1)) if power_m else 0,
        "type": move_type,
        "accuracy": int(acc_m.group(1)) if acc_m else 0,
        "pp": int(pp_m.group(1)) if pp_m else 0,
        "secondary_chance": int(sec_m.group(1)) if sec_m else 0,
        "priority": int(pri_m.group(1)) if pri_m else 0,
    }

# 3. Build output
output = {
    "effects": effect_by_id,  # id -> name
    "effect_ids": {v: k for k, v in effect_by_id.items()},  # name -> id
    "moves": moves,
}

# Save
out_path = os.path.join(os.path.dirname(__file__), "data", "move_effects.json")
with open(out_path, "w") as f:
    json.dump(output, f, indent=2)

print(f"Extracted {len(effect_by_id)} effects, {len(moves)} moves")
print(f"Saved to {out_path}")

# Verify some key moves
for name in ["Thunderbolt", "Toxic", "Swords Dance", "Protect", "Rock Tomb", "Confuse Ray"]:
    if name in moves:
        m = moves[name]
        print(f"  {name}: effect={m['effect']}, power={m['power']}, type={m['type']}, acc={m['accuracy']}, sec={m['secondary_chance']}%")
    else:
        print(f"  {name}: NOT FOUND")
