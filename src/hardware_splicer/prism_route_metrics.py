"""Read-only PCB route-metrics and stackup telemetry via KiCAD-Prism's standalone Rust CLI (prism-kicad, Apache-2.0).

Benchmarked 2026-12-01 against HS-BUS-A and spi_flash_adapter_v1 (examples/kicad_prism_benchmark/prism_vs_hs_bus_a_20261201.json):
- Zero-KiCad parse extracts per-net copper length (nm), layer usage, via spans, and stackup in ~0.7-1.1 s.
- Immediately surfaced HS-BUS-A's 25.16 mm /USB_DP (46.85 mm) vs /USB_DM (21.69 mm) length mismatch.
- Do NOT use prism-kicad for JLCPCB CPL export (Pin 1 origin shifted 1.50-2.54 mm on asymmetric/THT parts)
  or for diffing UUID-regenerated boards (use hardware_splicer.kicad_diff instead).

Configuration: set ``HARDWARE_SPLICER_PRISM_BIN`` to a built ``prism-kicad`` executable (or put it on PATH).

    PYTHONPATH=src python -m hardware_splicer.prism_route_metrics projects/hs-bus-a/kicad/hs_bus_a.kicad_pro
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA = "hardware_splicer.prism_route_metrics.v1"
BOUNDARY = (
    "Read-only geometric route telemetry extracted by an outside tool (KiCAD-Prism prism-kicad, Apache-2.0). "
    "Per-net copper lengths and differential-pair length skew are review evidence, never impedance, EMC, "
    "thermal, or fabrication sign-off."
)

_DIFF_PAIR_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"^(.+?)(_DP|_D_P|DP)$", "P"),
    (r"^(.+?)(_DM|_D_M|_DN|_D_N|DM|DN)$", "N"),
    (r"^(.+?)(_P|\+)$", "P"),
    (r"^(.+?)(_N|-)$", "N"),
)


class PrismMetricsError(RuntimeError):
    """Raised when prism-kicad is unavailable or returns a non-zero parse/extract failure."""


def config() -> Path:
    """Resolve the prism-kicad executable from HARDWARE_SPLICER_PRISM_BIN or PATH."""
    env_bin = os.environ.get("HARDWARE_SPLICER_PRISM_BIN", "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return p.resolve()
        raise PrismMetricsError(f"HARDWARE_SPLICER_PRISM_BIN is not an executable file: {p}")
    found = shutil.which("prism-kicad")
    if found:
        return Path(found).resolve()
    raise PrismMetricsError(
        "prism-kicad is not configured: set HARDWARE_SPLICER_PRISM_BIN or install prism-kicad on PATH"
    )


def _pair_key_and_polarity(net_name: str) -> tuple[str, str] | None:
    norm = str(net_name or "").strip().lstrip("/")
    if not norm:
        return None
    upper = norm.upper()
    for pat, pol in _DIFF_PAIR_PATTERNS:
        m = re.match(pat, upper)
        if m and m.group(1):
            return m.group(1), pol
    return None


def analyze_route_metrics(
    route_metrics: dict[str, Any],
    stackup: dict[str, Any] | None = None,
    *,
    max_diff_skew_mm: float = 5.0,
) -> dict[str, Any]:
    """Summarize Prism route-metrics.json + stackup.json and flag differential-pair length skew."""
    raw_nets = route_metrics.get("nets") if isinstance(route_metrics, dict) else None
    if not isinstance(raw_nets, list):
        raise PrismMetricsError("route-metrics payload missing 'nets' list")

    nets: list[dict[str, Any]] = []
    total_length_nm = 0
    total_vias = 0
    diff_buckets: dict[str, dict[str, dict[str, Any]]] = {}

    for row in raw_nets:
        if not isinstance(row, dict):
            continue
        name = str(row.get("netName") or "").strip()
        length_nm = int(row.get("routeLengthNm") or 0)
        via_count = int(row.get("viaCount") or 0)
        layers = [str(x) for x in (row.get("usedLayers") or []) if str(x)]
        length_mm = round(length_nm / 1_000_000.0, 2)
        total_length_nm += length_nm
        total_vias += via_count
        entry = {
            "net": name,
            "length_mm": length_mm,
            "via_count": via_count,
            "layers": layers,
        }
        nets.append(entry)

        pair_info = _pair_key_and_polarity(name)
        if pair_info is not None:
            stem, pol = pair_info
            diff_buckets.setdefault(stem, {})[pol] = entry

    nets.sort(key=lambda x: (-float(x["length_mm"]), x["net"]))

    differential_pairs: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for stem, sides in sorted(diff_buckets.items()):
        if "P" not in sides or "N" not in sides:
            continue
        p_row, n_row = sides["P"], sides["N"]
        skew_mm = round(abs(float(p_row["length_mm"]) - float(n_row["length_mm"])), 2)
        via_delta = abs(int(p_row["via_count"]) - int(n_row["via_count"]))
        exceeds = skew_mm > float(max_diff_skew_mm)
        pair_rec = {
            "pair": stem,
            "pos_net": p_row["net"],
            "neg_net": n_row["net"],
            "pos_length_mm": p_row["length_mm"],
            "neg_length_mm": n_row["length_mm"],
            "skew_mm": skew_mm,
            "via_delta": via_delta,
            "exceeds_skew_limit": exceeds,
        }
        differential_pairs.append(pair_rec)
        if exceeds:
            findings.append({
                "severity": "warning",
                "rule": "diff_pair_length_skew",
                "pair": stem,
                "skew_mm": skew_mm,
                "limit_mm": float(max_diff_skew_mm),
                "message": (
                    f"{p_row['net']} ({p_row['length_mm']} mm) vs {n_row['net']} ({n_row['length_mm']} mm) "
                    f"differs by {skew_mm} mm (> {max_diff_skew_mm} mm threshold)"
                ),
            })

    stackup_summary: dict[str, Any] = {}
    if isinstance(stackup, dict):
        thickness_nm = stackup.get("boardThicknessNm")
        stackup_summary = {
            "explicit_stackup_present": bool(stackup.get("present")),
            "board_thickness_mm": round(float(thickness_nm) / 1_000_000.0, 2) if thickness_nm is not None else None,
            "copper_layers": list(stackup.get("copperLayers") or []),
            "via_spans": list(stackup.get("viaSpans") or []),
        }
        if not stackup_summary["explicit_stackup_present"]:
            findings.append({
                "severity": "info",
                "rule": "missing_explicit_stackup",
                "message": "Board file states no explicit physical stackup; copper/dielectric assumptions are KiCad defaults.",
            })

    return {
        "schema_version": SCHEMA,
        "authority": "evidence_only",
        "claim_boundary": BOUNDARY,
        "summary": {
            "nets_count": len(nets),
            "total_route_length_mm": round(total_length_nm / 1_000_000.0, 2),
            "total_vias": total_vias,
            "differential_pairs_checked": len(differential_pairs),
            "skew_warnings": sum(1 for f in findings if f.get("rule") == "diff_pair_length_skew"),
        },
        "stackup": stackup_summary,
        "differential_pairs": differential_pairs,
        "findings": findings,
        "nets": nets,
    }


def extract_prism_route_metrics(
    project_path: Path,
    *,
    source_root: Path | None = None,
    max_diff_skew_mm: float = 5.0,
    timeout_s: int = 120,
    prism_bin: Path | None = None,
) -> dict[str, Any]:
    """Run prism-kicad parse + extract in a temporary directory and return analyzed route telemetry."""
    exe = Path(prism_bin).resolve() if prism_bin is not None else config()
    proj = Path(project_path).resolve()
    if proj.suffix != ".kicad_pro" or not proj.is_file():
        raise PrismMetricsError(f"not a KiCad project file (.kicad_pro): {proj}")

    root = Path(source_root).resolve() if source_root is not None else proj.parent
    rev_key = hashlib.sha256(proj.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory(prefix="hs_prism_metrics_") as td:
        td_path = Path(td)
        bundle = td_path / "board.prism"
        ext_dir = td_path / "ext"
        ext_dir.mkdir()

        build_cmd = [
            str(exe),
            "bundle",
            "build",
            str(proj),
            "--stage",
            "parse",
            "--source-root",
            str(root),
            "--revision-key",
            rev_key,
            "-o",
            str(bundle),
        ]
        b_run = subprocess.run(build_cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        if b_run.returncode != 0 or not bundle.is_file():
            raise PrismMetricsError(f"prism-kicad parse failed (exit {b_run.returncode}): {b_run.stdout[:300]}")

        ext_cmd = [
            str(exe),
            "bundle",
            "extract",
            str(bundle),
            "projections/route-metrics.json",
            "projections/stackup.json",
            "-o",
            str(ext_dir),
        ]
        e_run = subprocess.run(ext_cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        if e_run.returncode != 0:
            raise PrismMetricsError(f"prism-kicad extract failed (exit {e_run.returncode}): {e_run.stdout[:300]}")

        rm_path = ext_dir / "projections/route-metrics.json"
        st_path = ext_dir / "projections/stackup.json"
        if not rm_path.is_file():
            raise PrismMetricsError("extracted bundle missing projections/route-metrics.json")

        rm_data = json.loads(rm_path.read_text(encoding="utf-8"))
        st_data = json.loads(st_path.read_text(encoding="utf-8")) if st_path.is_file() else None

    report = analyze_route_metrics(rm_data, st_data, max_diff_skew_mm=max_diff_skew_mm)
    report["project_file"] = proj.name
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract read-only per-net route metrics and diff-pair skew via prism-kicad.")
    ap.add_argument("project", type=Path, help="Path to .kicad_pro file")
    ap.add_argument("--source-root", type=Path, default=None, help="Optional source root directory (defaults to project dir)")
    ap.add_argument("--max-diff-skew-mm", type=float, default=5.0, help="Differential-pair length skew warning threshold in mm")
    ap.add_argument("--json", action="store_true", help="Print full JSON report")
    args = ap.parse_args(argv)
    try:
        res = extract_prism_route_metrics(
            args.project,
            source_root=args.source_root,
            max_diff_skew_mm=args.max_diff_skew_mm,
        )
    except PrismMetricsError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        s = res["summary"]
        print(
            f"Prism Route Metrics ({res['project_file']}): {s['nets_count']} nets | "
            f"total={s['total_route_length_mm']} mm | vias={s['total_vias']} | "
            f"diff_pairs={s['differential_pairs_checked']} (warnings={s['skew_warnings']})"
        )
        for dp in res["differential_pairs"]:
            flag = " [SKEW]" if dp["exceeds_skew_limit"] else ""
            print(
                f"  [pair] {dp['pair']}: {dp['pos_net']}={dp['pos_length_mm']} mm vs "
                f"{dp['neg_net']}={dp['neg_length_mm']} mm (delta={dp['skew_mm']} mm, via_delta={dp['via_delta']}){flag}"
            )
        for f in res["findings"]:
            print(f"  [{f['severity']}] {f['rule']}: {f['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
