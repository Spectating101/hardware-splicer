"""A model reads a client's request into facts. HS keeps only the facts whose words and numbers are in the request.

`prompt_to_job.scope_prompt` reads a request with patterns. It is exact where a pattern fits and blind elsewhere: on ten
unseen requests (docs/status/generated/request-reading-batch1-20261218) it missed sizes in inches, took a setpoint for
the room's temperature, and has no notion of a schedule, a fault behaviour or a device the client owns that is not in
the donor catalogue. A model reads all of those, but a model also invents. So:

1. The model lists every fact the request states, each with the request's own words (``quote``), the figure as written
   and the unit as written. It converts nothing.
2. HS drops a fact whose quote is not in the request, whose figure is not in its quote, or whose unit HS does not
   know. HS does the unit conversion itself.
3. ``reconcile`` lays the model's reading beside the pattern reader's, field by field. Where both state a figure and
   agree it is settled. Anything else is listed as open with both values and the quote: neither reader overrides the
   other, and nothing is settled on one reader's word.

    PYTHONPATH=src python -m hardware_splicer.request_reader request.txt [--model neon] [--account a]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.request_reader.v1"
BOUNDARY = ("A language model's reading of a client's request. HS checked that each fact's words are in the request "
            "and each figure is in those words, and converted the units itself. It did not check that the model "
            "found every fact, nor what a fact without a figure means.")
KINDS = ("budget", "power_source", "supply_voltage", "wall_limit", "power_limit", "runtime", "size", "mass", "ambient",
         "setpoint", "schedule", "owned_device", "actuator", "sensor", "fault")
SOURCES = ("mains", "battery", "solar", "vehicle", "usb")
PROMPT = """Below is a request from a client who wants a small machine built.

List EVERY fact the request states that a designer must respect, one row per fact. Copy, do not convert: give each
figure and unit exactly as the client wrote them (inches stay inches, days stay days). Do not add facts the request
does not state, and do not guess a figure.

Row kinds:
- "budget": what they will spend. value: the amount. unit: the currency as written ("NT$", "US$").
- "power_source": where power comes from. value: one of "mains", "battery", "solar", "vehicle", "usb".
- "supply_voltage": a supply voltage they name (wall, vehicle line, adapter). value in volts, unit "V".
- "wall_limit": a breaker, circuit or current limit at the supply. value, unit "A".
- "power_limit": a limit on the machine's power draw. value, unit "W".
- "runtime": how long it must run with no charging or no sun. value and unit as written ("hours", "days").
- "size": the outer size limit. value: the three figures as a list. unit as written ("cm", "mm", "inches"); when
  the sides are in different units, the three units in order ("m, mm, mm"). If the request limits only one or two
  sides, give just those figures.
- "mass": the weight limit of the machine itself (not material it handles). value, unit as written.
- "ambient": the highest temperature of the place it works in (not a temperature the machine makes). value, unit "C".
- "setpoint": a figure the machine must reach, hold, count, time or stay within. value, unit as written, and
  role: "target", "min", "max", "range_low" or "range_high".
- "schedule": times of day it acts. value: the list of times as "HH:MM".
- "owned_device": a spare or broken device the client says they have. value: null.
- "actuator": something the machine must move, heat, pump, light or sound. value: null.
- "sensor": something the machine must measure or detect. value: null.
- "fault": an "if X happens, do Y" the client asks for. value: null.

Answer with JSON only:
{{"facts": [{{"kind": "<kind>", "quote": "<the request's own words for this fact, copied exactly, one phrase or
  sentence>", "what": "<the fact in a few plain words>", "value": <number, list or null>, "unit": "<as written, or
  null>", "role": "<for setpoints, else null>"}}]{inside_form}}}
{inside}
=== REQUEST ===
{request}"""

_NUM = r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_LEN_MM = {"mm": 1.0, "millimetre": 1.0, "millimeter": 1.0, "cm": 10.0, "centimetre": 10.0, "centimeter": 10.0,
           "m": 1000.0, "in": 25.4, "inch": 25.4, "inche": 25.4, '"': 25.4}
_MASS_G = {"g": 1.0, "gram": 1.0, "kg": 1000.0, "kilogram": 1000.0, "kilo": 1000.0, "lb": 453.6, "pound": 453.6,
           "台斤": 600.0, "catty": 600.0, "cattie": 600.0}
_TIME_H = {"h": 1.0, "hr": 1.0, "hour": 1.0, "day": 24.0, "night": None, "min": 1 / 60.0, "minute": 1 / 60.0}
_CURRENCY = {"nt$": "budget_ntd", "ntd": "budget_ntd", "twd": "budget_ntd", "nt": "budget_ntd",
             "us$": "budget_usd", "usd": "budget_usd", "$": "budget_usd"}


# Gemini's web page typesets whatever stands between two dollar signs as a formula, which scrambled every reply that
# quoted an "NT$" budget (22 Dec 2026). The model is shown this sign instead and HS turns it back before parsing.
_DOLLAR = "\uff04"


def _flat(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


def _unit(table: dict, unit: Any):
    """The table's factor for a unit as a client writes it: case and a plural "s" aside."""
    u = str(unit or "").strip().lower().rstrip(".")
    for cand in (u, u.rstrip("s")):
        if cand in table:
            return table[cand]
    return None


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "eleven": 11, "twelve": 12, "a dozen": 12, "half a": 0.5, "half an": 0.5}


def _figures(text: str) -> list[float]:
    """Every figure the words give: digits, digits with a thousands "k" ("NT$8.5k" is 8500) and the small number
    words a client writes ("three vials", "a dozen", "half a kilo")."""
    out = [float(m.group(1).replace(",", "")) for m in re.finditer(_NUM, text)]
    out += [float(m.group(1).replace(",", "")) * 1000.0 for m in re.finditer(_NUM + r"\s?[kK]\b", text)]
    out += [float(v) for w, v in _WORDS.items() if re.search(r"\b" + w + r"\b", text, re.I)]
    return out


def _loads(content: str) -> dict[str, Any] | None:
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(content[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _number(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")):
        return None
    return float(x)


def verify(request: str, rows: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(kept, dropped). A kept fact's quote is in the request and every figure it gives is in that quote."""
    text = _flat(request)
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in KINDS:
            dropped.append({"row": row, "why": "not a fact row of a known kind"})
            continue
        quote = str(row.get("quote") or "").strip()
        if len(_flat(quote)) < 5 or _flat(quote) not in text:
            dropped.append({"row": row, "why": "the quoted words are not in the request"})
            continue
        kind, value = row["kind"], row.get("value")
        out = {"kind": kind, "quote": quote, "what": str(row.get("what") or "").strip(), "value": None,
               "unit": (str(row["unit"]).strip() if row.get("unit") not in (None, "") else None)}
        if kind == "power_source":
            if value not in SOURCES:
                dropped.append({"row": row, "why": f"power_source must be one of {list(SOURCES)}"})
                continue
            out["value"] = value
        elif kind == "schedule":
            times = value if isinstance(value, list) else []
            ok = bool(times) and all(isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t)
                                     and (t in quote or t.lstrip("0") in quote) for t in times)
            if not ok:
                dropped.append({"row": row, "why": "a schedule time is not in the quoted words as HH:MM"})
                continue
            out["value"] = list(times)
        elif kind in ("owned_device", "actuator", "sensor", "fault"):
            pass  # words only: the quote is the fact
        else:
            wanted = value if isinstance(value, list) else [value]
            nums = [_number(v) for v in wanted]
            if not nums or None in nums or (kind == "size") != (len(nums) == 3):
                dropped.append({"row": row, "why": "the value is not a finite number (three for a size)"})
                continue
            seen = _figures(quote)
            if any(not any(abs(n - s) <= 1e-9 for s in seen) for n in nums):
                dropped.append({"row": row, "why": "a figure is not in the quoted words (figures must be copied, "
                                                   "not converted)"})
                continue
            out["value"] = nums if kind == "size" else nums[0]
            if kind == "setpoint":
                out["role"] = row.get("role") if row.get("role") in ("target", "min", "max", "range_low",
                                                                     "range_high") else None
        kept.append(out)
    return kept, dropped


def normalise(kept: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """HS's own conversion of the kept facts into its constraint names: ({field: {value, quote}}, unreadable).

    Two facts for one field that convert to different values are both set aside as unreadable: HS does not pick."""
    found: dict[str, list[tuple[Any, str]]] = {}
    unreadable: list[dict[str, Any]] = []

    def put(field: str, value: Any, fact: dict[str, Any]) -> None:
        found.setdefault(field, []).append((value, fact["quote"]))

    for f in kept:
        kind, v, unit = f["kind"], f["value"], f["unit"]
        if kind == "budget":
            field = _CURRENCY.get(str(unit or "").strip().lower().replace(" ", ""))
            put(field, v, f) if field else unreadable.append({"fact": f, "why": f"currency {unit!r} not known"})
        elif kind == "power_source":
            put("power_source", v, f)
        elif kind == "supply_voltage":
            put("supply_v", v, f)
        elif kind == "wall_limit":
            put("wall_limit_a", v, f)
        elif kind == "power_limit":
            k = {"w": 1.0, "kw": 1000.0, "mw": 0.001}.get(str(unit or "").strip().lower())
            put("max_load_w", v * k, f) if k else unreadable.append({"fact": f, "why": f"power unit {unit!r} not known"})
        elif kind == "runtime":
            k = _unit(_TIME_H, unit)
            put("min_runtime_h", round(v * k, 4), f) if k else unreadable.append(
                {"fact": f, "why": f"time unit {unit!r} not known"})
        elif kind == "size":
            # one unit for all three sides, or one for each ("0.8 m by 500 mm by 420 mm": "m, mm, mm")
            units = [u.strip() for u in str(unit or "").split(",")]
            ks = [_unit(_LEN_MM, u) for u in (units * 3 if len(units) == 1 else units)]
            if len(ks) == 3 and all(ks):
                put("max_dims_mm", sorted((round(x * k, 1) for x, k in zip(v, ks)), reverse=True), f)
            else:
                unreadable.append({"fact": f, "why": f"length unit {unit!r} not known"})
        elif kind == "mass":
            k = _unit(_MASS_G, unit)
            put("max_mass_g", round(v * k, 1), f) if k else unreadable.append(
                {"fact": f, "why": f"mass unit {unit!r} not known"})
        elif kind == "ambient":
            if str(unit or "").strip().lower().lstrip("°") in ("c", "celsius"):
                put("ambient_c", v, f)
            else:
                unreadable.append({"fact": f, "why": f"temperature unit {unit!r} not known (Celsius only)"})
    out: dict[str, Any] = {}
    for field, vals in found.items():
        if all(v == vals[0][0] for v, _ in vals):
            out[field] = {"value": vals[0][0], "quote": vals[0][1]}
        else:
            unreadable.append({"field": field, "why": "the request gives this more than once with different values",
                               "values": [{"value": v, "quote": q} for v, q in vals]})
    # A current limit at the supply the client names caps the machine's power on any supply: a 15 A breaker on
    # 110 V mains, or "at most 20 A" from a 12 V vehicle line.
    if "wall_limit_a" in out and "supply_v" in out:
        out["wall_limit_w"] = {"value": round(out["wall_limit_a"]["value"] * out["supply_v"]["value"], 2),
                               "quote": out["wall_limit_a"]["quote"]}
    return out, unreadable


def read(request: str, *, ask: Callable[[str], Any] | None = None, model: str = "neon", account: str = "", inside: str = "") -> dict[str, Any]:
    """``inside``: see ``idea_reader.read``. ``ask`` takes the prompt and returns the reply (text, or a dict with ``text`` or ``content``). The default asks
    Gemini through the web app, as the salvage judge does."""
    if not request.strip():
        raise ValueError("request must not be empty")
    from .request_parts import FORM

    if ask is None:
        from .salvage_judge import gemini_ask

        ask = gemini_ask(model, account, thinking="medium", timeout_s=600)
    base = {"schema_version": SCHEMA, "claim_boundary": BOUNDARY}
    try:
        reply = ask(PROMPT.format(request=request.strip(), inside=inside, inside_form=FORM if inside else "").replace("$", _DOLLAR))
    except Exception as exc:  # no reading is a reported state, never an empty one that looks like "no facts"
        return {**base, "ran": False, "why": f"no model answered ({type(exc).__name__}: {str(exc)[:200]})", "facts": []}
    content = reply.get("text") or reply.get("content") or "" if isinstance(reply, dict) else str(reply or "")
    data = _loads(str(content).replace(_DOLLAR, "$"))
    if data is None or not isinstance(data.get("facts"), list):
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for", "facts": []}
    kept, dropped = verify(request, data["facts"])
    constraints, unreadable = normalise(kept)
    return {**base, "ran": True, "facts": kept, "dropped": dropped, "constraints": constraints, "unreadable": unreadable, **({"inside": data.get("inside")} if inside else {})}


# pattern reader's field -> the model reading's field
_FIELDS = (("budget_ntd", "budget_ntd"), ("budget_usd", "budget_usd"), ("max_dims_mm", "max_dims_mm"),
           ("max_mass_g", "max_mass_g"), ("ambient_c", "ambient_c"), ("min_runtime_h", "min_runtime_h"))


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    try:
        return abs(float(a) - float(b)) <= 0.01 * max(abs(float(a)), abs(float(b)), 1e-9)
    except (TypeError, ValueError):
        return a == b


def reconcile(scope: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    """The pattern reader's constraints beside the model's, field by field. ``settled`` only where both state it and
    agree; everything else is ``open`` with both values. A pattern figure counts as stated only if it came from the
    prompt (a default is HS's, not the client's)."""
    c, m = scope.get("constraints") or {}, reading.get("constraints") or {}
    rows: list[dict[str, Any]] = []

    def row(field: str, pattern: Any, model: dict[str, Any] | None) -> None:
        mv = model["value"] if model else None
        if pattern is not None and model is not None:
            status = "agree" if _same(pattern, mv) else "differ"
        elif pattern is None and model is None:
            return
        else:
            status = "pattern_only" if model is None else "model_only"
        rows.append({"field": field, "status": status, "pattern": pattern, "model": mv,
                     "quote": model["quote"] if model else None})

    def stated(field: str) -> Any:
        e = c.get(field)
        return e["value"] if isinstance(e, dict) and str(e.get("source", "")).startswith("prompt") else None

    for pf, mf in _FIELDS:
        row(pf, stated(pf), m.get(mf))
    mains = m.get("power_source", {}).get("value") == "mains"
    row("mains_v" if mains or "mains_v" in c else "rail_v", stated("mains_v") if mains or "mains_v" in c else stated("rail_v"),
        m.get("supply_v"))
    limit = min((x for x in (m.get("max_load_w"), m.get("wall_limit_w")) if x), key=lambda x: x["value"], default=None)
    row("max_load_w", stated("max_load_w"), limit)
    if not reading.get("ran"):
        return {"ran": False, "why": reading.get("why"), "settled": [], "open": [], "fields": []}
    return {"ran": True, "fields": rows, "settled": [r["field"] for r in rows if r["status"] == "agree"],
            "open": [r for r in rows if r["status"] != "agree"],
            "beyond_patterns": {k: [f for f in reading.get("facts", []) if f["kind"] == k]
                                for k in ("schedule", "setpoint", "owned_device", "actuator", "sensor", "fault")},
            "dropped": reading.get("dropped", []), "unreadable": reading.get("unreadable", [])}



def tiebreak(rec: dict[str, Any], scope: dict[str, Any], third: dict[str, Any]) -> dict[str, Any]:
    """Mark each row where the patterns and the second reader ``differ`` with what a third reading says: ``majority``
    is ``"model"`` when the third reading gives the second reader's value, ``"pattern"`` when it gives the patterns',
    and ``None`` when it gives neither or says nothing. Nothing else in ``rec`` changes; what a majority is allowed to
    do is the caller's rule."""
    if not rec.get("ran") or not third.get("ran"):
        return rec
    theirs = {r["field"]: r for r in reconcile(scope, third).get("fields", []) if r.get("model") is not None}
    for r in rec.get("fields", []):
        if r["status"] != "differ":
            continue
        t = theirs.get(r["field"])
        r["third"] = t["model"] if t else None
        r["third_quote"] = t["quote"] if t else None
        r["majority"] = None if t is None else "model" if _same(t["model"], r["model"]) else "pattern" if _same(t["model"], r["pattern"]) else None
    return rec


def main(argv: list[str] | None = None) -> int:
    from . import prompt_to_job

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("request", help="a text file holding the client's request")
    parser.add_argument("--model", default="neon")
    parser.add_argument("--account", default="")
    args = parser.parse_args(argv)
    text = Path(args.request).read_text(encoding="utf-8")
    reading = read(text, model=args.model, account=args.account)
    print(json.dumps({"reading": reading, "reconciled": reconcile(prompt_to_job.scope_prompt(text), reading)}, indent=1,
                     ensure_ascii=False))
    return 0 if reading.get("ran") else 1


if __name__ == "__main__":
    sys.exit(main())
