"""Validate GameRegistry can load all new games."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.game_registry import GameRegistry

games = ["frlg", "rs", "emerald", "dp", "platinum", "hgss", "bw", "b2w2"]

for gid in games:
    reg = GameRegistry()
    try:
        reg.load(gid)
        b = reg.bosses()
        e = reg.encounters()
        s = reg.species()
        m = reg.moves()
        rp = reg.route_progression()
        rf = reg.rival_fights()
        sf = reg.starter_families()
        ls = reg.learnsets()
        ev = reg.evolutions()
        print(f"{gid:10s} OK  bosses={len(b):3d}  encounters={len(e):3d}  "
              f"species={len(s):3d}  moves={len(m):3d}  "
              f"progression={len(rp):2d}  rivals={len(rf):2d}  "
              f"starters={len(sf)}  learnsets={len(ls):3d}")
    except Exception as ex:
        print(f"{gid:10s} FAIL: {ex}")
