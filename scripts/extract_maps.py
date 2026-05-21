"""Extract CS2 radar PNGs + overview calibration into frontend/public/maps/.

Wraps Source2Viewer-CLI (https://github.com/ValveResourceFormat/ValveResourceFormat).
Install that yourself and put it on PATH (or pass --s2v).

Usage:

    # Show every map this CS2 install ships an extractable radar for.
    python3 scripts/extract_maps.py --list

    # Extract specific maps (auto-detects CS2 install).
    python3 scripts/extract_maps.py ar_pool_day de_cache

    # Custom CS2 install / CLI location.
    python3 scripts/extract_maps.py \\
        --cs2 "/games/Counter-Strike Global Offensive" \\
        --s2v /opt/s2v/Source2Viewer-CLI \\
        ar_pool_day

Per map, the script:

  1. Locates `<map>_radar_psd.vtex_c` (older maps) or `<map>_radar_tga.vtex_c`
     (newer maps, e.g. ar_pool_day) inside either the main `csgo/pak01_dir.vpk`
     or the per-map `csgo/maps/<map>.vpk` (Operation-era maps).
  2. Locates `resource/overviews/<map>.txt` in the same two places.
  3. Decompiles the .vtex_c to a 1024x1024 PNG via Source2Viewer-CLI.
  4. Parses the overview .txt (Valve KV) for pos_x/pos_y/scale/rotate/zoom.
  5. Copies the PNG to frontend/public/maps/<map>.png.
  6. Atomically merges the calibration into frontend/public/maps/map-data.json.

Maps whose radar isn't shipped at all (some Operation maps generate the radar
at runtime from the .vmap_c and ship no PNG — e.g. de_poseidon, de_sanctum,
de_stronghold, de_warden, cs_alpine) cannot be extracted by this script. The
Map tab's auto-fit projection handles those without crashing — just no radar
background. Use --list to see what's actually available.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
MAPS_DIR = REPO_ROOT / "frontend" / "public" / "maps"
MAP_DATA_PATH = MAPS_DIR / "map-data.json"

# Standard Linux Steam install locations. The first existing one wins.
DEFAULT_CS2_CANDIDATES = [
    Path.home() / ".steam/steam/steamapps/common/Counter-Strike Global Offensive",
    Path.home() / ".local/share/Steam/steamapps/common/Counter-Strike Global Offensive",
    Path.home() / ".steam/debian-installation/steamapps/common/Counter-Strike Global Offensive",
]

# Paths inside a CS2 install.
MAIN_VPK_REL = Path("game/csgo/pak01_dir.vpk")
PER_MAP_VPK_DIR_REL = Path("game/csgo/maps")  # contains <map>.vpk per map

# Valve ships radars under two filename conventions; try both.
RADAR_VARIANTS = ("_radar_psd.vtex_c", "_radar_tga.vtex_c")
RADAR_DIR = "panorama/images/overheadmaps"
OVERVIEW_DIR = "resource/overviews"


# -- VDF (Valve KV) parsing ---------------------------------------------------

_KV_TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|(//[^\n]*)')


def _tokenize_kv(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _KV_TOKEN_RE.finditer(text):
        quoted, brace, comment = match.groups()
        if comment is not None:
            continue
        tokens.append(quoted if quoted is not None else brace)
    return tokens


def parse_kv(text: str) -> dict:
    """Parse Valve KV1 text into a nested dict. Returns the outermost block."""
    tokens = _tokenize_kv(text)
    pos = 0

    def parse_block() -> dict:
        nonlocal pos
        out: dict = {}
        while pos < len(tokens):
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                return out
            pos += 1
            if pos >= len(tokens):
                break
            nxt = tokens[pos]
            if nxt == "{":
                pos += 1
                out[tok] = parse_block()
            else:
                out[tok] = nxt
                pos += 1
        return out

    # File shape: `"<map_name>" { ... }`. Skip the wrapper and parse the inside.
    if len(tokens) < 2 or tokens[1] != "{":
        return {}
    pos = 2
    return parse_block()


# -- Source2Viewer-CLI shell helpers ------------------------------------------


def find_default_cs2() -> Path | None:
    for candidate in DEFAULT_CS2_CANDIDATES:
        if (candidate / MAIN_VPK_REL).exists():
            return candidate
    return None


def vpk_list_paths(s2v: str, vpk: Path) -> set[str]:
    """Return the set of file paths inside a VPK (one --vpk_list call)."""
    result = subprocess.run(
        [s2v, "-i", str(vpk), "--vpk_list"],
        check=True,
        capture_output=True,
        text=True,
    )
    paths: set[str] = set()
    for line in result.stdout.splitlines():
        # Lines look like: "<path> CRC:00xxxxxxxx size:NNNN"
        head = line.split(" CRC:", 1)[0].strip()
        if head:
            paths.add(head)
    return paths


def extract_file(s2v: str, vpk: Path, vpk_filepath: str, output_dir: Path, decompile: bool) -> None:
    """Extract one file out of a VPK to output_dir, optionally decompiling."""
    cmd = [s2v, "-i", str(vpk), "-o", str(output_dir), "-f", vpk_filepath]
    if decompile:
        cmd.append("--vpk_decompile")
    subprocess.run(cmd, check=True, capture_output=True, text=True)


# -- Per-map orchestration ----------------------------------------------------


def _to_int(value: object, default: int | None = None) -> int | None:
    if value is None:
        return default
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def _to_float(value: object, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return default


def kv_to_entry(parsed: dict) -> dict:
    """Map a parsed overview KV block to our map-data.json schema."""
    vertical = parsed.get("verticalsections")
    lower = vertical.get("lower") if isinstance(vertical, dict) else None
    alt_max_raw = lower.get("AltitudeMax") if isinstance(lower, dict) else None

    return {
        "pos_x": _to_int(parsed.get("pos_x"), default=0),
        "pos_y": _to_int(parsed.get("pos_y"), default=0),
        "scale": _to_float(parsed.get("scale"), default=1.0),
        # Existing awpy entries null out rotate/zoom when source omits OR has 0.
        "rotate": _to_int(parsed.get("rotate")) or None,
        "zoom": _to_float(parsed.get("zoom")) or None,
        "lower_level_max_units": _to_float(alt_max_raw, default=-1_000_000.0),
    }


class VpkIndex:
    """Caches --vpk_list results so we hit each VPK once per script run."""

    def __init__(self, s2v: str, cs2_root: Path) -> None:
        self._s2v = s2v
        self._cs2 = cs2_root
        self._cache: dict[Path, set[str]] = {}

    def main_vpk(self) -> Path:
        return self._cs2 / MAIN_VPK_REL

    def per_map_vpk(self, map_name: str) -> Path:
        return self._cs2 / PER_MAP_VPK_DIR_REL / f"{map_name}.vpk"

    def listing(self, vpk: Path) -> set[str]:
        if vpk not in self._cache:
            self._cache[vpk] = vpk_list_paths(self._s2v, vpk) if vpk.exists() else set()
        return self._cache[vpk]

    def find_radar(self, map_name: str) -> tuple[Path, str] | None:
        """Return (vpk_containing_radar, full_vpk_path_to_radar) or None."""
        for vpk in (self.main_vpk(), self.per_map_vpk(map_name)):
            listing = self.listing(vpk)
            for suffix in RADAR_VARIANTS:
                path = f"{RADAR_DIR}/{map_name}{suffix}"
                if path in listing:
                    return vpk, path
        return None

    def find_overview(self, map_name: str) -> tuple[Path, str] | None:
        """Return (vpk_containing_overview, full_vpk_path_to_txt) or None."""
        path = f"{OVERVIEW_DIR}/{map_name}.txt"
        for vpk in (self.main_vpk(), self.per_map_vpk(map_name)):
            if path in self.listing(vpk):
                return vpk, path
        return None

    def list_extractable_maps(self) -> dict[str, dict[str, str]]:
        """Scan the main pak + every per-map VPK; return {map_name: {radar:..., overview:...}}.

        Only includes maps that have BOTH a radar and an overview present.
        """
        main = self.listing(self.main_vpk())
        radar_re = re.compile(r"^panorama/images/overheadmaps/(.+?)(_radar_psd|_radar_tga)\.vtex_c$")
        overview_re = re.compile(r"^resource/overviews/(.+?)\.txt$")

        found: dict[str, dict[str, str]] = {}

        def harvest(listing: set[str]) -> None:
            for entry in listing:
                rm = radar_re.match(entry)
                if rm:
                    name = rm.group(1)
                    found.setdefault(name, {})["radar"] = entry
                om = overview_re.match(entry)
                if om:
                    name = om.group(1)
                    found.setdefault(name, {})["overview"] = entry

        harvest(main)

        per_map_dir = self._cs2 / PER_MAP_VPK_DIR_REL
        if per_map_dir.is_dir():
            for vpk in sorted(per_map_dir.glob("*.vpk")):
                # Skip non-dir VPKs (each map has <name>.vpk which IS the dir vpk)
                if vpk.name.endswith("_dir.vpk") or "_" in vpk.stem and vpk.stem.split("_")[-1].isdigit():
                    continue
                harvest(self.listing(vpk))

        return {k: v for k, v in found.items() if "radar" in v and "overview" in v}


def extract_one(
    s2v: str,
    index: VpkIndex,
    map_name: str,
    work_dir: Path,
) -> tuple[Path, dict] | str:
    """Extract radar PNG + overview KV for one map.

    Returns (png_path, kv_entry) on success, or an error string on failure.
    """
    radar = index.find_radar(map_name)
    if radar is None:
        return "no radar PNG shipped (likely a runtime-generated radar — use auto-fit fallback)"
    overview = index.find_overview(map_name)
    if overview is None:
        return "radar found but no overview .txt — cannot derive pos_x/pos_y/scale"

    radar_vpk, radar_path = radar
    overview_vpk, overview_path = overview

    try:
        extract_file(s2v, radar_vpk, radar_path, work_dir, decompile=True)
        extract_file(s2v, overview_vpk, overview_path, work_dir, decompile=False)
    except subprocess.CalledProcessError as exc:
        msg = f"Source2Viewer-CLI exit {exc.returncode}"
        if exc.stderr:
            msg += f" — {exc.stderr.splitlines()[0]}" if exc.stderr.strip() else ""
        return msg

    # Decompiled output filename mirrors the source: `<map>_radar_psd.png` or `_tga.png`.
    pngs = list(work_dir.rglob(f"{map_name}_radar_*.png"))
    txts = list(work_dir.rglob(f"{map_name}.txt"))
    if not pngs:
        return "extraction ran but no decompiled PNG produced (check --vpk_decompile flag)"
    if not txts:
        return "extraction ran but overview .txt was not written"

    parsed = parse_kv(txts[0].read_text(encoding="utf-8", errors="replace"))
    return pngs[0], kv_to_entry(parsed)


# -- map-data.json merge ------------------------------------------------------


def merge_map_data(updates: dict[str, dict]) -> None:
    existing = json.loads(MAP_DATA_PATH.read_text(encoding="utf-8"))
    existing.update(updates)
    tmp = MAP_DATA_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(existing, separators=(", ", ": ")), encoding="utf-8")
    os.replace(tmp, MAP_DATA_PATH)


# -- CLI ----------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract CS2 radar PNGs + overview calibration into frontend/public/maps/.",
    )
    parser.add_argument("maps", nargs="*", help="Map names, e.g. ar_pool_day de_cache")
    parser.add_argument(
        "--list",
        action="store_true",
        help="List every map this CS2 install can extract a radar + overview for, then exit.",
    )
    parser.add_argument(
        "--cs2",
        type=Path,
        help='Path to the CS2 install root (the "Counter-Strike Global Offensive" folder). '
        "Auto-detected from standard Steam paths if omitted.",
    )
    parser.add_argument(
        "--s2v",
        default="Source2Viewer-CLI",
        help="Source2Viewer-CLI executable (default: from PATH)",
    )
    args = parser.parse_args()

    if not args.list and not args.maps:
        parser.error("supply at least one map name, or use --list to see what's available")

    cs2_root = args.cs2 or find_default_cs2()
    if cs2_root is None:
        print("ERROR: CS2 install not found. Pass --cs2 explicitly.", file=sys.stderr)
        print("  Looked in:", file=sys.stderr)
        for candidate in DEFAULT_CS2_CANDIDATES:
            print(f"    {candidate}", file=sys.stderr)
        return 1
    main_vpk = cs2_root / MAIN_VPK_REL
    if not main_vpk.exists():
        print(f"ERROR: main VPK not found at {main_vpk}", file=sys.stderr)
        return 1

    s2v_resolved = shutil.which(args.s2v) or (args.s2v if Path(args.s2v).exists() else None)
    if s2v_resolved is None:
        print(f"ERROR: {args.s2v!r} not found. Install Source2Viewer-CLI or pass --s2v.", file=sys.stderr)
        return 1

    if not MAP_DATA_PATH.exists():
        print(f"ERROR: {MAP_DATA_PATH} not found.", file=sys.stderr)
        return 1

    index = VpkIndex(s2v_resolved, cs2_root)

    if args.list:
        print(f"CS2: {cs2_root}\n")
        print("Maps with extractable radar + overview in this install:")
        existing = json.loads(MAP_DATA_PATH.read_text(encoding="utf-8"))
        for name in sorted(index.list_extractable_maps()):
            mark = "  " if name in existing else "+ "
            print(f"  {mark}{name}")
        print("\n('+' = not yet in map-data.json)")
        return 0

    print(f"CS2:   {cs2_root}")
    print(f"S2V:   {s2v_resolved}")
    print(f"Out:   {MAPS_DIR}")
    print(f"Maps:  {' '.join(args.maps)}")
    print()

    updates: dict[str, dict] = {}
    failures: list[tuple[str, str]] = []
    for map_name in args.maps:
        with tempfile.TemporaryDirectory(prefix=f"clownify-maps-{map_name}-") as tmp:
            result = extract_one(s2v_resolved, index, map_name, Path(tmp))
            if isinstance(result, str):
                failures.append((map_name, result))
                print(f"  {map_name}: FAIL — {result}")
                continue
            png_src, entry = result
            png_dst = MAPS_DIR / f"{map_name}.png"
            shutil.copy(png_src, png_dst)
            updates[map_name] = entry
            print(
                f"  {map_name}: OK   png={png_dst.name} "
                f"pos=({entry['pos_x']}, {entry['pos_y']}) scale={entry['scale']}"
            )

    print()
    if updates:
        merge_map_data(updates)
        print(f"Merged {len(updates)} map(s) into {MAP_DATA_PATH}:")
        for m in updates:
            print(f"  + {m}")
    else:
        print("No maps extracted successfully.")

    if failures:
        print(f"\nFailed ({len(failures)}):")
        for name, msg in failures:
            print(f"  - {name}: {msg}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
