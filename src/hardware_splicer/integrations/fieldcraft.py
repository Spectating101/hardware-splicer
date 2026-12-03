"""FieldCraft CLI (MCP over stdio) integration for quadratic-tet linear static FEM checks.

HS never imports FieldCraft; it runs ``fieldcraft-cli`` as a separate program resolved from
``HARDWARE_SPLICER_FIELDCRAFT_CLI`` or ``~/.local/share/hardware-splicer/tools/fieldcraft/fieldcraft-0.9.1-linux-x86_64/bin/fieldcraft-cli``.
"""
from __future__ import annotations

import csv
import json
import math
import os
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

MAX_PROBE_NODES = 10_000
# Mesh sizes a stall check runs by default: coarse meshes understated HS-ARM-A's peak stress by about 40%.
DEFAULT_MESH_STUDY_MM = (2.5, 1.8, 1.4)
# The peak may move by at most this fraction between the two finest meshes for the result to count as converged.
CONVERGENCE_TOLERANCE = 0.10
# A point picks a face only if the face lies within this distance of it.
DEFAULT_PICK_TOLERANCE_MM = 0.5
# A point this close to two faces sits on their shared edge and picks neither.
EDGE_AMBIGUITY_MM = 0.02
DEFAULT_MAX_FACTOR_ENTRIES = 1_000_000_000
# A printed part is weakest across its layers. Its build direction ("print up") is one of these axes.
PRINT_AXES = ("x", "y", "z")

Progress = Callable[[dict[str, Any]], None]


class FieldCraftError(RuntimeError):
    """Raised when FieldCraft reports an error or fails to respond over MCP."""


class FieldCraftUnavailable(FieldCraftError):
    """Raised when the fieldcraft-cli binary is not installed or configured."""


def fieldcraft_cli() -> Path | None:
    """Resolve the fieldcraft-cli binary from HARDWARE_SPLICER_FIELDCRAFT_CLI or the default tool path."""
    env = os.environ.get("HARDWARE_SPLICER_FIELDCRAFT_CLI")
    if env is not None:
        if not env.strip():
            return None
        path = Path(env).expanduser()
        return path if path.is_file() else None
    default = (
        Path.home()
        / ".local"
        / "share"
        / "hardware-splicer"
        / "tools"
        / "fieldcraft"
        / "fieldcraft-0.9.1-linux-x86_64"
        / "bin"
        / "fieldcraft-cli"
    )
    return default if default.is_file() else None


def probe_chunks(n_nodes: int, size: int = 9999) -> list[tuple[int, int]]:
    """Return inclusive (first, last) node-label ranges covering 1..n_nodes (at most 10000 nodes each)."""
    if size < 1 or size > MAX_PROBE_NODES:
        raise ValueError(f"chunk size must be in 1..{MAX_PROBE_NODES}, got {size}")
    if n_nodes <= 0:
        return []
    return [(start, min(start + size - 1, n_nodes)) for start in range(1, n_nodes + 1, size)]


class FieldCraftSession:
    """Context manager driving ``fieldcraft-cli mcp`` over newline-delimited JSON-RPC stdio."""

    def __init__(self, root: Path | str, *, cli: Path | str | None = None, write_root: Path | str | None = None) -> None:
        self.root = Path(root).resolve()
        self.write_root = Path(write_root).resolve() if write_root is not None else self.root
        self._cli = Path(cli).expanduser() if cli is not None else None
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 0

    def __enter__(self) -> FieldCraftSession:
        exe = self._cli if self._cli is not None else fieldcraft_cli()
        if exe is None or not exe.is_file():
            raise FieldCraftUnavailable(
                "FieldCraft CLI not found; set HARDWARE_SPLICER_FIELDCRAFT_CLI or install fieldcraft-cli"
            )
        cmd = [
            str(exe),
            "mcp",
            "--headless",
            "--automation-read-root",
            str(self.root),
            "--automation-write-root",
            str(self.write_root),
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self._request(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "hardware-splicer", "version": "1.0"},
                },
            )
            self._notify("notifications/initialized", {})
        except Exception:
            self._close()
            raise
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._close()

    def _close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    def _send(self, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise FieldCraftError("FieldCraft session is not open")
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdout is None:
            raise FieldCraftError("FieldCraft session is not open")
        self._next_id += 1
        req_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        while True:
            line = self._proc.stdout.readline()
            if not line:
                stderr = ""
                if self._proc.stderr is not None:
                    try:
                        stderr = self._proc.stderr.read().strip()
                    except OSError:
                        stderr = ""
                raise FieldCraftError(
                    f"FieldCraft MCP closed before answering {method}" + (f": {stderr[-400:]}" if stderr else "")
                )
            line = line.strip()
            if not line:
                continue
            msg = json.loads(line)
            if msg.get("id") != req_id:
                continue
            if "error" in msg and msg["error"] is not None:
                raise FieldCraftError(f"{method} JSON-RPC error: {msg['error']}")
            return msg.get("result") or {}

    def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        """Invoke the FieldCraft MCP ``execute`` tool and return its parsed JSON output."""
        res = self._request(
            "tools/call",
            {"name": "execute", "arguments": {"command": command, "params": params or {}}},
        )
        content = res.get("content") or []
        text = "\n".join(item.get("text", "") for item in content if isinstance(item, dict) and "text" in item).strip()
        if res.get("isError"):
            raise FieldCraftError(f"{command} failed: {text or res}")
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise FieldCraftError(f"{command} returned non-JSON output: {text[:200]}") from exc
        if isinstance(parsed, dict) and "out" in parsed:
            if parsed.get("ok") is False:
                raise FieldCraftError(f"{command} failed: {parsed.get('error') or parsed}")
            return parsed["out"]
        return parsed


def _cli_version(exe: Path) -> str:
    run = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=15, check=False)
    out = (run.stdout or run.stderr or "").strip()
    return out.splitlines()[0] if out else "unknown"


def _face_entities(body_id: str, faces: list[int | str] | tuple[int | str, ...]) -> list[dict[str, str]]:
    """FieldCraft set members for faces: {"body", "face"} with face names like F1:face:4."""
    return [{"body": body_id, "face": f if isinstance(f, str) and ":" in f else f"F1:face:{f}"} for f in faces]


def _extract_body_id(bodies_out: Any) -> str:
    bodies = bodies_out.get("bodies") if isinstance(bodies_out, dict) else bodies_out
    if isinstance(bodies, list) and bodies:
        first = bodies[0]
        if isinstance(first, dict):
            return str(first.get("id") or first.get("name") or "F1")
        return str(first)
    return "F1"


def _disp_magnitude(val: Any) -> float:
    if isinstance(val, (int, float)):
        return abs(float(val))
    if isinstance(val, (list, tuple)):
        return math.sqrt(sum(float(c) ** 2 for c in val))
    if isinstance(val, dict):
        if "magnitude" in val:
            return float(val["magnitude"])
        return math.sqrt(sum(float(val.get(k, 0.0)) ** 2 for k in ("x", "y", "z", "ux", "uy", "uz")))
    return 0.0


def _update_tension(probe: Any, tension: dict[str, dict[str, Any]]) -> None:
    """Fold the largest tensile normal stress along x, y and z (s_xx, s_yy, s_zz) into ``tension``, with its node."""
    if not isinstance(probe, dict):
        return
    for row in probe.get("nodes") or []:
        stress = row.get("stress") if isinstance(row, dict) else None
        if not isinstance(stress, (list, tuple)) or len(stress) < 3:
            continue
        for axis, value in zip(PRINT_AXES, stress[:3]):
            if value is not None and float(value) > tension[axis]["mpa"]:
                tension[axis] = {"mpa": float(value), "node": row.get("node")}


def _update_probe_extrema(probe: Any, max_vm: float, max_vm_node: int | None, max_disp: float) -> tuple[float, int | None, float]:
    """Fold one solve.probe reply into the running maxima (reply shape as FieldCraft 0.9.1 returns it)."""
    if not isinstance(probe, dict):
        return max_vm, max_vm_node, max_disp
    mv = probe.get("max_von_mises")
    value = mv.get("value") if isinstance(mv, dict) else mv
    if value is not None and float(value) > max_vm:
        max_vm = float(value)
        node = mv.get("node") if isinstance(mv, dict) else None
        max_vm_node = int(node) if node is not None else max_vm_node
    for row in probe.get("nodes") or []:
        if isinstance(row, dict) and row.get("displacement") is not None:
            max_disp = max(max_disp, _disp_magnitude(row["displacement"]))
    return max_vm, max_vm_node, max_disp


def _extract_reaction_moment(rxn: Any, set_name: str = "clamp") -> list[float]:
    """The reaction moment summed over `set_name` from a results.reactions reply ({"sets": [{"set", "moment"}]})."""
    if isinstance(rxn, dict):
        for entry in rxn.get("sets") or []:
            if isinstance(entry, dict) and entry.get("set") == set_name and isinstance(entry.get("moment"), list):
                return [float(c) for c in entry["moment"]]
    raise FieldCraftError(f"results.reactions gave no moment for set {set_name!r}")


Vec = tuple[float, float, float]


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def point_triangle_distance(p: Vec, a: Vec, b: Vec, c: Vec) -> float:
    """Distance from p to the closest point of triangle abc (Ericson, Real-Time Collision Detection, 5.1.5)."""
    ab, ac, ap = _sub(b, a), _sub(c, a), _sub(p, a)
    d1, d2 = _dot(ab, ap), _dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        q = a
    else:
        bp = _sub(p, b)
        d3, d4 = _dot(ab, bp), _dot(ac, bp)
        cp = _sub(p, c)
        d5, d6 = _dot(ab, cp), _dot(ac, cp)
        vc = d1 * d4 - d3 * d2
        vb = d5 * d2 - d1 * d6
        va = d3 * d6 - d5 * d4
        if d3 >= 0 and d4 <= d3:
            q = b
        elif vc <= 0 and d1 >= 0 and d3 <= 0:
            t = d1 / (d1 - d3)
            q = (a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2])
        elif d6 >= 0 and d5 <= d6:
            q = c
        elif vb <= 0 and d2 >= 0 and d6 <= 0:
            t = d2 / (d2 - d6)
            q = (a[0] + t * ac[0], a[1] + t * ac[1], a[2] + t * ac[2])
        elif va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
            t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
            bc = _sub(c, b)
            q = (b[0] + t * bc[0], b[1] + t * bc[1], b[2] + t * bc[2])
        else:
            denom = va + vb + vc
            v, w = vb / denom, vc / denom
            q = (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)
    return math.dist(p, q)


def read_binary_stl(path: Path | str) -> list[tuple[Vec, Vec, Vec]]:
    """Triangles of a binary STL file (as FieldCraft's mesh.export.stl writes by default)."""
    data = Path(path).read_bytes()
    if len(data) < 84:
        raise FieldCraftError(f"STL file too short: {path}")
    (count,) = struct.unpack_from("<I", data, 80)
    tris = []
    for k in range(count):
        v = struct.unpack_from("<12f", data, 84 + 50 * k)
        tris.append(((v[3], v[4], v[5]), (v[6], v[7], v[8]), (v[9], v[10], v[11])))
    return tris


def pick_faces(
    face_triangles: dict[int, list[tuple[Vec, Vec, Vec]]],
    points: list[list[float]] | list[Vec],
    *,
    tolerance_mm: float = DEFAULT_PICK_TOLERANCE_MM,
) -> list[dict[str, Any]]:
    """The face nearest each point, from each face's mesh triangles.

    Refuses a point with no face within ``tolerance_mm`` and a point on an edge (two faces
    within ``EDGE_AMBIGUITY_MM`` of each other), naming the faces it found, so a pick is never a guess.
    """
    picks = []
    for raw in points:
        p = tuple(float(c) for c in raw)
        if len(p) != 3:
            raise ValueError(f"a face point needs x, y and z in mm, got {list(raw)}")
        dists = sorted(
            (min(point_triangle_distance(p, *t) for t in tris), face)
            for face, tris in face_triangles.items()
            if tris
        )
        if not dists:
            raise FieldCraftError("the mesh has no face triangles to pick from")
        best_d, best = dists[0]
        if best_d > tolerance_mm:
            raise FieldCraftError(
                f"no face within {tolerance_mm} mm of point {list(p)}: the nearest is face {best} at {best_d:.3f} mm"
            )
        if len(dists) > 1 and dists[1][0] - best_d < EDGE_AMBIGUITY_MM:
            raise FieldCraftError(
                f"point {list(p)} is on the edge between faces {best} and {dists[1][1]}: move it onto one face"
            )
        picks.append({"at_mm": [round(c, 4) for c in p], "face": best, "distance_mm": round(best_d, 4)})
    return picks


def read_deck_nodes(path: Path | str, set_names: list[str]) -> tuple[dict[int, Vec], dict[str, list[int]]]:
    """Node coordinates and the named node sets from an Abaqus deck FieldCraft wrote (deck.write)."""
    coords: dict[int, Vec] = {}
    sets: dict[str, list[int]] = {name: [] for name in set_names}
    section: str | None = None
    current: str | None = None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("**"):
                continue
            if line.startswith("*"):
                head = line.upper()
                current = None
                section = None
                if head.startswith("*NODE") and not head.startswith("*NODE OUTPUT"):
                    section = "node"
                elif head.startswith("*NSET"):
                    if "GENERATE" in head:
                        raise FieldCraftError("deck uses *NSET GENERATE, which HS does not read")
                    for part in line.split(",")[1:]:
                        key, _, val = part.partition("=")
                        if key.strip().upper() == "NSET" and val.strip() in sets:
                            current, section = val.strip(), "nset"
                continue
            if section == "node":
                f = line.split(",")
                coords[int(f[0])] = (float(f[1]), float(f[2]), float(f[3]))
            elif section == "nset" and current is not None:
                sets[current].extend(int(x) for x in line.split(",") if x.strip())
    return coords, sets


def read_deck_elements(path: Path | str) -> dict[int, list[int]]:
    """Element connectivity (label -> node labels, corners first) from an Abaqus deck FieldCraft wrote."""
    elements: dict[int, list[int]] = {}
    in_elements = False
    pending: list[int] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("**"):
                continue
            if line.startswith("*"):
                in_elements = line.upper().startswith("*ELEMENT") and not line.upper().startswith("*ELEMENT OUTPUT")
                pending = []
                continue
            if in_elements:
                pending += [int(x) for x in line.split(",") if x.strip()]
                if not line.endswith(","):
                    elements[pending[0]] = pending[1:]
                    pending = []
    return elements


def nodes_within_radius(
    coords: dict[int, Vec], labels: list[int], centre: Vec, axis: Vec, radius_mm: float
) -> list[int]:
    """The nodes among ``labels`` within ``radius_mm`` of the line through ``centre`` along ``axis``."""
    n = math.sqrt(_dot(axis, axis))
    if n <= 0:
        raise ValueError("the clamp axis must be a non-zero 3-vector")
    u = (axis[0] / n, axis[1] / n, axis[2] / n)
    out = []
    for label in labels:
        d = _sub(coords[label], centre)
        along = _dot(d, u)
        radial = (d[0] - along * u[0], d[1] - along * u[1], d[2] - along * u[2])
        if math.sqrt(_dot(radial, radial)) <= radius_mm:
            out.append(label)
    return out


def nodes_near_clamp_rim(
    coords: dict[int, Vec], held: list[int], centre: Vec, axis: Vec, radius_mm: float, band_mm: float
) -> set[int]:
    """Nodes within ``band_mm`` of the rim of a held disc: the circle of ``radius_mm`` about the axis line, in each
    plane across the axis where the held nodes lie. A rigid clamp's rim concentrates stress without limit as the mesh
    is refined, so a peak there says nothing about the part."""
    n = math.sqrt(_dot(axis, axis))
    u = tuple(c / n for c in axis)
    planes = sorted({round(_dot(_sub(coords[k], centre), u), 1) for k in held if k in coords})
    near = set()
    for label, xyz in coords.items():
        v = _sub(xyz, centre)
        a = _dot(v, u)
        radial = math.sqrt(max(_dot(v, v) - a * a, 0.0))
        if any(math.hypot(radial - radius_mm, a - plane) < band_mm for plane in planes):
            near.add(label)
    return near


def _update_away(probe: Any, skip: set[int], away: dict[str, Any]) -> None:
    """Fold the peak von Mises and tension of the nodes outside ``skip`` into ``away``."""
    if not isinstance(probe, dict):
        return
    for row in probe.get("nodes") or []:
        if not isinstance(row, dict) or row.get("node") in skip:
            continue
        vm = row.get("von_mises")
        if vm is not None and float(vm) > away["vm"]:
            away["vm"], away["node"] = float(vm), row.get("node")
        stress = row.get("stress")
        if isinstance(stress, (list, tuple)) and len(stress) >= 3:
            for axis, value in zip(PRINT_AXES, stress[:3]):
                if value is not None and float(value) > away["tension"][axis]:
                    away["tension"][axis] = float(value)
                    away["tension_node"][axis] = row.get("node")


def _face_count(bodies_out: Any) -> int:
    bodies = bodies_out.get("bodies") if isinstance(bodies_out, dict) else bodies_out
    if isinstance(bodies, list) and bodies and isinstance(bodies[0], dict):
        return len(bodies[0].get("faces") or [])
    return 0


def _solve_case(
    fc: FieldCraftSession,
    step: Path,
    work: Path,
    *,
    clamp_faces: list[int] | None,
    clamp_at: list[list[float]] | None,
    load_faces: list[int] | None,
    load_at: list[list[float]] | None,
    axis_mm: list[float],
    effort_nm: float | None,
    force_n: list[float] | None,
    material: dict[str, Any],
    mesh_size_mm: float,
    max_factor_entries: int,
    moment_axis: list[float],
    clamp_radius_mm: float | None,
    clamp_centre_mm: list[float] | None,
    pick_tolerance_mm: float,
    clamp_axis: list[float] | None = None,
    clamp_edge_band_mm: float | None = None,
    layout: Any = None,
    core: dict[str, float] | None = None,
) -> dict[str, Any]:
    """One mesh size, one solve. Faces given as points are picked on this mesh; the result names them.

    With a print ``layout`` (hardware_splicer.print_layout) each element's material follows the share of it the
    printer fills solid: solid PLA mixed by that share with the sparse ``core`` (rule of mixtures)."""
    ex = fc.execute
    ex("model.units", {"system": "mm-t-s-N-MPa"})
    ex("geometry.open", {"path": str(step), "model": "new"})
    bodies_out = ex("geometry.bodies", {})
    body_id = _extract_body_id(bodies_out)
    mat_name = str(material.get("name") or "printed_part")
    ex(
        "model.material.create",
        {
            "name": mat_name,
            "elastic": {"type": "isotropic", "young": float(material["young"]), "poisson": float(material["poisson"])},
            "density": float(material["density"]),
        },
    )
    ex("mesh.tet.generate", {"body": body_id, "order": "quadratic", "size": float(mesh_size_mm)})
    info = ex("model.info", {}) or {}
    n_nodes = int(info.get("nodes") or 0)
    n_elements = sum(int(v) for v in (info.get("elements") or {}).values())
    ex("model.set.create", {"name": "all", "geometry": [{"body": body_id}]})
    step_made = False
    core_nodes: set[int] | None = None
    as_printed: dict[str, Any] | None = None
    if layout is None:
        ex("model.section.create", {"name": "solid", "set": "all", "material": mat_name, "kind": {"type": "solid"}})
    else:
        from ..print_layout import element_solid_fraction

        if not core:
            raise ValueError("a print layout needs the core's properties")
        # The step exists before deck.write: FieldCraft refuses to write a model with no analysis step.
        ex("model.step.create", {"name": "Stall", "procedure": {"type": "static"}})
        step_made = True
        deck = work / "layout.inp"
        # deck.write needs a section: a whole-part one for the mesh's sake, removed once the deck is read.
        ex("model.section.create", {"name": "solid", "set": "all", "material": mat_name, "kind": {"type": "solid"}})
        ex("deck.write", {"path": str(deck), "format": "abaqus"})
        ex("model.section.delete", {"name": "solid"})
        lcoords, _ = read_deck_nodes(deck, [])
        elements = read_deck_elements(deck)
        frac = element_solid_fraction(layout, elements, lcoords)
        bins: dict[float, list[int]] = {}
        for label, f in frac.items():
            bins.setdefault(round(f * 5) / 5, []).append(label)
        e_solid, e_core = float(material["young"]), float(core["young"])
        for k, (f, labels) in enumerate(sorted(bins.items())):
            name = f"{mat_name}_solid{int(round(f * 100))}"
            ex("model.material.create", {
                "name": name, "density": float(material["density"]),
                "elastic": {"type": "isotropic", "young": f * e_solid + (1 - f) * e_core, "poisson": float(material["poisson"])},
            })
            ex("model.set.create", {"name": f"printed_{k}", "elements": sorted(labels)})
            ex("model.section.create", {"name": f"printed_{k}", "set": f"printed_{k}", "material": name, "kind": {"type": "solid"}})
        touched: dict[int, float] = {}
        for label, nodes in elements.items():
            for n in nodes:
                touched[n] = max(touched.get(n, 0.0), frac[label])
        core_nodes = {n for n, f in touched.items() if f == 0.0}
        as_printed = {"elements_by_solid_share": {f"{f:g}": len(v) for f, v in sorted(bins.items())},
                      "solid_element_share": round(sum(frac.values()) / len(frac), 4), "core_nodes": len(core_nodes)}

    picks: dict[str, list[dict[str, Any]]] = {}
    if clamp_at or load_at:
        face_tris: dict[int, list[tuple[Vec, Vec, Vec]]] = {}
        for face in range(_face_count(bodies_out)):
            name = f"pick_face_{face}"
            ex("model.set.create", {"name": name, "geometry": _face_entities(body_id, [face])})
            out = work / f"{name}.stl"
            ex("mesh.export.stl", {"path": str(out), "set": name})
            face_tris[face] = read_binary_stl(out)
            ex("model.set.delete", {"name": name})
        if clamp_at:
            picks["clamp"] = pick_faces(face_tris, clamp_at, tolerance_mm=pick_tolerance_mm)
            clamp_faces = sorted({p["face"] for p in picks["clamp"]})
        if load_at:
            picks["load"] = pick_faces(face_tris, load_at, tolerance_mm=pick_tolerance_mm)
            load_faces = sorted({p["face"] for p in picks["load"]})
    if not clamp_faces or not load_faces:
        raise ValueError("give the clamp and load faces, as face numbers or as points on them")

    ex("model.set.create", {"name": "clamp_faces", "geometry": _face_entities(body_id, clamp_faces)})
    ex("model.set.create", {"name": "load", "geometry": _face_entities(body_id, load_faces)})

    # The step exists before deck.write: FieldCraft refuses to write a model with no analysis step.
    if not step_made:
        ex("model.step.create", {"name": "Stall", "procedure": {"type": "static"}})

    clamp_set = "clamp_faces"
    clamp_nodes = None
    if clamp_radius_mm is not None:
        deck = work / "clamp.inp"
        ex("deck.write", {"path": str(deck), "format": "abaqus"})
        coords, sets = read_deck_nodes(deck, ["clamp_faces"])
        centre = tuple(float(c) for c in (clamp_centre_mm or axis_mm))
        disc_axis = tuple(float(c) for c in (clamp_axis or moment_axis))
        held = nodes_within_radius(coords, sets["clamp_faces"], centre, disc_axis, float(clamp_radius_mm))
        if not held:
            raise FieldCraftError(
                f"no node of clamp faces {clamp_faces} lies within {clamp_radius_mm} mm of the clamp axis"
            )
        ex("model.set.create", {"name": "clamp", "nodes": held})
        clamp_set, clamp_nodes = "clamp", len(held)
        band = float(clamp_edge_band_mm if clamp_edge_band_mm is not None else mesh_size_mm)
        rim = nodes_near_clamp_rim(coords, held, centre, disc_axis, float(clamp_radius_mm), band)
    else:
        rim, band = None, None

    ex("model.boundary_condition.create", {"name": "clamp_fixed", "type": "fixed", "target": {"set": clamp_set}})
    axis_vec = [float(c) for c in moment_axis]
    axis_norm = math.sqrt(sum(c * c for c in axis_vec))
    unit_axis = [c / axis_norm for c in axis_vec]
    if force_n is not None:
        applied = [float(c) for c in force_n]
        ex(
            "model.load.create",
            {"name": "stall_load", "type": "force", "target": {"set": "load"}, "vector": applied, "distribution": "total"},
        )
    else:
        applied_nmm = float(effort_nm) * 1000.0
        ex("model.reference_point.create", {"name": "axis_rp", "xyz": [float(c) for c in axis_mm]})
        ex(
            "model.coupling.create",
            {"name": "load_coupling", "reference_point": "axis_rp", "set": "load", "kind": "distributing"},
        )
        ex(
            "model.load.create",
            {
                "name": "stall_load",
                "type": "moment",
                "target": {"reference_point": "axis_rp"},
                "vector": [applied_nmm * c for c in unit_axis],
            },
        )
    ex("model.step.activate", {"step": "Stall", "boundary_conditions": ["clamp_fixed"], "loads": ["stall_load"], "active": True})

    t0 = time.monotonic()
    ex("solve.static", {"step": "Stall", "max_factor_entries": int(max_factor_entries)})
    solve_seconds = round(time.monotonic() - t0, 3)

    max_vm, max_vm_node, max_disp = 0.0, None, 0.0
    tension = {axis: {"mpa": 0.0, "node": None} for axis in PRINT_AXES}
    away = {"vm": 0.0, "node": None, "tension": {axis: 0.0 for axis in PRINT_AXES}, "tension_node": {axis: None for axis in PRINT_AXES}}
    core_peak = {"vm": 0.0, "node": None}
    for first, last in probe_chunks(n_nodes):
        probe = ex("solve.probe", {"step": "Stall", "nodes": list(range(first, last + 1))})
        max_vm, max_vm_node, max_disp = _update_probe_extrema(probe, max_vm, max_vm_node, max_disp)
        _update_tension(probe, tension)
        if rim is not None:
            _update_away(probe, rim, away)
        if core_nodes:
            for row in (probe.get("nodes") or []) if isinstance(probe, dict) else []:
                n, vm = row.get("node"), row.get("von_mises")
                if n in core_nodes and (rim is None or n not in rim) and vm is not None and float(vm) > core_peak["vm"]:
                    core_peak.update(vm=float(vm), node=n)
    tension_nodes = away["tension_node"] if rim is not None else {axis: t["node"] for axis, t in tension.items()}
    wanted = [n for n in (max_vm_node, away["node"] if rim is not None else None, core_peak["node"], *tension_nodes.values())
              if n is not None]
    where: dict[int, list[float]] = {}
    if wanted:
        peak_csv = work / "peak.csv"
        ex("results.export.csv", {"what": "probe", "path": str(peak_csv), "step": "Stall", "nodes": sorted(set(wanted))})
        with open(peak_csv, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                where[int(row["node"])] = [round(float(row[f"{k} [mm]"]), 3) for k in "xyz"]
    peak_xyz = where.get(max_vm_node) if max_vm_node is not None else None

    rxn = ex("results.reactions", {"step": "Stall", "sets": [clamp_set], "about": [float(c) for c in axis_mm]})
    entry = next(
        (e for e in (rxn.get("sets") or []) if isinstance(e, dict) and e.get("set") == clamp_set), None
    ) if isinstance(rxn, dict) else None
    if entry is None:
        raise FieldCraftError(f"results.reactions gave nothing for set {clamp_set!r}")
    if force_n is not None:
        reaction = [float(c) for c in entry.get("force") or []]
        size = math.sqrt(sum(c * c for c in applied))
        eq_err_pct = round(100.0 * math.sqrt(sum((r + a) ** 2 for r, a in zip(reaction, applied))) / size, 4) if size else 0.0
    else:
        reaction = [float(c) for c in entry.get("moment") or []]
        rxn_along = sum(r * a for r, a in zip(reaction, unit_axis))
        eq_err_pct = round(100.0 * abs(rxn_along + applied_nmm) / abs(applied_nmm), 4) if applied_nmm else 0.0

    run = {
        "mesh_size_mm": float(mesh_size_mm),
        "nodes": n_nodes,
        "elements": n_elements,
        "solve_seconds": solve_seconds,
        "max_von_mises_mpa": round(max_vm, 4),
        "max_von_mises_node": max_vm_node,
        "peak_xyz_mm": peak_xyz,
        "max_displacement_mm": round(max_disp, 4),
        "max_tension_mpa": {axis: round(t["mpa"], 4) for axis, t in tension.items()},
        "max_tension_node": {axis: t["node"] for axis, t in tension.items()},
        "max_tension_xyz_mm": {axis: where.get(t["node"]) for axis, t in tension.items()},
        "equilibrium_error_pct": eq_err_pct,
        "clamp_faces": list(clamp_faces),
        "load_faces": list(load_faces),
        "clamp_nodes": clamp_nodes,
    }
    if force_n is not None:
        run["reaction_force_n"] = [round(v, 4) for v in reaction]
    else:
        run["reaction_moment_nmm"] = [round(v, 4) for v in reaction]
    if rim is not None:
        run["clamp_edge"] = {
            "band_mm": band,
            "nodes_in_band": len(rim),
            "peak_in_band": max_vm_node in rim,
            "away_max_von_mises_mpa": round(away["vm"], 4),
            "away_max_von_mises_node": away["node"],
            "away_peak_xyz_mm": where.get(away["node"]),
            "away_max_tension_mpa": {axis: round(v, 4) for axis, v in away["tension"].items()},
            "away_tension_xyz_mm": {axis: where.get(n) for axis, n in away["tension_node"].items()},
        }
    if as_printed is not None:
        run["as_printed"] = {**as_printed, "core_max_von_mises_mpa": round(core_peak["vm"], 4),
                             "core_peak_xyz_mm": where.get(core_peak["node"])}
    if picks:
        run["picks"] = picks
    return run


def judged_series(runs: list[dict[str, Any]]) -> tuple[bool, list[dict[str, Any]]]:
    """(disc clamp?, the runs as judged): every node's peaks, or with a disc clamp the peaks beyond its rim's band."""
    disc = bool(runs) and all("clamp_edge" in r for r in runs)
    if not disc:
        return False, runs
    return True, [
        {**r, "max_von_mises_mpa": r["clamp_edge"]["away_max_von_mises_mpa"],
         "peak_xyz_mm": r["clamp_edge"]["away_peak_xyz_mm"], "max_tension_mpa": r["clamp_edge"]["away_max_tension_mpa"],
         "max_tension_xyz_mm": r["clamp_edge"].get("away_tension_xyz_mm")}
        for r in runs
    ]


def judge_layers(
    runs: list[dict[str, Any]], *, yield_mpa: float, layer_mpa: float | None, print_up: str | None
) -> dict[str, Any]:
    """Factor of safety for each build direction: the lower of in-plane yield over peak von Mises and the layer
    bond's strength over the peak tension across the layers (the normal stress along the build direction).

    Without ``layer_mpa`` (no figure for the material) only the von Mises check stands. Without ``print_up`` the
    reported factor is the best direction's, and ``orientation_matters`` says whether another direction falls short.
    """
    peak_vm = max(r["max_von_mises_mpa"] for r in runs)
    vm_fos = round(yield_mpa / peak_vm, 2) if peak_vm > 0 else None
    if layer_mpa is None or not all("max_tension_mpa" in r for r in runs):
        return {"von_mises_fos": vm_fos, "by_print_up": None, "print_up": print_up, "factor_of_safety": vm_fos,
                "governs": "von Mises against in-plane yield (no layer-bond figure)"}
    rows = {}
    for axis in PRINT_AXES:
        series = [r["max_tension_mpa"][axis] for r in runs]
        tension = max(series)
        worst_run = runs[series.index(tension)]
        layer_fos = round(layer_mpa / tension, 2) if tension > 0 else None
        candidates = [f for f in (vm_fos, layer_fos) if f is not None]
        fos = min(candidates) if candidates else None
        settled = judge_convergence(runs, peaks=series)
        rows[axis] = {"tension_across_layers_mpa": round(tension, 3), "layer_fos": layer_fos, "factor_of_safety": fos,
                      "governs": "layer bond" if layer_fos is not None and vm_fos is not None and layer_fos < vm_fos else "von Mises",
                      "tension_series_mpa": [round(t, 3) for t in series], "tension_converged": settled["converged"],
                      "tension_xyz_mm": (worst_run.get("max_tension_xyz_mm") or {}).get(axis),
                      "tension_reading": settled["reading"]}
    # Best first: a direction whose layer tension settled across the meshes beats one whose number is still moving
    # (or that the von Mises check governs), then the higher factor of safety.
    def rank(a):
        settled = rows[a]["tension_converged"] or rows[a]["governs"] == "von Mises"
        return (not settled, -(rows[a]["factor_of_safety"] or float("inf")))

    ranked = sorted(PRINT_AXES, key=rank)
    chosen = print_up if print_up in rows else ranked[0]
    return {
        "von_mises_fos": vm_fos,
        "by_print_up": rows,
        "print_up": print_up,
        "best_print_up": ranked[0],
        "worst_print_up": ranked[-1],
        "factor_of_safety": rows[chosen]["factor_of_safety"],
        "governs": f"{rows[chosen]['governs']}, printed with {chosen} up" + ("" if print_up else " (the best settled direction)"),
    }


def judge_convergence(
    runs: list[dict[str, Any]], tolerance: float = CONVERGENCE_TOLERANCE, *, peaks: list[float] | None = None
) -> dict[str, Any]:
    """Whether the peak stress settled across the meshes that ran (coarsest first); ``peaks`` judges another series."""
    peaks = list(peaks) if peaks is not None else [r["max_von_mises_mpa"] for r in runs]
    if len(peaks) < 2:
        return {"converged": False, "change_pct": None, "reading": "only one mesh ran, so nothing shows the peak has settled"}
    a, b = peaks[-2], peaks[-1]
    change = abs(b - a) / max(a, b) if max(a, b) > 0 else 0.0
    rising = len(peaks) >= 3 and all(y > x * (1 + tolerance) for x, y in zip(peaks, peaks[1:]))
    converged = change <= tolerance and not rising
    if converged:
        reading = f"the peak moved {change:.1%} between the two finest meshes"
    elif rising:
        reading = (
            "the peak rises at every refinement: a sharp inside corner or the edge of the clamp concentrates "
            "stress without limit, so no mesh gives a true value; round the corner or hold a smaller area"
        )
    else:
        reading = f"the peak moved {change:.1%} between the two finest meshes, more than {tolerance:.0%}"
    return {"converged": converged, "change_pct": round(100 * change, 2), "reading": reading}


def stall_check(
    step_path: Path | str,
    *,
    axis_mm: list[float] | tuple[float, float, float],
    material: dict[str, Any],
    clamp_faces: list[int] | None = None,
    clamp_at: list[list[float]] | None = None,
    load_faces: list[int] | None = None,
    load_at: list[list[float]] | None = None,
    effort_nm: float | None = None,
    force_n: list[float] | None = None,
    mesh_study_mm: list[float] | tuple[float, ...] = DEFAULT_MESH_STUDY_MM,
    moment_axis: list[float] | tuple[float, float, float] = (0, 1, 0),
    clamp_radius_mm: float | None = None,
    clamp_centre_mm: list[float] | None = None,
    pick_tolerance_mm: float = DEFAULT_PICK_TOLERANCE_MM,
    max_factor_entries: int = DEFAULT_MAX_FACTOR_ENTRIES,
    clamp_axis: list[float] | tuple[float, float, float] | None = None,
    print_up: str | None = None,
    on_progress: Progress | None = None,
    clamp_edge_band_mm: float | None = None,
    layout: Any = None,
    core: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Stall-load proof check of a printed part over a mesh study (coarsest first).

    The load is either the stall torque ``effort_nm`` about ``moment_axis`` through ``axis_mm``, spread over
    the load faces, or a total force ``force_n`` on them (a gripper jaw: stall torque over the lever).
    ``clamp_radius_mm`` holds only the clamp-face nodes within that radius of the axis line (where a servo
    horn grips), instead of whole faces; the disc's axis is ``clamp_axis`` through ``clamp_centre_mm`` (default:
    the load's axis), since the driving horn and the loaded joint need not share one. Faces are given by number
    or by points on them (``*_at``). A finer mesh that exceeds the solver's memory cap is recorded and ends the
    study. With ``material['layer_mpa']`` (the layer bond's strength) the factor of safety also covers the peak
    tension across the layers for the build direction ``print_up`` ('x', 'y' or 'z'), or for each direction when it
    is not given. ``on_progress`` is called with a dict before and after each mesh.

    With a disc clamp, the nodes within ``clamp_edge_band_mm`` (default: the coarsest mesh size, the same band on
    every mesh) of the disc's rim are left out of the judged peak: a rigid clamp's rim concentrates stress without
    limit, so the peak there grows with every refinement whatever the part. The raw peak is still reported.

    With a print ``layout`` and the sparse ``core``'s properties ({young, strength_mpa}) the part is judged as printed:
    each element mixes solid PLA and core by the share of it the slice fills solid, and the factor of safety is the
    skin's, against the material's yield and layer bond (for the layout's build direction). The nodes wholly in the
    core are reported against the core's crush strength, from the bending-dominated estimate to the stretch-dominated
    one, but do not set the factor of safety.
    """
    exe = fieldcraft_cli()
    if exe is None:
        raise FieldCraftUnavailable(
            "FieldCraft CLI not found; set HARDWARE_SPLICER_FIELDCRAFT_CLI or install fieldcraft-cli"
        )
    step = Path(step_path).expanduser().resolve()
    if not step.is_file():
        raise FileNotFoundError(f"STEP file not found: {step}")
    if (effort_nm is None) == (force_n is None):
        raise ValueError("give exactly one load: effort_nm (a stall torque) or force_n (a force vector)")
    if not (clamp_faces or clamp_at) or not (load_faces or load_at):
        raise ValueError("give the clamp and load faces, as face numbers or as points on them")
    if math.sqrt(sum(float(c) ** 2 for c in moment_axis)) <= 0:
        raise ValueError("moment_axis must be a non-zero 3-vector")
    if clamp_axis is not None and math.sqrt(sum(float(c) ** 2 for c in clamp_axis)) <= 0:
        raise ValueError("clamp_axis must be a non-zero 3-vector")
    if layout is not None:
        print_up = print_up or layout.up[1]
        if print_up != layout.up[1]:
            raise ValueError(f"print_up {print_up} differs from the layout's build direction {layout.up}")
    if print_up is not None and print_up not in PRINT_AXES:
        raise ValueError("print_up must be 'x', 'y' or 'z' (the build direction)")
    report = on_progress or (lambda _event: None)
    sizes = sorted({float(s) for s in mesh_study_mm}, reverse=True)
    if not sizes or sizes[-1] <= 0:
        raise ValueError("mesh_study_mm needs at least one positive size")
    band = float(clamp_edge_band_mm) if clamp_edge_band_mm is not None else sizes[0]

    version = _cli_version(exe)
    runs: list[dict[str, Any]] = []
    stopped = None
    picks = None
    with tempfile.TemporaryDirectory(prefix="hs-fieldcraft-") as tmp:
        work = Path(tmp)
        for k, size in enumerate(sizes):
            report({"event": "mesh_start", "index": k + 1, "of": len(sizes), "mesh_size_mm": size})
            try:
                with FieldCraftSession(step.parent, cli=exe, write_root=work) as fc:
                    run = _solve_case(
                        fc, step, work,
                        clamp_faces=clamp_faces, clamp_at=clamp_at if k == 0 else None,
                        load_faces=load_faces, load_at=load_at if k == 0 else None,
                        axis_mm=list(axis_mm), effort_nm=effort_nm, force_n=force_n, material=material,
                        mesh_size_mm=size, max_factor_entries=max_factor_entries, moment_axis=list(moment_axis),
                        clamp_radius_mm=clamp_radius_mm, clamp_centre_mm=clamp_centre_mm,
                        pick_tolerance_mm=pick_tolerance_mm,
                        clamp_axis=list(clamp_axis) if clamp_axis is not None else None,
                        clamp_edge_band_mm=band,
                        **({"layout": layout, "core": core} if layout is not None else {}),
                    )
            except FieldCraftError as exc:
                if not runs:
                    raise
                stopped = {"mesh_size_mm": size, "error": str(exc)[:400]}
                report({"event": "mesh_stopped", "index": k + 1, "of": len(sizes), "mesh_size_mm": size, "error": stopped["error"]})
                break
            report({"event": "mesh_done", "index": k + 1, "of": len(sizes), "mesh_size_mm": size,
                    "peak_mpa": run["max_von_mises_mpa"], "nodes": run["nodes"], "solve_seconds": run["solve_seconds"]})
            if k == 0:
                # Later meshes use the faces the first one picked: face numbers do not change with the mesh.
                clamp_faces, load_faces = run["clamp_faces"], run["load_faces"]
                picks = run.pop("picks", None)
            runs.append(run)

    disc, judged_runs = judged_series(runs)
    judged = judge_convergence(judged_runs)
    worst = max(judged_runs, key=lambda r: r["max_von_mises_mpa"])
    yield_mpa = float(material["yield_mpa"])
    peak = worst["max_von_mises_mpa"]
    layer_mpa = material.get("layer_mpa")
    layers = judge_layers(judged_runs, yield_mpa=yield_mpa, layer_mpa=float(layer_mpa) if layer_mpa is not None else None,
                          print_up=print_up)
    fos = layers["factor_of_safety"]
    governs = layers["governs"]
    as_printed = None
    if layout is not None:
        core_peaks = [r["as_printed"]["core_max_von_mises_mpa"] for r in runs]
        core_max = max(core_peaks)
        core_fos = round(float(core["strength_mpa"]) / core_max, 2) if core_max > 0 else None
        as_printed = {
            "print_up": layout.up,
            "core": dict(core),
            "solid_element_share": [r["as_printed"]["solid_element_share"] for r in runs],
            "core_peaks_mpa": core_peaks,
            "core_peak_xyz_mm": runs[core_peaks.index(core_max)]["as_printed"]["core_peak_xyz_mm"],
            "core_fos": core_fos,
            # A grid's walls are stretch-dominated along their own directions: an upper bound on the core's strength.
            "core_fos_if_stretch_dominated": round(float(core["relative_density"]) / 3 * yield_mpa / core_max, 2)
            if core_max > 0 and core.get("relative_density") else None,
            "core_converged": judge_convergence(runs, peaks=core_peaks)["converged"] if len(runs) > 1 else None,
        }
        # The skin's figure stands as the factor of safety; the core's crush strength is a Gibson-Ashby estimate whose
        # family (bending- or stretch-dominated) changes it about threefold, so it is reported as a range, not ranked.
    clamp_edge = None
    if disc:
        raw = max(r["max_von_mises_mpa"] for r in runs)
        edge_runs = [r for r in runs if r["clamp_edge"]["peak_in_band"]]
        clamp_edge = {
            "band_mm": band,
            "raw_peak_mpa": raw,
            "raw_peaks_mpa": [r["max_von_mises_mpa"] for r in runs],
            "peak_on_edge_in": [r["mesh_size_mm"] for r in edge_runs],
            "reading": (
                f"the raw peak sits on the clamp's rim in the {', '.join(f'{r['mesh_size_mm']:g}' for r in edge_runs)} mm "
                f"mesh{'es' if len(edge_runs) > 1 else ''} ({', '.join(str(r['max_von_mises_mpa']) for r in edge_runs)} MPa), "
                f"a rigid clamp's artefact; judged on the nodes more than {band:g} mm from the rim"
                if edge_runs else f"the raw peak is away from the clamp's rim; judged on the nodes more than {band:g} mm from it"
            ),
        }
    return {
        "tool": "FieldCraft",
        "version": version,
        "step_file": str(step),
        "load": {"effort_nm": float(effort_nm)} if effort_nm is not None else {"force_n": [float(c) for c in force_n]},
        "axis_mm": [float(c) for c in axis_mm],
        "moment_axis": [float(c) for c in moment_axis],
        "clamp_axis": [float(c) for c in clamp_axis] if clamp_axis is not None else None,
        "clamp_faces": list(clamp_faces),
        "load_faces": list(load_faces),
        "clamp": (
            f"clamp-face nodes within {clamp_radius_mm} mm of the axis" if clamp_radius_mm is not None else "whole clamp faces"
        ),
        "picks": picks,
        "mesh_series": runs,
        "stopped": stopped,
        **judged,
        "reported_mesh_mm": worst["mesh_size_mm"],
        "reported": "the highest peak of the meshes that ran" + (", beyond the clamp rim's band" if disc else ""),
        "clamp_edge": clamp_edge,
        "max_von_mises_mpa": peak,
        "peak_xyz_mm": worst["peak_xyz_mm"],
        "max_displacement_mm": max(r["max_displacement_mm"] for r in runs),
        "equilibrium_error_pct": max(r["equilibrium_error_pct"] for r in runs),
        "yield_mpa": yield_mpa,
        "layer_mpa": float(layer_mpa) if layer_mpa is not None else None,
        "von_mises_fos": layers["von_mises_fos"],
        "by_print_up": layers["by_print_up"],
        "print_up": print_up,
        "best_print_up": layers.get("best_print_up"),
        "worst_print_up": layers.get("worst_print_up"),
        "governs": governs,
        "factor_of_safety": fos,
        "as_printed": as_printed,
        "material_source": material.get("source"),
    }


def link_stall_check(
    step_path: Path | str,
    clamp_faces: list[int] | tuple[int, ...],
    load_faces: list[int] | tuple[int, ...],
    axis_mm: list[float] | tuple[float, float, float],
    effort_nm: float,
    *,
    material: dict[str, Any],
    mesh_size_mm: float = 2.5,
    max_factor_entries: int = 400_000_000,
    moment_axis: tuple[float, float, float] | list[float] = (0, 1, 0),
) -> dict[str, Any]:
    """One mesh of a link's stall-torque check (whole clamp faces): the 2 Dec trial's call, kept for scripts."""
    res = stall_check(
        step_path, axis_mm=axis_mm, material=material, clamp_faces=list(clamp_faces), load_faces=list(load_faces),
        effort_nm=effort_nm, mesh_study_mm=[mesh_size_mm], moment_axis=moment_axis, max_factor_entries=max_factor_entries,
    )
    run = res["mesh_series"][0]
    return {
        "tool": res["tool"], "version": res["version"], "step_file": res["step_file"], "effort_nm": float(effort_nm),
        "mesh_size_mm": run["mesh_size_mm"], "nodes": run["nodes"], "elements": run["elements"],
        "solve_seconds": run["solve_seconds"], "max_von_mises_mpa": run["max_von_mises_mpa"],
        "max_von_mises_node": run["max_von_mises_node"], "max_displacement_mm": run["max_displacement_mm"],
        "yield_mpa": res["yield_mpa"], "factor_of_safety": res["factor_of_safety"],
        "reaction_moment_nmm": run["reaction_moment_nmm"], "equilibrium_error_pct": run["equilibrium_error_pct"],
        "material_source": res["material_source"],
    }
