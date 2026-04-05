"""Check which species hold items in wild encounters (from decompiled data)."""
import re

species_info_path = "f:/Personal_Fran/Juegos/Videogames/Pokemon/repos/pret/pokefirered/src/data/pokemon/species_info.h"

with open(species_info_path, "r") as f:
    content = f.read()

current_species = None
results = []

for line in content.split("\n"):
    sp_match = re.match(r"\s+\[SPECIES_(\w+)\]", line)
    if sp_match:
        current_species = sp_match.group(1)
    
    item_match = re.match(r"\s+\.item(Common|Rare)\s*=\s*(ITEM_\w+)", line)
    if item_match and current_species:
        rarity = item_match.group(1)  # Common or Rare
        item = item_match.group(2)
        if item != "ITEM_NONE":
            # Format species name
            sp_name = current_species.replace("_", " ").title()
            specials = {"Nidoran M": "Nidoran M", "Nidoran F": "Nidoran F",
                       "Mr Mime": "Mr. Mime", "Farfetchd": "Farfetch'd",
                       "Ho Oh": "Ho-Oh"}
            for k, v in specials.items():
                sp_name = sp_name.replace(k, v)
            
            item_name = item.replace("ITEM_", "").replace("_", " ").title()
            pct = "50%" if rarity == "Common" else "5%"
            results.append((sp_name, item_name, pct, rarity.lower()))

# Sort and print
for sp, item, pct, rarity in sorted(results, key=lambda x: x[1]):
    print(f"{sp} holds {item} ({pct} chance, {rarity})")
