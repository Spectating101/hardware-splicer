"""PrusaSlicer CLI integration: slice a printed part in each direction it could stand and measure what each costs.

HS never links PrusaSlicer (AGPL-3.0); it runs ``prusa-slicer`` as a separate program, resolved from
``HARDWARE_SPLICER_PRUSASLICER_CLI``. The printer, print and filament settings come from Prusa's own vendor bundle
(``PrusaResearch.ini``, shipped with the slicer), resolved here through their ``inherits`` chains into one config:
the slicer's ``--printer-profile`` flags drop the printer and filament presets when run headless (2.9.2), so a run
that trusted them would slice for a 200 mm default bed at 200 C.

What a slice measures: the G-code's own extrusion per feature type (``;TYPE:`` comments), so the support share is
filament actually laid as support, not a guess from overhang angles; the slicer's time and mass estimates; the first
layer's contact with the bed; and the height. What it does not: whether supports come off cleanly, warping, or how
the part prints on a machine other than the one profiled.
"""
from __future__ import annotations

import math
import os
import re
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

DEFAULT_PRINTER = "Original Prusa MK4S 0.4 nozzle"
DEFAULT_PRINT = "0.20mm STRUCTURAL @MK4S 0.4"
DEFAULT_FILAMENT = "Prusament PLA @MK4S"
# The strength figures HS uses (Prusament PLA TDS) come from fully filled specimens, so parts whose strength was
# checked are sliced fully filled too; a lighter fill would print a part weaker than the one that was checked.
DEFAULT_FILL = "100%"
DIRECTIONS = ("+x", "-x", "+y", "-y", "+z", "-z")
SUPPORT_TYPES = ("Support material", "Support material interface")
NOT_PART_TYPES = SUPPORT_TYPES + ("Skirt/Brim", "Wipe tower", "Custom")
# (x, y, z) -> coordinates after a 90/180 degree rotation that brings the named direction to +z (each a proper
# rotation, so triangle winding and outward normals survive).
_TURN = {
    "+z": lambda x, y, z: (x, y, z),
    "-z": lambda x, y, z: (x, -y, -z),
    "+y": lambda x, y, z: (x, -z, y),
    "-y": lambda x, y, z: (x, z, -y),
    "+x": lambda x, y, z: (-z, y, x),
    "-x": lambda x, y, z: (z, y, -x),
}


class PrusaSlicerMissing(RuntimeError):
    """Raised when the prusa-slicer CLI is not installed or configured."""


def prusaslicer_cli() -> Path | None:
    """The slicer from HARDWARE_SPLICER_PRUSASLICER_CLI, or the tools folder's wrapper."""
    env = os.environ.get("HARDWARE_SPLICER_PRUSASLICER_CLI")
    if env is not None:
        if not env.strip():
            return None
        path = Path(env).expanduser()
        return path if path.is_file() else None
    default = Path.home() / ".local" / "share" / "hardware-splicer" / "tools" / "prusaslicer" / "prusa-slicer-cli"
    return default if default.is_file() else None


def vendor_bundle(cli: Path | None = None) -> Path | None:
    """PrusaResearch.ini from HARDWARE_SPLICER_PRUSASLICER_PROFILES, else next to the unpacked slicer."""
    env = os.environ.get("HARDWARE_SPLICER_PRUSASLICER_PROFILES")
    if env:
        path = Path(env).expanduser()
        return path if path.is_file() else None
    cli = cli or prusaslicer_cli()
    if cli is None:
        return None
    path = cli.resolve().parent / "root" / "usr" / "share" / "PrusaSlicer" / "profiles" / "PrusaResearch.ini"
    return path if path.is_file() else None


def read_bundle(text: str) -> dict[tuple[str, str], dict[str, str]]:
    sections: dict[tuple[str, str], dict[str, str]] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^\[(\w+):(.+)\]\s*$", line)
        if m:
            current = (m.group(1), m.group(2))
            sections[current] = {}
        elif current and " = " in line and not line.lstrip().startswith("#"):
            key, value = line.split(" = ", 1)
            sections[current][key.strip()] = value
    return sections


def resolve_preset(sections: dict[tuple[str, str], dict[str, str]], kind: str, name: str) -> dict[str, str]:
    """One preset's settings with its ``inherits`` chain applied: parents left to right, then its own keys."""
    def walk(n: str, seen: tuple[str, ...]) -> dict[str, str]:
        if n in seen:
            raise ValueError(f"{kind} preset {n!r} inherits itself")
        own = sections.get((kind, n))
        if own is None:
            raise KeyError(f"no {kind} preset {n!r} in the vendor bundle")
        out: dict[str, str] = {}
        for parent in (p.strip().strip('"') for p in own.get("inherits", "").split(";")):
            if parent:
                out.update(walk(parent, seen + (n,)))
        out.update({k: v for k, v in own.items() if k != "inherits"})
        return out

    return walk(name, ())


def slicer_config(bundle_text: str, printer: str, print_: str, filament: str, **overrides: str) -> dict[str, str]:
    """A flat config for ``--load``: printer, then print, then filament, then overrides."""
    sections = read_bundle(bundle_text)
    cfg: dict[str, str] = {}
    for kind, name in (("printer", printer), ("print", print_), ("filament", filament)):
        cfg.update(resolve_preset(sections, kind, name))
    for key in ("renamed_from", "compatible_printers", "compatible_printers_condition", "compatible_prints",
                "compatible_prints_condition", "printer_variant", "printer_vendor"):
        cfg.pop(key, None)
    cfg.update(printer_settings_id=printer, print_settings_id=print_, filament_settings_id=filament,
               binary_gcode="0", gcode_comments="1", support_material="1", support_material_auto="1")
    cfg.update({k: str(v) for k, v in overrides.items()})
    return cfg


def _read_stl(path: Path) -> list[tuple[tuple[float, ...], ...]]:
    data = path.read_bytes()
    if len(data) >= 84:
        n = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * n == len(data):
            tris = []
            for i in range(n):
                f = struct.unpack_from("<12f", data, 84 + 50 * i)
                tris.append((f[3:6], f[6:9], f[9:12]))
            return tris
    tris, verts = [], []
    for line in data.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if parts[:1] == ["vertex"]:
            verts.append(tuple(float(v) for v in parts[1:4]))
            if len(verts) == 3:
                tris.append(tuple(verts))
                verts = []
    if not tris:
        raise ValueError(f"{path} is not an STL with triangles")
    return tris


def write_turned_stl(src: Path, up: str, out: Path) -> dict[str, list[float]]:
    """Write ``src`` turned so its ``up`` direction (+x, -y, ...) points up; return the turned bounds."""
    turn = _TURN[up]
    tris = [tuple(turn(*v) for v in tri) for tri in _read_stl(src)]
    buf = bytearray(b"HS turned " + up.encode() + b" " * (80 - 10 - len(up)))
    buf += struct.pack("<I", len(tris))
    for a, b, c in tris:
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        nx, ny, nz = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        buf += struct.pack("<12fH", nx / ln, ny / ln, nz / ln, *a, *b, *c, 0)
    out.write_bytes(bytes(buf))
    pts = [p for tri in tris for p in tri]
    return {"min": [round(min(p[i] for p in pts), 3) for i in range(3)],
            "max": [round(max(p[i] for p in pts), 3) for i in range(3)]}


def _seconds(text: str) -> int:
    total = 0
    for value, unit in re.findall(r"(\d+)\s*([dhms])", text):
        total += int(value) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit]
    return total


def read_gcode(text: str) -> dict[str, Any]:
    """Filament laid per feature type, the first layer's part and support extrusion, and the slicer's estimates.

    Only moves that travel in X or Y and push filament count (retracts and their primes do not)."""
    footer = dict(re.findall(r"^; ([^=\n]+?) = (.*)$", text, flags=re.M))
    relative = footer.get("use_relative_e_distances", "1").strip() == "1"
    by_type: dict[str, float] = {}
    first_layer: dict[str, float] = {}
    kind, layer, last_e, max_z = None, 0, 0.0, 0.0
    for line in text.splitlines():
        if line.startswith(";TYPE:"):
            kind = line[6:].strip()
        elif line.startswith(";LAYER_CHANGE"):
            layer += 1
        elif line.startswith(";Z:"):
            max_z = max(max_z, float(line[3:]))
        elif line.startswith("G92") and " E" in line:
            last_e = float(re.search(r"E(-?[\d.]+)", line).group(1))
        elif line.startswith(("G1 ", "G2 ", "G3 ")) and "E" in line:
            m = re.search(r" E(-?[\d.]+)", line.split(";")[0])
            if not m:
                continue
            e = float(m.group(1))
            delta = e if relative else e - last_e
            last_e = e if not relative else last_e
            if delta > 0 and re.search(r" [XY]-?[\d.]", line.split(";")[0]) and kind:
                by_type[kind] = by_type.get(kind, 0.0) + delta
                if layer == 1:
                    first_layer[kind] = first_layer.get(kind, 0.0) + delta
    diameter = float(footer.get("filament_diameter", "1.75").split(",")[0])
    area = math.pi * diameter * diameter / 4
    first_h = float(str(footer.get("first_layer_height", "0.2")).rstrip("%") or 0.2)
    laid = sum(by_type.values())
    support = sum(by_type.get(t, 0.0) for t in SUPPORT_TYPES)
    grams = float(footer["filament used [g]"]) if "filament used [g]" in footer else None
    part_first = sum(v for t, v in first_layer.items() if t not in NOT_PART_TYPES)
    return {
        "filament_mm_by_type": {k: round(v, 1) for k, v in sorted(by_type.items())},
        "support_share": round(support / laid, 4) if laid else 0.0,
        "support_g": round(grams * support / laid, 2) if grams is not None and laid else None,
        "grams": grams,
        "seconds": _seconds(footer.get("estimated printing time (normal mode)", "")),
        "bed_contact_mm2": round(part_first * area / first_h, 1),
        "first_layer_support_mm2": round(sum(first_layer.get(t, 0.0) for t in SUPPORT_TYPES) * area / first_h, 1),
        "height_mm": round(max_z, 2),
        "layers": layer,
        "settings": {k: footer.get(k) for k in ("printer_settings_id", "print_settings_id", "filament_settings_id",
                                                 "fill_density", "perimeters", "layer_height",
                                                 "support_material_threshold", "bed_shape")},
    }


def slice_directions(
    stl: Path | str,
    directions: tuple[str, ...] | list[str] = DIRECTIONS,
    *,
    printer: str = DEFAULT_PRINTER,
    print_profile: str = DEFAULT_PRINT,
    filament: str = DEFAULT_FILAMENT,
    fill_density: str = DEFAULT_FILL,
    cli: Path | str | None = None,
    bundle: Path | str | None = None,
    keep: Path | str | None = None,
    timeout_s: int = 120,
    attempts: int = 3,
    split_support: bool = True,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Slice ``stl`` once per direction, each turned so that direction points up, and read each G-code."""
    cli_path = Path(cli) if cli else prusaslicer_cli()
    if cli_path is None or not cli_path.is_file():
        raise PrusaSlicerMissing("prusa-slicer not found: set HARDWARE_SPLICER_PRUSASLICER_CLI")
    bundle_path = Path(bundle) if bundle else vendor_bundle(cli_path)
    if bundle_path is None or not bundle_path.is_file():
        raise PrusaSlicerMissing("PrusaResearch.ini not found: set HARDWARE_SPLICER_PRUSASLICER_PROFILES")
    bad = [d for d in directions if d not in _TURN]
    if bad:
        raise ValueError(f"directions must be among {', '.join(DIRECTIONS)}, not {', '.join(bad)}")
    stl = Path(stl)
    extra = {"fill_density": fill_density, **{k: str(v) for k, v in (overrides or {}).items()}}
    if fill_density.strip().rstrip("%") == "100":
        extra["fill_pattern"] = "rectilinear"  # the slicer refuses grid, gyroid and the like at full density
    cfg = slicer_config(bundle_path.read_text(encoding="utf-8"), printer, print_profile, filament, **extra)
    out: dict[str, Any] = {"stl": str(stl), "printer": printer, "print_profile": print_profile, "filament": filament,
                           "fill_density": fill_density, "directions": {}}
    with tempfile.TemporaryDirectory(prefix="hs_slice_") as tmp:
        work = Path(keep) if keep else Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        ini = work / "slicer.ini"
        ini.write_text("".join(f"{k} = {v}\n" for k, v in sorted(cfg.items())), encoding="utf-8")
        plate_ini = work / "slicer_plate.ini"
        plate_ini.write_text("".join(f"{k} = {v}\n" for k, v in sorted({**cfg, "support_material_buildplate_only": "1"}.items())),
                             encoding="utf-8")

        def run(config: Path, turned: Path, gcode: Path) -> tuple[subprocess.CompletedProcess | None, int]:
            # 2.9.2 headless now and then stalls with the CPU idle, and the same slice then runs in seconds; so each
            # try gets a short timeout and a stalled one is run again.
            hung = 0
            for _ in range(attempts):
                try:
                    return subprocess.run([str(cli_path), "--load", str(config), "--export-gcode", "-o", str(gcode),
                                           str(turned)], capture_output=True, text=True, timeout=timeout_s,
                                          stdin=subprocess.DEVNULL), hung
                except subprocess.TimeoutExpired:
                    hung += 1
            return None, hung

        for up in directions:
            turned = work / f"{stl.stem}_{up[0] == '+' and 'p' or 'm'}{up[1]}.stl"
            bounds = write_turned_stl(stl, up, turned)
            gcode = turned.with_suffix(".gcode")
            t0 = time.monotonic()
            proc, hung = run(ini, turned, gcode)
            row: dict[str, Any] = {"bounds_mm": bounds, "slice_seconds": round(time.monotonic() - t0, 1)}
            if hung:
                row["stalled_tries"] = hung
            if proc is None:
                row.update(ok=False, error=f"the slicer stalled {hung} times ({timeout_s} s each)")
            elif proc.returncode != 0 or not gcode.is_file():
                tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
                row.update(ok=False, error=" ".join(tail) or f"exit {proc.returncode}")
            else:
                row.update(ok=True, **read_gcode(gcode.read_text(encoding="utf-8", errors="replace")))
                if split_support and row["support_g"]:
                    # Support that stands on the part rather than the bed: what is left out when supports may only
                    # start on the build plate. It is the support that scars the part and can be hard to get out.
                    plate = turned.with_name(turned.stem + "_plate.gcode")
                    p2, _ = run(plate_ini, turned, plate)
                    if p2 is not None and p2.returncode == 0 and plate.is_file():
                        on_plate = read_gcode(plate.read_text(encoding="utf-8", errors="replace"))["support_g"] or 0.0
                        row["support_on_part_g"] = round(max(row["support_g"] - on_plate, 0.0), 2)
                elif split_support:
                    row["support_on_part_g"] = 0.0
            out["directions"][up] = row
    return out


def on_part_share(row: dict[str, Any]) -> float:
    """Share of the filament laid as support standing on the part (all support when that was not measured)."""
    if row.get("support_on_part_g") is not None and row.get("grams"):
        return round(row["support_on_part_g"] / row["grams"], 4)
    return row["support_share"]


def step_to_stl(step: Path | str, out: Path | str, *, timeout_s: int = 300) -> Path:
    """A STEP part as an STL in the same frame, tessellated by CadQuery in HS's CAD interpreter (0.02 mm chordal).

    The slicer's own STEP import needs OpenCASCADE libraries its unpacked package does not carry."""
    from .mesh2cad import cad_python

    py = cad_python()
    if py is None:
        raise ValueError("a STEP part needs HS's CAD interpreter (HARDWARE_SPLICER_CAD_PYTHON) to become an STL")
    out = Path(out)
    code = ("import sys, cadquery as cq; s = cq.importers.importStep(sys.argv[1]); "
            "cq.exporters.export(s, sys.argv[2], tolerance=0.02, angularTolerance=0.1)")
    proc = subprocess.run([str(py), "-c", code, str(step), str(out)], capture_output=True, text=True, timeout=timeout_s,
                          stdin=subprocess.DEVNULL)
    if proc.returncode != 0 or not out.is_file():
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
        raise ValueError(f"could not turn {Path(step).name} into an STL: {' '.join(tail) or proc.returncode}")
    return out


def best_per_axis(directions: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """For each axis, the sign with least support, then least support on the part, larger bed contact, less time."""
    best: dict[str, dict[str, Any]] = {}
    for up, row in directions.items():
        if not row.get("ok"):
            continue
        axis = up[1]
        key = (row["support_share"], on_part_share(row), -row["bed_contact_mm2"], row["seconds"])
        if axis not in best or key < best[axis]["_key"]:
            best[axis] = {"up": up, "_key": key, "on_part_share": on_part_share(row),
                          **{k: row.get(k) for k in ("support_share", "support_g", "support_on_part_g", "grams",
                                                     "seconds", "bed_contact_mm2", "height_mm")}}
    for v in best.values():
        v.pop("_key")
    return best
