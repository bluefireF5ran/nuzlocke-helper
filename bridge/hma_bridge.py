"""HexManiac Advance Bridge — calls HexManiac.Bridge to scrape ROM data.

Provides a Python interface to the C# HexManiac.Bridge tool, which extracts
pokemon data directly from GBA ROM files via HexManiac.Core.

Usage:
    from bridge.hma_bridge import scrape_rom, scrape_rom_to_files

    # Extract everything to a dict
    data = scrape_rom("path/to/pokemon_firered.gba")

    # Extract specific categories to individual files
    scrape_rom_to_files("path/to/pokemon_firered.gba", "data/fr_scraped/",
                        categories=["species", "moves", "encounters"])
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

# Path to the HexManiac.Bridge project
_BRIDGE_DIR = Path(__file__).resolve().parent.parent.parent / "repos" / "HexManiac.Bridge"
_BRIDGE_EXE = _BRIDGE_DIR / "bin" / "publish" / "HexManiac.Bridge.exe"
_BRIDGE_DLL = _BRIDGE_DIR / "bin" / "publish" / "HexManiac.Bridge.dll"
_BRIDGE_CSPROJ = _BRIDGE_DIR / "HexManiac.Bridge.csproj"

# All valid extraction categories
ALL_CATEGORIES = [
    "species",
    "moves",
    "learnsets",
    "evolutions",
    "encounters",
    "trainers",
    "items",
    "tms",
    "tm-compat",
    "gifts",
    "catch-rates",
    "growth-rates",
    "map-items",
    "map-trainers",
    "shops",
    "map-all",
]


def _ensure_bridge() -> list[str]:
    """Check that the bridge exe/dll exists; attempt dotnet run fallback.

    On Windows the published binary is HexManiac.Bridge.exe.
    On Linux/macOS it is HexManiac.Bridge.dll (invoked via 'dotnet HexManiac.Bridge.dll').

    Returns the command prefix (executable or dotnet run) to invoke the bridge.
    """
    if _BRIDGE_EXE.exists():
        return [str(_BRIDGE_EXE)]
    if _BRIDGE_DLL.exists():
        return ["dotnet", str(_BRIDGE_DLL)]
    # Fall back to dotnet run (slower, requires SDK)
    if _BRIDGE_CSPROJ.exists():
        return ["dotnet", "run", "--project", str(_BRIDGE_CSPROJ),
                "--configuration", "Release", "--"]
    raise FileNotFoundError(
        f"HexManiac.Bridge not found. Build it first:\n"
        f"  cd {_BRIDGE_DIR}\n"
        f"  dotnet publish -c Release --self-contained false -o bin/publish\n"
        f"On Linux/macOS: install the .NET SDK ('sudo apt install dotnet-sdk-8.0' or equivalent).\n"
        f"On Windows: install the .NET SDK from https://dotnet.microsoft.com/download"
    )


def scrape_rom(rom_path: str, categories: Optional[list[str]] = None,
               timeout: int = 120) -> dict:
    """Scrape ROM data via HexManiac.Bridge and return parsed JSON.

    Args:
        rom_path: Path to the GBA ROM file.
        categories: List of categories to extract (e.g. ["species", "moves"]).
                    If None, extracts everything (--all).
        timeout: Subprocess timeout in seconds (default 120, ROM loading is slow).

    Returns:
        Dict with category names as keys and their extracted data as values.
        Common keys: species, moves, learnsets, evolutions, pret_encounters,
        pret_water_encounters, pret_trainers, pret_items, pret_tms, tm_compat,
        pret_gifts, catch_rates, growth_rates, hma_map_items, hma_map_trainers,
        hma_shops.

    Raises:
        FileNotFoundError: If ROM file or bridge executable not found.
        RuntimeError: If bridge returns non-zero exit code.
        json.JSONDecodeError: If bridge output is not valid JSON.
        subprocess.TimeoutExpired: If bridge exceeds timeout.
    """
    rom = Path(rom_path)
    if not rom.exists():
        raise FileNotFoundError(f"ROM file not found: {rom_path}")

    cmd = _ensure_bridge()
    cmd.append(str(rom.resolve()))

    if categories:
        for cat in categories:
            flag = f"--{cat}" if not cat.startswith("--") else cat
            if flag.lstrip("--") not in [c.lstrip("--") for c in ALL_CATEGORIES]:
                print(f"Warning: unknown category '{cat}'", file=sys.stderr)
            cmd.append(flag)
    else:
        cmd.append("--all")

    print(f"Running HexManiac.Bridge: {Path(cmd[0]).name} {rom.name}", file=sys.stderr)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"HexManiac.Bridge error (exit {result.returncode}):\n"
            f"{result.stderr.strip()}"
        )

    # Progress info is on stderr; stdout has the JSON
    if result.stderr:
        # Log progress lines
        for line in result.stderr.strip().splitlines():
            if line.startswith("  "):
                print(f"  HMA: {line.strip()}", file=sys.stderr)

    return json.loads(result.stdout)


def scrape_rom_to_files(rom_path: str, output_dir: str,
                        categories: Optional[list[str]] = None,
                        timeout: int = 120) -> list[str]:
    """Scrape ROM data and write individual JSON files to a directory.

    Uses the bridge's native --output-dir flag for efficient file writing.

    Args:
        rom_path: Path to the GBA ROM file.
        output_dir: Directory to write JSON files to (created if missing).
        categories: List of categories to extract. If None, extracts everything.
        timeout: Subprocess timeout in seconds.

    Returns:
        List of filenames written (e.g. ["species.json", "moves.json", ...]).

    Raises:
        Same exceptions as scrape_rom().
    """
    rom = Path(rom_path)
    if not rom.exists():
        raise FileNotFoundError(f"ROM file not found: {rom_path}")

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    cmd = _ensure_bridge()
    cmd.append(str(rom.resolve()))
    cmd.extend(["--output-dir", str(out.resolve())])

    if categories:
        for cat in categories:
            flag = f"--{cat}" if not cat.startswith("--") else cat
            cmd.append(flag)
    else:
        cmd.append("--all")

    print(f"Running HexManiac.Bridge: {Path(cmd[0]).name} {rom.name} → {out}",
          file=sys.stderr)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"HexManiac.Bridge error (exit {result.returncode}):\n"
            f"{result.stderr.strip()}"
        )

    # Log output
    if result.stderr:
        for line in result.stderr.strip().splitlines():
            if "Wrote" in line or "Done" in line:
                print(f"  HMA: {line.strip()}", file=sys.stderr)

    # Collect written files
    written = [f.name for f in out.glob("*.json")]
    print(f"  HMA: {len(written)} files written to {out}", file=sys.stderr)
    return written


def detect_game_code(rom_path: str) -> str:
    """Read the 4-character game code from a GBA ROM header.

    Returns codes like 'BPRE' (FireRed), 'BPGE' (LeafGreen),
    'BPEE' (Emerald), 'AXVE' (Ruby), 'AXPE' (Sapphire).
    """
    rom = Path(rom_path)
    if not rom.exists():
        raise FileNotFoundError(f"ROM file not found: {rom_path}")

    with open(rom, "rb") as f:
        f.seek(0xAC)
        code = f.read(4).decode("ascii", errors="replace")

    return code


# Game code to game_id mapping for known Gen 3 titles
GAME_CODE_MAP = {
    "BPRE": "frlg",  # FireRed
    "BPRF": "frlg",  # FireRed (v1.1)
    "BPGE": "frlg",  # LeafGreen
    "BPGF": "frlg",  # LeafGreen (v1.1)
    "BPEE": "emerald",
    "AXVE": "rs",     # Ruby
    "AXPE": "rs",     # Sapphire
}


def game_id_from_rom(rom_path: str) -> str:
    """Detect the Nuzlocke Helper game_id from a ROM file's header code."""
    code = detect_game_code(rom_path)
    game_id = GAME_CODE_MAP.get(code)
    if not game_id:
        raise ValueError(
            f"Unknown game code '{code}'. "
            f"Known codes: {', '.join(GAME_CODE_MAP.keys())}"
        )
    return game_id


if __name__ == "__main__":
    # Quick CLI test: python -m bridge.hma_bridge <rom_path> [output_dir]
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m bridge.hma_bridge <rom_path> [output_dir]")
        print(f"Bridge exe: {_BRIDGE_EXE} ({'exists' if _BRIDGE_EXE.exists() else 'NOT BUILT'})")
        sys.exit(1)

    rom = sys.argv[1]
    print(f"Game code: {detect_game_code(rom)} → {game_id_from_rom(rom)}")

    if len(sys.argv) >= 3:
        files = scrape_rom_to_files(rom, sys.argv[2])
        print(f"Written: {files}")
    else:
        data = scrape_rom(rom)
        for key, val in data.items():
            if isinstance(val, dict):
                print(f"  {key}: {len(val)} entries")
            elif isinstance(val, list):
                print(f"  {key}: {len(val)} entries")
            else:
                print(f"  {key}: {type(val).__name__}")