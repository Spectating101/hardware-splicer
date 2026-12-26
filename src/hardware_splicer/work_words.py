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

from . import design_papers

PICTURES, MODELS = (".png", ".jpg", ".jpeg"), (".glb", ".step", ".stp", ".stl")
_PAPERS = {"project.json": "the project's papers: parts, steps, prices", "machine.json": "the parts list and the connections", "splice.json": "the old devices and their joins", "worth.json": "what it is worth: hours, finds, who wants it", "notes.md": "its notes", "brief.md": "what was asked",
           "wiring.csv": "the wire list", "assembly.md": "the building guide", "request.txt": "what was asked"}
# A command line is known by the programs it starts. In this order: the first that fits says it. (program, what it is doing in one word, the line)
_COMMANDS = (
    (r"kicad-cli\s+pcb\s+drc", "check", "Having KiCad check the board"), (r"kicad-cli\s+sch\s+erc", "check", "Having KiCad check the circuit"), (r"kicad-cli\s+(?:pcb|sch)\s+export", "draw", "Taking a drawing out of KiCad"),
    (r"hs-ask\s+look-over|hs-job\s+before-buying", "buy", "Holding every part against its shop page"), (r"hs-job\s+photo", "check", "Holding the 3D model against a photograph"), (r"hs-ask\s+map|hs-job\s+map-device", "learn", "Looking up what is inside a device"), (r"hs-ask\s+(?:check|judged)|hs-job\s+(?:check|run)", "check", "Asking HS to test it"),
    (r"hs-job\s+use\s+hs_price\w*|hs-job\s+price", "buy", "Looking for prices"), (r"hs-job\s+(?:use\s+)?hs_splice_map", "learn", "Reading the map of an old device"), (r"hs-job\s+(?:help|tools)|hs-ask\s+form", "learn", "Reading how HS wants a design written"),
    (r"hs-job\s+use", "calculate", "Working something out with HS's tools"), (r"hs-project\s+check", "check", "Checking the project's papers"),
    (r"kicad-cli|pcbnew", "draw", "Working on the circuit in KiCad"), (r"freerouting", "draw", "Laying the tracks of the board"), (r"blender", "draw", "Making a picture in Blender"), (r"prusa-slicer", "check", "Trying how a part prints"),
    (r"ngspice", "simulate", "Simulating the circuit"), (r"qemu-system-\w+|avr-harness", "simulate", "Running the program on a simulated board"), (r"arduino-cli\s+compile", "check", "Compiling the program"), (r"arduino-cli", "other", "Working on the program"),
    (r"cad-python", "draw", "Drawing the solid parts"), (r"mesh2cad|solidcraft", "draw", "Working on the 3D model"), (r"curl|wget", "search", "Reading a page on the web"), (r"pip3?\s+(?:install|download)|git\s+clone", "search", "Fetching something open"),
    (r"python3?", "calculate", "Working something out"), (r"cat|ls|head|tail|less|find|grep|rg|sed\s+-n|jq|wc|stat|file|tree|pdftotext", "look", "Looking through the project"))
_START = r"(?:^|[;&|(\n]\s*|\$\(\s*|\b(?:then|do|else|exec|nice|time|timeout\s+\S+|xargs)\s+)(?:\S*/)?(?:%s)(?![\w-])"
_KNOWN = tuple((re.compile(_START % program), doing, line) for program, doing, line in _COMMANDS)
_TOOLS = {"hs_job_check": ("check", "Asking HS to test it"), "hs_job_run": ("check", "Asking HS to test it"), "hs_job_before_buying": ("buy", "Holding every part against its shop page"), "hs_job_beside_photo": ("check", "Holding the 3D model against a photograph"), "hs_job_map_device": ("learn", "Looking up what is inside a device"),
          "hs_job_tools": ("learn", "Reading how HS wants a design written"), "hs_job_use": ("calculate", "Working something out with HS's tools"), "hs_splice_map": ("learn", "Reading the map of an old device")}
DOING = ("learn", "look", "search", "write", "draw", "calculate", "simulate", "check", "buy", "other")
_DRAWN = (".kicad_pcb", ".kicad_sch", ".svg", ".dxf", ".scad")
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


def _on(command: str, desk: Path) -> str | None:
    """The one file of the design a command names; None where it names none or several."""
    found = []
    for word in re.split(r"[\s'\"=;|&<>()]+", command):
        rel = word.removeprefix(str(desk) + "/").removeprefix("./")
        if "." in rel and not rel.startswith(("/", "-", "..")) and rel not in found and (desk / rel).is_file():
            found.append(rel)
    return found[0] if len(found) == 1 else None


def doing_of(act: dict[str, Any], desk: Path) -> dict[str, Any]:
    """What a step is, told by the program or tool that was started and the file it is on, never by the agent's sentence:
    {"doing": one of ``DOING``, "says": a line for the person, "on": the file of the design, or None}."""
    what, at = act.get("what"), str(act.get("path") or "")
    rel = at.removeprefix(str(desk) + "/") if at.startswith(str(desk) + "/") else at if at and not at.startswith("/") else None
    out = lambda doing, says, on=None: {"doing": doing, "says": says, "on": on}  # noqa: E731
    if what == "read":
        if rel:
            return out("look", f"{'Looking at' if Path(rel).suffix.lower() in PICTURES else 'Reading'} {thing(rel)}", rel)
        if "splice_map" in at or "/maps/" in at:
            return out("learn", "Reading the map of an old device")
        if "/docs/" in at or "/skills/" in at:
            return out("learn", "Reading how HS wants a design written")
        return out("look", "Looking at a picture it made" if Path(at).suffix.lower() in PICTURES else "Reading a working file")
    if what == "write":
        if not rel:
            return out("write", "Writing a working file")
        drawn = Path(rel).suffix.lower() in _DRAWN or Path(rel).suffix == ".py" and "cad" in Path(rel).parts
        return out("draw" if drawn else "write", f"{'Drawing' if drawn else 'Writing'} {thing(rel)}", rel)
    if what == "run":
        command = str(act.get("command") or "")
        doing, says = next(((d, line) for pattern, d, line in _KNOWN if pattern.search(command)), ("other", "Working in the folder"))
        on = _on(command, desk)
        return out(doing, f"Reading {thing(on)}" if doing == "look" and on else says, on)
    if what == "open":
        return out("search", f"Reading a page at {urlsplit(str(act.get('url'))).hostname or 'the web'}")
    if what == "search":
        return out("search", f"Looking on the web for {str(act.get('query') or '')[:120]}")
    if what == "tool":
        return out(*_TOOLS.get(str(act.get("name") or "").split("__")[-1], ("calculate", "Working something out with HS's tools")))
    return out("other", "Giving a piece of the work to a helper" if what == "help" else "Working")


_VIOLATIONS, _NOT_LAID = re.compile(r"Found (\d+) violations?", re.I), re.compile(r"Found (\d+) unconnected items?", re.I)


def findings(command: str, out: str) -> list[dict[str, Any]]:
    """What KiCad's own check printed. Which check it was is told by the command; where one command ran both, the numbers cannot be told apart and it is said so."""
    board, circuit = (bool(re.search(_START % rf"kicad-cli\s+{which}", command)) for which in (r"pcb\s+drc", r"sch\s+erc"))
    if not board and not circuit:
        return []
    where = "in the board and the circuit" if board and circuit else "on the board" if board else "in the circuit"
    rows = []
    if found := [int(n) for n in _VIOLATIONS.findall(out)]:
        n = sum(found)
        rows.append({"by_tool": "KiCad", "says": f"KiCad finds {n or 'no'} fault{'' if n == 1 or not n else 's'} {where}", "faults": n})
    if n := sum(int(n) for n in _NOT_LAID.findall(out)):
        rows.append({"by_tool": "KiCad", "says": f"KiCad finds {n} connection{'' if n == 1 else 's'} not laid yet", "faults": n})
    return rows


def _json(at: Path) -> dict[str, Any]:
    try:
        said = json.loads(at.read_text(encoding="utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def parts_of(folder: Path) -> list[dict[str, Any]]:
    """[{name, ...}] from whichever parts list the design has."""
    rows = _json(folder / "design/project.json").get("parts") or design_papers.machine(folder).get("bom") or []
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
