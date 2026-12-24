"""A model writes down what a request says the machine must do, as rules HS can run. HS keeps only what the request says.

``request_reader`` reads a request's facts (a budget, a size, a setpoint). This reads its behaviour: "when the lid opens the
motor stops", "hold 37 C", "every 6 hours water for 10 s", "the A button". The rules are the ones ``behaviour_checks`` runs.
They are written before any design exists, by a model that is not the designer.

A model also invents, so every rule must quote the request, and every figure in a rule must be in its quote (times may be
written in minutes or hours; HS checks the conversion). A rule whose figure is not there is set aside, not corrected. Where
the client names a limit without a figure ("when the battery is low") the rule is kept with the figure open: the designer
must choose one and say why, and the report says who chose it.

    PYTHONPATH=src python -m hardware_splicer.behaviour_reader request.txt [--model neon] [--account a]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from . import behaviour_checks as bc
from .request_reader import _DOLLAR, _figures, _flat, _loads

SCHEMA = "hardware_splicer.behaviour_reader.v1"
PROMPT = """Below is a request from a client who wants a machine built. Write down what the machine must DO, as rules a test rig
can run against its firmware. Do not design anything. Do not add behaviour the client did not ask for.

First name the SIGNALS the rules need, in snake_case, using the client's words:
- "event": something that is so or is not so, and that the machine must notice: a button, a lid, a limit switch, a jam, a person.
  Name it for the state that is true ("lid_closed", "button_a"). "momentary": true for a push button or a passing item.
- "quantity": something with a figure: a temperature, a level, a voltage, a position, a joystick or knob. Give "unit" as the client
  writes it. For a stick or knob a person moves add "dial": true, unit "%", 0 to 100 with 50 as the centre of a stick. A joystick or
  analog stick is two of them, "<stick>_x" (100 is right) and "<stick>_y" (100 is down), each with its own report and its two rules.
- "output": something the machine switches: a motor direction, a heater, a pump, a lamp, a beeper. A motor that must run both ways is
  two outputs ("opening", "closing"). A phone or screen that must sleep and wake is an output too ("phone_awake"): off is asleep.
- For keys in general ("a key", "one press") use one momentary event ("key") and one report ("key_sent"). Keys the client names, or tells
  apart by where they are, are momentary events of their own beside it, with a report for what they give together: "Ctrl on the left with a
  digit on the right gives a shortcut" is a "when" rule from "ctrl_left" and "digit_right" to "shortcut_sent". Letting go is a rule too: "a
  key must stop within 80 ms of letting go" is "when" key "off", "then" key_sent "off", within_s 0.08.
- A cable that may come out is an event named for being plugged in ("cable_in"); its coming out is a "fault" of kind sensor_lost.
- "report": something a phone, computer or console must be told: a gamepad button or axis, a key, a printed line.

Then write the RULES. Every rule has "quote": the client's own words, copied exactly, one phrase or sentence. Types:
- "when": {{"type": "when", "quote": "...", "when": COND, "then": COND, "within_s": n, "held_s": n, "after_s": n, "for_s": n, "until": COND, "only": true}}
  held_s: how long the condition must have lasted first ("if it stays blocked for 12 seconds" is held_s 12, not for_s). for_s: how long the
  machine then does it. after_s: a delay before it does it. until: it stays so until then. Leave out what the client does not say. "only": true when the client makes every condition necessary ("only", "unless", "as long as", "must be closed first").
- "hold": {{"type": "hold", "quote": "...", "signal": "<quantity>", "value": n, "tol": n, "within_s": n, "when": COND}}
- "never": {{"type": "never", "quote": "...", "cond": COND}}
- "toggle": {{"type": "toggle", "quote": "...", "event": "<event>", "output": "<output>"}} one button that turns something on, then off.
- "count": {{"type": "count", "quote": "...", "event": "<event>", "n": n, "then": COND}} on the n-th one, not before; n is 2 or more.
  "One press must give one letter, never two" is no count but a "when" rule from the press to its report; add "once": true.
- "repeats": {{"type": "repeats", "quote": "...", "when": COND, "then": COND, "n": n}} the machine itself does it n times in a row, then no more ("takes 24
  pictures", "stamps 5 bags, then stops"): "then" is the one report or output that comes on each time. "within_s" only if the client says how long. What it does when the last one is done
  ("then it beeps") is a second such rule with the same "when", "then" and "n", and "finally": COND.
- "every": {{"type": "every", "quote": "...", "every_s": n, "for_s": n, "then": COND}}
  "At most once every 2 minutes" is a limit and no such rule: leave it in "not_testable".
- "at": {{"type": "at", "quote": "...", "time": "HH:MM", "then": COND, "for_s": n}}
- "always": {{"type": "always", "quote": "...", "then": COND}} it simply runs whenever the machine has power (charging, a fan that never stops).
- "together": {{"type": "together", "quote": "...", "events": ["<event>", ...]}} these buttons must work pressed at the same time.
  Of keys in general, on a keyboard or keypad ("several keys at once must all register"): {{"type": "together", "quote": "...", "event": "<the
  key in general>", "n": n}}; n only if the client gives a number. HS then tries every key alone and many at once, extra keys included.
- "fault": {{"type": "fault", "quote": "...", "fault": {{"kind": "sensor_lost" | "output_dead" | "power_cut", "signal": "<which>"}}, "then": COND}}
COND is {{"all": [ATOM, ...]}} or {{"any": [ATOM, ...]}}. An ATOM is {{"signal": "<name>", "op": OP}} or {{"signal": ..., "op": OP, "value": n}}:
events and outputs take "on" or "off"; quantities take "above", "below" or "within" with a value; reports take "on", "off", or for an
axis "above" / "below" with a value from -1 to 1. "then" takes outputs, quantities and reports. "when" takes events and quantities.

Rules for figures:
- A value must be the client's own figure, in the client's unit, and stand in the quote. Do not convert it.
- Times go in seconds; the client's figure must stand in the quote ("half an hour" is 1800).
- Where the client names a limit but gives no figure ("when the battery is low"), set "value": null. Never make one up.
- For a dial, use above 90 and below 10, with the report above 0.7 and below -0.7.

If the client wants something to run but does not say what starts it, add one momentary event "start" with "assumed": true, and a "when" rule
from it that quotes the words saying it must run. Do this only when no other rule turns that output on, and not for something that runs
whenever there is power ("always").

Name the MAIN JOB: what the machine is for when nothing goes wrong ("a pusher-indexer for cassava chips" pushes the root forward, one
slice at a time). Clients often name the machine and then describe only its exceptions ("if it hits a stone, retract"). The main job still
needs a rule of its own: if no sentence says when it happens, use the assumed "start" above and quote the words that name the machine. Give
"main_job": {{"quote": "...", "does": "<a few plain words>", "signals": ["<the outputs or reports that do it>"]}}. If no output of a
controller could do it (a bracket, a case), leave "signals" empty.

Write one rule per button and per direction when the client lists several; an ordinary part of a named thing counts as listed (a D-pad is
four directions). What should happen at each end of a movement, and what stops something that was started, are rules too if the client says
them. A condition in which nothing may be reported ("no button may reach the phone while the lid is closed") is one "never" rule per report.
Behaviour the rules cannot say, or that happens in software on a phone or computer, goes in "not_testable" with its quote. Only behaviour:
leave out sizes, weights, prices, the power supply, the place, what the client owns and other parts of the request HS checks elsewhere.

Answer with JSON only:
{{"signals": {{"<name>": {{"kind": "...", "unit": "...", "momentary": true, "dial": true, "what": "<a few plain words>"}}}},
 "rules": [...], "main_job": {{"quote": "...", "does": "...", "signals": ["..."]}}, "not_testable": [{{"quote": "...", "why": "..."}}]}}

=== REQUEST ===
{request}"""

_LIMITED = re.compile(r"\b(?:at most|no more than|not more (?:often )?than|maximum|max\.?|up to|at least [\d.]+ ?\w+ (?:between|apart))\b", re.I)
_TIMES = ("within_s", "held_s", "after_s", "for_s", "every_s")
_FACTORS = (1.0, 60.0, 3600.0, 86400.0, 0.001)
_CONDS = ("when", "then", "cond", "until", "finally")


def _cond(v: Any) -> Any:
    """A lone atom or a bare list of them means "all"."""
    if isinstance(v, dict) and v.get("signal"):
        return {"all": [v]}
    return {"all": v} if isinstance(v, list) else v


def _time_said(seconds: float, quote: str) -> bool:
    said = _figures(quote) + [1.0 for _ in re.finditer(r"(?<!half )\b(?:an?|each|every|per|one)\s+(?:second|minute|hour|day)\b", quote, re.I)]
    said += [24.0] if re.search(r"\b(?:daily|every day|once a day)\b", quote, re.I) else []
    return any(abs(seconds - n * k) <= 1e-6 * max(1.0, seconds) for n in said for k in _FACTORS)


def verify(request: str, data: dict[str, Any]) -> dict[str, Any]:
    """The model's rules, held to the request: (signals, rules, set aside)."""
    text = _flat(request)
    signals: dict[str, dict[str, Any]] = {}
    for name, s in (data.get("signals") if isinstance(data.get("signals"), dict) else {}).items():
        if re.fullmatch(r"[a-z][a-z0-9_]{0,40}", str(name)) and isinstance(s, dict) and s.get("kind") in bc.KINDS:
            signals[name] = {"kind": s["kind"], **{k: str(s[k])[:120] for k in ("unit", "what") if s.get(k)}, **{k: True for k in ("momentary", "dial", "assumed") if s.get(k) is True}}
    rules, aside = [], []

    def drop(rule: Any, why: str) -> None:
        aside.append({"kind": "rule", "quote": str(rule.get("quote") or "") if isinstance(rule, dict) else "", "why": why})

    # a figure the client gave a signal in one place ("140 C max") stands where another sentence relies on it ("if overtemp")
    given: dict[str, set[float]] = {}
    for rule in data.get("rules") if isinstance(data.get("rules"), list) else []:
        if isinstance(rule, dict) and _flat(str(rule.get("quote") or "")) and _flat(str(rule["quote"])) in text:
            for a in [a for k in _CONDS for a in bc.atoms(_cond(rule.get(k))) if isinstance(a, dict)] + [rule]:
                if bc._finite(a.get("value")) and a["value"] in _figures(str(rule["quote"])):
                    given.setdefault(str(a.get("signal")), set()).add(a["value"])
    for rule in data.get("rules") if isinstance(data.get("rules"), list) else []:
        if not isinstance(rule, dict):
            continue
        rule = {k: _cond(v) if k in _CONDS else v for k, v in rule.items() if v is not None and k != "id"}
        quote = str(rule.get("quote") or "").strip()
        if len(_flat(quote)) < 3 or _flat(quote) not in text:
            drop(rule, "a model wrote a rule whose words are not in the request; left out")
            continue
        rule = bc.once(rule, signals)  # a press that is to count once is a press and its report, which HS checks with bouncing contacts
        if "once" in rule and not (rule["once"] is True and rule.get("type") == "when"):
            rule.pop("once")
        figures, problem = _figures(quote), None
        if rule.get("type") == "together" and rule.get("n") is not None and rule["n"] not in figures:
            rule.pop("n")
        for k in _TIMES:  # a time the client did not say is HS's to set, so it is dropped; the rule stands without it
            if k in rule and not (bc._finite(rule[k]) and _time_said(float(rule[k]), quote)):
                if k == "every_s" or (k in ("for_s", "after_s", "held_s") and bc._finite(rule[k]) and rule[k] > 0):
                    problem = f"the time in {k} is not in the client's words"
                rule.pop(k)
        if rule.get("type") == "count" and rule.get("n") not in figures:
            problem = "the count is not in the client's words"
        if rule.get("type") == "every" and _LIMITED.search(quote):  # "at most once every 2 minutes" forbids, it asks for nothing on time
            problem = "the client sets a limit on how often it may happen, not a rhythm it must keep"
        if rule.get("type") == "repeats" and rule.get("n") not in figures and not (rule.get("finally") and any(
                isinstance(o, dict) and o.get("type") == "repeats" and not o.get("finally") and o.get("n") == rule.get("n") and _flat(str(o.get("quote") or "-")) in text and o["n"] in _figures(str(o["quote"]))
                for o in data["rules"])):
            problem = "how many times is not in the client's words"
        if rule.get("type") == "at":
            hh, _, mm = str(rule.get("time") or "").partition(":")
            hour = float(hh) if hh.isdigit() else -1.0
            if not ({hour, hour - 12.0 if hour > 12 else hour, 12.0 if hour == 0 else hour} & set(figures)) and not re.search(r"\b(noon|midnight)\b", quote, re.I):
                problem = "the time of day is not in the client's words"
        if rule.get("tol") is not None and rule["tol"] not in figures:
            rule.pop("tol")
        spots = [a for k in _CONDS for a in bc.atoms(rule.get(k)) if isinstance(a, dict)] + ([rule] if rule.get("type") == "hold" else [])
        dialled = any((signals.get(a.get("signal")) or {}).get("dial") for a in spots)
        for a in spots:
            kind = (signals.get(a.get("signal")) or {}).get("kind")
            if a is not rule and a.get("op") in ("on", "off"):
                a.pop("value", None)
            elif kind == "quantity" and not (signals[a["signal"]].get("dial")) or kind == "report" and not dialled:
                if a.get("value") is None:
                    a["open"] = True
                elif not bc._finite(a["value"]) or not any(abs(abs(a["value"]) - f) <= 1e-9 for f in [*figures, *given.get(str(a.get("signal")), ())]):
                    problem = f"the figure {a['value']!r} for {a['signal'].replace('_', ' ')} is not in the client's words"
        if problem is None:
            # an open figure is filled by the designer later; the shape is checked now with a stand-in
            stand = json.loads(json.dumps(rule))
            for a in [x for k in _CONDS for x in bc.atoms(stand.get(k)) if isinstance(x, dict)] + [stand]:
                if a.get("open"):
                    a["value"] = 1.0
            problem = bc.rule_problem(stand, signals)
        if problem:
            drop(rule, f"HS set this rule aside: {problem}")
            continue
        rules.append(rule)
    # an assumed start is only for what nothing else starts
    guess = {n for n, s in signals.items() if s.get("assumed")}
    starts = {a["signal"] for r in rules if not guess & {x["signal"] for x in bc.atoms(r.get("when"))} for a in bc.atoms(r.get("then")) if a.get("op") == "on"}
    starts |= {r["output"] for r in rules if r["type"] == "toggle"}
    rules = [r for r in rules if not (guess & {x["signal"] for x in bc.atoms(r.get("when"))} and all(a["signal"] in starts for a in bc.atoms(r["then"])))]
    # "everything stops": what no rule ever starts cannot be seen to stop, and must not keep the rest from being tried
    begun = {a["signal"] for r in rules for a in bc.atoms(r.get("then")) if a.get("op") == "on"} | {r["output"] for r in rules if r["type"] == "toggle"}
    for r in rules:
        ends = bc.atoms(r.get("then"))
        never = [a for a in ends if a.get("op") == "off" and a["signal"] not in begun and signals[a["signal"]]["kind"] == "output"]
        if "all" in (r.get("then") or {}) and never and len(never) < len(ends):
            r["then"] = {"all": [a for a in ends if a not in never]}
            aside.append({"kind": "behaviour", "quote": r["quote"], "why": f"no rule says when {' or '.join(a['signal'].replace('_', ' ') for a in never)} comes on, so stopping it cannot be tried"})
    for row in data.get("not_testable") if isinstance(data.get("not_testable"), list) else []:
        if isinstance(row, dict) and _flat(str(row.get("quote") or "")) and _flat(str(row["quote"])) in text:
            aside.append({"kind": "behaviour", "quote": str(row["quote"]), "why": str(row.get("why") or "no rule can say this")[:300]})
    job = data.get("main_job") if isinstance(data.get("main_job"), dict) else None
    if job and _flat(str(job.get("quote") or "")) and _flat(str(job["quote"])) in text:
        job = {"quote": str(job["quote"]).strip(), "does": str(job.get("does") or "")[:160],
               "signals": [n for n in job.get("signals") or [] if isinstance(n, str) and (signals.get(n) or {}).get("kind") in ("output", "report", "quantity")]}
    else:
        job = None
    return {"signals": signals, "rules": rules, "aside": aside, **({"main_job": job} if job else {})}


def read(request: str, *, ask: Callable[[str], Any] | None = None, model: str = "neon", account: str = "") -> dict[str, Any]:
    if not request.strip():
        raise ValueError("request must not be empty")
    if ask is None:
        from .salvage_judge import gemini_ask

        ask = gemini_ask(model, account, thinking="medium", timeout_s=600)
    base = {"schema_version": SCHEMA}
    try:
        reply = ask(PROMPT.format(request=request.strip()).replace("$", _DOLLAR))
    except Exception as exc:  # no reading is a reported state, never an empty one that looks like "nothing to do"
        return {**base, "ran": False, "why": f"no model answered ({type(exc).__name__}: {str(exc)[:200]})"}
    content = reply.get("text") or reply.get("content") or "" if isinstance(reply, dict) else str(reply or "")
    data = _loads(str(content).replace(_DOLLAR, "$"))
    if data is None or not isinstance(data.get("rules"), list):
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for"}
    return {**base, "ran": True, **verify(request, data)}


_ACTS = ("setpoint", "schedule", "fault")


def spec(reading: dict[str, Any], facts: list[dict[str, Any]] | None = None, request: str = "") -> dict[str, Any]:
    """The function spec for a reading. ``facts`` (``request_reader``'s, a second reading of the same words) show what the rules
    left out: a setpoint, a time of day or an "if X, do Y" whose words no rule quotes is listed as not checked."""
    other = [_flat(str(f.get("quote") or "")) for f in facts or [] if f.get("kind") not in (*_ACTS, "actuator", "sensor")]
    # what the model could not turn into a rule, less what is no behaviour: a budget, a size, the things the client owns
    left = [a for a in reading.get("aside") or [] if a.get("kind") != "behaviour" or not any(o and (o in _flat(a["quote"]) or _flat(a["quote"]) in o) for o in other)]
    said = [_flat(str(r.get("quote") or "")) for r in [*(reading.get("rules") or []), *left]]
    for f in facts or []:
        words = _flat(str(f.get("quote") or ""))
        if f.get("kind") in _ACTS and words and not any(words in s or s in words or len(set(words.split()) & set(s.split())) >= 0.6 * len(set(words.split())) for s in said if s):
            left.append({"kind": f["kind"], "quote": f["quote"], "why": "another reading found this and no rule covers it"})
    out = bc.make_spec(reading.get("signals") or {}, reading.get("rules") or [], left,
                       [{"kind": f["kind"], "quote": f["quote"]} for f in facts or [] if f.get("kind") in ("actuator", "sensor")])
    if job := reading.get("main_job"):
        out["main_job"] = {**job, "rules": bc.does(job["signals"], out["rules"])}
    if re.search(r"\b(?:android|phones?)\b", request, re.I) and re.search(r"\bgame\s*-?(?:pad|controller)\b", request, re.I):
        out["gamepad_host"] = "android"  # which number means which button is then a matter of fact, and is checked
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("request", help="a text file holding the client's request")
    ap.add_argument("--model", default="neon")
    ap.add_argument("--account", default="")
    ns = ap.parse_args(argv)
    got = read(Path(ns.request).read_text(encoding="utf-8"), model=ns.model, account=ns.account)
    print(json.dumps({**got, "spec": spec(got) if got.get("ran") else None}, indent=1, ensure_ascii=False))
    return 0 if got.get("ran") else 1


if __name__ == "__main__":
    sys.exit(main())
