"""The last look at a finished design before anybody spends money.

    hs-job before-buying [DESIGN FOLDER] [--offline]

It needs only the papers (``design_papers``), so it works on any design folder, with or without a job. Four things, in this order:

1. what will most likely make it fail in reality. The designer names three, each with the cheapest test, in the guide under a heading such as
   "What can still go wrong"; what nobody has tried comes first, before anything HS has passed;
2. every bought line beside its shop page (``bought_part_check``);
3. what each board's pins get and stand (``board_wiring``), from the wiring table, or where there is none from the parts and the drawings' words;
4. screws, 5. the files the steps send the builder to (``build_steps_check``).

What a part is for, whether a glue holds and whether every tool is there are no rules here: the reading matter asks them, and the fresh reader (``buy_reader``) answers.

``wrong`` is a contradiction found by rule. Most real errors are not: of fourteen found in two designs on 24 Dec 2026 the rules saw few, and reading each page's
words and pictures beside the use saw the others. So it also writes that reading matter, and two short questions, for whoever checks the design.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from . import board_wiring, bought_part_check, build_steps_check, design_papers, design_solids
from .design_papers import Papers
from .suite_failure import Failure, failure, row

AT = {"risks": "the guide", "bought": "parts list", "wiring": "the wiring", "screws": "the steps and the parts list", "steps": "the steps"}
BOUNDARY = "Finds contradictions between a design's papers and with the shops' pages. What it does not find is not thereby right; nothing was built or measured."
_HEAD = re.compile(r"^#+ .*(?:go wrong|make it fail|biggest risks?|not known yet|can still stop)", re.I)
_TRIED = re.compile(r"\b(?:tried|tested|measured|done) (?:on|by|in)\b|\bheld\b", re.I)


BOARDS = "# Does each pin get what it stands?\n\nWhat HS knows of the boards in the list, from their makers' papers. Hold every wire of the drawing and of the steps to it: the voltage that feeds each board, the level each output puts on the next pin, outputs that meet, grounds, and what somebody has to set.\n\n"


def is_risks(heading: str) -> bool:
    return bool(_HEAD.match(heading))


def risks(p: Papers) -> list[str]:
    """What the guide itself says is most likely to make it fail, what nobody has tried first."""
    for text in [p.steps, *p.texts.values()]:
        lines, out = text.splitlines(), []
        start = next((i for i, line in enumerate(lines) if is_risks(line)), None)
        if start is None:
            continue
        for i in range(start + 1, len(lines)):
            line = lines[i].strip()
            if line.startswith("#"):
                break
            ruled = i + 1 < len(lines) and re.fullmatch(r"\s*\|[\s|:-]+", lines[i + 1])
            if re.match(r"[-*] |\d+[.)] |\|", line) and not ruled and not re.fullmatch(r"[\s|:-]+", line):
                out.append(" -> ".join(c.strip().replace("**", "") for c in line.strip("|").split("|")) if line.startswith("|") else line.lstrip("-*0123456789.) ").replace("**", ""))
        if out:
            return sorted(out, key=lambda s: bool(_TRIED.search(s)))
    return []


def _numbered(text: str) -> str:
    return "\n".join(f"{i}: {line.strip()}" for i, line in enumerate(text.splitlines(), 1) if line.strip())


def bodies(solids: list[dict[str, Any]]) -> str:
    return "\n".join(f"{b['name']}: {' x '.join(f'{v:g}' for v in b['size'])} mm, z {b['at'][2]:g} to {b['to'][2]:g}" for b in solids[:90])


def _reading(p: Papers, solids: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, str]:
    """Three pages for whoever checks the design: each bought part beside its page, the joints, the order."""
    parts = ["# Is this the part?\n\nFor each line: is what the page says and shows the thing the design uses? Its size, plug, thread, count and variant; the current, voltage and heat it is rated for against what it gets here; whether it is the kind that is needed (soft or stiff, fixed in a wall or loose on a cable, for square pins or round ones, bare or with a socket on it); what is already soldered or moulded on; its colour. Look at every sheet of pictures."]
    for i, r in enumerate(rows, 1):
        parts.append("\n".join(filter(None, [f"## {i}. {r['part']}", r["note"] and f"The list says: {r['note']}", r["link"], r.get("page") and f"The shop calls it: {r['page']}", r.get("variants") and f"Variant: {'; '.join(r['variants'])}" + ("" if len(r["variants"]) == 1 else "   (the list does not say which)"),
                                             r.get("says") and f"The page says: {r['says'][:900]}", r.get("unread") and f"NOT READ: {r['unread']}", r.get("sheet") and f"Pictures: {r['sheet']}", *(f"The design: {u}" for u in r["uses"]), *(f"WRONG {w}" for w in r["wrong"]), *(f"LOOK {s}" for s in r["look"])])))
    have = "\n".join(f"- {q.name}; {q.qty:g}; {q.kind}" + (f"; {q.note}" if q.note else "") for q in p.lines)
    steps = _numbered(p.steps)
    joints = f"# Does it hold together?\n\nTake each screwed, glued or clamped joint. How thick is what the screw goes through, how much is left in the last part, does its tip or head hit anything, is that size in the list and are there enough? Which glue goes on each glued face, is it in the list, and does it hold on both materials?\n\n## Steps\n{steps}\n\n## Parts\n{have}\n\n## Bodies in the 3D model\n{bodies(solids)}\n"
    order = f"# Can it be done in this order?\n\nDo the steps in your head with only what is there. Stop where a part, tool, lead or load is used that is in no list, or that a later step makes; the same for what the papers fall back on when something fails. Add up every length and count that the steps cut or use, spares and tests included, against the list.\n\n## Steps\n{steps}\n\n## Parts\n{have}\n"
    return {"parts": "\n\n".join(parts) + "\n", "joints": joints, "order": order}


def check(folder: Path | str, *, ask: bool = True, into: Path | None = None) -> dict[str, Any]:
    """``ask``: open shop pages that are not kept (a page a second, kept three days). ``into``: write the reading matter there."""
    return gather(folder, ask=ask, into=into)[0]


def gather(folder: Path | str, *, ask: bool = True, into: Path | None = None) -> tuple[dict[str, Any], Papers, list[dict[str, Any]], list[dict[str, Any]]]:
    """(what ``check`` says, the papers, the bodies of the model, each bought line beside its page)."""
    began = time.time()
    p = design_papers.load(folder)
    if not p.lines and not p.steps:
        return {"ok": False, "folder": str(p.folder), "risks": [], "wrong": [], "look": [], "not_read": [], "reading": {}, "why": "there is no parts list and no steps in this folder (parts.csv, machine.json or project.json; STEPS.md, assembly.md or GUIDE.md)"}, p, [], []
    model, solids = design_solids.longest(p.models)
    named = risks(p)
    none: list[Failure] = [] if len(named) >= 3 else [failure(f"risks: the guide names {len(named) or 'none'} of the three things most likely to make this fail in reality", at=AT["risks"],
                                                              passes="a heading \"What can still go wrong\" with three rows: what, the cheapest test that would show it, and what that costs. Physics, the inside of an old device, a shop part, the person")]
    bought = bought_part_check.check(p, solids, ask=ask)
    screws, more = build_steps_check.screws(p, solids, {r["part"]: f"{r.get('page', '')} {r.get('says', '')}" for r in bought["rows"]})
    _, asks = board_wiring.as_failures(wired := board_wiring.of_papers(p))
    found = {"risks": none, "bought": bought["found"], "wiring": [failure(r["says"], at="the wiring" + (f"; {r['from']}" if r["from"] else ""), passes=r["passes_when"]) for r in wired["rows"] if r["level"] == "wrong"], "screws": screws, "steps": build_steps_check.steps(p)}
    look = {"bought": bought["look"], "wiring": [f"{a['quote']} {a['why']}" for a in asks] + ([f"the design has no `connections`; HS took them out of {wired['read_from']}, where a cell in other words can be misread"] if str(wired["read_from"]).startswith("the table") else []), "screws": more}
    files = {}
    if into is not None:
        bought_part_check.sheets(bought["rows"], into / "pictures")
        for name, text in {**_reading(p, solids, bought["rows"]), **({"boards": BOARDS + board_wiring.cards_of(p)} if wired["parts"] else {})}.items():
            (into / f"{name}.md").write_text(text, encoding="utf-8")
            files[name] = str(into / f"{name}.md")
    return {"schema": "hs.before_buying.v1", "ok": not any(found.values()) and not any(r.get("unread") for r in bought["rows"]), "folder": str(p.folder), "risks": named, "wrong": [row(f, kind, AT[kind]) for kind, rows in found.items() for f in rows],
            "look": [f"{kind}: {s.removeprefix(kind + ': ')}" for kind, rows in look.items() for s in rows], "asked": [{"what": a["quote"][0].upper() + a["quote"][1:], "why": a["why"]} for a in asks], "not_read": [f"{r['part'][:60]}: {r['unread']}" for r in bought["rows"] if r.get("unread")], "reading": files,
            "seconds": round(time.time() - began, 1), "model": model.name if model else None, "claim_boundary": BOUNDARY}, p, solids, bought["rows"]


def write(folder: Path | str, into: Path | None = None, ask: bool = True) -> dict[str, Any]:
    """``check``, with the reading matter in before_buying/: beside a folder called design, else in it (and never read back)."""
    home = design_papers.load(folder).folder
    return check(folder, ask=ask, into=into or (home.parent if home.name == "design" else home) / "before_buying")
