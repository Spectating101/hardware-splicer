"""One question, one answer: what does this part stand, by whose word, and may HS judge by it?

    python -m hardware_splicer.part_facts ask "TL072" [--order-code C6961] [--pin VCC]
    python -m hardware_splicer.part_facts confirm TLV3501 supply 5.5 --sheet https://... --quote "VS Supply voltage 2.2 2.7 5.5 V" [--pin VDDIO] [--also TLV3501AIDBVR]

Every check that asks for a limit of a part asks here. The sources, the surer first:

1. ``quoted``: a maker's sheet, its words quoted and found in the file again (``data/part_limits.json``, ``data/part_quotes.json``, and what ``confirm`` has kept in the tools folder);
2. ``catalogue``: a field of the open parts list (``part_catalogue``);
3. ``symbol``: the supply range KiCad's own library writes of a part;
4. ``board``: HS's library of ready-made boards (``board_facts``), for the boards no parts list has.

IBIS files of makers would stand between the first two. HS has none yet: they come one by one from the makers' pages, which do not allow bulk crawling.

``judge`` is the figure HS may clear and accuse by: a quoted one, or KiCad's. The shop's list may only make HS ask. Of 60 of its figures held against the makers'
sheets on 25 Dec 2026, three were too high (examples/part_facts/catalogue_sample_20261225.json): it lists copies under the original's number, and headline figures above the recommended ones.
Where sources differ all are shown, and ``value`` is the lowest. Not known is an answer.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from . import part_catalogue as pc

OWN_QUOTES = Path(__file__).with_name("data") / "part_quotes.json"  # lines found in makers' sheets by ``confirm``, shipped with HS
SURE = ("quoted", "catalogue", "symbol", "board")
SAYS = {"quoted": "the maker's sheet, quoted", "catalogue": "a field of the shop's parts list", "symbol": "KiCad's own library", "board": "HS's library of boards"}
MAY_JUDGE = ("quoted", "symbol")
APART = 0.02          # two figures nearer than this are one
LEAST_SUPPLY = 0.7    # no chip in the list runs on less: a field that says so was filled in wrongly
LIMITS = ("supply", "both", "supply_a", "supply_b", "input", "motor")
# What else a sheet says of a part, with its unit. Only a quoted line gives these; the parts list is not asked for them.
MORE = {
    "supply_least": ("V", "the lowest supply the maker recommends"),
    "supply_abs": ("V", "the absolute maximum of the supply"),
    "pin_abs": ("V", "the absolute maximum of a signal pin, whatever the supply"),
    "pin_over_supply": ("V", "how far a signal pin may be above the part's own supply, absolute maximum"),
    "out_high": ("V", "the least a HIGH output gives, under the conditions named"),
    "out_low": ("V", "the most a LOW output leaves, under the conditions named"),
    "pin_ma": ("mA", "the most current one output pin may give or take"),
}
_CODE = re.compile(r"C\d{3,}")
_MADE_BY = re.compile(r"^(?:mpn|mp|mft_pn|mfr_pn|mfr part|part ?number|manufacturer[_ ]part[_ ]number|manufacturer_pn|part)$", re.I)
_ORDERED = re.compile(r"^(?:lcsc|jlc)", re.I)


def quotes_file() -> Path:
    from .outside_tools_setup import tools_dir

    return tools_dir() / "part-facts/quoted.json"


@functools.lru_cache(maxsize=2)
def _quotes(at: str, stamp: float) -> dict[str, Any]:
    from . import part_facts_index as pfi

    return pfi.load_index(Path(at))


def names_of(comp: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(order codes, part numbers) that a drawn part gives in its fields, the surest first. The value counts as a number up to its first space."""
    fields = {str(k).strip(): str(v).strip() for k, v in (comp.get("fields") or {}).items() if v}
    codes = [v.upper() for k, v in fields.items() if _ORDERED.match(k) and _CODE.fullmatch(v.upper())]
    said = [v for k, v in fields.items() if _MADE_BY.match(k)] + [str(comp.get("value") or ""), str(comp.get("part") or "")]
    return codes, list(dict.fromkeys(s.split()[0].strip("()[],;") for s in said if s.split()))


def _alike(a: str, b: str) -> bool:
    """Whether two part numbers can be one part: the shorter begins the longer, the maker's own letters in front aside."""
    x, y = sorted((pc.key(a), pc.key(b)), key=len)
    bare = lambda k: re.sub(r"^[A-Z]+(?=\d)", "", k)  # noqa: E731
    return len(x) >= 4 and (y.startswith(x) or len(bare(x)) >= 4 and bare(y).startswith(bare(x)) or x[:6] == y[:6] and len(x) >= 6)


def _catalogue(codes: list[str], numbers: list[str]) -> tuple[list[dict[str, Any]], str, list[str]]:
    """(rows, how they were found, what is odd about it)."""
    odd = []
    for c in codes:
        if row := pc.by_code(c):
            real = [n for n in numbers if len(pc.key(n)) >= 4 and re.search(r"\d", n)]
            if real and not any(_alike(row["number"], n) for n in real):
                odd.append(f"the order code {c} is for {row['number']}, and the drawing says {real[0]}")
                continue
            return [row], "order code", odd
    for n in numbers:
        how, rows = pc.by_number(n)
        if rows:
            return rows, {"exact": "part number", "begins": "part numbers that begin so"}[how], odd
    return [], "", odd


def _quoted(numbers: list[str]) -> list[dict[str, Any]]:
    """What was read in a maker's sheet for this very number. Not by its beginning: an LM358LV stands 5.5 V, an LM358 32."""
    kept = [_quotes(str(at), at.stat().st_mtime)["parts"] for at in (quotes_file(), OWN_QUOTES) if at.is_file()]
    for n in numbers:
        if hit := next((parts[pc.key(n)] for parts in kept if pc.key(n) in parts), None):
            return [{"what": f["param"], "value": float(f["value"]), "least": None, "unit": f["unit"], "sure": "quoted", "of": n, "conditions": f.get("section") or "",  # a quoted "supply" may be of one side only: between a plus and a minus rail ``both`` is asked for
                     "source": {"url": f["source_url"], "quote": f["quote"], "seen": f.get("as_of")}} for f in hit["facts"] if isinstance(f["value"], (int, float))]
    return []


def facts(comp: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Every figure any source has for this part, the surer first, and what is odd: [{what, value, least, unit, sure, of, conditions, source, spread?}].
    ``what`` is one of LIMITS, or "supply@VDDIO" for a figure of one named pin."""
    from . import part_limits as pl

    codes, numbers = names_of(comp)
    out = _quoted(numbers)
    for entry, sure in ((pl.quoted_of(comp), None), (pl.described(comp), "symbol")):
        if entry and entry["supply"].get("work_v"):
            most = entry["supply"].get("abs_v")
            out.append({"what": "supply", "value": float(entry["supply"]["work_v"]), "least": None, "unit": "V", "sure": sure or entry["sure"], "of": entry["id"], "conditions": f"never more than {most:g} V" if most else "",
                        "source": {"url": entry["source"]["url"], "quote": entry["source"]["quote"]}})
    rows, how, odd = _catalogue(codes, numbers)
    by: dict[str, list[tuple[str, float | None, float, dict[str, Any]]]] = {}
    for r in rows:
        for name, (least, most) in r["figures"].items():
            what = pc.FIELDS[name]
            if most < LEAST_SUPPLY:
                continue
            if what == "both":  # -15 V to 15 V is a part for 30 V between its two supply pins
                least, most = None, most - least if least is not None and least < 0 else 2 * most
            by.setdefault(what, []).append((name, least, most, r))
    for what, got in by.items():
        name, least, most, r = min(got, key=lambda g: g[2])
        tops = sorted({g[2] for g in got})
        out.append({"what": what, "value": most, "least": least, "unit": "V", "sure": "catalogue", "of": r["number"], "conditions": f"found by {how}", "span": name in ("Single Supply", "Dual Supply"),
                    "source": {"url": r["page"], "quote": f"{name}: {f'{least:g} to ' if least is not None else ''}{most:g} V", "sheet": r["sheet"], "seen": r["listed"]}, **({"spread": tops} if tops[-1] > tops[0] * (1 + APART) else {})})
    return sorted(out, key=lambda f: SURE.index(f["sure"])), odd


def _answer(what: str, mine: list[dict[str, Any]], odd: list[str]) -> dict[str, Any]:
    judge = next((f for f in mine if f["sure"] in MAY_JUDGE), None)
    first, low = mine[0], min(mine, key=lambda f: f["value"])
    if low["value"] >= first["value"] * (1 - APART):
        low = first
    differ = [f for f in mine if abs(f["value"] - low["value"]) > APART * f["value"]]
    says = f"{low['of']}: {low['value']:g} {low['unit']} at the most, by {SAYS[low['sure']]} ({low['source']['quote']})" + "".join(f"; {SAYS[f['sure']]} says {f['value']:g} {f['unit']} ({f['of']})" for f in differ)
    if low.get("spread"):
        says += f"; parts of that number differ, {', '.join(f'{v:g}' for v in low['spread'])} V"
    return {"known": True, "what": what, **{k: low[k] for k in ("value", "least", "unit", "conditions", "source", "sure", "of")}, "span": bool(low.get("span")), "may": "judge" if judge else "ask", "judge": judge,
            "conflict": bool(differ or low.get("spread")), "others": [f for f in mine if f is not low], "odd": odd, "says": "; ".join([says, *odd])}


def answers(comp: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every limit any source has for a part, each as one answer, by what it is a limit of."""
    got, odd = facts(comp)
    return {w: _answer(w, [f for f in got if f["what"] == w], odd) for w in dict.fromkeys(f["what"] for f in got)}


def answer(comp: dict[str, Any] | str, what: str = "supply", pin: str | None = None) -> dict[str, Any]:
    """One limit of a part, or of one pin of it: {known, value, least, unit, conditions, source, sure, may, judge, conflict, others, odd, says}."""
    comp = {"value": comp} if isinstance(comp, str) else comp
    got = answers(comp)
    if pin and (hit := next((a for w, a in got.items() if w.lower() == f"{what}@{pin}".lower()), None)):
        return hit
    if what in got and not pin:
        return got[what]
    says = f"no source HS has knows this limit of {(names_of(comp)[1] or ['this part'])[0]}" + (f", pin {pin}" if pin else "") + (f"; there is {', '.join(got)}" if got else "")
    return {"known": False, "what": what, "may": None, "judge": None, "others": [], "odd": [], "conflict": False, "says": says}


def _held_to(part: str, what: str, value: float, quote: str, pin: str | None, also: tuple[str, ...], text: str) -> None:
    """Raises ValueError with what speaks against keeping a figure."""
    from . import finding_evidence as fe

    if what not in LIMITS and what not in MORE:
        raise ValueError(f"the figure is one of {', '.join([*LIMITS, *MORE])}")
    if not any(abs(float(n) - value) < 1e-9 for n in re.findall(r"\d+(?:\.\d+)?|\.\d+", quote)):
        raise ValueError(f"{value:g} does not stand in the quoted line")
    if odd := [a for a in also if not _alike(part, a)]:
        raise ValueError(f"{odd[0]} is not a number of {part}")
    if not fe.quote_found(quote, text):
        raise ValueError("this line does not stand in the sheet")
    named = pc.key(text)
    if strange := [n for n in (part, *also) if pc.key(n)[:5] not in named]:
        raise ValueError(f"the sheet does not name {strange[0]}")


def confirm_all(readings: list[dict[str, Any]], *, keep: bool = True, texts: dict[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Figures somebody read in makers' sheets: [{part, also, sheet, facts: [{what, value, quote, pin?, at?, section?}]}]. HS fetches each sheet itself, once; a line has to
    stand in it, with the figure, and the sheet has to name the part. ``also``: other numbers of the same part. ``at``: the conditions of the figure.
    Returns {kept, refused}; with ``keep`` False nothing is written."""
    from . import finding_evidence as fe, part_facts_index as pfi

    texts, notes = dict(texts or {}), {}
    at, out = quotes_file(), {"kept": [], "refused": []}
    index = pfi.load_index(at) if keep else pfi.empty_index()
    for r in readings:
        if not r.get("facts"):  # a part whose sheet could not be read, listed with the reason
            continue
        part, also, sheet = str(r["part"]), tuple(r.get("also") or ()), str(r["sheet"])
        if sheet not in texts and sheet not in notes:
            text, note = fe.fetch_text(sheet)
            texts.update({sheet: text} if text is not None else {})
            notes.update({sheet: note} if text is None else {})
        for f in r.get("facts") or []:
            row = {"part": part, **{k: f[k] for k in ("what", "value", "quote", "pin", "at", "section") if f.get(k) not in (None, "")}, "sheet": sheet}
            try:
                if sheet in notes:
                    raise ValueError(f"the sheet could not be read: {notes[sheet]}")
                value = float(f["value"])
                _held_to(part, str(f["what"]), value, str(f.get("quote") or ""), f.get("pin"), also, texts[sheet])
            except (KeyError, TypeError, ValueError) as exc:
                out["refused"].append({**row, "why": str(exc)})
                continue
            param = f"{f['what']}@{f['pin']}" if f.get("pin") else str(f["what"])
            for n in dict.fromkeys((part, *also)):
                pfi.add_fact(index, part_number=n, param=param, value=value, unit=MORE.get(f["what"], ("V",))[0], quote=str(f["quote"]), source_url=sheet, section="; ".join(filter(None, (str(f.get("section") or ""), str(f.get("at") or "")))),
                             as_of=time.strftime("%Y-%m-%d"))
            out["kept"].append(row)
    if keep and out["kept"]:
        pfi.save_index(index, at)
    return out


def confirm(part: str, what: str, value: float, quote: str, sheet: str, *, pin: str | None = None, also: tuple[str, ...] = (), section: str = "", at: str = "", text: str | None = None) -> dict[str, Any]:
    """``confirm_all`` for one figure. Raises ValueError with what is missing."""
    got = confirm_all([{"part": part, "also": list(also), "sheet": sheet, "facts": [{"what": what, "value": value, "quote": quote, "pin": pin, "section": section, "at": at}]}], texts={sheet: text} if text is not None else None)
    if got["refused"]:
        raise ValueError(got["refused"][0]["why"])
    return {**got["kept"][0], "param": f"{what}@{pin}" if pin else what, "value": float(value)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="do", required=True)
    a = sub.add_parser("ask", help="every limit HS knows of a part, or one of one pin")
    a.add_argument("part")
    a.add_argument("--order-code", default="")
    a.add_argument("--pin")
    c = sub.add_parser("confirm", help="keep a figure read in a maker's sheet, once HS has found the line there")
    c.add_argument("part", nargs="?")
    c.add_argument("what", nargs="?", choices=[*LIMITS, *MORE])
    c.add_argument("value", nargs="?", type=float)
    c.add_argument("--sheet")
    c.add_argument("--quote")
    c.add_argument("--file", type=Path, help="many at once: [{part, also, sheet, facts: [{what, value, quote, pin, at, section}]}]")
    c.add_argument("--dry", action="store_true", help="with --file: say what would be refused and keep nothing")
    c.add_argument("--pin")
    c.add_argument("--also", action="append", default=[])
    c.add_argument("--section", default="")
    ns = ap.parse_args(argv)
    if ns.do == "confirm" and ns.file:
        got = confirm_all(json.loads(ns.file.read_text(encoding="utf-8")), keep=not ns.dry)
        print(json.dumps({"kept": len(got["kept"]), "refused": got["refused"]}, indent=1, ensure_ascii=False))
        return 1 if got["refused"] else 0
    if ns.do == "confirm":
        if ns.value is None or not ns.sheet or not ns.quote:
            ap.error("confirm needs PART WHAT VALUE --sheet --quote, or --file")
        try:
            print(json.dumps(confirm(ns.part, ns.what, ns.value, ns.quote, ns.sheet, pin=ns.pin, also=tuple(ns.also), section=ns.section), indent=1, ensure_ascii=False))
        except ValueError as exc:
            print(f"not kept: {exc}", file=sys.stderr)
            return 1
        return 0
    comp = {"value": ns.part, "fields": {"LCSC": ns.order_code} if ns.order_code else {}}
    found = {"supply": hit} if ns.pin and (hit := answer(comp, "supply", ns.pin))["known"] else answers(comp) if not ns.pin else {}
    print(json.dumps(found or answer(comp, pin=ns.pin), indent=1, ensure_ascii=False))
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
