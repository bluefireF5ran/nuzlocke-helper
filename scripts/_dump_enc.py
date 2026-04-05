import json
d = json.load(open("data/frlg/encounters.json"))
for route, data in d.items():
    parts = []
    if "pokemon" in data:
        parts.append("shared=" + ",".join(data["pokemon"]))
    if "fr_only" in data:
        parts.append("FR=" + ",".join(data["fr_only"]))
    if "lg_only" in data:
        parts.append("LG=" + ",".join(data["lg_only"]))
    if "gift" in data:
        parts.append("gift")
    if "static" in data:
        parts.append("static=" + ",".join(data["static"]))
    if "method" in data:
        parts.append("method=" + data["method"])
    sep = " | "
    print(route + ": " + sep.join(parts))
