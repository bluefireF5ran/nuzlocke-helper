"""Quick smoke test for TM compatibility fix."""
from core.save_parser import read_save
from analysis.recommender import recommend_tms_for_boss
from core.pokemon_data import SPECIES_DATA
import os

_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SAVE = os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav')
if not os.path.exists(SAVE):
    import pytest
    pytest.skip(
        "needs a local game save, which is not distributable",
        allow_module_level=True,
    )
state = read_save(SAVE)

party = []
for m in state["party"]:
    sp = SPECIES_DATA.get(m["species"])
    if sp:
        party.append({"species": m["species"], "types": list(sp[0]), "level": m["level"]})

# Fake a Dragon boss to test ice-move recommendations
boss_team = [{"species": "Dragonite", "types": ["Dragon", "Flying"], "level": 55}]
matchups = {}
for p in party:
    matchups[p["species"]] = {
        "Dragonite_Lv55": {"can_solo_safely": False, "can_solo_risky": True}
    }

recs = recommend_tms_for_boss(party, boss_team, matchups, state.get("badges", 0))
print(f"Badges: {state.get('badges', 0)}")
print(f"Party: {[m['species'] for m in state['party']]}")
print(f"Recommendations ({len(recs)}):")
for r in recs:
    print(f"  {r['mon']:12} -> {r['move']:15} ({r['source']}) - {r['reason']}")

# Verify no illegal TM suggestions
from core.game_logic import TM_COMPAT
violations = []
for r in recs:
    compat = TM_COMPAT.get(r["mon"], set())
    if r["move"] not in compat:
        violations.append(f"  ILLEGAL: {r['mon']} cannot learn {r['move']}")
if violations:
    print("\nVIOLATIONS FOUND:")
    for v in violations:
        print(v)
else:
    print("\nAll recommendations are valid - no illegal TM suggestions!")
