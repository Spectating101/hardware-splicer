"""A model reads a KiCad netlist the way a reviewing engineer would, and HS checks every connection it cites.

The rule checks in ``kicad_design_review`` know a fixed list of defects. Most real schematic bugs are not on any list:
two signals swapped between parts whose pins are named, a control pin left floating that the part's datasheet says must
be tied, a strapping pin used for a bus, a supply on the wrong pin of a connector. Finding those takes knowing the parts.
A language model knows many parts; it also invents connections. So:

1. HS writes the netlist as a plain digest: each part with its pins, pin types and the net each pin is on.
2. The model returns findings. Each finding must cite the connections it rests on as (part, pin, net) triples.
3. HS checks every triple against the netlist. A finding that cites a part, pin or connection the netlist does not
   contain is dropped and counted; it is never shown as a finding.
4. A second call is given the surviving findings and told to refute each one from the netlist and the parts' datasheets.
   Each finding is then reported with its standing: "upheld" (the second look agrees it would stop the board working) or
   "disputed" (it does not, with its reason). Disputed findings stay in the report, after the upheld ones: on the 35 real
   bugs of the 27 November held-out set, 3 of the first read's 14 catches were disputed by the second look.

Measured on 61 real bugs from projects no checker here had seen (examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json,
this module frozen before the set was opened): 29 caught, against 20 for KiCad ERC, kicad-happy and HS's rules together, and 36
with all four. On 33 shipped open boards: 8 upheld findings, 26 boards with none.

A few mistakes need no judgement, only each part's supply rail and pin types: a 3.3 V output into a 5 V CMOS logic input, a
5 V output into a 3.3 V input, an internal regulator output with no capacitor. On the fourth blind board set the model caught
some of these and missed others of the same kind, so ``kicad_level_check`` finds them by rule and adds the ones the model
did not make; they are second-looked, board-checked and settled the same way.

What survives is a reason to look: the connections are verified, the engineering judgement is the model's and is not.
Nothing here approves a design, and a clean result is not a statement that the schematic is right.

    PYTHONPATH=src python -m hardware_splicer.kicad_model_review board.kicad_sch   # or a .net file
    PYTHONPATH=src python -m hardware_splicer.kicad_model_review board.kicad_sch --datasheets
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from .kicad_design_review import GROUND, SUPPLY, KicadReviewError, parse_netlist

SCHEMA = "hardware_splicer.kicad_model_review.v1"
BOUNDARY = ("A language model's reading of the netlist. HS checked that every connection a finding cites exists in the netlist; "
            "it did not check the engineering judgement. A reason to look, never a verdict; nothing is approved.")
BOARD_BOUNDARY = ("The board check compares pads, nets and footprints in the PCB file with what the finding cites; "
                  "it does not read the BOM or firmware.")
DEFAULT_MODEL = "sonnet"
MAX_DIGEST_CHARS = 120_000  # one reading; a larger circuit is read in parts (``digests``), never shortened
MAX_PARTS = 10
NEAR = 12  # a net with more pins than this is a wide bus: like a supply, it does not make two parts neighbours
MAX_FINDINGS = 12
CONFIDENCE = ("high", "medium", "low")
_UNCONNECTED = re.compile(r"^unconnected-\(", re.I)
_PASSIVE_REF = re.compile(r"^(R|C|L|FB|D|LED|TP|JP|SW|F|Y|X)\d", re.I)

SYSTEM = ("You are a senior electronics engineer reviewing a schematic netlist before the board is ordered. "
          "You are precise, you know common parts' datasheets, and you report only defects you can point to.")

PROMPT = """Below is the netlist of a KiCad schematic, written part by part. Each pin line reads

    <pin number> <pin name> [<electrical type>] -> <net name>

A part marked NOT FITTED (DNP) is drawn but is not on the built board: its pins connect nothing, so a path through it
does not exist, and a part that would be needed only with it fitted is an option, not a defect.
"(unconnected)" means the pin is on a net by itself. A net named like Net-(U1-PA0) is unnamed in the schematic; its name
only says one pin that is on it. The NETS section lists, for every net with two or more pins, all the pins on it.

Find wiring defects that would stop the circuit working or damage a part. Look for, among anything else you recognise:
- signals swapped between two parts whose pins are named (data in/out, clocks, transmit/receive, differential pairs,
  tip/ring, inputs and outputs of buffers, gates and amplifiers);
- supply and ground on the wrong pins of a part or connector, inverted supply rails, a supply pin fed from the wrong rail
  or from nothing;
- an input, enable, reset, boot, mode or address pin left floating, or on a label that reaches nothing else, when the
  part needs it tied; a missing pull-up or pull-down the part's datasheet or the bus standard requires (open-drain
  outputs, I2C, MOSFET gates driven from a pin that floats at reset, boot and strap pins);
- a pin used for something the part forbids or that upsets start-up (strapping pins, input-only pins used as outputs,
  pins reserved for flash or memory);
- two nets that should be one (a label misspelled so a pin reaches nothing), or one net that joins things that must
  be separate (a short through a wrongly numbered symbol, outputs tied together);
- polarity of diodes, LEDs, electrolytic and tantalum capacitors, transistors and connectors with a standard pinout;
- a connector whose pin order does not match the standard or the named module that plugs into it.

Rules for your answer:
- Report only what the netlist shows. Every finding must cite the exact connections it rests on, copied from the
  netlist: the part designator, the pin number and the net name. A finding citing a connection that is not in the
  netlist is discarded.
- Do not report style, missing decoupling, missing test points, unused GPIO, part choice, or anything you would only
  call a recommendation. Do not report a pin marked (unconnected) unless leaving it open breaks the part.
- Net names can be named from either end: a net called RX on a part's TX pin is normal. Judge by pin functions.
- If you are not sure of a part's pinout or requirement, say so in "confidence" rather than guessing.
- At most {max_findings} findings, the most serious first. If you find nothing, return an empty list.

Return one JSON object:
{{"findings": [{{"title": "<one line>", "defect": "<what is wrong, in one or two sentences>",
  "why": "<the part requirement, standard or datasheet fact it rests on>", "fix": "<what to change>",
  "confidence": "high|medium|low",
  "connections": [{{"ref": "U1", "pin": "3", "net": "/SDA"}}]}}]}}

NETLIST
{digest}
"""


POWER_FINDINGS = 5
POWER_PROMPT = """Below is the netlist of a KiCad schematic, written part by part, in the same form as before: each pin line
reads <pin number> <pin name> [<electrical type>] -> <net name>, a part marked NOT FITTED (DNP) is not on the built
board, "(unconnected)" means the pin is on a net by itself, and the NETS section lists every net's pins.

Look only at the power paths. Trace every source (USB VBUS, a DC jack, a battery or cell, solar, another board's supply)
to every rail it can reach, through every regulator, charger, diode, fuse and switch, and find wiring that would damage
a part, drain or damage a battery, or stop the board powering up or off. Among anything else you recognise:
- a source that can feed back into another: a regulator's or charger's output joined to a USB port's VBUS, USB or a
  charger reaching primary (non-rechargeable) cells, a battery reaching a pin meant for 5 V or USB, two regulator
  outputs joined;
- a power switch or load switch that cannot fully turn on or off somewhere in the input range the parts allow: a
  P-channel MOSFET whose gate-source voltage from its divider stays past its threshold, a MOSFET in backwards so its body
  diode bypasses it, a switch that breaks only the ground return while another ground path exists;
- a relay coil, fan, motor, buzzer, LED string or module supplied from a rail above the voltage its value or part number
  states;
- a pull-up, interrupt or I/O line tied to a rail above the part's own supply, or kept powered while that part is
  unpowered;
- a part's supply, enable or input pin outside its rated range anywhere across its source's range: batteries from fresh
  to flat (alkaline 1.6 to 0.9 V a cell, Li-ion 4.2 to 3.0 V, LiFePO4 3.6 to 2.5 V, LTO 2.8 to 1.8 V), USB 4.75 to
  5.5 V, a DC input across the range the parts allow. Work it out from the cells or divider the netlist shows;
- a signal or analog pin driven, or fed through a divider, from a rail that stays live while that part's own supply is
  off, or above that supply (most CMOS pins' absolute maximum is their supply + 0.3 V);
- a regulator, charger or protection part wired against its datasheet (feedback, enable, sense, bootstrap or battery
  pins).

Rules for your answer:
- Report only what the netlist shows, and only power-path defects. Every finding must cite the exact connections it rests
  on, copied from the netlist: the part designator, the pin number and the net name.
- Do not report missing decoupling, efficiency, part choice, or anything you would only call a recommendation.
- If you are not sure of a part's pinout or rating, say so in "confidence" rather than guessing.
- At most {max_findings} findings, the most serious first. If you find nothing, return an empty list.

Return one JSON object:
{{"findings": [{{"title": "<one line>", "defect": "<what is wrong, in one or two sentences>",
  "why": "<the part requirement or datasheet fact it rests on>", "fix": "<what to change>",
  "confidence": "high|medium|low",
  "connections": [{{"ref": "U1", "pin": "3", "net": "/VBUS"}}]}}]}}

NETLIST
{digest}
"""


DATASHEET_PARTS = 16
DATASHEET_FINDINGS = 3
DATASHEET_PROMPT = """Below are the pin connections of one part on the board, followed by excerpts from its datasheet
({url}). Each pin line shows the net it is on (with its rail voltage when known) and the other parts on that net, or
"not connected" when the pin is open.

PART CONNECTIONS
{part}

DATASHEET EXCERPTS
{excerpt}

Report only defects where this board's wiring of this part breaks something the excerpt states:
- a pin's voltage above its absolute maximum rating or outside its recommended operating range (use the rail voltages
  and the computed "about" voltages given);
- a required external part (such as a capacitor value, pull-up, or resistor) absent from the pin's net;
- a pin tied or left open against what the excerpt says.

Rules for your answer:
- Quote the datasheet line the finding rests on in "why". If the excerpt does not state it, do not report it.
- Do not report a capacitor's or diode's polarity or orientation where the netlist gives its pins no names.
- Copy each cited connection (ref, pin, net) from the part connections above; for "not connected" pins use "(unconnected)"
  as the net.
- "No defects" is a valid answer: if nothing in the excerpt is broken, return an empty list.
- At most {max_findings} findings, the most serious first.

Return one JSON object:
{{"findings": [{{"title": "<one line>", "defect": "<what is wrong, in one or two sentences>",
  "why": "<exact datasheet line it rests on>", "fix": "<what to change>",
  "confidence": "high|medium|low",
  "connections": [{{"ref": "U1", "pin": "3", "net": "+5V"}}]}}]}}
"""


def _read_datasheet(datasheets: Callable[..., dict[str, Any] | None], model: dict[str, Any], ref: str,
                    voltages: dict[str, dict[str, Any]] | None) -> dict[str, Any] | None:
    """Call a datasheet reader with the voltages when it takes them (``datasheet_reader``'s does); older two-argument
    readers are called as before."""
    import inspect

    try:
        takes = len(inspect.signature(datasheets).parameters) >= 3
    except (TypeError, ValueError):
        takes = False
    return datasheets(model, ref, voltages) if takes else datasheets(model, ref)


def _add_new(kept: list[dict[str, Any]], more: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add findings that cite no pin a kept finding already cites: the same pin is the same mistake."""
    seen = {(c["ref"], c["pin"]) for f in kept for c in f.get("connections", [])}
    return kept + [f for f in more if not seen & {(c["ref"], c["pin"]) for c in f.get("connections", [])}]


VOLTAGE_LINES = 80


def digest(model: dict[str, Any], *, voltages: dict[str, dict[str, Any]] | None = None, only: set[str] | None = None) -> str:
    """The netlist as text a reader can follow: parts with their pins, then nets with their pins. With ``voltages``
    (from ``net_voltages.infer``), a first block gives the DC voltage HS worked out for nets whose names do not say it.
    ``only`` keeps these parts, every net they are on, and the values of the other parts on those nets."""
    comps, nets = model["components"], model["nets"]
    touched = {name for name, nodes in nets.items() if only is None or any(n["ref"] in only for n in nodes)}
    pin_net: dict[tuple[str, str], str] = {}
    for name, nodes in nets.items():
        for n in nodes:
            pin_net[(n["ref"], n["pin"])] = name
    node_info = {(n["ref"], n["pin"]): n for nodes in nets.values() for n in nodes}

    def net_label(name: str | None) -> str:
        if name is None or _UNCONNECTED.match(name) or len(nets.get(name, [])) < 2:
            return "(unconnected)"
        return name

    def sort_key(ref: str) -> tuple[int, str, int]:
        m = re.match(r"([A-Za-z_]+)(\d+)", ref)
        return (1 if _PASSIVE_REF.match(ref) else 0, m.group(1) if m else ref, int(m.group(2)) if m else 0)

    lines: list[str] = []
    if voltages:
        from .net_voltages import describe

        # First, so a cut netlist never loses it; bounded, so it does not crowd the read.
        shown = [(net, describe(model, net, voltages)) for net in sorted(voltages) if net in touched]
        shown = [(net, d) for net, d in shown if d and not _UNCONNECTED.match(net)]
        if shown:
            lines.append("COMPUTED VOLTAGES (worked out by HS from resistor dividers and pull-ups, fixed regulator outputs and "
                         "battery packs; DC with no load; 'up to' is a full battery). Use them where a net name gives no voltage.")
            lines += [f"{net}: {d}" for net, d in shown[:VOLTAGE_LINES]]
            if len(shown) > VOLTAGE_LINES:
                lines.append(f"[{len(shown) - VOLTAGE_LINES} more nets with computed voltages not listed]")
            lines.append("")
    lines.append("PARTS")
    for ref in sorted(comps if only is None else only & set(comps), key=sort_key):
        comp = comps[ref]
        head = f"{ref}  value={comp['value']!r}  symbol={comp['lib']}:{comp['part']}"
        if comp.get("description"):
            head += f"  ({comp['description'][:90]})"
        if comp.get("footprint"):
            head += f"  footprint={comp['footprint']}"
        if comp.get("not_fitted"):
            head += "  NOT FITTED (DNP)"
        pins = comp.get("pins") or []
        seen = {p["num"] for p in pins}
        # A symbol whose library entry was not exported still has its nodes: read the pins from the nets.
        extra = sorted({(r, p) for (r, p) in node_info if r == ref and p not in seen})
        rows = [(p["num"], p["name"], p["type"]) for p in pins] + [(p, node_info[(r, p)]["function"], node_info[(r, p)]["type"]) for r, p in extra]
        if len(rows) <= 2 and _PASSIVE_REF.match(ref):
            ends = " <-> ".join(net_label(pin_net.get((ref, num))) for num, _n, _t in rows)
            lines.append(f"{head}  :  {ends}")
            continue
        lines.append(head)
        for num, name, kind in rows:
            lines.append(f"    {num} {name or '~'} [{kind or '?'}] -> {net_label(pin_net.get((ref, num)))}")
    lines.append("")
    lines.append("NETS")
    named: set[str] = set()
    for name in sorted(touched):
        nodes = nets[name]
        if len(nodes) < 2:
            continue
        named |= {n["ref"] for n in nodes[:40]}
        members = ", ".join(f"{n['ref']}.{n['pin']}" + (f"({n['function']})" if n["function"] and n["function"] != n["pin"] else "") for n in nodes[:40])
        more = f", and {len(nodes) - 40} more" if len(nodes) > 40 else ""
        lines.append(f"{name}: {members}{more}")
    if only is not None:
        lines += ["", "ELSEWHERE (parts on these nets that are read separately)"]
        lines += [f"{ref} {str(comps[ref]['value'])[:40]}" for ref in sorted((named - only) & set(comps), key=sort_key)]
    return "\n".join(lines)


PART_HEAD = ("PART {i} OF {n} OF ONE CIRCUIT, which is too large for one reading. Check the parts listed under PARTS; the others are read separately. A part that "
             "stands under NETS and ELSEWHERE only is on the board all the same: never report it as missing.\n\n")


def digests(model: dict[str, Any], *, voltages: dict[str, dict[str, Any]] | None = None, max_chars: int = MAX_DIGEST_CHARS) -> list[dict[str, Any]]:
    """The whole netlist as one text or, where that is too long, as several: ``[{"text", "refs"}]``. Every part stands in full in at
    least one of them, with the small parts around it and every net it is on, so nothing is left out. One chip is never split."""
    comps, nets = model["components"], model["nets"]
    whole = digest(model, voltages=voltages)
    if len(whole) <= max_chars:
        return [{"text": whole, "refs": set(comps)}]
    on: dict[str, set[str]] = {ref: set() for ref in comps}
    for name, nodes in nets.items():
        for n in nodes:
            if n["ref"] in on:
                on[n["ref"]].add(name)
    near = {name: {n["ref"] for n in nodes} & set(comps) for name, nodes in nets.items() if 1 < len(nodes) <= NEAR and not (GROUND.search(name) or SUPPLY.search(name))}

    def with_its_small_parts(ref: str) -> set[str]:
        group, edge = {ref}, {ref}
        for _ in range(2):
            edge = {p for r in edge for name in on[r] & set(near) for p in near[name] if _PASSIVE_REF.match(p)} - group
            group |= edge
        return group

    parts: list[set[str]] = []
    now: set[str] = set()
    # Chips and connectors first, each time the one that shares most nets with what is already there; then what stands alone.
    left = sorted(comps, key=lambda r: (bool(_PASSIVE_REF.match(r)), -len(on[r]), r))
    while left:
        reach = {name for r in now for name in on[r] if name in near}
        ref = max(left, key=lambda r: (not _PASSIVE_REF.match(r), len(on[r] & reach)))
        grown = now | with_its_small_parts(ref)
        if now and len(digest(model, voltages=voltages, only=grown)) + len(PART_HEAD) > max_chars:
            parts.append(now)
            now = set()
            continue
        now = grown
        left = [r for r in left if r != ref and not (_PASSIVE_REF.match(r) and r in now)]
    parts.append(now)
    return [{"text": PART_HEAD.format(i=i, n=len(parts)) + digest(model, voltages=voltages, only=refs), "refs": refs} for i, refs in enumerate(parts, 1)]


def read_in_parts(ask: Callable[[str], dict[str, Any]], prompt: Callable[[str], str], texts: list[dict[str, Any]]) -> dict[str, Any]:
    """Ask about each text. ``answers`` are the usable ones, ``not_read`` says which parts nobody read and why, ``reply`` is the first usable reply."""
    answers: list[dict[str, Any]] = []
    not_read: list[dict[str, Any]] = []
    first: dict[str, Any] = {}
    read: set[str] = set()
    stopped = ""
    for i, t in enumerate(texts):
        why = stopped or (f"HS reads no more than {MAX_PARTS} pieces of one circuit" if i >= MAX_PARTS else "")
        if not why:
            reply = ask(prompt(t["text"]))
            data = _loads(str(reply.get("content") or "")) if reply.get("ok") else None
            if data is not None and isinstance(data.get("findings"), list):
                answers.append(data)
                read |= t["refs"]
                first = first or reply
                continue
            why = "the reply was not the JSON asked for" if reply.get("ok") else str(reply.get("error") or "no answer")
            stopped = "" if reply.get("ok") else why  # a reader that cannot be reached is not asked again for the next piece
        not_read.append({"refs": t["refs"], "why": why})
    return {"answers": answers, "not_read": [{**n, "refs": sorted(n["refs"] - read)} for n in not_read], "reply": first}


def unread_note(not_read: list[dict[str, Any]], pieces: int) -> str:
    """One plain sentence on what of a circuit read in pieces nobody read, or ''."""
    if not not_read:
        return ""
    refs = sorted({r for n in not_read for r in n["refs"]}, key=lambda r: (bool(_PASSIVE_REF.match(r)), r))
    return (f"{len(not_read)} of {pieces} pieces of this large circuit {'were' if len(not_read) > 1 else 'was'} not read, {len(refs)} part{'s' if len(refs) != 1 else ''} ({', '.join(refs[:12])}{' and more' if len(refs) > 12 else ''}): "
            + "; ".join(dict.fromkeys(n["why"] for n in not_read)))


def _loads(content: str) -> dict[str, Any] | None:
    content = content.strip()
    if content.startswith("```"):
        content = "\n".join(content.splitlines()[1:-1])
    try:
        data = json.loads(content)
    except ValueError:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(content[start:end + 1])
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


def verify(model: dict[str, Any], raw: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split the model's findings into those whose every cited connection is in the netlist, and the rest with the reason."""
    comps, nets = model["components"], model["nets"]
    pin_net = {(n["ref"], n["pin"]): name for name, nodes in nets.items() for n in nodes}
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for item in raw[:MAX_FINDINGS * 2]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("defect") or "")[:200]
        conns = item.get("connections")
        if not isinstance(conns, list) or not conns:
            dropped.append({"title": title, "why_dropped": "cites no connection"})
            continue
        bad = None
        checked: list[dict[str, str]] = []
        for c in conns[:20]:
            if not isinstance(c, dict):
                bad = "a cited connection is not a part, pin and net"
                break
            ref, pin, net = str(c.get("ref") or ""), str(c.get("pin") or ""), str(c.get("net") or "")
            if ref not in comps:
                bad = f"cites {ref or 'a part'}, which is not in the netlist"
                break
            actual = pin_net.get((ref, pin))
            if actual is None:
                bad = f"cites {ref} pin {pin}, which is not in the netlist"
                break
            open_pin = bool(_UNCONNECTED.match(actual)) or len(nets.get(actual, [])) < 2
            said_open = net in ("", "(unconnected)") or bool(_UNCONNECTED.match(net))
            if not (actual == net or (open_pin and said_open)):
                bad = f"cites {ref} pin {pin} on {net or 'no net'}; the netlist has it on {'no other pin' if open_pin else actual}"
                break
            checked.append({"ref": ref, "pin": pin, "net": "(unconnected)" if open_pin else actual})
        if bad:
            dropped.append({"title": title, "why_dropped": bad})
            continue
        confidence = str(item.get("confidence") or "").lower()
        kept.append({
            "severity": "warning", "rule": "model_read", "title": title,
            "message": str(item.get("defect") or title)[:600], "why": str(item.get("why") or "")[:600], "fix": str(item.get("fix") or "")[:400],
            "confidence": confidence if confidence in CONFIDENCE else "low",
            "components": sorted({c["ref"] for c in checked}), "connections": checked,
            "basis": "model reading; cited connections checked against the netlist, the judgement not checked",
        })
    return kept[:MAX_FINDINGS], dropped


SECOND_LOOK = """Another engineer reviewed the schematic netlist below and raised the findings listed after it. Your job is to
try to knock each one down. For each finding, re-read the connections in the netlist and decide:

- "upheld": the netlist shows exactly what the finding says, the part really behaves as claimed, and as wired the circuit
  would malfunction, fail to start, or be damaged. You would stop the board order for it.
- "withdrawn": anything else. The connection is not as described; the part's pinout, ratings or requirements are not as
  claimed or you cannot be sure of them; the part has an internal pull-up, pull-down or default that makes it work; the
  design choice is unusual but works; it is an option, a jumper or an unpopulated part; it is a matter of margin, tuning
  or taste; or the netlist cannot tell (a value, a footprint, firmware, or an off-board part decides it).

Parts marked NOT FITTED (DNP) in the netlist are not on the built board: a finding that needs one of them in circuit
is withdrawn. Be strict. A reviewer who cries wolf is ignored, so withdraw when in doubt. Symbols with repeated or odd pin numbers,
nets named from the other end, and off-board connections are common and are not defects.

Return one JSON object: {{"verdicts": [{{"n": 1, "verdict": "upheld|withdrawn", "reason": "<one sentence>"}}]}}
with one entry per finding, in order.

NETLIST
{digest}

FINDINGS
{findings}
"""


def second_look(model: dict[str, Any], findings: list[dict[str, Any]], ask: Callable[[str], dict[str, Any]],
                text: str | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """Ask again, adversarially. Returns (upheld, disputed, why it did not run or None). A finding with no verdict is disputed."""
    if not findings:
        return [], [], None
    listed = "\n".join(
        f"{i}. {f['title']}\n   what: {f['message']}\n   why: {f['why']}\n   connections: "
        + "; ".join(f"{c['ref']} pin {c['pin']} on {c['net']}" for c in f["connections"]) for i, f in enumerate(findings, start=1))
    reply = ask(SECOND_LOOK.format(digest=text if text is not None else digest(model), findings=listed))
    if not reply.get("ok"):
        return [], [], f"no model answered the second look ({reply.get('error') or 'unknown'})"
    data = _loads(str(reply.get("content") or ""))
    rows = data.get("verdicts") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return [], [], "the second look's reply was not the JSON asked for"
    said: dict[int, tuple[str, str]] = {}
    for row in rows:
        if isinstance(row, dict):
            try:
                said[int(row.get("n"))] = (str(row.get("verdict") or "").lower(), str(row.get("reason") or "")[:300])
            except (TypeError, ValueError):
                continue
    upheld, withdrawn = [], []
    for i, f in enumerate(findings, start=1):
        verdict, reason = said.get(i, ("", "the second look gave no verdict"))
        if verdict == "upheld":
            upheld.append({**f, "standing": "upheld", "second_look": reason})
        else:
            withdrawn.append({**f, "severity": "info", "standing": "disputed", "second_look": reason})
    return upheld, withdrawn, None


def _with_rules(model: dict[str, Any], kept: list[dict[str, Any]],
                parts: Callable[[str], dict[str, Any] | None] | None = None) -> list[dict[str, Any]]:
    """Add ``kicad_level_check``'s and ``part_ratings_check``'s findings the model did not make. A model finding citing a pin
    a rule finding cites on the same part is the same mistake: it is kept, and marked with the rule that agrees."""
    from .kicad_level_check import check as level_check
    from .part_ratings_check import EXCEEDED, check as ratings_check, records_for

    records = records_for(model, parts) if parts is not None else None
    added: list[dict[str, Any]] = []
    # Only a rating exceeded or below-regulator finding goes to the review: each finding is settled with a model call, and a margin is a note, not a stop.
    for r in level_check(model) + [f for f in ratings_check(model, records) if f["rule"] in EXCEEDED]:
        cited = {(c["ref"], c["pin"]) for c in r["connections"]}
        same = [f for f in kept if cited & {(c["ref"], c["pin"]) for c in f.get("connections", [])}]
        for f in same:
            f.setdefault("rules_agree", []).append(r["rule"])
        if not same:
            added.append(r)
    return kept + added


def _missing_from_board(model: dict[str, Any], board: dict[str, Any]) -> dict[str, Any] | None:
    """One finding for the fitted, wired electrical parts the PCB file has no footprint for (a Bitaxe's Vcore bulk
    capacitors drawn in the schematic and never placed). It is read from the board file, so it is not second-looked or
    board-checked; settling decides whether the circuit needs the parts."""
    from .kicad_board_check import missing_parts

    refs = missing_parts(model["components"], model["nets"], board)
    if not refs:
        return None
    first = {r: next(((n["pin"], net) for net, nodes in model["nets"].items() if len(nodes) > 1
                      for n in nodes if n["ref"] == r), None) for r in refs}
    named = ", ".join(f"{r} ({model['components'][r].get('value', '')})" for r in refs[:12])
    return {"severity": "warning", "rule": "missing_from_board", "confidence": "high",
            "title": f"{len(refs)} fitted part{'s' if len(refs) > 1 else ''} in the schematic with no footprint on the PCB",
            "message": f"{named} {'are' if len(refs) > 1 else 'is'} fitted and wired in the schematic, but the PCB file has no "
                       "footprint for "+("them" if len(refs) > 1 else "it")+", so a board made from it is built without "
                       + ("them." if len(refs) > 1 else "it."),
            "why": "The circuit as drawn relies on these parts; unless they are fitted by hand or are optional, the built board "
                   "runs without them.",
            "fix": "Place the footprints on the PCB, or mark the parts DNP in the schematic if they are optional.",
            "components": refs, "connections": [{"ref": r, "pin": pn[0], "net": pn[1]} for r, pn in first.items() if pn],
            "basis": "board file: the schematic's fitted parts compared with the PCB's footprints",
            "standing": "upheld", "second_look": "not second-looked: read from the board file"}


def review(model: dict[str, Any], *, ask: Callable[[str], dict[str, Any]] | None = None, model_name: str | None = None,
           timeout_s: int = 420, second: bool = True, board: dict[str, Any] | None = None, rules: bool = True,
           power: bool = True, parts: Callable[[str], dict[str, Any] | None] | None = None,
           part_facts: dict[str, Any] | Path | None = None,
           datasheets: Callable[..., dict[str, Any] | None] | None = None, net_voltages: bool = True) -> dict[str, Any]:
    """Review a parsed netlist. ``ask`` takes the prompt and returns ``{ok, content, model?}``; the default is HS's text model chain.
    ``second`` runs the adversarial second look; without it every verified finding of the first read is reported.
    ``rules`` adds the exact checks of ``kicad_level_check`` (logic levels, open regulator outputs) the model did not make;
    they go through the second look, the board check and settling like the model's own. ``power`` asks a second,
    narrower read of the power paths alone and adds its findings the first read did not make; they are verified,
    second-looked and board-checked the same way, and marked ``"pass": "power"``.
    When ``parts`` (a fetcher like ``distributor_check.lcsc_fetcher``) is given, ``part_ratings_check`` also reads missing
    capacitor/resistor/inductor/regulator ratings from those records; the default ``None`` makes no lookup.
    When ``part_facts`` (a ``part_facts_index`` dict or JSON path) is given, verified datasheet ratings in the index are
    checked before falling through to ``parts``.
    When ``datasheets`` (a reader like ``datasheet_read.datasheet_reader()``) is given, each fitted IC's datasheet excerpt
    is fetched and checked against its pin connections before rule checks; findings are verified, marked
    ``"pass": "datasheet"`` with ``"datasheet": url``, and merged.
    ``net_voltages`` gives every read the DC voltages ``net_voltages.infer`` works out for nets whose names do not say
    them (dividers, pull-ups, fixed regulator outputs, battery packs), and the datasheet pass uses them to pick and show parts.
    When ``board`` (from ``kicad_board_check.board_view``) is given, each reported finding is checked against the PCB."""
    from .net_voltages import infer as infer_voltages
    from .part_ratings_check import records_for

    effective_parts = parts
    if part_facts is not None:
        from . import part_facts_index as pfi

        idx = pfi.load_index(Path(part_facts)) if isinstance(part_facts, (str, Path)) else part_facts
        effective_parts = pfi.chain_fetchers(pfi.to_ratings_fetcher(idx), parts)

    # Regulator outputs read from distributor records only when the caller allows lookups.
    voltages = infer_voltages(model, records_for(model, effective_parts) if effective_parts is not None else None) if net_voltages else None
    texts = digests(model, voltages=voltages)
    if ask is None:
        from .integrations.llm_text_client import call_llm_chat

        chosen = model_name or os.getenv("HARDWARE_SPLICER_REVIEW_MODEL") or DEFAULT_MODEL

        def ask(p: str) -> dict[str, Any]:
            return call_llm_chat(p, model=chosen, stage="schematic_review", json_mode=True, timeout_s=timeout_s, system=SYSTEM)
    got = read_in_parts(ask, lambda text: PROMPT.format(digest=text, max_findings=MAX_FINDINGS), texts)
    unread = unread_note(got["not_read"], len(texts))
    reply = got["reply"]
    boundary = f"{BOUNDARY} {BOARD_BOUNDARY}" if board is not None else BOUNDARY
    base = {"schema_version": SCHEMA, "claim_boundary": boundary, "components": len(model["components"]),
            "nets": len(model["nets"]), "digest_chars": sum(len(t["text"]) for t in texts), "read_in_pieces": len(texts),
            **({"not_read": unread} if unread and got["answers"] else {}),
            "board_checked": board is not None,
            **({"board": board.get("source")} if board is not None else {})}
    if not got["answers"]:
        why = got["not_read"][0]["why"]
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for" if why.startswith("the reply was not") else f"no model answered ({why})", "findings": [], "dropped": []}
    kept, dropped = verify(model, got["answers"][0]["findings"])
    for data in got["answers"][1:]:
        more, more_dropped = verify(model, data["findings"])
        kept, dropped = _add_new(kept, more), dropped + more_dropped
    power_note = None
    if power:
        # A second read with only the power paths in view: in one read they compete for the finding budget with
        # everything else, and lengthening that read lost other findings (measured on the fifth blind set).
        extra = read_in_parts(ask, lambda text: POWER_PROMPT.format(digest=text, max_findings=POWER_FINDINGS), texts)
        for data in extra["answers"]:
            more, more_dropped = verify(model, data["findings"][:POWER_FINDINGS * 2])
            kept = _add_new(kept, [{**f, "pass": "power"} for f in more[:POWER_FINDINGS]])
            dropped += [{**d, "pass": "power"} for d in more_dropped]
        if extra["not_read"]:
            of = f" for {len(extra['not_read'])} of {len(texts)} pieces" if len(texts) > 1 else ""
            power_note = f"the power-path read gave no usable answer{of} ({extra['not_read'][0]['why']})"
    ds_stats: dict[str, int] | None = None
    if datasheets is not None:
        from . import datasheet_read

        parts_asked = 0
        parts_with_datasheet = 0
        unusable_replies = 0
        for ref in datasheet_read.targets(model, DATASHEET_PARTS, voltages=voltages):
            ds = _read_datasheet(datasheets, model, ref, voltages)
            if ds is None:
                continue
            parts_with_datasheet += 1
            url = str(ds.get("url") or "")
            ds_excerpt = str(ds.get("excerpt") or "")
            if not ds_excerpt:
                continue
            parts_asked += 1
            ds_prompt = DATASHEET_PROMPT.format(
                part=datasheet_read.part_view(model, ref, voltages=voltages),
                excerpt=ds_excerpt,
                url=url,
                max_findings=DATASHEET_FINDINGS,
            )
            ds_reply = ask(ds_prompt)
            ds_data = _loads(str(ds_reply.get("content") or "")) if ds_reply.get("ok") else None
            if ds_data is not None and isinstance(ds_data.get("findings"), list):
                more, more_dropped = verify(model, ds_data["findings"][:DATASHEET_FINDINGS * 2])
                kept = _add_new(kept, [{**f, "pass": "datasheet", "datasheet": url} for f in more[:DATASHEET_FINDINGS]])
                dropped += [{**d, "pass": "datasheet", "datasheet": url} for d in more_dropped]
            else:
                unusable_replies += 1
        ds_stats = {
            "parts_asked": parts_asked,
            "parts_with_datasheet": parts_with_datasheet,
            "unusable_replies": unusable_replies,
        }
    if rules:
        kept = _with_rules(model, kept, parts=effective_parts)
    second_note = None
    if second and kept:
        upheld, disputed, unsettled = [], [], []
        for t in texts:  # each finding is put to the reader beside the piece that holds its parts
            here = [f for f in kept if any(c["ref"] in t["refs"] for c in f.get("connections", []))]
            kept = [f for f in kept if not any(f is h for h in here)]
            yes, no, note = second_look(model, here, ask, t["text"])
            second_note = second_note or note
            upheld, disputed, unsettled = upheld + yes, disputed + no, unsettled + (here if note else [])
        kept = upheld + disputed + unsettled + kept
    for f in kept:
        f.setdefault("standing", "not second-checked")
    if board is not None:
        from .kicad_board_check import check_finding

        for f in kept:
            bc = check_finding(f, model["components"], board, model["nets"])
            f["board_check"] = bc
            if bc["status"] in ("board differs", "not on the board"):
                f["standing"] = "schematic only"
        absent = _missing_from_board(model, board)
        if absent:
            kept.append(absent)
    counts = {"reported": len(kept), "upheld": sum(f["standing"] == "upheld" for f in kept),
              "disputed": sum(f["standing"] == "disputed" for f in kept),
              **({"schematic_only": sum(f["standing"] == "schematic only" for f in kept)} if board is not None else {}),
              "dropped_unverified": len(dropped),
              **{c: sum(f["confidence"] == c for f in kept) for c in CONFIDENCE}}
    return {**base, "ran": True, "model": reply.get("model"), "provider": reply.get("provider"), "findings": kept,
            "dropped": dropped, **({"second_look_note": second_note} if second_note else {}),
            **({"power_note": power_note} if power_note else {}),
            **({"datasheet_read": ds_stats} if ds_stats is not None else {}), "counts": counts}


def _project_source(path: Path) -> tuple[str | None, str | None]:
    """The GitHub repository and commit the schematic is checked out from, if it is, so the evidence step can read
    the project's own BOM and firmware; (None, None) otherwise."""
    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(path.parent), *args], capture_output=True, text=True, timeout=20,
                              check=False)
        return done.stdout.strip() if done.returncode == 0 else ""
    try:
        url, sha = git("remote", "get-url", "origin"), git("rev-parse", "HEAD")
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    return (m.group(1), sha or None) if m else (None, None)


def review_schematic(path: Path, board_path: Path | str | None = None, *, settle: bool = False,
                     **kwargs: Any) -> dict[str, Any]:
    """Review a schematic (or a .net); with ``settle``, also settle every upheld or disputed finding on checked
    evidence (``finding_evidence``), with the netlist and, when the schematic is in a GitHub checkout, the project."""
    path = Path(path)
    if board_path is not None and "board" not in kwargs:
        from .kicad_board_check import board_view

        kwargs = {**kwargs, "board": board_view(board_path)}

    def run(model: dict[str, Any]) -> dict[str, Any]:
        res = review(model, **kwargs)
        if settle and res.get("ran"):
            from . import finding_evidence

            repo, ref = _project_source(path)
            finding_evidence.settle_review(res, model, repo=repo, ref=ref)
        return res

    if path.suffix == ".net":
        return run(parse_netlist(path.read_text(encoding="utf-8", errors="replace")))
    from .model3d import resolve_kicad_cli

    cli = resolve_kicad_cli()
    if cli is None:
        raise KicadReviewError("kicad-cli not found: install KiCad or set HARDWARE_SPLICER_KICAD_CLI")
    from .kicad_sheet_files import exportable, note

    with tempfile.TemporaryDirectory() as tmp, exportable(path) as (sheet, sheets):
        out = Path(tmp) / "board.net"
        done = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "--output", str(out), str(sheet)],
                             capture_output=True, text=True, timeout=300, check=False)
        if not out.exists():
            raise KicadReviewError(f"kicad-cli could not export a netlist: {done.stderr.strip()[:300]}")
        res = run(parse_netlist(out.read_text(encoding="utf-8", errors="replace")))
    if note(sheets):
        res["sheet_files"] = {**sheets, "note": note(sheets)}
    return res


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    use_datasheets = "--datasheets" in args
    positional = [a for a in args if a != "--datasheets"]
    if len(positional) != 1 or any(a.startswith("-") for a in positional):
        print(__doc__, file=sys.stderr)
        return 2
    kwargs: dict[str, Any] = {}
    if use_datasheets:
        from . import datasheet_read

        kwargs["datasheets"] = datasheet_read.datasheet_reader()
    try:
        print(json.dumps(review_schematic(Path(positional[0]), **kwargs), indent=2))
    except (KicadReviewError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
