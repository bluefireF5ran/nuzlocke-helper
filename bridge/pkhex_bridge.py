"""PKHeX Bridge — calls PKHeX.Bridge to parse save files.

On Windows the published binary is PKHeX.Bridge.exe.
On Linux/macOS it is PKHeX.Bridge.dll (invoked via 'dotnet').
Falls back to 'dotnet run' if no published binary exists.

Output is standardized JSON matching the format expected by save_parser.py.
"""

import json
import subprocess
from pathlib import Path

import platform

# Path to the published PKHeX.Bridge executable
_BRIDGE_DIR = Path(__file__).resolve().parent.parent.parent / "repos" / "PKHeX-source" / "PKHeX.Bridge"
_BRIDGE_EXE = _BRIDGE_DIR / "bin" / "publish" / "PKHeX.Bridge.exe"
_BRIDGE_DLL = _BRIDGE_DIR / "bin" / "publish" / "PKHeX.Bridge.dll"
_BRIDGE_CSPROJ = _BRIDGE_DIR / "PKHeX.Bridge.csproj"


def _ensure_bridge():
    """Check that the bridge exe/dll exists; attempt dotnet run fallback.

    On Windows the published binary is PKHeX.Bridge.exe.
    On Linux/macOS it is PKHeX.Bridge.dll (invoked via 'dotnet PKHeX.Bridge.dll').
    """
    if _BRIDGE_EXE.exists():
        return [str(_BRIDGE_EXE)]
    if _BRIDGE_DLL.exists():
        return ["dotnet", str(_BRIDGE_DLL)]
    # Fall back to dotnet run (slower, requires SDK)
    if _BRIDGE_CSPROJ.exists():
        return ["dotnet", "run", "--project", str(_BRIDGE_CSPROJ), "--configuration", "Release", "--"]
    raise FileNotFoundError(
        f"PKHeX Bridge not found. Build it first:\n"
        f"  cd {_BRIDGE_DIR}\n"
        f"  dotnet publish -c Release --self-contained false -o bin/publish"
    )


def _run_bridge(args: list) -> str:
    """Run the bridge and return its decoded stdout.

    When its output is redirected on Windows, .NET encodes it with the console
    (OEM) code page rather than UTF-8, which garbles names like "Poké Ball".
    """
    result = subprocess.run(_ensure_bridge() + args, capture_output=True, timeout=30)
    if result.returncode != 0:
        err = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"PKHeX Bridge error: {err}")
    try:
        return result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        encoding = "oem" if platform.system() == "Windows" else "latin-1"
        return result.stdout.decode(encoding, errors="replace")


def read_save_pkhex(sav_path: str) -> dict:
    """Parse a save file via PKHeX.Bridge and return standardized game state.

    Returns dict with keys: trainer, gender, tid, player_otid, playtime,
    money, coins, badges, badge_list, bag, party, pc.
    """
    data = json.loads(_run_bridge([str(sav_path)]))

    # Convert bag from PKHeX format {PouchName: [{name, id, count}]}
    # to our format {pouchname: [(item_name, count), ...]}
    bag = {}
    for pouch_name, items in data.get("bag", {}).items():
        bag[pouch_name.lower()] = [(item["name"], item["count"]) for item in items]

    # Convert party/PC pokemon to our standard format
    party = [_convert_pokemon(p) for p in data.get("party", [])]
    pc = [_convert_pokemon(p) for p in data.get("pc", [])]

    return {
        "trainer": data.get("trainer", ""),
        "gender": data.get("gender", ""),
        "tid": data.get("tid", 0),
        "player_otid": data.get("player_otid", 0),
        "playtime": data.get("playtime", "0:00:00"),
        "money": data.get("money", 0),
        "coins": data.get("coins", 0),
        "badges": data.get("badges", 0),
        "badge_list": data.get("badge_list", []),
        "bag": bag,
        "party": party,
        "pc": pc,
    }


def get_met_locations(sav_path: str) -> dict:
    """Extract the Gen3 met location string table via PKHeX.

    Returns dict mapping location_id (str) -> location_name (str).
    """
    return json.loads(_run_bridge([str(sav_path), "--met-locations"]))


def _convert_pokemon(p: dict) -> dict:
    """Convert PKHeX Bridge pokemon dict to our standard format."""
    # Map PKHeX stat keys (lowercase) to our format (Showdown-style)
    ivs_raw = p.get("ivs", {})
    evs_raw = p.get("evs", {})
    ivs = {"HP": ivs_raw.get("hp", 0), "Atk": ivs_raw.get("atk", 0),
           "Def": ivs_raw.get("def", 0), "SpA": ivs_raw.get("spa", 0),
           "SpD": ivs_raw.get("spd", 0), "Spd": ivs_raw.get("spe", 0)}
    evs = {"HP": evs_raw.get("hp", 0), "Atk": evs_raw.get("atk", 0),
           "Def": evs_raw.get("def", 0), "SpA": evs_raw.get("spa", 0),
           "SpD": evs_raw.get("spd", 0), "Spd": evs_raw.get("spe", 0)}

    mon = {
        "species": p.get("species", ""),
        "species_id": p.get("species_id", 0),
        "nickname": p.get("nickname") or p.get("species", ""),
        "level": p.get("level", 0),
        "nature": p.get("nature", "Hardy"),
        "nature_mod": p.get("nature_mod", ""),
        "ability": p.get("ability", ""),
        "item": p.get("held_item") or "",
        "moves": p.get("moves", []),
        "ivs": ivs,
        "evs": evs,
        "exp": p.get("exp", 0),
        "met_location": p.get("met_location_id", 0),
        "met_location_name": p.get("met_location", ""),
        "met_level": p.get("met_level", 0),
        "pid": p.get("pid", 0),
        "ot": p.get("ot_name", ""),
        "otid": p.get("ot_id", 0),
    }
    if p.get("is_shiny"):
        mon["is_shiny"] = True
    if p.get("is_egg"):
        mon["is_egg"] = True
    if p.get("gender"):
        mon["gender"] = p["gender"]
    if p.get("from_pc"):
        mon["from_pc"] = True
        mon["box"] = p.get("box", 0)
    # Party stats
    if p.get("hp_current") is not None:
        mon["hp"] = p["hp_current"]
        mon["max_hp"] = p.get("hp_max", 0)
        mon["stats"] = {
            "HP": f'{p["hp_current"]}/{p.get("hp_max", 0)}',
            "Atk": p.get("stat_atk", 0),
            "Def": p.get("stat_def", 0),
            "SpA": p.get("stat_spa", 0),
            "SpD": p.get("stat_spd", 0),
            "Spd": p.get("stat_spe", 0),
        }
    return mon
