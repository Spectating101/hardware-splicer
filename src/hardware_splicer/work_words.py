"""What an agent does in a project, said so that a person can follow it, and to which part or join it belongs.

An agent's plug (``work_agents``) hands over acts in one neutral form; which agent it was does not matter here:

    {"do": "text", "text"}                         it says something
    {"do": "step", "id", "what", "path"|"command"|"url"|"query"|"name", "says"}   it begins something. what: read write run open search tool help
    {"do": "done", "id", "ok", "out"}              that is over, with what it printed
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PICTURES, MODELS = (".png", ".jpg", ".jpeg"), (".glb", ".step", ".stp", ".stl")
_PAPERS = {"project.json": "the project's papers: parts, steps, prices", "machine.json": "the parts list and the connections", "splice.json": "the old devices and their joins", "notes.md": "its notes", "brief.md": "what was asked",
           "wiring.csv": "the wire list", "assembly.md": "the building guide", "request.txt": "what was asked"}
# in this order: the first that fits says it
_COMMANDS = (
    (r"kicad-cli\s+pcb\s+drc", "Having KiCad check the board"), (r"kicad-cli\s+sch\s+erc", "Having KiCad check the circuit"), (r"kicad-cli\s+(?:pcb|sch)\s+export", "Taking a drawing out of KiCad"), (r"kicad-cli|pcbnew|kiutils", "Working in KiCad"),
    (r"freerouting", "Laying the tracks of the board"), (r"\bblender\b", "Working in Blender"), (r"cadquery|cad-python|\bcq\b", "Drawing the solid parts"), (r"prusa-slicer", "Slicing a part for printing"),
    (r"\bngspice\b", "Simulating the circuit"), (r"arduino-cli\s+compile", "Compiling the program"), (r"arduino-cli", "Working on the program"), (r"qemu-system", "Running the program on a simulated board"),
    (r"hs-ask\s+look-over|before-buying", "Having every part held against its shop page"), (r"hs-ask\s+map|map-device", "Looking up what is inside a device"), (r"hs-ask\s+check|hs-job\s+(?:check|run)", "Asking HS to test it"),
    (r"hs-job\s+price|hs_price", "Looking for prices"), (r"hs-job\s+use\s+(\w+)|hs-job\s+tools", "Using one of HS's tools"), (r"hs-project\s+check", "Checking the project's papers"),
    (r"\b(?:curl|wget)\b", "Reading a page"), (r"\bpip\s+(?:install|download)\b", "Fetching a tool"), (r"\bgit\s+clone\b", "Fetching an open design"))
_TOOLS = {"hs_job_check": "Asking HS to test it", "hs_job_run": "Asking HS to test it", "hs_job_before_buying": "Having every part held against its shop page", "hs_job_map_device": "Looking up what is inside a device", "hs_splice_map": "Reading the map of an old device"}
_WORD = re.compile(r"[\w.+-]{3,}", re.U)
_COMMON = {"the", "and", "for", "with", "from", "out", "its", "one", "two", "small", "part", "parts", "board", "piece", "set", "old", "new", "used"}


def thing(rel: str) -> str:
    """A file by what it is to the person."""
    p = Path(rel)
    if p.name in _PAPERS:
        return _PAPERS[p.name]
    kind = next((what for ends, what in ((PICTURES, "the picture"), (MODELS, "the 3D model"), ((".kicad_pcb",), "the board"), ((".kicad_sch",), "the circuit drawing"), ((".ino", ".cpp", ".h"), "the program"), ((".py", ".sh"), "the script"),
                                          ((".md", ".txt", ".pdf"), "the page"), ((".csv", ".json"), "the table"), ((".svg", ".dxf"), "the drawing")) if p.suffix.lower() in ends), "the file")
    return f"{kind} {p.stem.replace('_', ' ')}"


def said_of(act: dict[str, Any], desk: Path) -> str:
    """One short sentence on a step that begins."""
    own = " ".join(str(act.get("says") or "").split()).rstrip(".")
    what = act.get("what")
    if what in ("read", "write"):
        at = str(act.get("path") or "")
        if at.startswith(str(desk)):
            named = thing(at)
        elif "splice_map" in at or "/maps/" in at:
            named = "the map of an old device"
        else:
            named = "HS's own pages" if "/docs/" in at else Path(at).name or "a file"
        return f"{'Reading' if what == 'read' else 'Writing'} {named}"
    if what == "run":
        command = str(act.get("command") or "")
        known = next((says for pattern, says in _COMMANDS if re.search(pattern, command)), "")
        return own or known or "Working in the folder"
    if what == "open":
        return f"Reading a page at {urlsplit(str(act.get('url'))).hostname or 'the web'}"
    if what == "search":
        return f"Looking on the web for {str(act.get('query') or '')[:120]}"
    if what == "tool":
        name = str(act.get("name") or "").split("__")[-1]
        return own or _TOOLS.get(name) or f"Using {name.removeprefix('hs_').replace('_', ' ')}"
    if what == "help":
        return own or "Giving a piece of the work to a helper"
    return own or "Working"


_FOUND = (
    (re.compile(r"Found (\d+) violations?", re.I), lambda n: f"KiCad finds {n} fault{'' if n == 1 else 's'} on the board" if n else "KiCad finds no fault on the board"),
    (re.compile(r"Found (\d+) unconnected items?", re.I), lambda n: f"KiCad finds {n} connection{'' if n == 1 else 's'} not laid yet" if n else ""),
    (re.compile(r"ERC messages: (\d+)", re.I), lambda n: f"KiCad finds {n} thing{'' if n == 1 else 's'} in the circuit" if n else "KiCad finds nothing wrong in the circuit"),
)


def findings(out: str) -> list[dict[str, Any]]:
    """What a program the agent ran found, where its words are known."""
    rows = []
    for pattern, says in _FOUND:
        if (m := pattern.search(out)) and (line := says(int(m[1]))):
            rows.append({"by_tool": "KiCad", "says": line, "faults": int(m[1])})
    return rows


def _json(at: Path) -> dict[str, Any]:
    try:
        said = json.loads(at.read_text(encoding="utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def parts_of(folder: Path) -> list[dict[str, Any]]:
    """[{name, ...}] from whichever parts list the design has."""
    rows = _json(folder / "design/project.json").get("parts") or _json(folder / "design/machine.json").get("bom") or []
    return [{**r, "name": str(r.get("name") or r.get("item") or r.get("part") or "")} for r in rows if isinstance(r, dict) and (r.get("name") or r.get("item") or r.get("part"))] if isinstance(rows, list) else []


def names_in(folder: Path) -> list[dict[str, str]]:
    """Everything of the design that can be pointed at: parts, old devices and joins, each by its name."""
    record = _json(folder / "splice.json")
    out = [{"kind": "part", "name": p["name"]} for p in parts_of(folder)]
    out += [{"kind": "device", "name": str(d["name"])} for d in record.get("devices") or [] if isinstance(d, dict) and d.get("name")]
    out += [{"kind": "part", "name": str(d["name"])} for key in ("made", "taken") for d in record.get(key) or [] if isinstance(d, dict) and d.get("name")]
    out += [{"kind": "join", "name": f"{j['a']} > {j['b']}", "a": str(j["a"]), "b": str(j["b"])} for j in record.get("joins") or [] if isinstance(j, dict) and j.get("a") and j.get("b")]
    return list({(r["kind"], r["name"]): r for r in out}.values())


def _words(text: str) -> set[str]:
    return {w for w in (m.lower().strip(".-+") for m in _WORD.findall(text)) if len(w) >= 3 and w not in _COMMON}


def about(text: str, names: list[dict[str, str]]) -> dict[str, str] | None:
    """The one thing of the design a sentence is about. None where no name stands in it, or where two fit equally well: never a guess."""
    low, words = text.lower(), _words(text)
    scored = []
    for row in names:
        name = row["name"].lower()
        if row["kind"] == "join":
            if row["a"].lower() in low and row["b"].lower() in low:
                scored.append((1000, row))
            continue
        head = re.split(r"[,(:]", name)[0].strip()
        if len(head) > 2 and head not in _COMMON and re.search(rf"(?<!\w){re.escape(head)}(?!\w)", low):
            scored.append((100 + len(head), row))
        elif (mine := _words(head)) and len(mine) > 1 and mine <= words:
            scored.append((len(mine), row))
    scored.sort(key=lambda s: -s[0])
    if not scored or len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return {k: scored[0][1][k] for k in ("kind", "name")}


_TOLD = {"qty": "how many", "unit_ntd": "the price", "price_ntd": "the price", "link": "the shop page", "from": "where it comes from", "note": "the note", "value": "the value", "size": "the size"}


def differs(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What changed in a parts list, a line for each part."""
    a, z = {p["name"]: p for p in before}, {p["name"]: p for p in after}
    rows = [{"says": f"Added to the parts: {n}", "about": {"kind": "part", "name": n}} for n in z if n not in a]
    rows += [{"says": f"Taken out of the parts: {n}", "about": {"kind": "part", "name": n}} for n in a if n not in z]
    for n in z:
        if n in a and (keys := [k for k in {**a[n], **z[n]} if a[n].get(k) != z[n].get(k)]):
            rows.append({"says": f"Changed for {n}: {', '.join(dict.fromkeys(_TOLD.get(k, k.replace('_', ' ')) for k in keys[:4]))}", "about": {"kind": "part", "name": n}})
    return rows
