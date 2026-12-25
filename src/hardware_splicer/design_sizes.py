"""One file of pieces and sizes for a design, so that one changed figure travels: ``hs-job set ring.bore=155``.

``sizes.json`` stands at the top of a design's folder. It holds named figures, formulas that follow from them (the shafts' distance from a belt and two
pulleys), and the pieces, whose measures are those names. From it HS makes the 3D model, the drawings, the cutting list and cutting files, the lines of
the parts list that hang on a size, the figures in the guide (by a mark in its text), and the checks. ``change`` alters a figure, makes it all again and
says what changed, what no longer fits, and which sentences still name the old figure.

A design is taken over piece by piece. What is not in the file stays as it is in the design's own model, and HS says which.

Nothing here makes a design more ready. A price that was seen for another size becomes an estimate, and a project whose sizes changed after it was
tried says so, whatever its standing was. The form of the file: ``hs-job help sizes``.
"""
from __future__ import annotations

import ast
import contextlib
import difflib
import fcntl
import json
import math
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Iterator

FILE, MADE, LAST = "sizes.json", "made", "made/last.json"
SCHEMA, ANSWER = "hs.sizes.v1", "hs.sizes.answer.v1"
FIELDS = {"schema", "name", "about", "sizes", "materials", "groups", "pieces", "model", "views", "moves", "leave_out", "near", "may_touch", "tip", "belts", "must", "lines", "texts", "tried_with"}
SIZE_FIELDS = {"is", "what", "unit", "from", "page_says", "note"}
SOURCES = ("page", "measured", "chosen", "guess")
OWN = {"what", "of", "print", "cut_to", "replaces", "kg", "note", "from"}  # what a piece says beyond a thing of machine_model
MARK = re.compile(r"<!--=\s*(.+?)\s*-->(.*?)<!--/=-->", re.S)
NAME = r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+"
BOUNDARY = "Worked out from the figures in the file. Nothing was built or measured, and a drawn shape is not evidence that a bought part has it."
CHANGED = "Sizes changed after this design was last tried or read: "
RAN = ("Nothing stands in anything else, as drawn", "Nothing touches on the way of", "It does not tip over", "The belts fit their pulleys", "The sizes keep to their limits")


class SizesError(ValueError):
    """What is wrong with the file or with a change, in words for whoever asked; nothing was written."""


# ------------------------------------------------------------------------------------------------------ figures and formulas

def belt_length(apart: float, big: float, small: float, pitch: float = 2.0) -> float:
    """A closed belt round two toothed pulleys: twice the distance, half of each round, and what the difference in size adds."""
    return 2 * apart + (big + small) * pitch / 2 + ((big - small) * pitch) ** 2 / (4 * math.pi ** 2 * apart)


def belt_apart(length: float, big: float, small: float, pitch: float = 2.0) -> float:
    """How far apart the shafts of two pulleys stand for a belt of this length (the larger answer of ``belt_length`` turned round)."""
    b, k = length - (big + small) * pitch / 2, ((big - small) * pitch) ** 2 / (4 * math.pi ** 2)
    if b <= 0 or b * b < 8 * k:
        raise SizesError(f"a belt of {length:g} mm is too short for pulleys of {big:g} and {small:g} teeth")
    apart = (b + math.sqrt(b * b - 8 * k)) / 4
    if apart <= abs(big - small) * pitch / (2 * math.pi):
        raise SizesError(f"a belt of {length:g} mm is too short for pulleys of {big:g} and {small:g} teeth")
    return apart


def _deg(f: Any) -> Any:
    return lambda v: f(math.radians(v))


FUNCTIONS = {"belt_length": belt_length, "belt_apart": belt_apart, "sqrt": math.sqrt, "hypot": math.hypot, "min": min, "max": max, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil,
             "sin": _deg(math.sin), "cos": _deg(math.cos), "tan": _deg(math.tan), "asin": lambda v: math.degrees(math.asin(v)), "acos": lambda v: math.degrees(math.acos(v)), "atan": lambda v: math.degrees(math.atan(v)),
             "atan2": lambda a, b: math.degrees(math.atan2(a, b))}
_DO = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Mod: lambda a, b: a % b}


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (head := _dotted(node.value)):
        return f"{head}.{node.attr}"
    return None


def work_out(formula: str, get: Any, who: str) -> float:
    """A formula's figure. Angles are in degrees. Only arithmetic, the functions above and the names of sizes."""
    def at(n: ast.AST) -> Any:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -at(n.operand) if isinstance(n.op, ast.USub) else at(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in _DO:
            return _DO[type(n.op)](at(n.left), at(n.right))
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) and isinstance(n.right, ast.Constant) and n.right.value in (2, 3, 0.5):
            return at(n.left) ** n.right.value
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCTIONS and not n.keywords:
            return FUNCTIONS[n.func.id](*[at(a) for a in n.args])
        if name := _dotted(n):
            return math.pi if name == "pi" else get(name)
        raise SizesError(f"{who}: '{formula}' is not a formula HS reads: + - * / ( ), names of sizes and {', '.join(FUNCTIONS)}")
    try:
        value = float(at(ast.parse(formula.strip(), mode="eval").body))
    except SizesError as exc:
        raise SizesError(str(exc) if str(exc).startswith(who) else f"{who}: {exc}") from None
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError, RecursionError) as exc:
        raise SizesError(f"{who}: '{formula}' cannot be worked out ({exc})") from None
    if not math.isfinite(value):
        raise SizesError(f"{who}: '{formula}' gives no figure")
    return value


def names_in(formula: str) -> list[str]:
    return [n for n in dict.fromkeys(re.findall(rf"\b{NAME}\b", formula))]


def size_of(row: Any) -> Any:
    return row.get("is") if isinstance(row, dict) else row


def figures(sizes: dict[str, Any]) -> dict[str, float]:
    """Every size as a number."""
    out: dict[str, float] = {}

    def get(name: str, on: tuple[str, ...] = ()) -> float:
        if name in out:
            return out[name]
        if name not in sizes:
            near = difflib.get_close_matches(name, sizes, 1)
            raise SizesError(f"there is no size called {name}" + (f"; did you mean {near[0]}?" if near else ""))
        if name in on:
            raise SizesError(f"{' -> '.join([*on[on.index(name):], name])}: these sizes wait for one another")
        value = size_of(sizes[name])
        if isinstance(value, str) and value.startswith("="):
            value = work_out(value[1:], lambda n: get(n, (*on, name)), name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise SizesError(f"{name}: give a figure or a formula that begins with '='")
        out[name] = float(value)
        return out[name]
    for n in sizes:
        get(n)
    return out


def figure(v: float, places: int | None = None) -> str:
    """A number as it is written for a person: one decimal at most, unless asked."""
    text = f"{v:.{1 if places is None else places}f}"
    return text.rstrip("0").rstrip(".") if places is None and "." in text else text


def words(text: str, get: Any, who: str) -> str:
    """Figures put into a text: {ring.bore}, {ring.bore - 2}, {turn.apart:0} with no decimals, {parts.total:,}."""
    def put(m: re.Match) -> str:
        value = work_out(m.group(1), get, who)
        return f"{round(value):,}" if m.group(2) == "," else figure(value, int(m.group(2)) if m.group(2) else None)
    return re.sub(rf"\{{([^{{}}]*?{NAME}[^{{}}]*?)(?::(\d|,))?\}}", put, text)


def _around(q: dict[str, Any]) -> list[list[float]]:
    x, y = q.get("at") or [0, 0]
    n, step = int(q["n"]), q.get("step", 360 / q["n"])
    spots = [[x + q["d"] / 2 * math.cos(math.radians(q.get("from", 0) + i * step)), y + q["d"] / 2 * math.sin(math.radians(q.get("from", 0) + i * step))] for i in range(n)]
    return [[*p, *([q["z"]] if "z" in q else [])] for p in spots]


def _around_long(q: dict[str, Any]) -> list[list[float]]:
    """Evenly round a long round shape (two half circles and two straights), w long and d deep."""
    x, y = q.get("at") or [0, 0]
    r, straight = q["d"] / 2, q["w"] - q["d"]
    total, out = 2 * straight + 2 * math.pi * r, []
    for i in range(int(q["n"])):
        s = i / int(q["n"]) * total
        if s < straight:
            p = (-straight / 2 + s, -r)
        elif s < straight + math.pi * r:
            t = -math.pi / 2 + (s - straight) / r
            p = (straight / 2 + r * math.cos(t), r * math.sin(t))
        elif s < 2 * straight + math.pi * r:
            p = (straight / 2 - (s - straight - math.pi * r), r)
        else:
            t = math.pi / 2 + (s - 2 * straight - math.pi * r) / r
            p = (-straight / 2 + r * math.cos(t), r * math.sin(t))
        out.append([x + p[0], y + p[1], *([q["z"]] if "z" in q else [])])
    return out


def _teeth(q: dict[str, Any]) -> list[list[float]]:
    """The outline of a pulley for a 2GT belt (2 mm pitch): round grooves 0.75 deep, 0.555 mm radius, their mouths a little rounded. HS's own drawing from the
    belt's published sizes, not a maker's profile."""
    n, r, out = int(q["n"]), q["n"] / math.pi - 0.254, []
    if n < 12:
        raise SizesError("teeth: a 2GT pulley has at least 12")
    floor = r - 0.75
    groove = [(-0.72, r), (-0.60, r - 0.10), (-0.555, r - 0.22)] + [(0.555 * math.sin(t), floor + 0.555 - 0.555 * math.cos(t)) for t in [math.radians(a) for a in range(-75, 76, 25)]] + [(0.555, r - 0.22), (0.60, r - 0.10), (0.72, r)]
    for i in range(n):
        a = -2 * math.pi * i / n
        for x, y in groove:
            out.append([round(x * math.cos(a) - y * math.sin(a), 4), round(x * math.sin(a) + y * math.cos(a), 4)])
    return out[::-1]


LISTS = {"around": _around, "around_long": _around_long, "teeth": _teeth}


def fill(node: Any, get: Any, who: str) -> Any:
    """The same with every formula worked out and every list of places written out."""
    if isinstance(node, str):
        return work_out(node[1:], get, who) if node.startswith("=") else words(node, get, who)
    if isinstance(node, list):
        out = []
        for v in node:
            got = fill(v, get, who)
            out += got if isinstance(v, dict) and len(v) == 1 and next(iter(v)) in LISTS else [got]
        return out
    if isinstance(node, dict):
        if len(node) == 1 and (kind := next(iter(node))) in LISTS:
            try:
                return LISTS[kind](fill(node[kind], get, who))
            except (KeyError, TypeError, ZeroDivisionError) as exc:
                raise SizesError(f"{who}: {kind} lacks {exc}") from None
        return {k: fill(v, get, who) for k, v in node.items()}
    return node


# ------------------------------------------------------------------------------------------------------ the file

def home(folder: Path | str) -> Path:
    """The design's folder: where ``sizes.json`` is, at or above the place given, or in ``design`` under it."""
    start = Path(folder or ".").expanduser().resolve()
    for p in (start, start / "design", *start.parents):
        if (p / FILE).is_file():
            return p
    raise SizesError(f"there is no {FILE} in {start}. hs-job help sizes says how to write one")


def read(folder: Path) -> dict[str, Any]:
    """The file, once everything that can be seen without drawing is right with it."""
    try:
        doc = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SizesError(f"{FILE} is not readable JSON: {exc}") from None
    wrong = []
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise SizesError(f"{FILE}: 'schema' must be \"{SCHEMA}\"")
    wrong += [f"HS does not know '{k}'; it knows {', '.join(sorted(FIELDS))}" for k in sorted(set(doc) - FIELDS)]
    sizes, stuffs = doc.get("sizes"), doc.get("materials") or {}
    if not isinstance(sizes, dict) or not sizes:
        raise SizesError(f"{FILE}: 'sizes' must name at least one size")
    for n, row in sizes.items():
        if not re.fullmatch(NAME, n):
            wrong.append(f"size '{n}': a name is of the form ring.bore, in small letters, digits and _")
        if isinstance(row, dict):
            wrong += [f"size {n}: HS does not know '{k}'" for k in sorted(set(row) - SIZE_FIELDS)]
            if row.get("from") is not None and row["from"] not in SOURCES:
                wrong.append(f"size {n}: 'from' is one of {', '.join(SOURCES)}")
    seen: set[str] = set()
    for t in doc.get("pieces") or []:
        n = t.get("name") if isinstance(t, dict) else None
        if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n):
            wrong.append(f"piece {n!r}: a name holds letters, digits and _, and begins with a letter")
            continue
        if n in seen:
            wrong.append(f"piece {n} is in the file twice")
        seen.add(n)
        if t.get("of") and t["of"] not in stuffs:
            wrong.append(f"piece {n}: there is no material called {t['of']}")
    if not seen:
        wrong.append("'pieces' is empty")
    model = doc.get("model") or {}
    for t in [*(doc.get("texts") or []), *(model[k] for k in ("over", "to") if model.get(k))]:  # HS writes to these: never outside the design
        if not isinstance(t, str) or folder.resolve() not in (folder / t).resolve().parents:
            raise SizesError(f"{FILE}: {t!r} is not a file inside the design's folder")
    for kind, names in (("material", stuffs), ("view", [v.get("name") for v in doc.get("views") or []])):  # both become file names
        wrong += [f"{kind} {n!r}: a name holds letters, digits and _" for n in names if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n)]
    if model.get("over") and model.get("over") == model.get("to"):
        wrong.append("'model': 'to' must be another file than 'over', or the design's own model is lost")
    wrong += [f"there is no file {t}, which 'texts' names" for t in doc.get("texts") or [] if not (folder / t).is_file()]
    over = (doc.get("model") or {}).get("over")
    if over and not (folder / over).is_file():
        wrong.append(f"there is no file {over}, which 'model' says HS builds over")
    if wrong:
        raise SizesError(f"{FILE}: " + "; ".join(wrong))
    return doc


def dump(doc: dict[str, Any]) -> str:
    """The file as a person reads it: a line for each size, piece and check."""
    flat = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    out = []
    for k, v in doc.items():
        if isinstance(v, dict) and v:
            body = ",\n".join(f"  {flat(a)}: {flat(b)}" for a, b in v.items())
            out.append(f" {flat(k)}: {{\n{body}\n }}")
        elif isinstance(v, list) and v:
            body = ",\n".join(f"  {flat(b)}" for b in v)
            out.append(f" {flat(k)}: [\n{body}\n ]")
        else:
            out.append(f" {flat(k)}: {flat(v)}")
    return "{\n" + ",\n".join(out) + "\n}\n"


def _what(sizes: dict[str, Any], n: str) -> str:
    row = sizes.get(n)
    return str(row.get("what") or n) if isinstance(row, dict) else n


def _unit(sizes: dict[str, Any], n: str) -> str:
    row = sizes.get(n)
    return str(row.get("unit", "mm")) if isinstance(row, dict) else "mm"


def _reach(sizes: dict[str, Any]) -> dict[str, set[str]]:
    """Each size with every size that has a hand in it, itself included."""
    out: dict[str, set[str]] = {}

    def of(n: str) -> set[str]:
        if n not in out:
            out[n] = {n}
            v = size_of(sizes.get(n))
            if isinstance(v, str):
                out[n] |= {m for k in names_in(v) for m in of(k)}
        return out[n]
    for n in sizes:
        of(n)
    return out


# ------------------------------------------------------------------------------------------------------ making it

def _native(spec: dict[str, Any]) -> dict[str, Any]:
    from .engineering_toolbelt import _native_function

    got = _native_function("design_sizes_make", "make", {"spec": spec})
    if got.get("problem"):
        raise SizesError(got["problem"])
    return got


def _spec(folder: Path, doc: dict[str, Any], get: Any, out: Path) -> dict[str, Any]:
    stuffs, pieces, replaces, cut, real = doc.get("materials") or {}, [], {}, {}, {}
    for t in doc["pieces"]:
        who, stuff = t["name"], stuffs.get(t.get("of")) or {}
        q = fill({k: v for k, v in t.items() if k not in OWN - {"cut_to"}}, get, who)
        spots = q.pop("places", None)
        if spots:
            q["at"], q["copies"] = spots[0], spots[1:]
        cut_to, shown = q.pop("cut_to", None), q.pop("shown", None)  # shown: a plainer shape for the model, where the real one has thousands of faces
        if stuff:
            q.setdefault("material", stuff.get("colour") or "light")
            if stuff.get("surface"):
                q.setdefault("surface", stuff["surface"])
        if t.get("made"):
            q.setdefault("round", 0)
        replaces[who] = t.get("replaces") or []
        if t.get("print"):
            cut[who] = {"of": t.get("of") or "printed", "by": "print"}
        elif stuff.get("by"):
            cut[who] = {"of": t["of"], "by": stuff["by"], "t": stuff.get("t"), "cut_to": cut_to, "bent": bool(stuff.get("bent"))}
        if shown:
            real[who] = q
            q = {**q, "made": shown}
        pieces.append(q)
    rest = {k: fill(doc.get(k) or [], get, k) for k in ("moves", "near", "may_touch", "leave_out")}
    rest["views"] = [fill({k: v[k] for k in ("name", "look", "cut_at", "at", "window", "show", "leave_out") if k in v}, get, "views") for v in doc.get("views") or []]
    for m in rest["may_touch"]:
        m["a"], m["b"] = ([v] if isinstance(v, str) else v for v in (m["a"], m["b"]))
    return {"name": doc.get("name") or "design", "root": str(folder), "out": str(out), "over": (doc.get("model") or {}).get("over"), "drop": (doc.get("model") or {}).get("drop"), "groups": fill(doc.get("groups") or {}, get, "groups"),
            "pieces": pieces, "real": real, "replaces": replaces, "cut": cut, "sheets": {k: v["sheet"] for k, v in stuffs.items() if v.get("sheet")}, **rest}


def _weights(doc: dict[str, Any], got: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """What each piece weighs and where, and the pieces nobody gave a weight for."""
    stuffs, out, unknown = doc.get("materials") or {}, [], []
    said = {t["name"]: t for t in doc["pieces"]}
    for p in got["pieces"]:
        t = said[p["name"]]
        per = (stuffs.get(t.get("of")) or {}).get("g_cm3")
        kg = t["kg"] * p["count"] if t.get("kg") is not None else p["cm3"] * per / 1000 if per else None
        if kg:
            out.append({"name": p["name"], "kg": round(kg, 4), "at": p["centre"]})
        elif kg is None:
            unknown.append(p["name"])
    return out, unknown


def _kind(node: str) -> str:
    """A node's name without the number of the copy."""
    return re.sub(r"(?<=[A-Za-z_])-?\d+$", "", node)


def _belts(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    says, wrong = [], []
    for b in rows:
        pitch, name = b.get("pitch", 2.0), b["name"]
        apart, big, small = b["apart"], max(b["teeth"]), min(b["teeth"])
        need = belt_length(apart, big, small, pitch)
        hold = small * (math.pi - 2 * math.asin(min(1.0, (big - small) * pitch / (2 * math.pi) / apart))) / (2 * math.pi)
        off = abs(belt_apart(b["length"], big, small, pitch) - apart)
        says.append({"name": name, "length": b["length"], "needs": round(need, 1), "teeth": round(b["length"] / pitch, 2), "apart": round(apart, 1), "in_mesh": round(hold, 1)})
        if abs(b["length"] / pitch - round(b["length"] / pitch)) > 1e-6:
            wrong.append({"key": f"belt:{name}:teeth", "says": f"{name}: a belt of {figure(b['length'])} mm is not a whole number of teeth, {figure(pitch)} mm apart"})
        if off > b.get("slack", 0) + 1e-6:
            wrong.append({"key": f"belt:{name}:apart", "says": f"{name}: the shafts stand {figure(apart)} mm apart, which wants a belt of {figure(need)} mm, not {figure(b['length'])}"
                          + (f"; the slots take up {figure(b['slack'])} mm, and {figure(off)} are needed" if b.get("slack") else "")})
        if hold < 6:
            wrong.append({"key": f"belt:{name}:mesh", "says": f"{name}: only {figure(hold)} teeth of the small pulley hold the belt; six is the least"})
        if b.get("sold") and not any(abs(b["length"] - s) < 0.05 for s in b["sold"]):
            wrong.append({"key": f"belt:{name}:sold", "says": f"{name}: {figure(b['length'])} mm is not among the lengths seen in a shop ({', '.join(figure(s) for s in b['sold'])})"})
    return says, wrong


def _judge(doc: dict[str, Any], got: dict[str, Any], get: Any) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Everything that does not fit, each with a key that stays the same while its figures change, and the figures behind it."""
    from . import tip_over

    wrong = [{"key": f"cut:{w.split()[0]}:{'mm' if 'thick' in w else 'through'}", "says": w} for w in got["wrong"]]
    pairs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in got["touching"]:  # 64 ribs in one collar are one thing to mend
        pairs.setdefault((_kind(r["a"]), _kind(r["b"])), []).append(r)
    wrong += [{"key": f"touch:{a}:{b}", "says": f"{a} and {b} stand in one another ({some[0]['mm3']:g} mm3, {some[0]['deep']:g} mm deep" + (f", and {len(some) - 1} more of the same" if len(some) > 1 else "") + ")"} for (a, b), some in pairs.items()]
    wrong += [{"key": f"open:{n}", "says": f"{n}: its surface is not closed, so nobody can tell whether it stands in something"} for n in got["open"]]
    for r in (got["travel"] or {}).get("travel") or []:
        if r["clash_positions"]:
            free = f"; it is clear from {r['clear'][0]:g} to {r['clear'][1]:g} {r['unit'][0]}" if r.get("clear") else ""
            wrong.append({"key": f"travel:{'+'.join(r['moves'])}", "says": f"{' with '.join(r['moves'])}: on the way {', '.join(r['touching'][:4])}{' and more' if len(r['touching']) > 4 else ''} run into each other{free}"})
    for r in got["near"]:
        if r.get("least") is not None and r["mm"] < r["least"] - 0.05:
            wrong.append({"key": f"near:{r['says']}", "says": f"{r['says']}: {figure(r['mm'])} mm, and {figure(r['least'])} is the least ({r['a']} to {r['b']}" + (f", {r['move']} at {figure(r['at'])}" if r.get("move") else "") + ")"})
    belts, more = _belts(fill(doc.get("belts") or [], get, "belts"))
    wrong += more
    weights, unknown = _weights(doc, got)
    facts: dict[str, Any] = {"belts": belts, "no_weight": unknown, "weight_kg": round(sum(w["kg"] for w in weights), 2), "tip": None}
    if doc.get("tip"):
        tip = fill(doc["tip"], get, "tip")
        spec = {k: v for k, v in tip.items() if k != "also"}
        try:
            res = tip_over.check({**spec, "masses": [*weights, *(tip.get("also") or [])]})
        except (KeyError, ValueError) as exc:
            raise SizesError(f"tip: {exc}") from None
        facts["tip"] = {k: res[k] for k in ("mass_kg", "weakest_push", "weakest_slope", "push_at_mm", "must_hold_n", "must_stand_on_deg", "warnings")}
        wrong += [{"key": f"tip:{i}", "says": p} for i, p in enumerate(res["problems"])]
    for m in fill(doc.get("must") or [], get, "must"):
        low, high = m.get("least"), m.get("most")
        if low is not None and m["is"] < low - 1e-6 or high is not None and m["is"] > high + 1e-6:
            wrong.append({"key": f"must:{m['says']}", "says": f"{m['says']}: {figure(m['is'])} {m.get('unit', 'mm')}, and " + (f"{figure(low)} is the least" if low is not None and m["is"] < low else f"{figure(high)} is the most")})
    return wrong, facts


def _known(values: dict[str, float], got: dict[str, Any], facts: dict[str, Any]) -> dict[str, float]:
    """Figures that are there only once it is drawn, for the lines and the texts."""
    more = {f"cut.{k}.{n}": float(v[n]) for k, v in got["stuffs"].items() for n in ("m2", "rect_m2", "m", "pieces", "sheets") if n in v}
    more |= {f"near.{r['name']}": r["mm"] for r in got["near"] if r.get("name")}
    more["weight.kg"] = facts["weight_kg"]
    if tip := facts["tip"]:
        more |= {"tip.kg": tip["mass_kg"], "tip.push_n": tip["weakest_push"]["push_to_tip_n"], "tip.push_kg": tip["weakest_push"]["push_to_tip_n"] / 9.80665, "tip.slope": tip["weakest_slope"]["tips_at_slope_deg"]}
    return {**values, **more}


def _asker(values: dict[str, float]) -> Any:
    def get(name: str) -> float:
        if name in values:
            return values[name]
        near = difflib.get_close_matches(name, values, 1)
        raise SizesError(f"there is no size called {name}" + (f"; did you mean {near[0]}?" if near else ""))
    return get


BY = {"laser": "laser-cut", "saw": "sawn", "router": "cut by a router", "print": "3D-printed", "shop": "cut by the shop that sells it"}


def cutting_list(doc: dict[str, Any], got: dict[str, Any], base: str = "cut/") -> str:
    """Every piece that is made, by the stuff it is cut from."""
    stuffs, said = doc.get("materials") or {}, {t["name"]: t for t in doc["pieces"]}
    out = []
    for stuff, sums in got["stuffs"].items():
        mine = [r for r in got["cut"] if r["of"] == stuff]
        out += [f"**{(stuffs.get(stuff) or {}).get('what') or stuff}**, {BY.get(mine[0]['by'], mine[0]['by'])}" + (f": {sums['m2']:.2f} m2 of pieces" if sums["m2"] else f": {sums['m']:.1f} m in all" if sums.get("m") else "") + (f", on {sums['sheets']} sheet{'s' if sums['sheets'] != 1 else ''} of {' x '.join(figure(v) for v in stuffs[stuff]['sheet'])} mm ({', '.join(f'[{f}]({base}{f})' for f in sums['files'])})" if sums.get("sheets") else ""), "",
                "| Piece | How many | Long x wide x thick, mm | File | |", "|---|---|---|---|---|"]
        for r in mine:
            t = said[r["name"]]
            note = "; ".join(x for x in (f"{r['holes']} holes or openings" if r.get("holes") else "", "flat size, bent round" if r.get("bent") else "", words(str(t.get("note") or ""), _asker(got["figures"]), r["name"])) if x)
            out.append(f"| {t.get('what') or r['name']} | {r['n']} | {' x '.join(figure(v) for v in r['size'])} | " + (f"[{r['file']}]({base}{r['file']})" if r["file"] else "straight cuts only") + f" | {note} |")
        out.append("")
    return "\n".join(out).strip()


def _files(folder: Path, doc: dict[str, Any], got: dict[str, Any], out: Path, get: Any) -> None:
    """The drawings and the cutting list, beside what the CAD side wrote into ``out``."""
    import csv

    from . import design_drawing

    (out / "drawings").mkdir(exist_ok=True)
    views = {v["name"]: v for v in fill(doc.get("views") or [], get, "views")}
    for v in got["views"]:
        try:
            paper = design_drawing.draw(views[v["name"]], v["pieces"], figure)
        except ValueError as exc:
            raise SizesError(str(exc)) from None
        (out / "drawings" / f"{v['name']}.svg").write_text(paper.svg(), encoding="utf-8")
        paper.png(out / "drawings" / f"{v['name']}.png")
    if got["cut"]:
        stuffs, said = doc.get("materials") or {}, {t["name"]: t for t in doc["pieces"]}
        (out / "cut" / "CUTTING.md").write_text("# Cutting list\n\nTrue sizes in millimetres: whoever cuts allows for the width of the cut. In the files the layer CUT is the outline, NAME and SHEET are not cut. " + BOUNDARY + "\n\n" + cutting_list(doc, got, "") + "\n", encoding="utf-8")
        with (out / "cut" / "cutting.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["piece", "name", "how many", "material", "how", "long mm", "wide mm", "thick mm", "file"])
            for r in got["cut"]:
                w.writerow([r["name"], said[r["name"]].get("what") or r["name"], r["n"], (stuffs.get(r["of"]) or {}).get("what") or r["of"], r["by"], *(figure(v, 2) for v in r["size"]), r["file"] or ""])


# ------------------------------------------------------------------------------------------------------ the parts list

def _lines(doc: dict[str, Any], rows: list[dict[str, Any]], get: Any, sizes: dict[str, Any]) -> list[dict[str, Any]]:
    """The lines that hang on a size, written into ``rows``; what became of each. A price holds only for the sizes it was seen for."""
    said = []
    for line in doc.get("lines") or []:
        who = f"parts line '{line['part']}'"
        found = [r for r in rows if str(r.get("name") or "").startswith(line["part"])]
        if len(found) > 1:
            raise SizesError(f"{who}: {len(found)} lines of the parts list begin so; say more of the name")
        if line.get("gone"):
            if found:
                rows.remove(found[0])
                said.append({"name": found[0]["name"], "says": "taken off the list"})
            continue
        new = {k: fill(v, get, who) for k, v in line.items() if k in ("name", "qty", "from", "unit_ntd", "price", "link", "seen_on", "note", "donor") and v is not None}
        new.setdefault("name", line["part"])
        if not new["name"].startswith(line["part"]):
            raise SizesError(f"{who}: its name must begin with those words, or HS does not find it again")
        for k in ("qty", "unit_ntd"):
            if isinstance(new.get(k), float) and new[k].is_integer():
                new[k] = int(new[k])
        if "note" not in new and found and (kept := re.sub(r"^LOOK THIS UP: [^;]*(?:; |$)", "", str(found[0].get("note") or ""))):
            new["note"] = kept
        moved = {n: v for n, v in (line.get("good_while") or {}).items() if abs(get(n) - v) > 1e-6}
        if moved and new.get("price") in ("shop", "used"):
            was = " and ".join(f"{_what(sizes, n)} {figure(v)} {_unit(sizes, n)}" for n, v in moved.items())
            new["note"] = f"LOOK THIS UP: NT${new['unit_ntd']:g} and its page were for {was}, seen {new.get('seen_on', 'earlier')}" + (f"; {new['note']}" if new.get("note") else "")
            new["price"] = "estimate"
            new.pop("link", None)
            new.pop("seen_on", None)
            said.append({"name": new["name"], "says": f"the price and the page were for {was}: look the new one up", "look_up": True})
        if found:
            old = dict(found[0])
            row = found[0]
            if moved:  # nothing of the old offer stays with the new size
                for k in ("link", "seen_on", "price", "unit_ntd"):
                    row.pop(k, None)
            if "note" not in new:
                row.pop("note", None)
            row.update(new)
            if old != row and not any(s["name"] == row["name"] for s in said):
                was = ", ".join(f"{k}: {old.get(k)} -> {row.get(k)}" for k in ("name", "qty", "unit_ntd", "price") if old.get(k) != row.get(k))
                said.append({"name": row["name"], "says": was or "its note is new"})
        else:
            if new.get("qty") is None:
                raise SizesError(f"{who}: it is not in the parts list, and a new line needs qty, from and a price")
            rows.append({"from": "buy", **new})
            said.append({"name": new["name"], "says": "new on the list"})
    return said


def parts_table(rows: list[dict[str, Any]]) -> str:
    out = ["| What | How many | Search words | NT$ each | |", "|---|---|---|---|---|"]
    for r in rows:
        note, _, search = str(r.get("note") or "").partition("search: ")
        free = {"own": "yours", "salvage": "salvaged"}.get(r.get("from"))
        price = free or (f"{r['unit_ntd']:,}" if r.get("unit_ntd") is not None else "no price yet")
        out.append(f"| {r['name']} | {figure(float(r.get('qty') or 1))} | {search} | " + (f"[{price}]({r['link']})" if r.get("link") else price) + (" (estimate)" if r.get("price") == "estimate" else "") + f" | {note.strip().rstrip(';')} |")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------------ the texts

def _bare(text: str) -> str:
    """A text without HS's marks."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _sentence(text: str, at: int) -> str:
    """The sentence, or the cell of a table, round a place in a text."""
    start = max((m.end() for m in re.finditer(r"[.!?:]\s+|\n|\|", text[:at])), default=0)
    end = re.search(r"[.!?](?=\s|$)|\n|\|", text[at:])
    return " ".join(_bare(text[start:at + end.end() if end else len(text)]).strip(" |*-").split())


def put_figures(text: str, get: Any, tables: dict[str, str], who: str) -> tuple[str, list[dict[str, Any]]]:
    """The text with every marked figure as it is now, and the places where one changed."""
    changed, out, last = [], [], 0
    for m in MARK.finditer(text):
        what = m.group(1)
        if what.startswith("table "):
            kind = what[6:].strip()
            if kind not in tables:
                raise SizesError(f"{who}: there is no table '{kind}'; there is {' and '.join(tables)}")
            new = f"\n{tables[kind]}\n"
        else:
            expr, _, places = what.rpartition(":")
            if not expr or not re.fullmatch(r"\d|,", places):
                expr, places = what, ""
            value = work_out(expr, get, f"{who}, line {text[:m.start()].count(chr(10)) + 1}")
            new = f"{round(value):,}" if places == "," else figure(value, int(places) if places else None)
        out += [text[last:m.start(2)], new]
        last = m.end(2)
        if new != m.group(2):
            changed.append({"line": text[:m.start()].count("\n") + 1, "size": what, "was": None if what.startswith("table ") else m.group(2), "now": None if what.startswith("table ") else new, "at": sum(map(len, out))})
    out.append(text[last:])
    done = "".join(out)
    for c in changed:
        c["says"] = f"the table of {c['size'][6:]}" if c["now"] is None else _sentence(done, c.pop("at"))
        c.pop("at", None)
    return done, changed


_IDLE = set("the a an of to in on for from with and or is its it at by as one each mm deg long wide high thick outside inside hole length height size size's middle than that this above below between".split())


def _telling(what: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", what.lower()) if w not in _IDLE}


def old_figures(text: str, moved: list[dict[str, Any]], still: set[str]) -> list[dict[str, Any]]:
    """Sentences that name a figure that was changed, outside HS's marks, and speak of the same thing."""
    blank = MARK.sub(lambda m: re.sub(r"[^\n]", "\x00", m.group(0)), text)
    blank = re.sub(r"\]\([^)\n]*\)|https?://\S+|<!--.*?-->", lambda m: re.sub(r"[^\n]", "\x00", m.group(0)), blank, flags=re.S)
    out, seen = [], set()
    for s in moved:
        old = figure(s["was"])
        if old == figure(s["now"]):
            continue
        tell = _telling(s["what"])
        for m in re.finditer(rf"(?<![\d.,]){re.escape(old)}(?![\d]|[.,]\d)", blank):
            says = _sentence(text, m.start())
            here = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", says.lower())}
            if (m.start(), old) in seen or not (tell & here):
                continue
            seen.add((m.start(), old))
            out.append({"line": text[:m.start()].count("\n") + 1, "size": s["name"], "old": old, "sentence": says[:400], **({"maybe": f"another size is {old} too"} if old in still else {})})
    return sorted(out, key=lambda r: r["line"])


def _strings(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in ("link", "path", "picture", "schema", "slug"):
                yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node, 1):
            yield from _strings(v, f"{path} {i}")


def _steps(project: dict[str, Any], texts: dict[str, str]) -> None:
    """The project's build steps, taken from the guide's sections of the same title, without the marks."""
    sections = {}
    for text in texts.values():
        for part in re.split(r"(?m)^#{2,3} +(?=\S)", _bare(text))[1:]:
            title, _, body = part.partition("\n")
            sections[title.strip()] = body.strip()
    for step in project.get("steps") or []:
        body = sections.get(str(step.get("title")).strip())
        if not body:
            continue
        if step.get("picture"):
            body = re.sub(rf"!\[[^\]]*\]\({re.escape(step['picture'])}\)\n*", "", body, count=1).strip()
        step["text"] = body
        found = re.search(r"\*\*CHECK:?\*\*\s*(.+?)(?:\n\n|\Z)", body, re.S)
        if step.get("check") and found and not found.group(1).startswith("|"):
            step["check"] = found.group(1).strip()


# ------------------------------------------------------------------------------------------------------ the project

def _into_project(folder: Path, doc: dict[str, Any], project: dict[str, Any], texts: dict[str, str], got: dict[str, Any], wrong: list[dict[str, str]], facts: dict[str, Any], sizes_now: dict[str, float]) -> None:
    """The model, drawings, cutting files and the results of the checks into ``project.json``. The standing can only go down here."""
    model = doc.get("model") or {}
    for m in project.get("models") or []:
        if m.get("path") == model.get("over"):
            m["path"] = model["to"]

    def add(key: str, row: dict[str, Any]) -> None:
        rows = project.setdefault(key, [])
        if not any(r.get("path") == row["path"] for r in rows):
            rows.append(row)
    if model.get("to"):
        add("models", {"path": model["to"], "name": "The whole thing"})
    add("models", {"path": f"{MADE}/assembly.step", "name": "The pieces of the sizes file, as STEP"})
    for v in fill(doc.get("views") or [], _asker(got["figures"]), "views"):
        path = f"drawings/{v['name']}.png"
        for p in project.get("pictures") or []:
            if p.get("path") == path:
                p["caption"] = v.get("title") or v["name"]
        add("pictures", {"path": path, "caption": v.get("title") or v["name"], "kind": "drawing"})
    add("docs", {"path": FILE, "name": "All sizes in one file"})
    add("docs", {"path": MADE, "name": "What HS worked out from the sizes"})
    if got["cut"]:
        add("docs", {"path": "cut", "name": "Cutting list and cutting files"})
    if got["views"]:
        add("docs", {"path": "drawings", "name": "Drawings with sizes"})
    if model.get("over"):
        add("docs", {"path": model["over"], "name": "The 3D model the sizes file is built over"})
    for t in [*(doc.get("texts") or []), *(p[k] for p in doc["pieces"] for k in ("step", "pcb") if p.get(k))]:
        if not any(t == d.get("path") or t.startswith(f"{d.get('path')}/") for d in project.get("docs") or []):
            add("docs", {"path": t, "name": Path(t).stem})
    _steps(project, texts)
    keys = [w["key"].split(":")[0] for w in wrong]
    says = lambda *kinds: "; ".join(w["says"] for w in wrong if w["key"].split(":")[0] in kinds)  # noqa: E731
    rows = [(RAN[0], ("touch", "open"), f"{len(got['pieces'])} pieces of the sizes file against each other and against the {len(got['stays'])} that stayed as they were" + (f"; {len(got['open_others'])} of those are open surfaces and could not be judged" if got["open_others"] else "") + ".")]
    if got["travel"]:
        rows.append((f"{RAN[1]} {' and '.join('+'.join(r['moves']) for r in got['travel']['travel'])}", ("travel", "near"), "; ".join(f"{r['says']}: {'more than ' if r['more_than'] else ''}{figure(r['mm'])} mm" for r in got["near"]) or "Looked at in steps."))
    if tip := facts["tip"]:
        rows.append((RAN[2], ("tip",), f"{tip['weakest_push']['push_to_tip_n']:.0f} N at {tip['push_at_mm']:.0f} mm tips it, and {tip['weakest_slope']['tips_at_slope_deg']:.0f} degrees of slope; {tip['mass_kg']:.0f} kg in all."))
    if facts["belts"]:
        rows.append((RAN[3], ("belt",), "; ".join(f"{b['name']}: {figure(b['length'])} mm, shafts {figure(b['apart'])} mm apart, {figure(b['in_mesh'])} teeth of the small pulley hold" for b in facts["belts"]) + "."))
    if doc.get("must"):
        rows.append((RAN[4], ("must", "cut"), f"{len(doc['must'])} limits."))
    project["tests"] = [t for t in project.get("tests") or [] if not str(t.get("says", "")).startswith(RAN)]
    project["tests"] = [{"says": name, "result": "failed" if any(k in kinds for k in keys) else "passed", "how": "calculated", "note": (says(*kinds) or note)[:600]} for name, kinds, note in rows] + project["tests"]
    tried = doc.get("tried_with") or {}
    off = [f"{_what(doc['sizes'], n)} {figure(v)} to {figure(sizes_now[n])} {_unit(doc['sizes'], n)}" for n, v in tried.items() if n in sizes_now and abs(sizes_now[n] - v) > 1e-6]
    project["open"] = [o for o in project.get("open") or [] if not str(o.get("says", "")).startswith(CHANGED)]
    if off:
        older = sum(t.get("result") == "passed" and not str(t["says"]).startswith(RAN) for t in project["tests"])
        project["open"].insert(0, {"says": f"{CHANGED}{'; '.join(off)}. {older} other tests and {len(project.get('reviews') or [])} readings are of the sizes before.", "blocks": True})
        if (project.get("standing") or {}).get("state") in ("reviewed", "design"):
            project["standing"] = {"state": "unfinished", "says": "Sizes changed since it was tried", "why": f"{CHANGED}{'; '.join(off)}."}


# ------------------------------------------------------------------------------------------------------ a change

@contextlib.contextmanager
def _alone(folder: Path) -> Iterator[None]:
    with (folder / FILE).open("r", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SizesError("another change of this design is being made; wait for it") from None
        yield


def _set(doc: dict[str, Any], to: dict[str, Any]) -> dict[str, Any]:
    """The file with the figures asked for, and nothing else changed."""
    doc = json.loads(json.dumps(doc))
    sizes = doc["sizes"]
    for name, value in to.items():
        if name not in sizes:
            near = difflib.get_close_matches(name, sizes, 3, 0.5)
            raise SizesError(f"there is no size called {name}" + (f"; there is {', '.join(near)}" if near else ". hs-job sizes lists them"))
        row, now = sizes[name], size_of(sizes[name])
        if isinstance(value, str) and not value.startswith("="):
            try:
                value = float(value)
            except ValueError:
                raise SizesError(f"{name}: '{value}' is not a figure") from None
        if isinstance(now, str) and not isinstance(value, str):
            follows = [n for n in sorted(_reach(sizes)[name] - {name}) if not isinstance(size_of(sizes[n]), str)]
            raise SizesError(f"{name} follows from other sizes ({now}): change {' or '.join(follows) or 'the formula'} instead, or give it a formula of its own ({name}==...)")
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(row, dict):
            if row.get("from") == "page" and value != now:
                row["page_says"], row["from"] = now, "chosen"
            row["is"] = value
            if row.get("page_says") == value:
                row.pop("page_says")
                row["from"] = "page"
        else:
            sizes[name] = value
    return doc


def _make(folder: Path, doc: dict[str, Any], out: Path) -> dict[str, Any]:
    """Everything that follows from the figures, written under ``out``; the design is not touched."""
    values = figures(doc["sizes"])
    got = _native(_spec(folder, doc, _asker(values), out))
    wrong, facts = _judge(doc, got, _asker(values))
    got["figures"] = _known(values, got, facts)
    return {"values": values, "got": got, "wrong": wrong, "facts": facts}


def _kept(m: dict[str, Any]) -> dict[str, Any]:
    """What the next change is held against."""
    got = m["got"]
    return {"schema": "hs.sizes.last.v1", "figures": {k: round(v, 6) for k, v in m["values"].items()}, "pieces": [{k: p[k] for k in ("name", "count", "nodes", "stand_in", "size", "centre", "box", "cm3")} for p in got["pieces"]], "stays": got["stays"], "wrong": m["wrong"],
            "near": got["near"], "travel": (got["travel"] or {}).get("travel"), "tip": m["facts"]["tip"], "belts": m["facts"]["belts"], "no_weight": m["facts"]["no_weight"], "cut": got["cut"], "stuffs": got["stuffs"], "said": got["said"], "claim_boundary": BOUNDARY}


def _pieces_changed(doc: dict[str, Any], old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    what, was, out = {t["name"]: t.get("what") or t["name"] for t in doc["pieces"]}, {p["name"]: p for p in old}, []
    for p in new:
        q, row = was.pop(p["name"], None), {"name": p["name"], "what": what[p["name"]], "nodes": p["nodes"]}
        if q is None:
            out.append({**row, "is": "new", "was": None, "now": p["size"]})
        elif any(abs(a - b) > 0.05 for a, b in zip(q["size"], p["size"])) or q["count"] != p["count"]:
            out.append({**row, "is": "resized", "was": q["size"], "now": p["size"]})
        elif (by := max(abs(a - b) for a, b in zip(q["box"], p["box"]))) > 0.05:
            out.append({**row, "is": "moved", "was": q["centre"], "now": p["centre"], "by": round(by, 1)})
        elif abs(q.get("cm3", p["cm3"]) - p["cm3"]) > max(0.002, 1e-4 * p["cm3"]) or math.dist(q["centre"], p["centre"]) > 0.05:  # a hole grew or stands elsewhere
            out.append({**row, "is": "reshaped", "was": q["size"], "now": p["size"]})
    return out + [{"name": n, "what": n, "nodes": q["nodes"], "is": "gone", "was": q["size"], "now": None} for n, q in was.items()]


def change(folder: Path | str, to: dict[str, Any] | None = None) -> dict[str, Any]:
    """Set figures (or none) and make everything again. Refused as a whole, with nothing written, when it cannot be worked out or drawn."""
    folder, began = home(folder), time.time()
    with _alone(folder), tempfile.TemporaryDirectory(prefix="hs-sizes-") as tmp:
        before = read(folder)
        doc = _set(before, to or {})
        sizes = doc["sizes"]
        last_file = folder / LAST
        try:
            last = json.loads(last_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = None
        if last is None and to:  # nobody made it yet at the old figures: without that, nothing can be said about what changed
            last = _kept(_make(folder, before, Path(tmp) / "before"))
        out = Path(tmp) / "now"
        m = _make(folder, doc, out)
        got, wrong, values = m["got"], m["wrong"], m["values"]
        chosen = {n: v for n, v in values.items() if not isinstance(size_of(sizes[n]), str)}
        if "tried_with" not in doc:
            doc["tried_with"] = {n: v for n, v in (last or {"figures": chosen})["figures"].items() if n in chosen}
        project_file = folder / "project.json"
        project = json.loads(project_file.read_text(encoding="utf-8")) if project_file.is_file() else None
        known = got["figures"]
        said_lines = []
        if doc.get("lines"):
            if project is None:
                raise SizesError("'lines' needs a project.json with a parts list beside sizes.json")
            said_lines = _lines(doc, project.setdefault("parts", []), _asker(known), sizes)
        tables = {"cutting": cutting_list(doc, got)}
        if project is not None:
            bought = [p for p in project.get("parts") or [] if p.get("from") == "buy" and p.get("unit_ntd") is not None]
            known["parts.total"] = float(sum(p["unit_ntd"] * p.get("qty", 1) for p in bought))
            known["parts.estimated"] = float(sum(p["unit_ntd"] * p.get("qty", 1) for p in bought if p.get("price") == "estimate"))
            tables["parts"] = parts_table(project.get("parts") or [])
        old = (last or {}).get("figures") or {}
        moved = [{"name": n, "what": _what(sizes, n), "was": old[n], "now": round(v, 6), "unit": _unit(sizes, n)} for n, v in values.items() if n in old and abs(old[n] - v) > 1e-4]
        still = {figure(v) for n, v in values.items() if not any(s["name"] == n for s in moved)}
        texts, changed, named = {}, [], []
        for t in doc.get("texts") or []:
            text = (folder / t).read_text(encoding="utf-8")
            texts[t], some = put_figures(text, _asker(known), tables, t)
            changed += [{"file": t, **c} for c in some]
            named += [{"file": t, **r} for r in old_figures(texts[t], moved, still)]
        _files(folder, doc, got, out, _asker(known))
        written = {sub: sorted(p.name for p in (out / sub).glob("*")) for sub in ("cut", "drawings") if (out / sub).is_dir()}
        (out / "last.json").write_text(json.dumps({**_kept(m), "written": written}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        if project is not None:
            _into_project(folder, doc, project, texts, got, wrong, m["facts"], values)
            for path, text in _strings({k: v for k, v in project.items() if k not in ("steps", "parts", "goal", "docs")}):
                named += [{"file": "project.json", **r, "line": None, "where": path} for r in old_figures(text, moved, still) if not text.startswith((CHANGED, *RAN))]
        files = _put(folder, doc, out, texts, project, (last or {}).get("written") or {})
        fresh = {f"drawings/{v['name']}.png" for v in got["views"]}
        shown = [p["path"] for p in (project or {}).get("pictures") or [] if p.get("path") not in fresh]
        was_wrong, now_wrong = {w["key"]: w["says"] for w in (last or {}).get("wrong") or []}, {w["key"]: w["says"] for w in wrong}
        was_near = {r["says"]: r["mm"] for r in (last or {}).get("near") or []}
        asked = set(to or {})
        return {"schema": ANSWER, "ok": not wrong, "folder": str(folder), "set": [s for s in moved if s["name"] in asked], "follows": [s for s in moved if s["name"] not in asked],
                "pieces": _pieces_changed(doc, (last or {}).get("pieces") or [], got["pieces"]) if last else [], "new_wrong": [v for k, v in now_wrong.items() if k not in was_wrong], "still_wrong": [v for k, v in now_wrong.items() if k in was_wrong],
                "mended": [v for k, v in was_wrong.items() if k not in now_wrong], "clearances": [{**{k: r[k] for k in ("says", "mm", "least", "a", "b", "move", "at", "more_than")}, "was": was_near.get(r["says"])} for r in got["near"]],
                "tip": m["facts"]["tip"], "belts": m["facts"]["belts"], "parts": said_lines, "total_ntd": known.get("parts.total"), "texts": {"changed": changed, "old_figure": named}, "not_made_again": shown if moved else [],
                "page_says": [{"name": n, "what": _what(sizes, n), "page": r["page_says"], "now": r["is"]} for n, r in sizes.items() if isinstance(r, dict) and "page_says" in r],
                "stays": got["stays"], "no_weight": m["facts"]["no_weight"], "said": got["said"], "files": files, "took": got["took"], "seconds": round(time.time() - began, 1), "claim_boundary": BOUNDARY}


def _put(folder: Path, doc: dict[str, Any], out: Path, texts: dict[str, str], project: dict[str, Any] | None, before: dict[str, list[str]]) -> list[str]:
    """Everything in its place at last. Until here the design was as it had been."""
    done = []
    for sub in ("cut", "drawings"):
        there = {p.name for p in (out / sub).glob("*")} if (out / sub).is_dir() else set()
        for n in set(before.get(sub) or []) - there:  # a piece that is gone, or needs no file any more, leaves none behind
            if Path(n).name == n:
                (folder / sub / n).unlink(missing_ok=True)
        for n in sorted(there):
            (folder / sub).mkdir(exist_ok=True)
            shutil.copyfile(out / sub / n, folder / sub / n)
            done.append(f"{sub}/{n}")
    (folder / MADE).mkdir(exist_ok=True)
    for n in ("assembly.step", "last.json"):
        shutil.copyfile(out / n, folder / MADE / n)
        done.append(f"{MADE}/{n}")
    if to := (doc.get("model") or {}).get("to"):
        (folder / to).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out / "model.glb", folder / to)
        done.append(to)
    for t, text in texts.items():
        if text != (folder / t).read_text(encoding="utf-8"):
            (folder / t).write_text(text, encoding="utf-8")
            done.append(t)
    if project is not None:
        (folder / "project.json").write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        done.append("project.json")
    (folder / FILE).write_text(dump(doc), encoding="utf-8")
    return [*done, FILE]


def look(folder: Path | str) -> dict[str, Any]:
    """The sizes, what hangs on each, and what stands of the last making. Draws nothing."""
    folder = home(folder)
    doc = read(folder)
    sizes, values, reach = doc["sizes"], figures(doc["sizes"]), _reach(doc["sizes"])
    uses = {t["name"]: {m for n in names_in(json.dumps(t)) if n in reach for m in reach[n]} for t in doc["pieces"]}
    try:
        last = json.loads((folder / LAST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    stale = [n for n, v in values.items() if n not in (last.get("figures") or {}) or abs(last["figures"][n] - v) > 1e-4]
    rows = []
    for n, v in values.items():
        row = sizes[n] if isinstance(sizes[n], dict) else {}
        is_ = size_of(sizes[n])
        rows.append({"name": n, "what": _what(sizes, n), "unit": _unit(sizes, n), "is": round(v, 4), "formula": is_ if isinstance(is_, str) else None, "from": row.get("from"), "page_says": row.get("page_says"), "note": row.get("note"), "used_by": sorted(p for p, u in uses.items() if n in u)})
    made = {p["name"]: p for p in last.get("pieces") or []}
    return {"folder": str(folder), "sizes": rows, "pieces": [{"name": t["name"], "what": t.get("what") or t["name"], "of": t.get("of"), "nodes": (made.get(t["name"]) or {}).get("nodes") or [], "size": (made.get(t["name"]) or {}).get("size"), "sizes": sorted(uses[t["name"]])} for t in doc["pieces"]],
            "stays": last.get("stays") or [], "wrong": [w["says"] for w in last.get("wrong") or []], "guesses": [f"{r['what']}: {figure(r['is'])} {r['unit']}" for r in rows if r["from"] == "guess"] + [f"{t.get('what') or t['name']}: the whole piece" for t in doc["pieces"] if t.get("from") == "guess"],
            "made": bool(last), "not_made_since": stale, "claim_boundary": BOUNDARY}


def change_kept(state: dict[str, Any], to: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The same on a project kept in the app: a kept version is never altered, the change becomes the next one. (its record, the answer)"""
    from . import kept_projects

    with tempfile.TemporaryDirectory(prefix="hs-kept-") as tmp:
        copy = Path(tmp) / "design"
        shutil.copytree(Path(state["job_dir"]) / kept_projects.FOLDER, copy)
        home(copy) if (copy / FILE).is_file() else _no_file()
        now = figures(read(copy)["sizes"])
        if not to or all(n in now and not isinstance(v, str) and abs(now[n] - float(v)) < 1e-9 for n, v in to.items()):
            raise SizesError("that is the figure it has already" if to else "say which figure to change")
        answer = change(copy, to)
        record = kept_projects.keep(copy, Path(state["job_dir"]))
        return record, {**{k: v for k, v in answer.items() if k != "folder"}}


def _no_file() -> None:
    raise SizesError(f"this design has no {FILE}")


# ------------------------------------------------------------------------------------------------------ said in words

def _size(v: list[float] | None) -> str:
    return " x ".join(figure(x) for x in v) if v else ""


def say(o: dict[str, Any]) -> list[str]:
    """The answer of a change for a person: what changed, what no longer fits, what still names the old figure."""
    out = [f"{s['what']} ({s['name']}): {figure(s['was'], None)} -> {figure(s['now'])} {s['unit']}" for s in o["set"]] or (["Made again; no figure was changed."] if not o["follows"] else [])
    out += [f"  the page says {figure(p['page'])}: with {figure(p['now'])} it is another article, or you measured it" for p in o["page_says"] if any(s["name"] == p["name"] for s in o["set"])]
    if o["follows"]:
        out += ["What follows from it:", *(f"  {s['what']}: {figure(s['was'])} -> {figure(s['now'])} {s['unit']}" for s in o["follows"])]
    if o["pieces"]:
        out += [f"Pieces ({len(o['pieces'])}):", *(f"  {p['what']}: " + {"resized": f"{_size(p['was'])} -> {_size(p['now'])}", "moved": f"moved by {figure(p.get('by') or 0)} mm", "reshaped": "its holes or cut-outs changed, not its outside", "new": f"new, {_size(p['now'])}", "gone": "gone"}[p["is"]] for p in o["pieces"])]
    out += [f"{'NO LONGER FITS' if o['set'] else 'DOES NOT FIT'}: {w}" for w in o["new_wrong"]] + [f"still wrong: {w}" for w in o["still_wrong"]] + [f"mended: {w}" for w in o["mended"]]
    if not o["new_wrong"] and not o["still_wrong"]:
        out.append("Everything HS looked at still fits.")
    out += [f"clearance, {c['says']}: {'more than ' if c['more_than'] else ''}{figure(c['mm'])} mm" + (f" (was {figure(c['was'])})" if c.get("was") is not None and figure(c["was"]) != figure(c["mm"]) else "") for c in o["clearances"]]
    out += [f"belt, {b['name']}: {figure(b['length'])} mm, {figure(b['teeth'])} teeth, shafts {figure(b['apart'])} mm apart" for b in o["belts"]]
    if o["tip"]:
        out.append(f"tips at {o['tip']['weakest_push']['push_to_tip_n']:.0f} N pushed {o['tip']['push_at_mm']:.0f} mm up")
    out += [f"parts list, {p['name']}: {p['says']}" for p in o["parts"]] + ([f"parts in all: NT${o['total_ntd']:,.0f}"] if o["total_ntd"] else [])
    marks = o["texts"]["changed"]
    if marks:
        out += [f"Figures put right in the text ({len(marks)}):", *(f"  {c['file']}, line {c['line']}: {c['says'][:200]}" for c in marks[:12]), *([f"  and {len(marks) - 12} more"] if len(marks) > 12 else [])]
    if o["texts"]["old_figure"]:
        out += ["STILL NAMES THE OLD FIGURE, look yourself:", *(f"  {r['file']}, {r.get('where') or 'line ' + str(r['line'])} ({r['old']}): {r['sentence'][:260]}" + (f"  [{r['maybe']}]" if r.get("maybe") else "") for r in o["texts"]["old_figure"])]
    if o["not_made_again"]:
        out.append(f"Pictures HS does not make; look whether they still show it as it is: {', '.join(o['not_made_again'])}")
    if o["stays"]:
        kinds = list(dict.fromkeys(re.sub(r"-?\d+$", "", n) for n in o["stays"]))
        out.append(f"Not in the file, so left as they were ({len(o['stays'])}): {', '.join(kinds)}")
    out += [f"no weight known, so not in the tipping sum: {', '.join(o['no_weight'])}"] if o["no_weight"] and o["tip"] else []
    return [*out, f"{len(o['files'])} files written in {o['seconds']:g} s. {o['claim_boundary']}"]


def say_look(o: dict[str, Any]) -> list[str]:
    own, follow = [r for r in o["sizes"] if not r["formula"]], [r for r in o["sizes"] if r["formula"]]
    out = ["To set (hs-job set NAME=FIGURE):", *(f"  {r['name']} = {figure(r['is'])} {r['unit']}  {r['what']}" + (f"  [{r['from']}]" if r["from"] else "") + (f"  (the page says {figure(r['page_says'])})" if r["page_says"] is not None else "") for r in own)]
    out += ["Following from those:", *(f"  {r['name']} = {figure(r['is'])} {r['unit']}  {r['what']}  {r['formula']}" for r in follow)] if follow else []
    out.append(f"{len(o['pieces'])} pieces in the file" + (f"; {len(o['stays'])} of the model are not, and stay as they are: {', '.join(dict.fromkeys(re.sub(r'-?[0-9]+$', '', n) for n in o['stays']))}" if o["stays"] else ""))
    out += [f"wrong: {w}" for w in o["wrong"]] + [f"a guess: {g}" for g in o["guesses"]]
    if not o["made"]:
        out.append("Nothing was made from it yet: hs-job set")
    elif o["not_made_since"]:
        out.append(f"changed in the file and not made since: {', '.join(o['not_made_since'])}. hs-job set makes it")
    return out
