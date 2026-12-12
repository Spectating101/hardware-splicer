"""Check a board design JSON before the pipeline runs it, with answers an author can act on.

``component_board_pipeline`` stops at the first thing it cannot build. An agent writing a design from a brief names
symbols, footprints and pin numbers from memory, so the first failures are almost always a library name that does not
exist or a pin that the symbol numbers differently. ``lint`` reports all of them at once, each with the nearest real
names or the symbol's actual pins, then runs the schematic stage (pin coverage, KiCad's read-back netlist, ERC).

    PYTHONPATH=src python -m hardware_splicer.design_lint design.json [--out DIR]

Parts without ``sch_xy`` are laid out on a grid, so an author need not place schematic symbols by hand.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import component_board_pipeline as cbp
from . import fet_switching_loss
from . import kicad_component_board as kb


def grid_schematic(spec: dict[str, Any], pitch: float = 38.1, columns: int = 6) -> dict[str, Any]:
    """The same design with every part that has no ``sch_xy`` put on a grid clear of the placed ones. A symbol larger
    than a grid cell (a 32-pin chip, a long connector) gets a cell as wide and as tall as its pins need, so its pins
    never land on a neighbour's."""
    parts, tall = [], []
    top = max((p["sch_xy"][1] for p in spec["parts"] if p.get("sch_xy")), default=0) + pitch
    x, column, row_top, row_height = 50.8 - pitch / 2, 0, top - pitch / 2, pitch
    for part in spec["parts"]:
        if not part.get("sch_xy"):
            if _unit_count(part.get("lib_id", "")) > 1:  # its units go in a column: below the grid, one column each
                tall.append(part)
                continue
            width, height = _cell(part.get("lib_id", ""), pitch)
            if column == columns:
                x, column, row_top, row_height = 50.8 - pitch / 2, 0, row_top + row_height, pitch
            row_height = max(row_height, height)
            part = {**part, "sch_xy": [round(x + width / 2, 2), None], "_row": row_top, "_height": height}
            x, column = x + width, column + 1
        parts.append(part)
    rows: dict[float, float] = {}
    for part in parts:
        if "_row" in part:
            rows[part["_row"]] = max(rows.get(part["_row"], pitch), part["_height"])
    y, row_y = top - pitch / 2, {}
    for row in sorted(rows):  # a tall symbol makes its whole row tall, and pushes the rows below it down
        row_y[row] = round(y + rows[row] / 2, 2)
        y += rows[row]
    parts = [{**{k: v for k, v in p.items() if k not in ("_row", "_height")}, "sch_xy": [p["sch_xy"][0], row_y[p["_row"]]]}
             if "_row" in p else p for p in parts]
    below = y + pitch / 2
    by_ref = {p["ref"]: {**p, "sch_xy": [50.8 + n * pitch, below]} for n, p in enumerate(tall)}
    order = [p["ref"] for p in spec["parts"]]
    return {**spec, "parts": sorted(parts + list(by_ref.values()), key=lambda p: order.index(p["ref"]))}


def _cell(lib_id: str, pitch: float, margin: float = 12.7) -> tuple[float, float]:
    """Width and height of the grid cell a symbol needs: its pins' extent plus room for the net labels, in whole
    100-mil pairs so the symbol's origin stays on the grid, and never less than one ``pitch``."""
    try:
        pins = kb.symbol_pins(kb.library_symbol(lib_id))
    except Exception:  # an unknown symbol is reported by the lint itself
        return pitch, pitch
    need = lambda reach: max(pitch, -(-(2 * (reach + margin)) // 5.08) * 5.08)
    return need(max((abs(pin.x) for pin in pins), default=0.0)), need(max((abs(pin.y) for pin in pins), default=0.0))


def _unit_count(lib_id: str) -> int:
    try:
        return len(kb.symbol_units(kb.symbol_pins(kb.library_symbol(lib_id))))
    except Exception:  # an unknown symbol is reported by the lint itself
        return 1


def _near(name: str, names: list[str], n: int = 6) -> list[str]:
    low = {x.lower(): x for x in names}
    hits = difflib.get_close_matches(name.lower(), list(low), n=n, cutoff=0.5)
    hits += [k for k in low if name.lower() in k and k not in hits][: n - len(hits)]
    return [low[h] for h in hits]


def _symbol_problem(lib_id: str) -> str | None:
    lib, _, name = lib_id.partition(":")
    path = kb.library_path(lib)
    if not path.is_file():
        libs = sorted(p.stem for p in kb.symbol_dir().glob("*.kicad_sym")) + sorted(kb._EXTRA_LIBS)
        return f"symbol library '{lib}' does not exist; nearest: {_near(lib, libs)}"
    symbols = kb._library(lib)
    if name not in symbols:
        return f"symbol '{name}' is not in library '{lib}'; nearest there: {_near(name, list(symbols))}"
    return None


def _footprint_problem(footprint: str) -> str | None:
    lib, _, name = footprint.partition(":")
    folder = kb.footprint_dir() / f"{lib}.pretty"
    if not folder.is_dir():
        libs = sorted(p.stem for p in kb.footprint_dir().glob("*.pretty"))
        return f"footprint library '{lib}' does not exist; nearest: {_near(lib, libs)}"
    if not (folder / f"{name}.kicad_mod").is_file():
        return f"footprint '{name}' is not in '{lib}'; nearest there: {_near(name, sorted(p.stem for p in folder.glob('*.kicad_mod')))}"
    return None


def _pad_problem(footprint: str, pins: dict[str, str]) -> str | None:
    """Symbol pin numbers the footprint has no pad for: the part would be built with those pins unconnected."""
    lib, _, name = footprint.partition(":")
    text = (kb.footprint_dir() / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8")
    pads = set(re.findall(r'\(pad\s+"?([^"\s)]*)"?\s', text))
    missing = sorted(set(pins) - pads, key=lambda n: (len(n), n))
    if not missing:
        return None
    return (f"symbol pins {', '.join(f'{n}={pins[n]}' for n in missing)} have no pad in footprint '{name}' "
            f"(pads: {', '.join(sorted(pads - {''}, key=lambda n: (len(n), n)))}); use a symbol whose pin numbers match the package")


MAX_FILL = 0.45  # HS's rule of thumb for its own placer and a two-layer route, not a fabrication limit
MAX_FILL_PLACED = 0.65  # when the design fixes every part's position the placer is not used; the router is the judge


def courtyard_box(footprint: str) -> tuple[float, float, float, float] | None:
    """The footprint's courtyard (either side) as x0, y0, x1, y1 about its origin, from the library file."""
    lib, _, name = footprint.partition(":")
    tree = kb.parse_sexpr((kb.footprint_dir() / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8"))
    xs: list[float] = []
    ys: list[float] = []
    for node in tree:
        if not isinstance(node, list) or not str(node[0]).startswith("fp_"):
            continue
        layer = next((c for c in node if isinstance(c, list) and c and c[0] == "layer"), None)
        if not layer or not str(layer[1]).endswith(".CrtYd"):
            continue
        radius = 0.0
        points = [c for c in node if isinstance(c, list) and c and c[0] in ("start", "end", "center", "mid")]
        points += [xy for c in node if isinstance(c, list) and c and c[0] == "pts" for xy in c[1:] if isinstance(xy, list)]
        if node[0] == "fp_circle" and len(points) == 2:
            (_, cx, cy), (_, ex, ey) = points[0][:3], points[1][:3]
            radius = ((float(ex) - float(cx)) ** 2 + (float(ey) - float(cy)) ** 2) ** 0.5
            points = [points[0]]
        for point in points:
            xs += [float(point[1]) - radius, float(point[1]) + radius]
            ys += [float(point[2]) - radius, float(point[2]) + radius]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def board_edge_line(footprint: str) -> tuple[float, float, float, float] | None:
    """The line a footprint draws for the board edge (KiCad marks it with the text 'PCB Edge' on a drawing layer), as
    x0, y0, x1, y1 about the footprint's origin; None when the footprint has no such mark."""
    lib, _, name = footprint.partition(":")
    tree = kb.parse_sexpr((kb.footprint_dir() / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8"))
    kid = lambda node, tag: next((c for c in node if isinstance(c, list) and c and c[0] == tag), None)
    mark = next((n for n in tree if isinstance(n, list) and n and n[0] == "fp_text" and len(n) > 2
                 and re.search(r"(pcb|board)\s*edge", str(n[2]), re.I)), None)
    if mark is None or not kid(mark, "at"):
        return None
    tx, ty = float(kid(mark, "at")[1]), float(kid(mark, "at")[2])
    best: tuple[float, tuple[float, float, float, float]] | None = None
    for node in tree:
        if not isinstance(node, list) or not node or node[0] != "fp_line" or kid(node, "layer")[1] != kid(mark, "layer")[1]:
            continue
        x0, y0, x1, y1 = (float(v) for v in (*kid(node, "start")[1:3], *kid(node, "end")[1:3]))
        length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        if length < 2.0:
            continue
        away = abs((x1 - x0) * (y0 - ty) - (x0 - tx) * (y1 - y0)) / length
        if best is None or away < best[0]:
            best = (away, (x0, y0, x1, y1))
    return best[1] if best and best[0] <= 3.0 else None


def pad_points(footprint: str) -> list[tuple[str, float, float]]:
    """Each pad's number and centre about the footprint's origin."""
    lib, _, name = footprint.partition(":")
    tree = kb.parse_sexpr((kb.footprint_dir() / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8"))
    out = []
    for node in tree:
        if isinstance(node, list) and node and node[0] == "pad":
            at = next((c for c in node if isinstance(c, list) and c and c[0] == "at"), None)
            if at:
                out.append((str(node[1]), float(at[1]), float(at[2])))
    return out


def courtyard_mm(footprint: str) -> tuple[float, float] | None:
    """Width and height of the footprint's courtyard."""
    box = courtyard_box(footprint)
    return (box[2] - box[0], box[3] - box[1]) if box else None


def fixed_placement(spec: dict[str, Any], gap: float = 0.3, edge: float = 0.5) -> list[str]:
    """Problems with the positions the design fixes itself (``pcb_xy``, ``pcb_rot`` in quarter turns): a courtyard off
    the board or two courtyards closer than ``gap``. A part named in ``board.edge_parts`` (a right-angle connector) may
    hang over one side. Parts without a position are HS's to place and are not judged."""
    outline = (spec.get("board") or {}).get("outline_mm")
    boxes: dict[str, tuple[float, float, float, float]] = {}
    problems: list[str] = []
    for part in spec["parts"]:
        if not part.get("pcb_xy"):
            continue
        box = courtyard_box(part["footprint"])
        if not box:
            continue
        rot = float(part.get("pcb_rot", 0)) % 360
        if rot % 90:
            problems.append(f"{part['ref']}: pcb_rot {rot:g} is not a quarter turn")
            continue
        x0, y0, x1, y1 = box
        for _ in range(int(rot // 90)):  # KiCad turns anticlockwise on a board whose y axis points down
            x0, y0, x1, y1 = y0, -x1, y1, -x0
        x, y = part["pcb_xy"]
        boxes[part["ref"]] = (x + x0, y + y0, x + x1, y + y1)
        off = []
        for number, px, py in (pad_points(part["footprint"]) if outline else []):
            for _ in range(int(rot // 90)):
                px, py = py, -px
            if not (outline[0] <= x + px <= outline[2] and outline[1] <= y + py <= outline[3]):
                off.append(number)
        if off:
            problems.append(f"{part['ref']}: pad(s) {', '.join(sorted(set(off)))} lie outside the outline {outline}")
        line = board_edge_line(part["footprint"]) if outline else None
        if line:  # the footprint says where the board edge runs: a plug or socket set anywhere else cannot be mated
            ex0, ey0, ex1, ey1 = line
            for _ in range(int(rot // 90)):
                ex0, ey0, ex1, ey1 = ey0, -ex0, ey1, -ex1
            ex0, ey0, ex1, ey1 = x + ex0, y + ey0, x + ex1, y + ey1
            sides = ([outline[0], outline[2]] if abs(ex0 - ex1) < 1e-6 else []) + ([outline[1], outline[3]] if abs(ey0 - ey1) < 1e-6 else [])
            at = ex0 if abs(ex0 - ex1) < 1e-6 else ey0
            axis = "x" if abs(ex0 - ex1) < 1e-6 else "y"
            if not any(abs(at - side) <= edge for side in sides):
                problems.append(f"{part['ref']}: the footprint marks its board edge, which now runs along {axis} = {at:.2f}; that "
                                f"line must lie on a side of the outline {outline} (within {edge} mm) with the connector's "
                                f"mating end outside the board. Move or turn the part and name it in board.edge_parts.")
    for n, pour in enumerate((spec.get("board") or {}).get("pours") or [], start=1):
        rect = pour.get("rect") or []
        if str(pour.get("net", "")).lstrip("/") not in spec.get("nets", {}):
            problems.append(f"pour {n}: net {pour.get('net')!r} is not a net of the design")
        if pour.get("layer", "F.Cu") not in ("F.Cu", "B.Cu"):
            problems.append(f"pour {n}: layer must be F.Cu or B.Cu, not {pour.get('layer')!r}")
        if len(rect) != 4 or rect[0] >= rect[2] or rect[1] >= rect[3]:
            problems.append(f"pour {n}: rect must be [x0, y0, x1, y1] with x0 < x1 and y0 < y1")
        elif outline and (rect[0] < outline[0] + edge or rect[1] < outline[1] + edge or rect[2] > outline[2] - edge
                          or rect[3] > outline[3] - edge):
            problems.append(f"pour {n} ({pour.get('net')}): rect {rect} is not {edge} mm inside the outline {outline}")
    pours = [(n, p) for n, p in enumerate((spec.get("board") or {}).get("pours") or [], start=1) if len(p.get("rect") or []) == 4]
    for i, (n, a) in enumerate(pours):
        for m, b in pours[i + 1:]:
            ra, rb = a["rect"], b["rect"]
            if a.get("net") != b.get("net") and a.get("layer", "F.Cu") == b.get("layer", "F.Cu") \
                    and ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]:
                problems.append(f"pours {n} ({a.get('net')}) and {m} ({b.get('net')}) overlap on {a.get('layer', 'F.Cu')}")
    refs = list(boxes)
    overhang = set((spec.get("board") or {}).get("edge_parts") or [])
    for ref, (x0, y0, x1, y1) in boxes.items():
        if not outline:
            continue
        over = [x0 < outline[0] + edge, y0 < outline[1] + edge, x1 > outline[2] - edge, y1 > outline[3] - edge]
        if ref in overhang:  # an edge connector's body hangs over one side; its pads stay on the board (checked above)
            if not any(over):  # named as an edge part but set back from every side: a plug could not reach it
                problems.append(f"{ref}: an edge part must reach a side of the outline {outline} (its courtyard within "
                                f"{edge} mm of it, or over it); its courtyard is ({x0:.1f}, {y0:.1f}) to ({x1:.1f}, {y1:.1f})")
            elif sum(over) > 1:
                problems.append(f"{ref}: an edge part may cross one side of the outline {outline}; its courtyard is "
                                f"({x0:.1f}, {y0:.1f}) to ({x1:.1f}, {y1:.1f})")
        elif any(over):
            problems.append(f"{ref}: its courtyard ({x0:.1f}, {y0:.1f}) to ({x1:.1f}, {y1:.1f}) is not {edge} mm inside the "
                            f"outline {outline}")
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            ax0, ay0, ax1, ay1 = boxes[a]
            bx0, by0, bx1, by1 = boxes[b]
            if ax0 < bx1 + gap and bx0 < ax1 + gap and ay0 < by1 + gap and by0 < ay1 + gap:
                problems.append(f"{a} and {b}: courtyards overlap or are closer than {gap} mm "
                                f"({a} {ax0:.1f},{ay0:.1f}..{ax1:.1f},{ay1:.1f}; {b} {bx0:.1f},{by0:.1f}..{bx1:.1f},{by1:.1f})")
    return problems


def fit(spec: dict[str, Any]) -> dict[str, Any] | None:
    """Courtyard area of every part against the board outline; None when the design gives no outline. A part the design
    places counts only the part of its courtyard that is on the board (an edge connector hangs over the side). The limit
    is ``MAX_FILL`` while HS has parts to place, ``MAX_FILL_PLACED`` when the design places them all."""
    outline = (spec.get("board") or {}).get("outline_mm")
    if not outline:
        return None
    board = (outline[2] - outline[0]) * (outline[3] - outline[1])
    sizes = {p["ref"]: courtyard_mm(p["footprint"]) for p in spec["parts"]}
    area = 0.0
    for part in spec["parts"]:
        size = sizes[part["ref"]]
        if not size:
            continue
        box = courtyard_box(part["footprint"])
        rot = float(part.get("pcb_rot", 0)) % 360
        if part.get("pcb_xy") and not rot % 90:
            x0, y0, x1, y1 = box
            for _ in range(int(rot // 90)):
                x0, y0, x1, y1 = y0, -x1, y1, -x0
            x, y = part["pcb_xy"]
            w = min(x + x1, outline[2]) - max(x + x0, outline[0])
            h = min(y + y1, outline[3]) - max(y + y0, outline[1])
            area += max(w, 0.0) * max(h, 0.0)
        else:
            area += size[0] * size[1]
    placed = bool(spec["parts"]) and all(p.get("pcb_xy") for p in spec["parts"])
    largest = sorted(((r, s) for r, s in sizes.items() if s), key=lambda rs: -rs[1][0] * rs[1][1])[:8]
    return {"board_mm2": round(board), "parts_mm2": round(area), "fill": round(area / board, 2),
            "max_fill": MAX_FILL_PLACED if placed else MAX_FILL, "all_placed": placed,
            "largest": [f"{r} {w:.1f}x{h:.1f} mm" for r, (w, h) in largest]}


def lint(spec: dict[str, Any], out: Path | None = None) -> dict[str, Any]:
    problems: list[str] = []
    for key in ("name", "parts", "nets"):
        if key not in spec:
            problems.append(f"design has no '{key}'")
    if problems:
        return {"ok": False, "problems": problems}
    for name, path in (spec.get("symbol_libs") or {}).items():
        try:
            kb.register_symbol_library(name, path)
        except FileNotFoundError as exc:
            problems.append(str(exc))
    refs: dict[str, dict[str, str]] = {}
    for part in spec["parts"]:
        ref = part.get("ref", "?")
        if ref in refs:
            problems.append(f"{ref}: reference used twice")
        bad = _symbol_problem(part.get("lib_id", ""))
        if bad:
            problems.append(f"{ref}: {bad}")
            continue
        refs[ref] = {p.number: p.name for p in kb.symbol_pins(kb.library_symbol(part["lib_id"]))}
        if not part.get("footprint"):
            problems.append(f"{ref}: no footprint")
        elif bad := _footprint_problem(part["footprint"]) or _pad_problem(part["footprint"], refs[ref]):
            problems.append(f"{ref}: {bad}")
    wrong: dict[str, list[str]] = {}
    for net, ends in list(spec["nets"].items()) + [("(unused)", spec.get("unused") or [])]:
        for end in ends:
            ref, _, pin = end.partition(".")
            if ref not in refs:
                if not any(p.get("ref") == ref for p in spec["parts"]):
                    problems.append(f"net {net}: {end} names a part that is not in 'parts'")
            elif pin not in refs[ref]:
                wrong.setdefault(ref, []).append(f"{end} (net {net})")
    for ref, ends in wrong.items():
        pins = ", ".join(f"{n}={name}" for n, name in sorted(refs[ref].items(), key=lambda kv: (len(kv[0]), kv[0])))
        problems.append(f"{ref}: no such pin: {', '.join(ends)}. Endpoints use pin NUMBERS; this symbol has {pins}")
    if problems:
        return {"ok": False, "stage": "names", "problems": problems}
    with tempfile.TemporaryDirectory() as tmp:
        stage = cbp.schematic_stage(cbp.design_from_json(grid_schematic(spec)), Path(out or tmp))
    stage.pop("readback", None)
    result = {"ok": stage["ok"], "stage": "schematic", "problems": stage["problems"], "erc": stage.get("erc"),
              "pins": (stage.get("coverage") or {}).get("pins")}
    placed = fixed_placement(spec)
    if placed:
        result["ok"] = False
        result["problems"] = result["problems"] + placed
    room = fit(spec)
    if room:
        result["fit"] = room
        if room["fill"] > room["max_fill"]:
            result["ok"] = False
            result["problems"] = result["problems"] + [
                f"parts' courtyards cover {room['fill']:.0%} of the board ({room['parts_mm2']} of {room['board_mm2']} mm2); "
                f"over {room['max_fill']:.0%} HS cannot " + ("route them on two layers" if room["all_placed"] else "place and route them on one side "
                "(the limit is 65% when the design gives every part a pcb_xy)") + ". Choose smaller packages for the largest: "
                + ", ".join(room["largest"])]
    switching = fet_switching_loss.check_design(spec)
    if switching:
        result["switching_fets"] = switching
        bad = [r["message"] + (". " + "; ".join(r["notes"]) if r.get("notes") else "") for r in switching if r["verdict"] in ("over", "marginal", "error")]
        if bad:
            result["ok"] = False
            result["problems"] = result["problems"] + [
                b + ". Choose a part with less gate charge or a package with lower thermal resistance, or lower the frequency."
                if "not a part" not in b and "missing" not in b else b for b in bad]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("design")
    parser.add_argument("--out", help="keep the schematic and ERC report here")
    args = parser.parse_args(argv)
    result = lint(json.loads(Path(args.design).read_text()), Path(args.out) if args.out else None)
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
