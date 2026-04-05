import json
cache = json.loads(open('data/frlg/boss_matchup_cache.json', 'r', encoding='utf-8').read())
bosses = cache['bosses']

# Check E4 Gauntlet exists and structure
gauntlet = bosses.get('E4 Gauntlet', {})
print(f"E4 Gauntlet: {gauntlet.get('species_count', 0)} species, "
      f"is_gauntlet={gauntlet.get('is_gauntlet')}, "
      f"e4_seq={gauntlet.get('e4_sequence')}")
print()

# Top 10 gauntlet rankings
for i, r in enumerate(gauntlet.get('rankings', [])[:10]):
    pb = r.get('per_boss', {})
    boss_tiers = ' '.join(f"{bn[:3]}:{info.get('tier','?')}" for bn, info in pb.items())
    print(f"  {i+1:2d}. {r['tier']} {r['evolved']:15s} "
          f"score={r['score']:7.1f} cov={r['coverage']} "
          f"moves={r['best_moveset']} "
          f"[{boss_tiers}]")

# Check individual boss entries still work
print()
checks = ['Grimer', 'Muk', 'Koffing', 'Weezing', 'Shellder', 'Cloyster', 'Bellossom']
for boss in ['Sabrina', 'Giovanni - Viridian Gym']:
    data = bosses[boss]
    names = {r['species'] for r in data['rankings']}
    results = ', '.join(f"{c}={'Y' if c in names else 'n'}" for c in checks)
    print(f"{boss}: {data['species_count']}sp [{results}]")
