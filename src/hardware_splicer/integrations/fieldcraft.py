"""FieldCraft CLI (MCP over stdio) integration for quadratic-tet linear static FEM checks.

HS never imports FieldCraft; it runs ``fieldcraft-cli`` as a separate program resolved from
``HARDWARE_SPLICER_FIELDCRAFT_CLI`` or ``~/.local/share/hardware-splicer/tools/fieldcraft/fieldcraft-0.9.1-linux-x86_64/bin/fieldcraft-cli``.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import time
from pathlib import Path
from typing import Any

MAX_PROBE_NODES = 10_000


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

    def __init__(self, root: Path | str, *, cli: Path | str | None = None) -> None:
        self.root = Path(root).resolve()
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
            str(self.root),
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
    """Run a linear-static stall-torque proof check on a STEP link via FieldCraft."""
    exe = fieldcraft_cli()
    if exe is None:
        raise FieldCraftUnavailable(
            "FieldCraft CLI not found; set HARDWARE_SPLICER_FIELDCRAFT_CLI or install fieldcraft-cli"
        )
    step = Path(step_path).expanduser().resolve()
    if not step.is_file():
        raise FileNotFoundError(f"STEP file not found: {step}")

    axis_vec = [float(c) for c in moment_axis]
    axis_norm = math.sqrt(sum(c * c for c in axis_vec))
    if axis_norm <= 0:
        raise ValueError("moment_axis must be a non-zero 3-vector")
    unit_axis = [c / axis_norm for c in axis_vec]
    applied_nmm = float(effort_nm) * 1000.0
    moment_nmm = [applied_nmm * c for c in unit_axis]

    version = _cli_version(exe)
    mat_name = str(material.get("name") or "printed_link")

    with FieldCraftSession(step.parent, cli=exe) as fc:
        fc.execute("model.units", {"system": "mm-t-s-N-MPa"})
        fc.execute("geometry.open", {"path": str(step), "model": "new"})
        bodies_out = fc.execute("geometry.bodies", {})
        body_id = _extract_body_id(bodies_out)

        fc.execute(
            "model.material.create",
            {
                "name": mat_name,
                "elastic": {"type": "isotropic", "young": float(material["young"]), "poisson": float(material["poisson"])},
                "density": float(material["density"]),
            },
        )

        mesh = fc.execute(
            "mesh.tet.generate",
            {"body": body_id, "order": "quadratic", "size": float(mesh_size_mm)},
        )
        info = fc.execute("model.info", {})
        n_nodes = int((info or {}).get("nodes") or 0)
        n_elements = sum(int(v) for v in ((info or {}).get("elements") or {}).values())

        fc.execute("model.set.create", {"name": "all", "geometry": [{"body": body_id}]})
        fc.execute("model.set.create", {"name": "clamp", "geometry": _face_entities(body_id, clamp_faces)})
        fc.execute("model.set.create", {"name": "load", "geometry": _face_entities(body_id, load_faces)})

        fc.execute(
            "model.section.create",
            {"name": "solid", "set": "all", "material": mat_name, "kind": {"type": "solid"}},
        )

        fc.execute(
            "model.reference_point.create",
            {"name": "axis_rp", "xyz": [float(c) for c in axis_mm]},
        )
        fc.execute(
            "model.coupling.create",
            {"name": "load_coupling", "reference_point": "axis_rp", "set": "load", "kind": "distributing"},
        )

        fc.execute("model.boundary_condition.create", {"name": "clamp_fixed", "type": "fixed", "target": {"set": "clamp"}})
        fc.execute(
            "model.load.create",
            {"name": "stall_moment", "type": "moment", "target": {"reference_point": "axis_rp"}, "vector": moment_nmm},
        )

        fc.execute("model.step.create", {"name": "Stall", "procedure": {"type": "static"}})
        fc.execute("model.step.activate", {"step": "Stall", "boundary_conditions": ["clamp_fixed"], "loads": ["stall_moment"], "active": True})

        t0 = time.monotonic()
        fc.execute("solve.static", {"step": "Stall", "max_factor_entries": int(max_factor_entries)})
        solve_seconds = round(time.monotonic() - t0, 3)

        max_vm = 0.0
        max_vm_node: int | None = None
        max_disp = 0.0
        for first, last in probe_chunks(n_nodes):
            probe = fc.execute(
                "solve.probe",
                {"step": "Stall", "nodes": list(range(first, last + 1))},
            )
            max_vm, max_vm_node, max_disp = _update_probe_extrema(probe, max_vm, max_vm_node, max_disp)

        rxn = fc.execute("results.reactions", {"step": "Stall", "sets": ["clamp"], "about": [float(c) for c in axis_mm]})
        reaction_moment_nmm = _extract_reaction_moment(rxn, "clamp")

    rxn_along_axis = sum(r * a for r, a in zip(reaction_moment_nmm, unit_axis))
    eq_err_pct = (
        round(100.0 * abs(rxn_along_axis + applied_nmm) / abs(applied_nmm), 4)
        if applied_nmm != 0.0
        else 0.0
    )
    yield_mpa = float(material["yield_mpa"])
    fos = round(yield_mpa / max_vm, 2) if max_vm > 0.0 else None

    return {
        "tool": "FieldCraft",
        "version": version,
        "step_file": str(step),
        "effort_nm": float(effort_nm),
        "mesh_size_mm": float(mesh_size_mm),
        "nodes": n_nodes,
        "elements": n_elements,
        "solve_seconds": solve_seconds,
        "max_von_mises_mpa": round(max_vm, 4),
        "max_von_mises_node": max_vm_node,
        "max_displacement_mm": round(max_disp, 4),
        "yield_mpa": yield_mpa,
        "factor_of_safety": fos,
        "reaction_moment_nmm": [round(v, 4) for v in reaction_moment_nmm],
        "equilibrium_error_pct": eq_err_pct,
        "material_source": material.get("source"),
    }
