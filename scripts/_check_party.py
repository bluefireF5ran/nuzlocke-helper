"""Check party data structure."""
import os, config
config.SAV_PATH = os.path.normpath(os.path.join(config.PROJECT_ROOT, '..', 'Emulator', 'ROMs', 'save_tests', 'fr', '04_fr_squirtle_post_brock_actual_save.sav'))
from web.helpers import load_state_full
state, *_ = load_state_full()
for m in state['party']:
    print(f"{m['species']} Lv{m.get('level','?')}")
    print(f"  types: {m.get('types','?')}")
    print(f"  moves: {m.get('moves','?')}")
    print(f"  stats keys: {list(m.get('stats',{}).keys()) if isinstance(m.get('stats'), dict) else m.get('stats','?')}")
    print(f"  all keys: {list(m.keys())}")
    print()
