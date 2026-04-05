import json

d = json.load(open("data/frlg/bosses.json"))
for k in ["Brock", "Lance", "Champion"]:
    print(f"{k}: ai_flags={d[k]['ai_flags']}, items={d[k]['trainer_items']}, doubles={d[k]['doubles']}")

print()
d = json.load(open("data/emerald/bosses.json"))
for k in ["Winona", "Sidney", "Tate & Liza", "Maxie & Tabitha", "Steven"]:
    ai = d[k].get("ai_flags")
    items = d[k].get("trainer_items")
    dbl = d[k].get("doubles")
    extra = ""
    if "partner_ai_flags" in d[k]:
        extra = f", partner_ai_flags={d[k]['partner_ai_flags']}"
    print(f"{k}: ai_flags={ai}, items={items}, doubles={dbl}{extra}")
