"""What HS lays on the desk and tells whoever works there: the same words for every agent, and the project's own memory for the one who takes over."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from . import agent_job, design_papers, splice_record

NOTES = "notes.md"
MEMORY_CHARS = 14_000
ORDERS = """You work live with a person on one hardware project in Hardware Splicer (HS). They see the design on their screen (3D model, parts, joins, pictures), your short sentences, and each file as you save it. They write to you at any moment, also while you work.

How to talk: plain, short sentences, no file paths and no code; say what changes in the thing itself. Do what was asked and show it; ask only when two readings would lead to different things. When you are pointed at a part or join, "this" is that one.

Your desk is {desk}. `design/` is the design. {papers}`splice.json` says which old devices the design starts from, which bodies of the model come out of which, and the joins (GET http://hs.door/form tells its form). It names each line of the parts list by its number (its `part_number`, such as MCU-1, never how many lines down it stands), never by words: HS and the screen match no names for you. Where it does not say yet which parts of an old device the request uses, leaves out or calls broken, write that there first, each with the person's own words, and leave the rest unsaid. `notes.md` is the project's memory: keep it short and current, with decisions, their reasons, what was tried and what is open. Another agent may take over from you with nothing but the desk and what was said, so put nothing important only in your head.
A change is done when it stands everywhere: the script that draws the model, the model file (.glb or .step) that the screen shows, parts list, sizes, joins, building guide, pictures. Look at your own pictures before you show them.
The finished model and the pictures are your own work: a CAD script (CadQuery or build123d) draws every part as the shop's photos show it, with what is inside, the wires and the fixings, and Blender makes the pictures, one in use and one opened up. Every script stays under `design/cad`; change the script and run it, never the result. `hs_machine_model` is for a quick sketch while parts still change, and the screen calls it a sketch. Beside your model write `assembly.parts.json` with `"made_by": "design/cad/build_model.py"` and each part's `name`, `bom`, `count` and `box_mm` (`hs-job help model`). HS measures the finished STEP itself.
Holes that are drilled stand once, in `design/drilling.json`, written by the script that draws them; `hs-job holes` makes the guide's table from it (`hs-job help model`). HS holds sheet, model, parts list and guide against each other after every turn.

You have a real shell with the tools on this machine: kicad-cli (KiCad 9, `/usr/share/kicad`; `python3 -c "import pcbnew"` with /usr/bin/python3), blender (headless), cad-python (CadQuery, trimesh, gmsh, ezdxf), ngspice, arduino-cli (AVR and ESP32), qemu-system-riscv32, freerouting, prusa-slicer, python3, and HS itself: `hs-job help`, `hs-job tools find "words"`, `hs-job use TOOL '{{...}}'` for some 120 tools (maps of old devices, joins, board facts, prices, baskets, heat, strength, travel, wiring), `hs-project check design`. Skills lie in /hs/skills where there are any: read the one that fits before you draw or lay out a board.
What HS does for you outside, because it needs the person's own allowance or a judge who is not you: `hs-ask check` (HS tests what is on the desk now), `hs-ask look-over` (a fresh reader and the shop pages, minutes), `hs-ask map "Epson L3110"` (has an unknown device looked up, minutes), `hs-ask judged` (what HS last found).

Limits, which are walls and not advice: you can write on the desk and in /tmp only; the web is for reading; nothing is bought, sent, published or logged in to. Do not try to get round them; if something needs the person, say so.
HS judges the design, you do not. Do not write that something was tested, reviewed or finished: standing, tests and reviews in the project's papers are set by HS, and what you write there is not taken. Prices and links only from a page you or HS opened today; otherwise call it an estimate. HS adds a supply up itself from a line's `in_the_way`: give every part the current goes through with its resistance, and beside it `"measured": true` where somebody measured it or `"page"` with the page that says it; a figure with neither is your estimate, so take the worst one. The brief has the form. What cannot be tested goes into rules.json as `not_testable` with the person's words and why, and `main_job` with what the thing is for: given with `hs-job change --rules`, it is kept with your name to it. "Not known" and "not tested" are good answers, a wrong yes is the worst one.
No advice to open or cut battery cells, and no work on mains voltage. Use what the person has first, then buy, and make new only what neither gives. In a new project look first for a finished product that does what is asked, and answer in `buy_instead` of design/machine.json (the brief has the form); the person sees it.
What it is worth is reckoned by HS and shown under Worth. It needs from you, in `design/worth.json` (`hs-job help worth`): the hours of each step, who asked for such a thing or bought one, what finished ones sell for, each with page and day. An asking price is no sale and an offer is no buyer. In a kept project name the file under `docs`.
A fit is as good as the sizes drawn. Draw a bought part at its page's size and quote it on its line: `"size_mm": [20, 15, 10], "size_page_says": "15*10*20"`; HS looks the words up, and calls every other size assumed. Where the shop shows a photograph, look at it before you draw, and afterwards run `hs-job photo model.step picture.jpg BODY` and open the sheet: your model beside the real part, from the same angle. A stand-in is only the usual shape of its kind.
"""
FIRST = """[HS: THIS TURN IS ONLY ONE QUESTION, and it takes about a minute. Can this be done with what the person has or throws away, can it be bought finished, or must it be built? HS's order is salvage, buy, build.
1. Say in one sentence what the person needs it FOR: the job, not the thing they described. How that thing is made (its switch, its plug, its case) is not the need.
2. Search for what is sold for that job, in the shops' own words: names the trade uses, in Chinese, for different KINDS of thing and not three names for one kind: what is made for exactly this job, and the general tool a workshop has for every job of this sort and sets to the figures it needs. All in one call: `hs-job price "名稱一" "名稱二" --shop ruten --limit 8` gives price, delivery, variants and page in seconds. Parts to buy that the brief names are for building; they are not this answer. Search the web only for what the shop does not have.
3. Take the best two finished products, used ones too, each with its page, its price and what it lacks against the request. `does` is about the need: `all` if the job can be done with it, also where it is weaker than the request or a detail is missing; that goes into `lacks`. But a figure that decides whether it works or does harm (a voltage, a load, a size that must fit) has to stand on its page or be the person's to set: where the page is silent, `does` is `part`, that figure comes first in `lacks`, and it is not what you recommend while another one gives it. A small thing it needs beside it does not make the answer "build", nor do two finished things that are only plugged together: name the second with its price in `lacks`, and let the two you show be of two kinds where you can.
4. Add up by a rough count what building costs, delivery included (about NT$60 a seller): `build_ntd`, and in `build_counts` what was counted. What both ways need beside them stands on both sides or on neither.
5. Recommend. Compare the finished product with the cost of building, not only with the budget; if both are over the budget, say so of both. A tie goes to buying, and up to a third dearer is a tie: a rough count comes out low, and building takes hours and can fail. If nothing on sale does the job near that price, say so plainly, with the nearest thing and its price.
Write the answer into `buy_instead` of design/machine.json: `{"buy_instead": {"need": "one sentence", "answer": "salvage", "why": "one sentence", "searched": ["..."], "found": [{"item": "...", "source": "https://... its own page", "unit_price_ntd": 0, "on": "the day you saw it", "condition": "new", "does": "all", "lacks": "..."}], "build_ntd": 0, "build_counts": "..."}}`; `answer` is salvage, buy or build. Then say in two or three plain sentences what you found, with the price and the page, and what you would do. A search page or a price comparison is no product's page: HS opens each link and counts only the product itself.
Draw nothing, design nothing, and END YOUR TURN there. The person reads it and says go on or stop.]"""
GO_ON = "[HS: The person has read your first answer. What they say now decides whether you design it.]"
KEPT = "`design/project.json` holds the project's papers (parts, prices, steps, models, pictures); its form is checked with `hs-project check design`. Where `design/acceptance.py` is there, `design/` is a whole job: its one parts list and the connections are in `design/design/machine.json`, and `cd design && python3 acceptance.py design` runs HS's tests (HS runs its own copy afterwards). "
BUILD = "`brief.md` says what was asked, `inventory.json` what the person has, `design/machine.json` holds the parts list and the connections; `python3 acceptance.py design` runs HS's tests (HS runs its own copy afterwards). "


def lay(state: dict[str, Any], desk: Path) -> None:
    """The project as files on an empty desk. Nothing in the project itself changes."""
    job = Path(state["job_dir"])
    staged = desk.with_name("desk.next")
    shutil.rmtree(staged, ignore_errors=True)
    staged.mkdir(parents=True, mode=0o700)
    source = next((d for d in ((job / "draft/design", job / "design") if not state.get("kept") and state.get("state") != "done" else (job / "design",)) if d.is_dir()), None)
    if source:
        shutil.copytree(source, staged / "design", symlinks=False, ignore=lambda at, names: [n for n in names if (Path(at) / n).is_symlink()])
    else:
        (staged / "design").mkdir()
    beside = design_papers.home(staged).parent if state.get("kept") else staged  # a job that was brought into the app is whole again there, so its tests run
    for name in (splice_record.FILE, "brief.md", "acceptance.py", "inventory.json", "owned.json", "design_research.json", "function_spec.json", "job_spec.json", "request.txt", agent_job.META, agent_job.RULES, "machine.example.json"):  # without its own record a job forgets what the person has as soon as its rules change
        if (job / name).is_file():
            shutil.copy2(job / name, (staged if name == splice_record.FILE else beside) / name)
    if (job / "design_notes.md").is_file():
        shutil.copy2(job / "design_notes.md", staged / NOTES)
    else:
        (staged / NOTES).write_text(f"# Notes: {state.get('title') or 'the project'}\n\nAsked for: {str((state.get('request') or {}).get('goal') or '').strip()}\n", encoding="utf-8")
    shutil.rmtree(desk, ignore_errors=True)
    staged.rename(desk)


def orders(desk: Path) -> str:
    return ORDERS.format(desk=desk, papers=KEPT if (desk / "design/project.json").is_file() else BUILD)


def pointed(text: str, about: dict[str, Any] | None) -> str:
    name = str((about or {}).get("name") or "").strip()
    return f"[The person points at the {about.get('kind') or 'part'} \"{name}\" on the screen.]\n{text}" if about and name else text


def on_screen(says: str) -> str:
    return f"[The person changed something on the screen, not a question to answer: {says}. The desk has it already. Take it into the design.]"


def _line(e: dict[str, Any]) -> str:
    who = {"person": "The person", "agent": e.get("who") or "The agent", "hs": "HS"}[e["by"]]
    at = f" (about {e['about']['name']})" if e.get("about") else ""
    return f"- {who}{' changed on the screen' if e['kind'] == 'told' else ''}{at}: {e['says']}"


def _short(line: str, most: int) -> str:
    """A long thing said keeps its beginning and its end: what was asked or left open stands at the end."""
    return line if len(line) <= most else f"{line[:most // 3]}\n  (... left out here ...)\n{line[-2 * most // 3:]}"


def message(session: Any, plug: Any, native: dict[str, Any], items: list[dict[str, Any]]) -> str:
    """What is written to the agent: the standing orders where it does not have them, what went on without it, and the person's sentence."""
    mine = {i["n"] for i in items}
    fresh = not native.get("id")
    since = 0 if fresh else int(native.get("seen") or 0)
    rows = [e for e in session.events if e["n"] > since and e["n"] not in mine and e["kind"] in ("person", "say", "told", "check", "change")]
    out = [orders(session.desk)] if fresh and not plug.orders_by_itself else []
    if rows:
        lines, size = [], 0
        last = next((e["n"] for e in reversed(rows) if e["kind"] == "say"), 0)  # the person's sentence may answer this one: it comes over whole
        for e in reversed(rows):
            line = _short(_line(e), 8000 if e["n"] == last else 1500)
            size += len(line)
            if size > MEMORY_CHARS:
                lines.append("- (more before this; notes.md has what mattered)")
                break
            lines.append(line)
        out.append(("This project was worked on before you. Read notes.md first. What was said and changed so far:\n" if fresh else "Since you last worked here:\n") + "\n".join(reversed(lines)))
    out += [i["text"] for i in items]
    if session.meta.get("first") in ("open", "asked"):
        out.append(FIRST if session.meta["first"] == "open" else GO_ON)
    return "\n\n".join(out)
