"""The open parts catalogue as an index HS can ask offline: which supply and logic figures the shop's list gives for a part number.

    hs-tools install jlcparts                              about 60 MB are read from jlcparts, one file of about 20 MB is kept in the tools folder
    python -m hardware_splicer.part_catalogue show TL072

jlcparts (github.com/yaqwsx/jlcparts, MIT) publishes the parts list of JLCPCB with its fields as tables. Only fields are taken: a figure stands under a
name such as "Supply Voltage" or "Voltage - Supply(Vcca)", with its unit. The text beside it is not read. The shop's figures were typed in by somebody
and are no maker's words: ``part_facts`` decides what they may be used for.
"""
from __future__ import annotations

import functools
import gzip
import json
import os
import re
import sqlite3
import threading
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterable

from . import jlcparts_lookup as jl

FILE = "part-facts/jlcparts.sqlite"
# The catalogue's field -> what it is a limit of. ``both`` is a supply on either side of ground: the figure is the whole span.
FIELDS = {
    "Supply Voltage": "supply", "Single Supply": "supply", "Operating Voltage": "supply", "Voltage - Supply": "supply", "Dual Supply": "both",
    "Voltage - Supply(Vcca)": "supply_a", "Voltage - Supply(Vccb)": "supply_b", "Input Voltage": "input", "Input Voltage (Vin)": "input", "Voltage - Input(DC)": "input",
    "Motor Drive Voltage(Vm)": "motor", "Voltage - Supply (Driver)": "motor", "Input Logic Level - High": "high_from", "Input Logic Level - Low": "low_to"}
TOO_MANY = 80      # part numbers that begin alike: more than this is a series, not a part
LONGEST_TAIL = 9   # letters a full order number adds to the number a designer writes: package, temperature, reel


def key(text: Any) -> str:
    return "".join(ch for ch in str(text or "").upper() if ch.isascii() and ch.isalnum())


def _generic(k: str) -> str | None:
    """SN74LS245N is a 74LS245: the maker's letters before the common number of a logic chip."""
    m = re.fullmatch(r"[A-Z]{1,4}(74[A-Z]+\d.*)", k)
    return m[1] if m else None


def figures(attribute_ids: Iterable[int], lut: list[Any]) -> dict[str, list[float | None]]:
    """{field: [least, most]} in volts of the fields HS uses. Least is None where the catalogue gives one figure."""
    out: dict[str, list[float | None]] = {}
    for i in attribute_ids or []:
        try:
            name, spec = lut[i]
            values = list(spec["values"].values())
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        if name not in FIELDS or not values or any(v[1] != "voltage" or not isinstance(v[0], (int, float)) for v in values):
            continue
        numbers = [float(v[0]) for v in values]
        out[name] = [min(numbers) if len(numbers) > 1 else None, max(numbers)]
    return out


def path() -> Path:
    from .outside_tools_setup import tools_dir

    given = os.environ.get("HARDWARE_SPLICER_PART_CATALOGUE")
    return Path(given) if given else tools_dir() / FILE


def store(to: Path, rows: Iterable[tuple[str, str, str, dict[str, Any]]], created: str) -> int:
    """Write the index: rows of (order code, part number, link to its sheet, {field: [least, most]}). How many there are."""
    part = to.with_suffix(".part")
    part.unlink(missing_ok=True)
    db = sqlite3.connect(part)
    db.execute("CREATE TABLE part (code TEXT PRIMARY KEY, key TEXT, number TEXT, sheet TEXT, figures TEXT)")
    db.execute("CREATE TABLE about (name TEXT, value TEXT)")
    db.executemany("INSERT OR REPLACE INTO part VALUES (?,?,?,?,?)", ((c, key(n), n, sheet, json.dumps(f)) for c, n, sheet, f in rows))
    db.execute("CREATE TABLE called (key TEXT, code TEXT)")
    db.executemany("INSERT INTO called VALUES (?,?)", [(k, c) for c, own in db.execute("SELECT code, key FROM part").fetchall() for k in {own, _generic(own)} - {None}])
    db.execute("CREATE INDEX by_key ON called (key)")
    kept = db.execute("SELECT count(*) FROM part").fetchone()[0]
    db.executemany("INSERT INTO about VALUES (?,?)", [("created", created), ("parts", str(kept)), ("source", "https://github.com/yaqwsx/jlcparts (MIT), JLCPCB's parts list")])
    db.commit()
    db.execute("VACUUM")
    db.close()
    part.replace(to)
    _open.cache_clear()
    return kept


def build(to: Path | None = None, say: Any = print) -> Path:
    """Read the published tables once and keep what HS uses."""
    to = to or path()
    to.parent.mkdir(parents=True, exist_ok=True)

    def get(name: str) -> bytes:
        with urllib.request.urlopen(urllib.request.Request(f"{jl.BASE}/{name}", headers={"User-Agent": "hardware-splicer-jlcparts"}), timeout=120) as got:  # noqa: S310 - fixed https host
            return got.read()

    listing = json.loads(get("manifest.json"))
    lut = json.loads(gzip.decompress(get(listing["attributesLut"])))
    names = [n for n, f in listing["files"].items() if f.get("kind") == "components"]

    def rows() -> Iterable[tuple[str, str, str, dict[str, Any]]]:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for data in pool.map(get, names):
                for line in gzip.decompress(data).decode("utf-8").splitlines():
                    if line.startswith('["C'):
                        r = json.loads(line)
                        if len(r) > 8 and key(r[1]) and (got := figures(r[8], lut)):
                            yield r[0], r[1], r[4] or "", got

    kept = store(to, rows(), listing["created"])
    say(f"{kept} parts with a supply or logic figure, list of {listing['created'][:10]}, {to.stat().st_size // 10**6} MB in {to}")
    return to


_ONE = threading.Lock()  # one connection serves every thread, and two questions at once would take each other's rows


def _ask(db: sqlite3.Connection, say: str, about: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    with _ONE:
        return db.execute(say, about).fetchall()


@functools.lru_cache(maxsize=4)
def _open(at: str) -> tuple[sqlite3.Connection, str] | None:
    if not Path(at).is_file():
        return None
    db = sqlite3.connect(f"file:{at}?mode=ro", uri=True, check_same_thread=False)
    return db, db.execute("SELECT value FROM about WHERE name='created'").fetchone()[0][:10]


def _row(r: tuple[Any, ...], created: str) -> dict[str, Any]:
    return {"code": r[0], "number": r[1], "sheet": r[2], "figures": json.loads(r[3]), "listed": created, "page": f"https://jlcpcb.com/partdetail/{r[0]}"}


def by_code(code: str, at: Path | None = None) -> dict[str, Any] | None:
    got = _open(str(at or path()))
    if got is None:
        return None
    hit = _ask(got[0], "SELECT code, number, sheet, figures FROM part WHERE code=?", (str(code).strip().upper(),))
    return _row(hit[0], got[1]) if hit else None


def by_number(number: str, at: Path | None = None) -> tuple[str, list[dict[str, Any]]]:
    """("exact" | "begins" | "none", rows): the part of that very number, else all whose full order number begins with it."""
    got, k = _open(str(at or path())), key(number)
    if got is None or len(k) < 5 or not re.search(r"[A-Z]", k) or not re.search(r"\d", k):
        return "none", []
    db, created = got
    ask = "SELECT DISTINCT p.code, p.number, p.sheet, p.figures, c.key FROM called c JOIN part p ON p.code = c.code WHERE c.key >= ? AND c.key < ? LIMIT ?"
    rows = _ask(db, ask, (k, k + "\x7f", TOO_MANY + 1))
    if exact := [r for r in rows if r[4] == k]:
        return "exact", [_row(r, created) for r in exact]
    near = [r for r in rows if len(r[4]) - len(k) <= LONGEST_TAIL]
    return ("begins", [_row(r, created) for r in near]) if near and len(rows) <= TOO_MANY else ("none", [])


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["build"]:
        build()
        return 0
    if len(args) == 2 and args[0] == "show":
        how, rows = by_number(args[1])
        print(json.dumps({"how": how, "rows": rows}, indent=1, ensure_ascii=False))
        return 0 if rows else 1
    if args == ["probe"]:
        got = _open(str(path()))
        print(got[1] if got else "no index")
        return 0 if got and by_number("LM358DR")[1] else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
