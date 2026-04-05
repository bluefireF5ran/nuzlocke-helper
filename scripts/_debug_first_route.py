import json

d = json.load(open('data/crystal/boss_matchup_cache.json'))

# Check Bugsy for headbutt species
headbutt_only = {'Exeggcute', 'Pineco', 'Aipom', 'Heracross'}
print("=== Bugsy ===")
for e in d['bosses']['Bugsy']['rankings']:
    marker = ' *** HEADBUTT' if e['species'] in headbutt_only else ''
    print(f"  {e['species']:15s} {e['tier']} {e.get('first_route','')}{marker}")

print("\n=== Silver - Azalea Town ===")
for e in d['bosses']['Silver - Azalea Town']['rankings']:
    marker = ' *** HEADBUTT' if e['species'] in headbutt_only else ''
    if marker or e['species'] in headbutt_only:
        print(f"  {e['species']:15s} {e['tier']} {e.get('first_route','')}{marker}")

# Check Whitney for Sudowoodo and TM-dependent mons
print("\n=== Whitney badge/TMs ===")
w = d['bosses']['Whitney']
print(f"  species_count: {w.get('species_count', len(w['rankings']))}")
for e in w['rankings']:
    if e['species'] in ('Sudowoodo',):
        print(f"  {e['species']:15s} {e['tier']} {e.get('first_route','')}")

