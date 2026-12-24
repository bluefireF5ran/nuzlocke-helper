"""Dashboard routes — page serving and main dashboard data."""

import os
from flask import Blueprint, jsonify, send_from_directory

from core.game_data import BOSSES
from core.game_registry import registry

import config
from analysis.death_recovery import living_state
from analysis.readiness import compute_readiness
from core.run_state import get_boss_notes, get_undo_count, get_team_history
from web.helpers import (
    _HERE, load_state_full, enrich_mon, species_to_sprite,
    filter_boss_team, sprite_dir, badge_dir, badge_list,
)

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    return send_from_directory(os.path.join(_HERE, "templates"), "index.html")


@bp.route("/sprites/<path:filename>")
def serve_sprites(filename):
    return send_from_directory(os.path.join(_HERE, "..", "sprites"), filename)


@bp.route("/api/dashboard")
def api_dashboard():
    """Main dashboard data: party, PC, badges, boss, run state overview."""
    state, run_state, max_level, boss_name, boss_data, starter = load_state_full()

    party = [enrich_mon(m) for m in state["party"] if not m.get("is_egg")]
    pc = [enrich_mon(m, is_pc=True) for m in state.get("pc", []) if not m.get("is_egg")]
    alive = living_state(state, run_state)
    alive_ids = {id(m) for m in alive["party"] + alive["pc"]}
    raw = [m for m in state["party"] + state.get("pc", []) if not m.get("is_egg")]
    for mon, shown in zip(raw, party + pc):
        shown["dead"] = id(mon) not in alive_ids

    graveyard = run_state.get("graveyard", [])
    for g in graveyard:
        g["sprite"] = species_to_sprite(g["species"]) + ".png"

    version = config.get_game_version()
    version_names = {"firered": "Pokemon Fire Red", "leafgreen": "Pokemon Leaf Green"}
    display_name = version_names.get(version, registry.game_name)
    _game_logos = {"frlg": "charizard", "emerald": "rayquaza", "crystal": "suicune"}
    logo_sprites = {"firered": "charizard", "leafgreen": "venusaur"}
    logo_sprite = logo_sprites.get(version, _game_logos.get(registry.game_id, "charizard"))

    # Readiness checklist for next boss
    readiness = []
    if boss_name and boss_data:
        boss_cache = None
        try:
            from core.game_logic import BOSS_MATCHUP_CACHE
            boss_cache = BOSS_MATCHUP_CACHE.get("bosses", {}).get(boss_name)
        except Exception:
            pass
        readiness = compute_readiness(
            state["party"], boss_name, boss_data, boss_cache=boss_cache,
        )

    # ── Hardcore rule indicators ────────────────────────────────────────────
    level_cap = boss_data["level_cap"] if boss_data else None
    over_cap = []
    if level_cap:
        for m in party:
            if m["level"] > level_cap:
                over_cap.append({"species": m["species"], "level": m["level"]})

    # Deaths this boss cycle (since last boss was defeated)
    boss_deaths = 0
    if run_state.get("graveyard"):
        last_boss_idx = 0
        for i, g in enumerate(graveyard):
            if g.get("cause", "").startswith("vs "):
                last_boss_idx = i + 1
        boss_deaths = len(graveyard) - last_boss_idx if last_boss_idx > 0 else len(graveyard)

    return jsonify({
        "game_id": registry.game_id,
        "game_name": display_name,
        "game_version": version,
        "logo_sprite": logo_sprite,
        "region": registry.region,
        "sprite_dir": sprite_dir(),
        "badge_dir": badge_dir(),
        "all_badges": badge_list(),
        "trainer": state.get("trainer", "?"),
        "gender": state.get("gender", ""),
        "playtime": state.get("playtime", "?"),
        "badges": state.get("badges", 0),
        "badge_list": state.get("badge_list", []),
        "money": state.get("money", 0),
        "party": party,
        "pc": pc,
        "boss_name": boss_name,
        "boss_level_cap": level_cap,
        "boss_team": filter_boss_team(boss_data.get("pokemon", []), starter) if boss_data else [],
        "game_complete": boss_name is None and max_level > 0,
        "graveyard": graveyard,
        "used_tms": run_state.get("used_tms", {}),
        "starter": starter,
        "max_level": max_level,
        "readiness": readiness,
        "boss_notes": get_boss_notes(run_state),
        "undo_count": get_undo_count(run_state),
        # Hardcore rule indicators (pChal Hardcore Nuzlocke)
        "hardcore": {
            "level_cap": level_cap,
            "max_level": max_level,
            "over_level_cap": over_cap,
            "death_count": len(graveyard),
            "boss_cycle_deaths": boss_deaths,
        },
    })


# Type color map for inline report CSS
_TYPE_COLORS = {
    "Normal": "#a8a878", "Fire": "#f08030", "Water": "#6890f0",
    "Electric": "#f8d030", "Grass": "#78c850", "Ice": "#98d8d8",
    "Fighting": "#c03028", "Poison": "#a040a0", "Ground": "#e0c068",
    "Flying": "#a890f0", "Psychic": "#f85888", "Bug": "#a8b820",
    "Rock": "#b8a038", "Ghost": "#705898", "Dragon": "#7038f8",
    "Dark": "#705848", "Steel": "#b8b8d0",
}


@bp.route("/api/export_report")
def api_export_report():
    """Generate a self-contained HTML run report for saving/sharing."""
    state, run_state, max_level, boss_name, boss_data, starter = load_state_full()
    party = [enrich_mon(m) for m in state["party"] if not m.get("is_egg")]
    pc = [enrich_mon(m, is_pc=True) for m in state.get("pc", []) if not m.get("is_egg")]
    graveyard = run_state.get("graveyard", [])
    claimed = run_state.get("claimed_encounters", {})
    used_tms = run_state.get("used_tms", {})
    collected = run_state.get("collected_items", [])
    boss_notes = get_boss_notes(run_state)

    version = config.get_game_version()
    version_names = {"firered": "Pokemon Fire Red", "leafgreen": "Pokemon Leaf Green"}
    display_name = version_names.get(version, registry.game_name)

    badges_count = state.get("badges", 0)
    badge_names = badge_list()
    earned_badges = state.get("badge_list", [])

    # Build HTML
    def _mon_row(mon, idx=""):
        types_html = " ".join(
            f'<span style="background:{_TYPE_COLORS.get(t,"#888")};color:#fff;font-size:10px;'
            f'padding:1px 6px;border-radius:3px;font-weight:700;text-transform:uppercase">{t}</span>'
            for t in mon.get("types", [])
        )
        moves_html = ", ".join(mon.get("moves", []))
        hp = mon.get("stats", {}).get("hp", "?")
        return (
            f'<tr>'
            f'<td style="text-align:center">{idx}</td>'
            f'<td><strong>{mon["species"]}</strong></td>'
            f'<td style="text-align:center">{mon.get("level", "?")}</td>'
            f'<td>{types_html}</td>'
            f'<td style="text-align:center">{hp}</td>'
            f'<td style="font-size:12px;color:#aaa">{mon.get("nature", "")}</td>'
            f'<td style="font-size:11px;color:#bbb">{mon.get("ability", "")}</td>'
            f'<td style="font-size:11px;color:#ccc">{moves_html}</td>'
            f'<td style="font-size:11px;color:#daa520">{mon.get("held_item", "")}</td>'
            f'</tr>'
        )

    # Party section
    party_rows = "".join(_mon_row(m, i + 1) for i, m in enumerate(party))
    pc_rows = "".join(_mon_row(m) for m in pc)

    # Graveyard
    grave_rows = ""
    for g in graveyard:
        lv = f'Lv.{g["level"]}' if g.get("level") else ""
        cause = g.get("cause", "")
        types = " ".join(
            f'<span style="background:{_TYPE_COLORS.get(t,"#888")};color:#fff;'
            f'font-size:9px;padding:1px 4px;border-radius:2px">{t}</span>'
            for t in g.get("types", [])
        )
        grave_rows += (
            f'<tr><td>💀 {g["species"]}</td><td>{lv}</td>'
            f'<td>{types}</td><td>{cause}</td></tr>'
        )

    # Badges
    badge_html = " ".join(
        f'<span style="display:inline-block;padding:4px 10px;margin:2px;border-radius:12px;'
        f'font-size:11px;font-weight:700;color:#fff;'
        f'background:{"#2a9d8f" if b in earned_badges else "#444"}">'
        f'{"✓ " if b in earned_badges else "✗ "}{b.title()}</span>'
        for b in badge_names
    )

    # Claimed encounters
    enc_rows = ""
    for route, species in sorted(claimed.items()):
        status = "✓ Caught" if species else "⊘ Skipped"
        color = "#2a9d8f" if species else "#666"
        enc_rows += (
            f'<tr><td>{route}</td>'
            f'<td style="color:{color};font-weight:600">{status}</td>'
            f'<td>{species or "—"}</td></tr>'
        )

    # Used TMs
    tm_rows = ""
    for tm_key, poke in sorted(used_tms.items()):
        tm_rows += f'<tr><td>{tm_key}</td><td>→ {poke}</td></tr>'

    # Boss notes
    notes_rows = ""
    for boss, note in sorted(boss_notes.items()):
        notes_rows += (
            f'<tr><td style="font-weight:700;color:#e63946">{boss}</td>'
            f'<td>{note}</td></tr>'
        )

    # Team history
    team_history = get_team_history(run_state)
    history_rows = ""
    for snap in team_history:
        ts = snap.get("timestamp", "")[:10]  # date only
        bdg = snap.get("badges", 0)
        party_str = ", ".join(
            f'{m["species"]} Lv{m["level"]}' for m in snap.get("party", [])
        )
        history_rows += (
            f'<tr><td style="white-space:nowrap">{ts}</td>'
            f'<td style="text-align:center">{bdg}</td>'
            f'<td>{party_str}</td></tr>'
        )

    # Collected items
    items_html = ", ".join(collected) if collected else '<span style="color:#666">None</span>'

    # Progress
    boss_progress = f'{badges_count}/8 badges'
    if boss_name:
        boss_progress += f' — Next boss: {boss_name}'

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Nuzlocke Run Report — {display_name}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #1a1a2e; color: #e8e8f0; margin: 0; padding: 20px; }}
  .container {{ max-width: 900px; margin: 0 auto; }}
  h1 {{ font-size: 24px; color: #e63946; border-bottom: 3px solid #e63946; padding-bottom: 8px; }}
  h2 {{ font-size: 16px; color: #f4a261; text-transform: uppercase; letter-spacing: 1px; margin-top: 30px; }}
  .meta {{ display: flex; gap: 20px; flex-wrap: wrap; margin: 12px 0; font-size: 14px; color: #9999b3; }}
  .meta strong {{ color: #e8e8f0; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 20px; font-size: 13px; }}
  th {{ text-align: left; padding: 8px 10px; background: #22223a; color: #f4a261; font-size: 11px;
       text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #3a3a5c; }}
  td {{ padding: 6px 10px; border-bottom: 1px solid #2a2a48; }}
  tr:hover td {{ background: rgba(255,255,255,0.02); }}
  .badges {{ margin: 10px 0; }}
  .footer {{ margin-top: 40px; padding-top: 12px; border-top: 1px solid #3a3a5c; font-size: 11px; color: #666; }}
</style>
</head>
<body>
<div class="container">
  <h1>🎮 Nuzlocke Run Report</h1>
  <div class="meta">
    <span>Game: <strong>{display_name}</strong></span>
    <span>Trainer: <strong>{state.get("trainer", "?")}</strong></span>
    <span>Playtime: <strong>{state.get("playtime", "?")}</strong></span>
    <span>Progress: <strong>{boss_progress}</strong></span>
  </div>

  <h2>Badges</h2>
  <div class="badges">{badge_html}</div>

  <h2>Current Party ({len(party)} Pokémon)</h2>
  <table>
    <tr><th>#</th><th>Species</th><th>Level</th><th>Types</th><th>HP</th>
        <th>Nature</th><th>Ability</th><th>Moves</th><th>Item</th></tr>
    {party_rows}
  </table>

  {"<h2>PC Box</h2><table>" +
   '<tr><th></th><th>Species</th><th>Level</th><th>Types</th><th>HP</th>'
   '<th>Nature</th><th>Ability</th><th>Moves</th><th>Item</th></tr>'
   + pc_rows + '</table>' if pc_rows else ''}

  <h2>Graveyard ({len(graveyard)} deaths)</h2>
  {"<table><tr><th>Pokémon</th><th>Level</th><th>Types</th><th>Cause of Death</th></tr>"
   + grave_rows + "</table>" if grave_rows
   else '<p style="color:#2a9d8f;font-style:italic">No deaths yet! 🎉</p>'}

  <h2>Route Encounters ({len(claimed)} routes)</h2>
  {"<table><tr><th>Route</th><th>Status</th><th>Species</th></tr>"
   + enc_rows + "</table>" if enc_rows
   else '<p style="color:#666;font-style:italic">No encounters claimed yet.</p>'}

  <h2>Used TMs ({len(used_tms)})</h2>
  {"<table><tr><th>TM</th><th>Used On</th></tr>" + tm_rows + "</table>" if tm_rows
   else '<p style="color:#666;font-style:italic">No TMs used yet.</p>'}

  {"<h2>Boss Notes</h2><table><tr><th>Boss</th><th>Notes</th></tr>"
   + notes_rows + "</table>" if notes_rows else ""}

  {"<h2>Team History ({len(team_history)} snapshots)</h2>"
   "<table><tr><th>Date</th><th>Badges</th><th>Team</th></tr>"
   + history_rows + "</table>" if history_rows else ""}

  <h2>Collected Items ({len(collected)})</h2>
  <p>{items_html}</p>

  <div class="footer">
    Generated by Nuzlocke Helper — {display_name} ({badges_count} badges)
  </div>
</div>
</body>
</html>"""

    from flask import Response
    return Response(html, mimetype="text/html",
                    headers={"Content-Disposition": f"inline; filename=nuzlocke_report.html"})
