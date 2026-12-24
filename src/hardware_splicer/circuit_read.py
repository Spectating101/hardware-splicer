"""A language model reads the whole netlist, with HS's confirmed findings as leads, and HS looks up every connection it cites.

The rule checks know connections; most real mistakes need knowing the parts: a sensor's connector with supply and ground
exchanged, a symbol whose pins are numbered wrongly, two gate outputs swapped, an op-amp below its lowest supply. The model
is told to go through every part and connector one after the other and to compare it with the part's datasheet from memory.
What it reports must cite pins and nets as the netlist has them (``kicad_model_review.verify``); a second, adversarial
question then marks each as upheld or disputed. The judgement stays the model's: a finding is a reason to look.
"""
from __future__ import annotations

from typing import Any, Callable

from .kicad_model_review import SYSTEM, _loads, digest, second_look, verify

READER = "model reading"
MAX_FOUND = 10
MAX_LEADS = 14
PROMPT="""Below is the netlist of a KiCad schematic, part by part. Each pin line reads

    <pin number> <pin name> [<electrical type>] -> <net name>

"(unconnected)" means the pin is on a net by itself. A net named like Net-(U1-PA0) has no name in the drawing. A part marked NOT FITTED is not on the board. The NETS section lists all pins of each net.

This board has been drawn by a person and may hold mistakes that a rule check cannot see. Find them. Work through the board like this before you answer:

1. Take EVERY part with three or more pins, and EVERY connector, one after the other. From its value or name recall what it is and what its datasheet says: the number of each pin, what each pin must be connected to, what it may never be connected to. Compare that with the netlist pin by pin. In particular:
   - is the symbol's own pin numbering right for this part and package (regulators in SOT-223 and SOT-23, transistors, modules, displays, jacks)? A symbol can be wrong.
   - a connector or module named after a sensor, display, LED strip or other device: does its pin order fit that device (supply, ground, signal)?
   - both ends of each signal: does a transmit pin meet a receive pin, SDA meet SDA, a high-side output the high-side gate, D+ meet D+; are two signals exchanged compared with what the pins of the chip can do (an analog input needs an ADC pin, some pins are input only, some buses are fixed to certain pins)?
2. Follow every supply from where it enters to every part: is each regulator's input really fed, does each have what it needs outside (diode, coil, feedback divider, enable level, capacitors), does its rating carry the load named here, is any supply pin on the wrong voltage, can one source feed back into another, does a battery drain through a body diode?
3. For each transistor and diode: type (N or P, NPN or PNP), which way round, and can the driving pin switch it on AND off?
4. For each electrolytic capacitor, each reset, enable, boot and mode pin: right way round, and held at a defined level?
5. For analog parts: is each input biased and is the signal path not shorted by a capacitor to ground, op-amp inputs the right way round?
{leads}
Report a mistake only if the board as drawn would not do its job, would damage something, or breaks a plain requirement of the part. Not: style, missing test points, decoupling, ESD parts, unused GPIO, a choice you would only make differently. Do not guess: if you are not sure what a part is, do not report it.

For every mistake cite the connections it rests on, copied exactly from the netlist: part, pin number, net name. A mistake with a wrong citation is thrown away.
At most {n} mistakes, the most certain and most serious first.

Answer with one JSON object and nothing else:
{{"findings": [{{"title": "<one line>", "defect": "<what is wrong, one or two sentences, naming the pins>", "why": "<the fact about the part it rests on>", "fix": "<what to change>", "confidence": "high|medium|low", "connections": [{{"ref": "U1", "pin": "3", "net": "/SDA"}}]}}]{leadjson}}}

NETLIST
{digest}
"""
LEADS="""
Simple checks already found the following on this board; they are true statements about the connections. Do not repeat them as mistakes, but use them: say for each whether it really matters for these parts, and look at what stands around them, since one slip rarely comes alone.
{rows}
"""


def add_reading(report: dict[str, Any], model: dict[str, Any], ask: Callable[[str], dict[str, Any]]) -> None:
    """Read the circuit and add what is found to ``report["lines"]``; say in ``not_run`` when no usable answer came."""
    from .net_voltages import infer

    text = digest(model, voltages=infer(model, None))
    leads = [f for f in report["lines"] if f["tier"] != "note"][:MAX_LEADS]
    listed = LEADS.format(rows="\n".join(f"L{i}. {f['says']}" for i, f in enumerate(leads, 1))) if leads else ""
    reply = ask(PROMPT.format(digest=text, n=MAX_FOUND, leads=listed,
                              leadjson=', "leads": [{"n": 1, "matters": "yes|no", "why": "<short>"}]' if leads else ""))
    data = _loads(str(reply.get("content") or "")) if reply.get("ok") else None
    if data is None or not isinstance(data.get("findings"), list):
        report["not_run"].append({"check": READER, "why": str(reply.get("error") or "the reply was not the JSON asked for")[:240]})
        return
    kept, dropped = verify(model, data["findings"])
    note = None
    if kept:
        upheld, disputed, note = second_look(model, kept, ask, text)
        kept = kept if note else upheld + disputed
    for lead in data.get("leads") or []:
        try:
            line = leads[int(lead["n"]) - 1]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if str(lead.get("matters")).lower() == "no":
            line["doubted"] = str(lead.get("why") or "")[:240]
    lines = report["lines"]
    for f in kept:
        pins = [[c["ref"], c["pin"]] for c in f["connections"]]
        same = next((x for x in lines if READER not in x["found_by"] and x["tier"] != "note" and {tuple(p) for p in x["pins"]} & {tuple(p) for p in pins}), None)
        standing = f.get("standing", "not second-checked")
        row = {"tier": "stop" if standing == "upheld" and f["confidence"] != "low" else "look", "rule": "model_read", "says": f"{f['title']}. {f['message']}", "why": f["why"],
               "fix": f["fix"], "pins": pins, "nets": sorted({c["net"] for c in f["connections"]}), "standing": standing, "found_by": [READER]}
        if same is not None:
            same["found_by"].append(READER)
        lines.append(row)
    lines.sort(key=order)
    report["ran"].append({"check": READER, "model": reply.get("model"), "found": len(kept), "wrong_citations_dropped": len(dropped),
                          **({"second_look": note} if note else {})})


def order(line: dict[str, Any]) -> tuple[int, int, int]:
    """What a person should see first: grave and agreed, then grave, then the rest; a line the reader doubts goes down one step."""
    tier = {"stop": 0, "look": 2, "note": 4}[line["tier"]] + (1 if line.get("doubted") else 0)
    return (tier, -len(line["found_by"]), 0 if line["rule"] == "model_read" else 1)
