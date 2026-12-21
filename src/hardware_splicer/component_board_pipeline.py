"""Any component-level board, from a JSON design to checked KiCad files and fab outputs.

The pipeline HS-BUS-A proved, for any design an agent writes:

    schematic   symbols from the KiCad libraries, pin coverage, KiCad's read-back netlist == design, ERC
    pcb         footprints placed where the design says, every net routed by FreeRouting in one pass (net classes set
                the power widths; if every attempt fails, KiCadRoutingTools with the same widths, then Copper), router leftovers removed, ground stitching and pours, reference labels moved off copper
                and other parts' outlines, DRC with schematic parity
    fab         Gerbers + drill (zipped), pick-and-place, BOM, schematic PDF, 3D renders

Design JSON::

    {"name": "my_board", "title": "...", "parts": [{"ref": "R1", "lib_id": "Device:R", "value": "10k",
      "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [50.8, 50.8], "pcb_xy": [110, 120], "pcb_rot": 0,
      "fields": {"MPN": "...", "LCSC": "C25804"}}],
     "nets": {"VIN": ["J1.1", "R1.1"]}, "unused": ["U1.7"], "power_flag_nets": ["VIN", "GND"],
     "board": {"outline_mm": [100, 100, 150, 140], "rules": {...}, "netclasses": [...], "gnd_net": "GND",
               "net_currents_a": {"*VIN_12V": 5}},
     "symbol_libs": {"My_Parts": "path/to/My_Parts.kicad_sym"}}

``symbol_libs`` names the design's own symbol libraries, for parts KiCad's libraries lack; a ``lib_id`` then uses the
name (``My_Parts:CN3791``). Paths are relative to the working directory.

``board.pours`` ([{"net": "VBUS", "rect": [x0, y0, x1, y1], "layer": "F.Cu"}]) fills a rectangle with a net's copper,
over the ground pour: the way to carry amperes into fine-pitch pads that a wide track cannot enter. A poured net's
tracks are held to 0.3 mm. ``board.rules.hole_clearance`` overrides KiCad's 0.25 mm hole-to-copper rule.

``board.net_currents_a`` (amperes by net name or KiCad pattern) adds a net class per current, wide enough by IPC-2221 for a
10 C rise, before routing; after routing the narrowest track on each of those nets is checked (``trace_capacity``).
An explicit net class with the same pattern wins over the generated one.

Each stage stops at the first failed check and says so. A part with ``pcb_xy`` stays where the design puts it; a part
without one is placed by ``_pcbnew_helpers/place_free_footprints.py`` (by connectivity, decoupling capacitors beside
their IC's supply pin, clear of every other courtyard), optionally steered by ``board.placement_hints``
(``{"C3": ["U1"]}`` to sit near a part, or ``{"U2": [x0, y0, x1, y1]}`` for a region).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import kicad_component_board as kb
from .routing_engine import RoutingError, resolve_kicad_python, route_pcb

HELPER = Path(__file__).resolve().parent / "_pcbnew_helpers" / "build_component_board.py"
PLACER = Path(__file__).resolve().parent / "_pcbnew_helpers" / "place_free_footprints.py"
POUR_TRACK_MM = 0.3
DEFAULT_RULES = {"clearance": 0.15, "track": 0.2, "min_track": 0.2, "via_d": 0.6, "via_drill": 0.3, "edge_clearance": 0.3}


def design_from_json(spec: dict[str, Any]) -> kb.Design:
    for name, path in (spec.get("symbol_libs") or {}).items():
        kb.register_symbol_library(name, path)
    for name, path in (spec.get("footprint_libs") or {}).items():
        kb.register_footprint_library(name, path)
    parts = [kb.Part(ref=p["ref"], lib_id=p["lib_id"], value=str(p.get("value", "")), footprint=p.get("footprint", ""),
                     sch_xy=tuple(p.get("sch_xy") or (0, 0)), pcb_xy=tuple(p["pcb_xy"]) if p.get("pcb_xy") else None,
                     pcb_rot=float(p.get("pcb_rot", 0)), fields=dict(p.get("fields") or {}))
             for p in spec["parts"]]
    return kb.Design(name=spec["name"], title=spec.get("title", spec["name"]), parts=parts, nets=dict(spec["nets"]),
                     unused=list(spec.get("unused") or []), power_flag_nets=list(spec.get("power_flag_nets") or []),
                     paper=spec.get("paper", "A3"), revision=spec.get("revision", "A"))


def _lib_tables(out: Path, design: kb.Design) -> None:
    syms = sorted({p.lib_id.split(":")[0] for p in design.parts} | {"power"})
    fps = sorted({p.footprint.split(":")[0] for p in design.parts if p.footprint})
    (out / "sym-lib-table").write_text("(sym_lib_table\n  (version 7)\n" + "".join(
        f'  (lib (name "{n}")(type "KiCad")(uri "{kb.library_path(n)}")(options "")(descr ""))\n' for n in syms) + ")\n")
    (out / "fp-lib-table").write_text("(fp_lib_table\n  (version 7)\n" + "".join(
        f'  (lib (name "{n}")(type "KiCad")(uri "{kb.footprint_library_dir(n)}")(options "")(descr ""))\n' for n in fps) + ")\n")


def _pcbnew(*args: str) -> str:
    python = resolve_kicad_python() or "/usr/bin/python3"
    run = subprocess.run([python, str(HELPER), *args], capture_output=True, text=True, timeout=600)
    if run.returncode != 0:
        raise RuntimeError(f"pcbnew helper failed: {run.stderr[-1500:]}")
    return run.stdout


_SUPPLY_PIN_NAME = re.compile(
    r"^(?:[ADPI]?V(?:CC|DD|IN|OUT|BUS|BAT|SYS|REG|CORE|CAP|G)(?:_?(?:IN|OUT|IO|ANA|DIG|CORE|\d))?|V[+-]|BAT|3V3|3\.3V|5V|1V8|1\.8V)$",
    re.I,
)


def _non_supply_ic_pads(design: kb.Design) -> set[tuple[str, str]]:
    """IC pins whose schematic electrical type is signal/control (input, output, bidirectional, etc.), not supply,
    unless the pin name itself explicitly names a supply/battery pin. Prevents control straps tied to a rail (such as
    /SHDN, DIR, EN) or crystal/reset pins from triggering decoupling-capacitor distance warnings."""
    skip: set[tuple[str, str]] = set()
    for part in design.parts:
        if not re.match(r"^(U|IC)\d", part.ref):
            continue
        try:
            pins = kb.symbol_pins(kb.library_symbol(part.lib_id))
        except (KeyError, FileNotFoundError):
            continue
        for pin in pins:
            if pin.etype in ("power_in", "power_out", "passive", "unspecified"):
                continue
            if _SUPPLY_PIN_NAME.match(pin.name.strip()):
                continue
            skip.add((part.ref, str(pin.number)))
    return skip


def decoupling_report(board_path: Path, max_mm: float = 5.0, *, design: kb.Design | None = None) -> dict[str, Any] | None:
    """Nearest 1 uF-or-smaller capacitor to every IC supply pad (pcbnew). Over ``max_mm`` is HS's rule of thumb, not a
    datasheet figure: makers ask for the capacitor 'as close as possible' to the pin. When ``design`` is given, signal
    and control pins tied to a supply rail are excluded using the schematic symbol's pin types."""
    python = resolve_kicad_python() or "/usr/bin/python3"
    run = subprocess.run([python, str(HELPER.parent / "decoupling_report.py"), str(board_path), "--max-mm", str(max_mm)],
                         capture_output=True, text=True, timeout=300)
    if run.returncode != 0:
        return None
    report = json.loads(run.stdout)
    if design is not None and report and "pads" in report:
        skip = _non_supply_ic_pads(design)
        if skip:
            report["pads"] = [r for r in report["pads"] if (r["ic"], str(r["pad"])) not in skip]
    return report


def clear_silk_labels(board_path: Path, refs: tuple[str, ...] = ()) -> dict[str, Any] | None:
    """Move reference labels that sit on copper, another part's outline or the board edge to a clear spot beside their part
    (pcbnew, in place); only label text moves. ``refs`` limits it to those parts."""
    python = resolve_kicad_python() or "/usr/bin/python3"
    run = subprocess.run([python, str(HELPER.parent / "clear_silk_labels.py"), str(board_path), *refs], capture_output=True, text=True, timeout=300)
    if run.returncode != 0:
        return None
    return json.loads(run.stdout)


def _place_free(board_path: Path, locked: list[str], hints: dict[str, Any] | None,
                currents: dict[str, float] | None = None) -> dict[str, Any]:
    """Run the placer on the built board in place; the design's own positions are locked."""
    python = resolve_kicad_python() or "/usr/bin/python3"
    out = board_path.with_name("free_placed.kicad_pcb")
    argv = [python, str(PLACER), str(board_path), str(out), "--locked", ",".join(locked)]
    if hints:
        hints_path = board_path.with_name("placement_hints.json")
        hints_path.write_text(json.dumps(hints))
        argv += ["--hints", str(hints_path)]
    if currents:
        currents_path = board_path.with_name("placement_currents.json")
        currents_path.write_text(json.dumps(currents))
        argv += ["--currents", str(currents_path)]
    run = subprocess.run(argv, capture_output=True, text=True, timeout=900)
    if run.returncode != 0:
        raise RuntimeError(f"placer failed: {run.stderr[-1500:]}")
    report_path = Path(str(out) + ".placement.json")
    report = json.loads(report_path.read_text()) if report_path.is_file() else {}
    out.replace(board_path)
    for tmp in (report_path, board_path.with_name("placement_hints.json"), board_path.with_name("placement_currents.json")):
        tmp.unlink(missing_ok=True)
    return {"placed_by_hs": sorted(report.get("placed") or []), "decoupling": report.get("decoupling"), "locked": locked,
            "power_net_span_mm": report.get("power_net_span_mm") or {}}


def _netname(readback: dict, plain: str) -> str:
    return next(n for n in readback["nets"] if kb._plain(n) == plain)


def schematic_stage(design: kb.Design, out: Path, symbol_uuids: dict[str, str] | None = None) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    _lib_tables(out, design)
    coverage = kb.pin_coverage(design)
    if not coverage["pass"]:
        return {"ok": False, "stage": "schematic", "coverage": coverage,
                "problems": ["pin coverage: " + json.dumps({k: coverage[k] for k in ("unknown_endpoints", "on_several_nets",
                                                                                      "pins_neither_connected_nor_declared_unused")})]}
    sch = out / f"{design.name}.kicad_sch"
    kb.write_schematic(design, sch, symbol_uuids)
    readback = kb.schematic_netlist(sch)
    parity = kb.netlist_parity(design, readback)
    erc = kb.run_erc(sch, out)
    problems = ([] if parity["pass"] else [f"KiCad read-back differs from the design: {parity}"]) + \
               [f"ERC {v['severity']}: {v['type']}: {v['description']}" for v in erc["violations"] if v["severity"] == "error"]
    return {"ok": not problems, "stage": "schematic", "schematic": str(sch), "readback": readback,
            "coverage": {"pins": coverage["pins_total"], "pass": True}, "parity": parity,
            "erc": {"errors": erc["errors"], "warnings": erc["warnings"]}, "problems": problems}


def current_netclasses(board: dict[str, Any], rules: dict[str, Any]) -> list[dict[str, Any]]:
    """The design's own net classes, plus one per stated current that no explicit class already covers."""
    from . import trace_capacity

    explicit = list(board.get("netclasses") or [])
    taken = {p for nc in explicit for p in nc.get("patterns", [])}
    generated = trace_capacity.netclasses_for_currents(board.get("net_currents_a") or {}, min_track_mm=float(rules.get("track", 0.2)),
                                                       clearance_mm=max(0.2, float(rules.get("clearance", 0.15))))
    poured = {str(p["net"]).lstrip("/") for p in board.get("pours") or []}
    for nc in generated:  # a poured net's current is carried by the pour; its tracks only tie pads in, and a track as
        if any(pat.lstrip("*/") in poured for pat in nc["patterns"]):  # wide as the current asks cannot enter fine pads
            nc.update(track=min(float(nc["track"]), POUR_TRACK_MM), via_d=0.8, via_drill=0.4,
                      basis=nc.get("basis", "") + f"; the net has a pour, so tracks are held to {POUR_TRACK_MM} mm")
    return explicit + [nc for nc in generated if not set(nc["patterns"]) & taken]


def pour_zones(board: dict[str, Any], readback: dict) -> list[dict[str, Any]]:
    """``board.pours`` ([{"net", "rect": [x0, y0, x1, y1], "layer"}]) as zones that win over the ground pour."""
    zones = []
    for n, pour in enumerate(board.get("pours") or []):
        x0, y0, x1, y1 = pour["rect"]
        zones.append({"net": _netname(readback, str(pour["net"]).lstrip("/")), "layer": pour.get("layer", "F.Cu"),
                      "polygon": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "priority": 2, "clearance": 0.25,
                      "solid_pads": True, "name": f"{pour['net']} pour {n + 1}"})
    return zones


def _trace_current(pcb: Path | str, board: dict[str, Any]) -> dict[str, Any] | None:
    if not board.get("net_currents_a"):
        return None
    from . import trace_capacity

    report = trace_capacity.check_routed(Path(pcb), board["net_currents_a"])
    poured = {str(p["net"]).lstrip("/") for p in board.get("pours") or []}
    widths = trace_capacity.pour_widths(Path(pcb)) if poured else None
    report["pours"] = widths
    for finding in report["findings"]:  # a poured net's tracks only tie pads in: judge the pour, when it can be measured
        net = str(finding.get("net", ""))
        if net.lstrip("/") not in poured:
            continue
        amps = float(next(a for pat, a in board["net_currents_a"].items() if pat.lstrip("*/") == net.lstrip("/")))
        width = ((widths or {}).get(net) or {}).get("pour_min_mm")
        if width is None:
            finding["message"] += (" The net has a pour, which could not be measured"
                                   + (" (shapely is not installed)." if widths is None else " (it joins fewer than two current-carrying parts)."))
            continue
        rise = trace_capacity.temperature_rise(amps, width, report["copper_um"], True)
        if rise <= report["max_rise_c"]:
            finding["severity"] = "info"
            finding["message"] = (f"{net}: carried by a pour whose narrowest width between the parts on the current path is "
                                  f"{width:g} mm ({rise:.0f} C rise at {amps:g} A); its 0.3 mm tracks only tie pads in. The last "
                                  f"{trace_capacity.ENTRY_MM:g} mm into each pad is not judged.")
        else:
            need = trace_capacity.width_for_current(amps, report["max_rise_c"], report["copper_um"])
            finding.update(rule="pour_too_narrow_for_current",
                           message=f"{net}: the pour narrows to {width:g} mm between the parts on the current path, which would "
                                   f"rise {rise:.0f} C at {amps:g} A; at least {need:.2f} mm keeps it under {report['max_rise_c']:g} C.")
    return report


def stitch_avoid_for_pours(pours: list[dict[str, Any]], gnd_net: str, *, via_d: float = 0.6) -> list[list[tuple[float, float]]]:
    """Expanded polygons around non-ground pours so ground stitching vias neither cut necks into power pours nor sit
    unconnected on a pour's layer."""
    avoid: list[list[tuple[float, float]]] = []
    for z in pours:
        if z.get("net") == gnd_net:
            continue
        poly = z.get("polygon") or []
        if not poly:
            continue
        pad = via_d / 2 + float(z.get("clearance", 0.25)) + 0.1
        xs = [float(p[0]) for p in poly]
        ys = [float(p[1]) for p in poly]
        x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
        avoid.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    return avoid


def pcb_stage(design: kb.Design, readback: dict, out: Path, board: dict[str, Any], *, route_timeout_s: int = 600,
              route_attempts: int = 6) -> dict[str, Any]:
    rules = {**DEFAULT_RULES, **(board.get("rules") or {})}
    outline = board["outline_mm"]
    free = [p.ref for p in design.parts if p.pcb_xy is None]
    if free:  # built at the board centre first; the placer then moves each one
        centre = ((outline[0] + outline[2]) / 2, (outline[1] + outline[3]) / 2)
        design = replace(design, parts=[replace(p, pcb_xy=centre) if p.pcb_xy is None else p for p in design.parts])
    spec = kb.pcb_spec(design, readback, outline_mm=outline, rules=rules, netclasses=current_netclasses(board, rules))
    gnd = _netname(readback, board.get("gnd_net", "GND")) if board.get("gnd_net", "GND") else None
    pours = pour_zones(board, readback)
    if gnd:
        x0, y0, x1, y1 = outline
        poly = [(x0 + 0.4, y0 + 0.4), (x1 - 0.4, y0 + 0.4), (x1 - 0.4, y1 - 0.4), (x0 + 0.4, y1 - 0.4)]
        spec["stitch"] = {"net": gnd, "pitch": 4.0, "d": 0.6, "drill": 0.3, "avoid": stitch_avoid_for_pours(pours, gnd)}
        spec["zones"] = [{"net": gnd, "layer": layer, "polygon": poly, "priority": 1, "clearance": 0.3, "solid_pads": True,
                          "name": f"GND {layer}"} for layer in ("F.Cu", "B.Cu")]
    spec["zones"] = list(spec.get("zones") or []) + pours
    spec_path = out / "pcb_spec.json"
    spec_path.write_text(json.dumps(spec, indent=1))
    # A Copper board from an earlier attempt outranks a KiCad 9 board wherever a design is judged, so it may not outlive it.
    shutil.rmtree(out / "copper", ignore_errors=True)
    placed = out / "placed.kicad_pcb"
    _pcbnew(str(spec_path), str(placed))
    placement = _place_free(placed, [p.ref for p in design.parts if p.ref not in free], board.get("placement_hints"),
                            board.get("net_currents_a")) if free else None
    routed_path = out / "routed.kicad_pcb"
    pcb = out / f"{design.name}.kicad_pcb"
    attempts = []
    routed, problems, drc, labels, router_error = None, [], None, None, None
    # FreeRouting differs between runs: on HS-BUS-A 5 of 14 attempts came back DRC-clean (2026-11-27), so keep the first
    # clean result of up to six
    for _ in range(max(1, route_attempts)):
        try:
            routed = route_pcb(placed.read_text(), timeout_s=route_timeout_s, max_passes=20,
                               project_text=placed.with_suffix(".kicad_pro").read_text())
        except RoutingError as exc:
            # A timeout or a crash. Another FreeRouting run on the same placement is no more likely to finish (the
            # 65-part I2C expander Pmod timed out twice at 600 s, 2026-12-13), so hand the placement to the next router.
            router_error = f"FreeRouting: {exc}"
            problems = problems + [router_error]
            break
        routed_path.write_text(routed.text)
        _pcbnew("--finish", str(spec_path), str(routed_path), str(pcb))
        labels = clear_silk_labels(pcb)
        drc = kb.run_drc(pcb, out)
        problems = [f"DRC {g}: {i['severity']}: {i['type']}: {'; '.join(w for w in i['where'] if w)}"
                    for g in ("violations", "unconnected_items", "schematic_parity") for i in drc[g]["items"] if i["severity"] == "error"]
        attempts.append(len(problems))
        if not problems:
            break
    routing_stats, krt = (routed.stats if routed is not None else None), None
    if problems:
        # Every FreeRouting attempt left errors: KiCadRoutingTools (MIT) next, with the board's net-class widths passed
        # explicitly (its autorouter caps power nets at 0.3 mm). Its board goes through the same finish, label and DRC steps,
        # and replaces the FreeRouting board only if it comes back with no DRC error.
        from . import krt_route
        widths = {pat: float(nc["track"]) for nc in spec.get("netclasses", []) for pat in nc.get("patterns", []) if nc.get("track")}
        krt_routed, krt_pcb = out / "krt_routed.kicad_pcb", out / "krt.kicad_pcb"
        try:
            krt = krt_route.route_with_krt(placed, krt_routed, power_widths=widths, rules=rules, timeout_s=route_timeout_s * 2)
            _pcbnew("--finish", str(spec_path), str(krt_routed), str(krt_pcb))
            krt_labels = clear_silk_labels(krt_pcb)
            krt_drc = kb.run_drc(krt_pcb, out)
            krt_problems = [f"DRC {g}: {i['severity']}: {i['type']}: {'; '.join(w for w in i['where'] if w)}"
                            for g in ("violations", "unconnected_items", "schematic_parity") for i in krt_drc[g]["items"] if i["severity"] == "error"]
            krt["drc_problems"] = len(krt_problems)
            attempts.append(len(krt_problems))
            if not krt_problems:
                shutil.move(str(krt_pcb), str(pcb))
                problems, drc, labels = [], krt_drc, krt_labels
                routing_stats = {"engine": "KiCadRoutingTools", "seconds": krt["seconds"], "power_widths_mm": krt["power_widths_mm"]}
        except (krt_route.KrtRouteError, subprocess.SubprocessError) as exc:
            krt = {"complete": False, "error": str(exc)}
        for tmp in (krt_routed, krt_pcb, krt_routed.with_suffix(".kicad_pro"), krt_pcb.with_suffix(".kicad_pro")):
            tmp.unlink(missing_ok=True)
    copper = None
    if problems:
        # FreeRouting and KiCadRoutingTools both left errors: hand the same placement to Copper (copper-kicad-mcp, MIT) when it is
        # configured. Its result is a KiCad 10 board, judged by KiCad 10's DRC; the KiCad 9 board above is kept.
        from . import copper_route
        try:
            copper = copper_route.route_with_copper(placed, out / "copper", pour_net=gnd)
        except copper_route.CopperRouteError as exc:
            copper = {"complete": False, "error": str(exc)}
    for tmp in (placed, routed_path, placed.with_suffix(".kicad_pro"), placed.with_suffix(".kicad_prl"), spec_path):
        tmp.unlink(missing_ok=True)
    if copper and copper.get("complete"):
        return {"ok": True, "stage": "pcb", "pcb": copper["routed_board"], "kicad_format": "KiCad 10", "router": copper["router"],
                "placement": placement, "route_attempts": attempts, "router_error": router_error, "freerouting_board": str(pcb),
                "drc": {"errors": copper["drc_errors"], "unconnected": copper["drc_unconnected"], "warnings": copper["drc_warnings"]},
                "problems": [], "copper": {k: v for k, v in copper.items() if k not in ("rounds", "elegance")},
                "trace_current": _trace_current(copper["routed_board"], board),
                "note": (f"FreeRouting left DRC errors in all {len(attempts)} attempts; Copper routed the same placement clean. "
                         "Its board is KiCad 10: export fabrication files with a KiCad 10 kicad-cli.")}
    if drc is None:
        # no router produced a board to judge
        return {"ok": False, "stage": "pcb", "pcb": None, "routing": None, "placement": placement, "krt": krt,
                "copper": copper, "route_attempts": attempts, "router_error": router_error, "problems": problems,
                "note": "No router finished this placement: FreeRouting stopped, and KiCadRoutingTools and Copper did not "
                        "produce a DRC-clean board."}
    decoupling = decoupling_report(pcb, design=design)
    far = [r for r in (decoupling or {}).get("pads", []) if r["over_limit"]]
    trace_current = _trace_current(pcb, board)
    return {"ok": not problems, "stage": "pcb", "pcb": str(pcb), "routing": routing_stats, "placement": placement,
            "krt": krt, "copper": copper, "decoupling": decoupling, "trace_current": trace_current, "silk_labels": labels,
            "trace_current_warnings": [f["message"] for f in (trace_current or {}).get("findings", []) if f["severity"] == "warning"],
            # HS's rule of thumb, as with decoupling: a current-carrying node spread over more than 10 mm is a long loop
            "power_loop_warnings": [f"{net}: its pads are spread over {span} mm; keep a current-carrying node's parts together"
                                    for net, span in ((placement or {}).get("power_net_span_mm") or {}).items() if span > 10],
            "decoupling_warnings": [f"{r['ic']} pad {r['pad']} ({r['net']}): nearest capacitor {r['nearest_cap']} is {r['distance_mm']} mm away"
                                    for r in far],
            "route_attempts": attempts, "router_error": router_error,
            "drc": {g: {"errors": drc[g]["errors"], "warnings": drc[g]["warnings"]} for g in ("violations", "unconnected_items", "schematic_parity")},
            "drc_warnings": [f"{i['type']}: {'; '.join(w for w in i['where'] if w)}" for g in ("violations",) for i in drc[g]["items"]
                             if i["severity"] == "warning"],
            "problems": problems,
            "note": "FreeRouting varies between runs; the stage re-routes up to route_attempts times and reports each "
                    "attempt's DRC error count."}


def fab_stage(design: kb.Design, out: Path, models_dir: str | None = None, *, pcb: Path | None = None,
              pcb_cli: list[str] | None = None) -> dict[str, Any]:
    """Fabrication files for the board that passed DRC: ``pcb`` (default ``<out>/<name>.kicad_pcb``), exported with
    ``pcb_cli`` (default the local KiCad 9 kicad-cli). The schematic exports always use the local kicad-cli."""
    out = Path(out).resolve()
    pcb, sch = Path(pcb).resolve() if pcb else out / f"{design.name}.kicad_pcb", out / f"{design.name}.kicad_sch"
    fab = out / "fab"
    if fab.exists():
        shutil.rmtree(fab)
    gerbers = fab / "gerbers"
    gerbers.mkdir(parents=True)

    def cli(*args: str, board: bool = False) -> None:
        cmd = [*(pcb_cli if board and pcb_cli else [kb.kicad_cli()]), *args]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if run.returncode != 0:
            raise RuntimeError(f"kicad-cli {' '.join(args[:3])} failed: {run.stderr[-800:]}")

    cli("pcb", "export", "gerbers", "--layers", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
        "--subtract-soldermask", "-o", str(gerbers) + "/", str(pcb), board=True)
    cli("pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th", "-o", str(gerbers) + "/", str(pcb), board=True)
    shutil.make_archive(str(fab / f"{design.name}_gerbers"), "zip", gerbers)
    cli("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-fp-th",
        "-o", str(fab / f"{design.name}_pos.csv"), str(pcb), board=True)
    cli("sch", "export", "bom", "--fields", "Reference,Value,Footprint,MPN,LCSC,${QUANTITY}",
        "--labels", "Refs,Value,Footprint,MPN,LCSC,Qty", "--group-by", "Value,Footprint,MPN,LCSC",
        "-o", str(fab / f"{design.name}_bom.csv"), str(sch))
    cli("sch", "export", "pdf", "-o", str(fab / f"{design.name}_schematic.pdf"), str(sch))
    models = models_dir or os.environ.get("KICAD9_3DMODEL_DIR")
    render = fab / f"{design.name}_iso.png"
    cli("pcb", "render", *(["-D", f"KICAD9_3DMODEL_DIR={models}"] if models and not pcb_cli else []), "--output", str(render),
        "--quality", "high", "--rotate", "'-40,0,-25'", "--perspective", "--width", "1600", "--height", "1000", str(pcb), board=True)
    zip_path = fab / f"{design.name}_gerbers.zip"
    return {"ok": True, "stage": "fab", "pcb": str(pcb), "files": sorted(str(p.relative_to(out)) for p in fab.rglob("*") if p.is_file()),
            "gerbers_zip_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(), "render": str(render), "problems": []}


def run(spec: dict[str, Any], out: Path, *, stages: tuple[str, ...] = ("schematic", "pcb", "fab")) -> dict[str, Any]:
    design = design_from_json(spec)
    result: dict[str, Any] = {"design": design.name, "stages": {}}
    sch = schematic_stage(design, out)
    readback = sch.pop("readback", None)
    result["stages"]["schematic"] = sch
    if not sch["ok"] or "pcb" not in stages:
        return {**result, "ok": sch["ok"], "problems": sch["problems"]}
    pcb = pcb_stage(design, readback, out, spec["board"])
    result["stages"]["pcb"] = pcb
    if not pcb["ok"] or "fab" not in stages:
        return {**result, "ok": pcb["ok"], "problems": pcb["problems"]}
    if pcb.get("kicad_format") == "KiCad 10":
        # Copper's board passed DRC, not the KiCad 9 board FreeRouting left behind: export that one, with KiCad 10
        from .copper_route import kicad10_cli
        board = Path(pcb["pcb"]).resolve()
        fab = fab_stage(design, out, pcb=board, pcb_cli=kicad10_cli(Path(out), board.parent))
    else:
        fab = fab_stage(design, out)
    result["stages"]["fab"] = fab
    return {**result, "ok": True, "problems": []}
