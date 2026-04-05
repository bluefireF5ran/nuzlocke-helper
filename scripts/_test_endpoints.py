"""Quick smoke test: hit the running web server to verify E4 Gauntlet endpoints."""
import urllib.request, json

BASE = "http://localhost:5000"

# Test 1: /api/bosses includes E4 Gauntlet
print("=== /api/bosses ===")
r = urllib.request.urlopen(f"{BASE}/api/bosses")
bosses = json.loads(r.read())
gauntlet = [b for b in bosses if b.get("is_gauntlet")]
print(f"Total bosses: {len(bosses)}")
print(f"Gauntlet entries: {len(gauntlet)}")
for g in gauntlet:
    print(f"  {g['name']} (cap {g['level_cap']})")
assert len(gauntlet) == 1, "Expected exactly 1 gauntlet entry"
assert gauntlet[0]["name"] == "E4 Gauntlet"

# Test 2: /api/boss_analysis?boss=E4 Gauntlet
print("\n=== /api/boss_analysis?boss=E4 Gauntlet ===")
r = urllib.request.urlopen(f"{BASE}/api/boss_analysis?boss=E4%20Gauntlet")
data = json.loads(r.read())
print(f"boss_name: {data.get('boss_name')}")
print(f"is_gauntlet: {data.get('is_gauntlet')}")
print(f"e4_sequence: {data.get('e4_sequence')}")
tiers = data.get("pre_computed_tiers", {})
print(f"Tier entries: {len(tiers)}")
# Check first entry has per_boss
first_sp = next(iter(tiers))
first = tiers[first_sp]
print(f"First: {first_sp} -> tier={first['tier']}, coverage={first.get('coverage')}")
print(f"  per_boss keys: {list(first.get('per_boss', {}).keys())}")
assert data["is_gauntlet"] is True
assert len(tiers) > 0

# Test 3: /api/boss_tiers?boss=E4 Gauntlet
print("\n=== /api/boss_tiers?boss=E4 Gauntlet ===")
r = urllib.request.urlopen(f"{BASE}/api/boss_tiers?boss=E4%20Gauntlet")
data = json.loads(r.read())
print(f"boss_name: {data.get('boss_name')}")
print(f"is_gauntlet: {data.get('is_gauntlet')}")
print(f"species_count: {data.get('species_count')}")
print(f"rankings: {len(data.get('rankings', []))} entries")
assert data.get("is_gauntlet") is True

print("\n✓ All endpoint tests passed!")
