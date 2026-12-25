"""One truth for the holes of a design: the drilling sheet, the 3D model, the parts list and the guide are held against each other after every change.

``design/drilling.json``::

    {"schema": "hs.drilling.v1", "of": "BOX-1", "holes": [
        {"for": "BAN-1", "what": "red banana socket", "face": "front", "across_mm": -40, "up_mm": 20, "d_mm": 8}]}

``of`` is the line of the parts list that is drilled, ``for`` the line that goes into the hole. ``face`` is front (-y in the model), back, left (-x), right,
floor or lid. ``across_mm`` is counted from the middle of the face, to the right as one looks AT that face from outside; ``up_mm`` from its bottom edge. On floor
and lid one looks from above, front edge below: ``across_mm`` to the right, ``up_mm`` to the back, both from the middle.

The guide does not say these figures a second time: its table is made from the sheet and stands between two marks (``hs-job holes`` writes it). Only files of
known form are compared; nothing here reads sentences. An agent moved seven holes by up to 17 mm in one of them and HS said nothing (25 Dec 2026).
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

FILE, SCHEMA = "drilling.json", "hs.drilling.v1"
OPEN, CLOSE = "<!--hs:drilling-->", "<!--/hs:drilling-->"
FACES = {"front": ("y", 0), "back": ("y", 1), "left": ("x", 0), "right": ("x", 1), "floor": ("z", 0), "lid": ("z", 1)}
OFF_MM, WIDE_MM, WALL_MM = 1.0, 0.5, 6.0


class BadSheet(ValueError):
    """What is wrong with the sheet's form, in words."""


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 5000


def checked(sheet: Any) -> dict[str, Any]:
    if not isinstance(sheet, dict) or not isinstance(sheet.get("holes"), list) or not str(sheet.get("of") or "").strip():
        raise BadSheet(f"{FILE} needs `of`, the line of the parts list that is drilled, and `holes`, a list")
    for i, h in enumerate(sheet["holes"], 1):
        if not isinstance(h, dict) or h.get("face") not in FACES or not all(_number(h.get(k)) for k in ("across_mm", "up_mm", "d_mm")) or h["d_mm"] <= 0:
            raise BadSheet(f"hole {i} needs `face` ({', '.join(FACES)}) and the numbers `across_mm`, `up_mm` and `d_mm`")
    return sheet


def place(h: dict[str, Any], box: list[float]) -> dict[str, float]:
    """Where a hole of the sheet stands in the model, for the two directions that count."""
    middle = [(box[i] + box[i + 3]) / 2 for i in range(3)]
    across, up = float(h["across_mm"]), float(h["up_mm"])
    if h["face"] in ("floor", "lid"):
        return {"x": middle[0] + across, "y": middle[1] + up}
    if h["face"] in ("front", "back"):
        return {"x": middle[0] + (across if h["face"] == "front" else -across), "z": box[2] + up}
    return {"y": middle[1] + (across if h["face"] == "right" else -across), "z": box[2] + up}


def _says(h: dict[str, Any], bom: dict[str, dict[str, Any]]) -> str:
    return str(h.get("what") or bom.get(str(h.get("for")), {}).get("item") or h.get("for") or "a hole").split(",")[0]


def _at(face: str, across: float, up: float) -> str:
    side = "in the middle" if abs(across) < 0.05 else f"{abs(across):g} mm {'right' if across > 0 else 'left'}"
    return f"{side}, {f'{abs(up):g} mm to the ' + ('back' if up >= 0 else 'front') if face in ('floor', 'lid') else f'{up:g} mm up'}"


def table(sheet: dict[str, Any], bom: Any = None) -> str:
    """The guide's table, made from the sheet."""
    lines = {str(b.get("part_number")): b for b in bom or [] if isinstance(b, dict)}
    rows = ["| Face | Hole | Across from its middle, seen from outside | Up from its bottom edge |", "|---|---|---|---|"]
    for h in sheet["holes"]:
        across, up = _at(h["face"], float(h["across_mm"]), float(h["up_mm"])).split(", ")
        rows.append(f"| {h['face'].capitalize()} | {h['d_mm']:g} mm, {_says(h, lines)} | {across} | {up.removesuffix(' up')} |")
    return "\n".join(rows)


def _solids_of(line: str, bodies: list[dict[str, Any]], sidecar: dict[str, Any]) -> list[dict[str, Any]]:
    import re

    labels = {str(p.get("label") or p.get("name")) for p in sidecar.get("parts") or [] if isinstance(p, dict) and str(p.get("bom")) == line}
    return [b for b in bodies if any(q in labels or re.sub(r"-\d+$", "", q) in labels for q in re.sub(r"[#~]\d+$", "", b["body"]).split("/"))]


def _through_walls(solids: list[dict[str, Any]]) -> tuple[list[float], list[dict[str, Any]]]:
    """(the outside box of the thing, its holes that open on an outer face, each with that face)."""
    box = [min(b["box"][i] for b in solids) for i in range(3)] + [max(b["box"][i] for b in solids) for i in range(3, 6)]
    out = []
    for b in solids:
        for h in b["holes"]:
            for face, (axis, end) in FACES.items():
                i = "xyz".index(axis)
                if h["axis"] == axis and abs((h["to"] if end else h["from"]) - box[i + 3 * end]) < 0.6 and h["to"] - h["from"] < 3 * WALL_MM:
                    out.append({"face": face, "d": h["d"], **{"xyz"[k]: v for k, v in enumerate(h["at"]) if v is not None}})
    return box, out


def compare(sheet: dict[str, Any] | None, bodies: list[dict[str, Any]], sidecar: dict[str, Any], bom: Any, guide: str = "") -> dict[str, Any]:
    """{"wrong": [...], "open": [...], "holes": n, "says"}: ``wrong`` where two of the papers contradict each other, ``open`` where there is nothing to compare."""
    lines = {str(b.get("part_number")): b for b in bom or [] if isinstance(b, dict) and b.get("part_number")}
    out: dict[str, Any] = {"wrong": [], "open": [], "holes": 0}
    if sheet is None:
        drilled = [(line, n) for line in lines if (own := _solids_of(line, bodies, sidecar)) and (n := sum(h["face"] not in ("lid", "floor") for h in _through_walls(own)[1])) >= 2]
        if drilled:
            line, n = max(drilled, key=lambda x: x[1])
            out["holes"] = n
            out["open"].append(f"the model has {n} holes in the walls of {line}, and there is no drilling sheet of known form (design/{FILE}): nobody has held the guide's holes against them")
        return out
    try:
        checked(sheet)
    except BadSheet as exc:
        return {**out, "wrong": [f"The drilling sheet cannot be used: {exc}"]}
    line = str(sheet["of"])
    if line not in lines:
        out["wrong"].append(f"The drilling sheet is for {line}, which is not in the parts list")
    if not (own := _solids_of(line, bodies, sidecar)):
        return {**out, "open": [f"the model shows nothing that is {line}, so its holes were not compared"]}
    box, holes = _through_walls(own)
    left = list(holes)
    for h in sheet["holes"]:
        name, there = _says(h, lines), place(h, box)
        out["holes"] += 1
        if h.get("for") and str(h["for"]) not in lines:
            out["wrong"].append(f"The hole for {h['for']} in the {h['face']}: no such line in the parts list")
        asks = lines.get(str(h.get("for")), {}).get("hole_mm")
        if _number(asks) and abs(float(asks) - float(h["d_mm"])) > WIDE_MM:
            out["wrong"].append(f"{name}: the sheet drills {h['d_mm']:g} mm, its line in the parts list asks for {asks:g} mm")
        off = lambda m: max(abs(m[k] - v) for k, v in there.items())  # noqa: E731
        same = sorted((m for m in left if m["face"] == h["face"]), key=lambda m: (abs(m["d"] - h["d_mm"]) > WIDE_MM, off(m)))
        if not same or abs(same[0]["d"] - h["d_mm"]) > WIDE_MM and off(same[0]) > OFF_MM:
            out["wrong"].append(f"{name}: the sheet has a {h['d_mm']:g} mm hole in the {h['face']} ({_at(h['face'], h['across_mm'], h['up_mm'])}), the model has none there")
            continue
        m = same[0]
        left.remove(m)
        if abs(m["d"] - h["d_mm"]) > WIDE_MM:
            out["wrong"].append(f"{name}: the sheet drills {h['d_mm']:g} mm, the model shows {m['d']:g} mm")
        elif off(m) > OFF_MM:
            out["wrong"].append(f"{name}: the hole stands {off(m):.1f} mm elsewhere in the model than in the sheet ({h['face']}, {_at(h['face'], h['across_mm'], h['up_mm'])})")
    named = {h["face"] for h in sheet["holes"]}
    for m in left:
        if m["face"] in named and m["face"] != "lid" and m["d"] >= 2.9:
            out["wrong"].append(f"The model has a {m['d']:g} mm hole in the {m['face']} that the drilling sheet does not have")
    if OPEN in guide and CLOSE in guide:
        if guide.split(OPEN, 1)[1].split(CLOSE, 1)[0].split() != table(sheet, bom).split():
            out["wrong"].append("The guide's table of holes is not the one of the drilling sheet")
    else:
        out["open"].append("the guide has no table made from the drilling sheet, so whether it names the same holes is not known (hs-job holes writes it)")
    return out


def measure(step: Path, python: str) -> list[dict[str, Any]]:
    run = subprocess.run(["nice", "-n", "12", python, str(Path(__file__).with_name("step_holes.py")), str(step)], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": ""})
    if "{" not in run.stdout:
        raise RuntimeError(f"step_holes said no result: {((run.stderr or '').strip().splitlines() or ['nothing'])[-1][:300]}")
    return json.loads(run.stdout[run.stdout.index("{"):])["bodies"]


def read(design: Path) -> dict[str, Any] | None:
    at = design / FILE
    if not at.is_file():
        return None
    try:
        got = json.loads(at.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except ValueError:
        return {}


def guide_of(design: Path) -> Path:
    return next((p for p in (design / "assembly.md", design / "GUIDE.md", design / "BUILD.md") if p.is_file()), design / "assembly.md")


def write_table(design: Path) -> str:
    """The table put between its marks in the guide; at its end where it has none yet. Returns what was done."""
    sheet = read(design)
    if sheet is None:
        raise BadSheet(f"there is no {FILE} in {design.name}/")
    checked(sheet)
    try:
        bom = json.loads((design / "machine.json").read_text(encoding="utf-8")).get("bom")
    except (OSError, ValueError, AttributeError):
        bom = None
    at = guide_of(design)
    text = at.read_text(encoding="utf-8") if at.is_file() else ""
    new = f"{OPEN}\n{table(sheet, bom)}\n{CLOSE}"
    if OPEN in text and CLOSE in text:
        head, rest = text.split(OPEN, 1)
        text = head + new + rest.split(CLOSE, 1)[1]
    else:
        text = text.rstrip() + f"\n\n## Holes\n\n{new}\n"
    at.write_text(text, encoding="utf-8")
    return f"{len(sheet['holes'])} holes stand in {at.name} as in {FILE}"
