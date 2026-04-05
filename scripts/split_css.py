#!/usr/bin/env python3
"""Split monolithic style.css into 8 modular CSS files.

Usage: python3 scripts/split_css.py
"""
import os, re, shutil

CSS_DIR = os.path.join(os.path.dirname(__file__), '..', 'web', 'static', 'css')
CSS_DIR = os.path.abspath(CSS_DIR)
CSS_PATH = os.path.join(CSS_DIR, 'style.css')
HTML_PATH = os.path.join(os.path.dirname(__file__), '..', 'web', 'templates', 'index.html')
HTML_PATH = os.path.abspath(HTML_PATH)

with open(CSS_PATH, 'r') as f:
    lines = f.readlines()

total = len(lines)
print(f"Read {total} lines from style.css")

# ── Line ranges (1-based, inclusive) for each output file ──────────────
# Every line from 1..total must be covered exactly once (gaps are blank lines)
file_sections = {
    'base.css': [
        (1, 93),       # :root variables, light theme, theme toggle, reset, body
    ],
    'layout.css': [
        (95, 286),     # Top bar, buttons, tabs, cards, badges, pokemon grid, type badges
    ],
    'boss.css': [
        (288, 535),    # Boss preview, readiness, verdict, speed tiers, heatmap, battle plans, roster
        (1123, 1196),  # TM recs, resource tradeoffs
        (2268, 2395),  # Mini coverage summary, boss history, plan export, AI move prediction
        (2547, 2581),  # Expandable damage calcs
        (2609, 2656),  # Boss difficulty comparison
        (3186, 3602),  # Boss analysis enhancements batch 1-3 (key factors → synergy)
        (3638, 3678),  # MC gauge animation, plan step transitions, heatmap continuous color
    ],
    'tracker.css': [
        (537, 967),    # Route tracker, suggestions, deep encounters, pick cards, move pills
        (1839, 1868),  # Progression chain, shop inventories, trainer count
        (2397, 2443),  # Tracker filter bar
    ],
    'coverage.css': [
        (1197, 1315),  # Coverage warnings, scrollbar, sub-toggle, coverage tab, EXP advisor, future value
        (2708, 2779),  # Evolution coverage preview, grinding route recommendations
    ],
    'battle.css': [
        (1513, 1838),  # Monte Carlo simulation, E4 prep, tier badges, checklist
        (2994, 3184),  # Team builder, battle replay
    ],
    'components.css': [
        (969, 1122),   # Items, graveyard, tooltip, loading, misc, mon detail panel
        (1317, 1511),  # Catch calculator, gauntlet, mon card enhancements, run state, death modal
        (2093, 2266),  # Toast, level cap bar, shortcuts modal, empty states, tab animation
        (2445, 2538),  # Items progress bar, shopping list, collapsible section memory
        (2583, 2607),  # Run summary card
        (2658, 2699),  # Death statistics
        (2787, 2834),  # Loading skeletons, enhanced tab transitions
        (2862, 2992),  # Save watch indicator, run history/timeline
        (3604, 3636),  # Collapsible sections (boss analysis)
        (3846, 3951),  # UI refactoring: slide panels, advanced toggle, collapsible cards
    ],
    'themes.css': [
        (1870, 2091),  # Responsive tablet (≤768px) + phone (≤480px) breakpoints
        (2540, 2545),  # Responsive Phase 4 (tracker filter mobile)
        (2701, 2706),  # Responsive Phase 5 (run summary, death stats mobile)
        (2781, 2785),  # Responsive Phase 6 (grinding mobile)
        (2836, 2860),  # Game theme color variants (data-game attributes)
        (3680, 3695),  # Per-game theme accents (body.game-*)
        (3697, 3844),  # Mobile-first redesign (bottom tab bar, touch-friendly)
    ],
}

# ── Verify coverage ────────────────────────────────────────────────────
all_covered = set()
for sections in file_sections.values():
    for start, end in sections:
        for i in range(start, end + 1):
            assert i not in all_covered, f"Line {i} covered twice!"
            all_covered.add(i)

all_lines = set(range(1, total + 1))
uncovered = all_lines - all_covered
if uncovered:
    uncovered_sorted = sorted(uncovered)
    print(f"WARNING: {len(uncovered)} uncovered lines (blank lines between sections):")
    # Group consecutive lines
    groups = []
    for n in uncovered_sorted:
        if not groups or n != groups[-1][-1] + 1:
            groups.append([n])
        else:
            groups[-1].append(n)
    for g in groups:
        if len(g) == 1:
            print(f"  Line {g[0]}: {lines[g[0]-1].rstrip()!r}")
        else:
            print(f"  Lines {g[0]}-{g[-1]}: {len(g)} blank lines")
else:
    print("✓ All lines covered")

# ── Backup original ────────────────────────────────────────────────────
backup_path = CSS_PATH + '.bak'
if not os.path.exists(backup_path):
    shutil.copy2(CSS_PATH, backup_path)
    print(f"Backed up to {backup_path}")
else:
    print(f"Backup already exists at {backup_path}")

# ── Generate each file ─────────────────────────────────────────────────
LOAD_ORDER = ['base.css', 'layout.css', 'components.css', 'boss.css',
              'tracker.css', 'coverage.css', 'battle.css', 'themes.css']

for filename in LOAD_ORDER:
    sections = file_sections[filename]
    out_path = os.path.join(CSS_DIR, filename)
    content_parts = []
    for start, end in sections:
        section_lines = lines[start - 1:end]  # 1-based → 0-based
        content_parts.append(''.join(section_lines))
    content = '\n'.join(content_parts)
    with open(out_path, 'w') as f:
        f.write(content)
    line_count = len(content.splitlines())
    print(f"  {filename}: {line_count:>4} lines  ({len(sections)} section{'s' if len(sections) > 1 else ''})")

# ── Replace style.css with @import entry point ─────────────────────────
import_content = """/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — CSS Entry Point
   All styles are split into modular files loaded in dependency order.
   DO NOT add styles here — add them to the appropriate module file.
   ═══════════════════════════════════════════════════════════════════ */

/* 1. Variables, reset, light theme */
@import url('base.css');

/* 2. Layout: top bar, tabs, cards, grid */
@import url('layout.css');

/* 3. Reusable components: buttons, modals, toasts, tooltips */
@import url('components.css');

/* 4. Boss analysis features */
@import url('boss.css');

/* 5. Route tracker, filters, deep encounters */
@import url('tracker.css');

/* 6. Coverage, EXP, value, grinding */
@import url('coverage.css');

/* 7. Battle: MC simulation, E4 prep, replay, team builder */
@import url('battle.css');

/* 8. Themes, responsive breakpoints, mobile */
@import url('themes.css');
"""
with open(CSS_PATH, 'w') as f:
    f.write(import_content)
print(f"  style.css:   {len(import_content.splitlines()):>4} lines  (entry point with @imports)")

# ── Update index.html: replace single <link> with multiple <link> tags ─
with open(HTML_PATH, 'r') as f:
    html = f.read()

old_link_pattern = r'<link[^>]*href=["\'][^"\']*style\.css["\'][^>]*/?\s*>'
new_links = '\n'.join(
    f'  <link rel="stylesheet" href="/static/css/{f}">'
    for f in LOAD_ORDER
)

match = re.search(old_link_pattern, html)
if match:
    html = re.sub(old_link_pattern, new_links, html, count=1)
    with open(HTML_PATH, 'w') as f:
        f.write(html)
    print(f"\n✓ Updated index.html: 1 <link> → {len(LOAD_ORDER)} <link> tags")
else:
    print("\nWARNING: Could not find style.css <link> tag in index.html")
    # Debug: show head section
    head_match = re.search(r'<head>.*?</head>', html, re.DOTALL)
    if head_match:
        print("Head section:")
        for line in head_match.group().splitlines()[:20]:
            print(f"  {line}")

print("\n✅ CSS split complete!")
print(f"   Original: {total} lines → 8 modular files + entry point")
print(f"   Backup: {backup_path}")
