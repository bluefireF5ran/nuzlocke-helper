"""Quick test to verify met_location extraction from save."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.save_parser import read_save

import os
_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
if not os.path.exists(os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav')):
    import pytest
    pytest.skip(
        "needs a local game save, which is not distributable",
        allow_module_level=True,
    )
state = read_save(os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav'))
print(f"Trainer: {state['trainer']} TID: {state['tid']} OTID: {state['player_otid']}")
print()

print("=== PARTY ===")
for m in state['party']:
    loc = m.get('met_location', -1)
    mlv = m.get('met_level', -1)
    ot = m.get('ot', '?')
    otid = m.get('otid', 0)
    is_trade = otid != state['player_otid']
    trade_tag = ' [TRADE]' if is_trade else ''
    print(f"  {m['species']:12s} Lv{m['level']:2d} | met_loc={loc:3d} met_lv={mlv:2d} OT={ot}{trade_tag}")

print()
print("=== PC ===")
for m in state.get('pc', []):
    loc = m.get('met_location', -1)
    mlv = m.get('met_level', -1)
    ot = m.get('ot', '?')
    otid = m.get('otid', 0)
    is_trade = otid != state['player_otid']
    trade_tag = ' [TRADE]' if is_trade else ''
    lv = m.get('level', '?')
    print(f"  {m['species']:12s} Lv{lv:>2} | met_loc={loc:3d} met_lv={mlv:2d} OT={ot}{trade_tag}")
