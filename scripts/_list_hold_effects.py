"""List all items in the decompile that have battle-relevant hold effects."""
import json, os

DECOMPILE = r"f:\Personal_Fran\Juegos\Videogames\Pokemon\repos\pret\pokefirered"

with open(os.path.join(DECOMPILE, "src", "data", "items.json")) as f:
    items = json.load(f)["items"]

for item in items:
    he = item.get("holdEffect", "HOLD_EFFECT_NONE")
    if he == "HOLD_EFFECT_NONE":
        continue
    raw_id = item.get("itemId", "")
    name = raw_id.replace("ITEM_", "")
    nice = " ".join(w.capitalize() for w in name.split("_"))
    param = item.get("holdEffectParam", 0)
    price = item.get("price", 0)
    print(f"{nice:25s} | {he:40s} | param={param:3d} | price={price}")
