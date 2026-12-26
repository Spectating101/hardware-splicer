"""What a project says about its own splice, beside the design and never in it: which old devices it starts from, which bodies of the 3D
model come out of which, what was taken from a device's map, and how two parts are joined.

``splice.json`` in the job folder. It is a person's or an agent's word about what belongs together. It promotes nothing: a link does not
say that a part fits, and a join carries the verdict of the map or none. Without the file the page matches by name and says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

FILE = "splice.json"
OURS = ".splice_hs.json"  # marks of the rows HS wrote itself, so that a person's own can be told from them
SCHEMA = "hs.splice_record.v1"
BY_NUMBER = "hs.splice_record.v2"  # every line of the parts list that it speaks of stands there by its number, so that nobody matches names any more
LISTS = ("devices", "made", "taken", "joins", "about", "steps")
MAX_BYTES = 512 * 1024
_LOCK = threading.Lock()


class BadRecord(ValueError):
    pass


def checked(data: Any) -> dict[str, Any]:
    """The record with only what HS knows in it; anything of another form is refused with the reason."""
    if not isinstance(data, dict):
        raise BadRecord("The splice record must be an object.")
    out: dict[str, Any] = {"schema": BY_NUMBER if data.get("schema") == BY_NUMBER else SCHEMA}
    for key in LISTS:
        rows = data.get(key) or []
        if not isinstance(rows, list) or len(rows) > 400 or not all(isinstance(r, dict) for r in rows):
            raise BadRecord(f"'{key}' must be a list of objects.")
        out[key] = rows
    for key in ("by", "confirmed"):  # whose reading it is, and the day a person looked at it
        if data.get(key) is not None:
            if not isinstance(data[key], str) or len(data[key]) > 200:
                raise BadRecord(f"'{key}' must be a short text.")
            out[key] = data[key]
    links = data.get("links") or {}
    if not isinstance(links, dict) or not all(isinstance(v, str) for v in links.values()):
        raise BadRecord("'links' must say for a body of the model which part it is.")
    out["links"] = links
    for row in [*out["devices"], *out["made"], *out["taken"]]:
        if not isinstance(row.get("name"), str) or not row["name"].strip():
            raise BadRecord("Every device, made thing and taken part needs its 'name'.")
    if len(json.dumps(out, ensure_ascii=False).encode()) > MAX_BYTES:
        raise BadRecord("The splice record is too large.")
    return out


def load(job: Path) -> dict[str, Any]:
    at = job / FILE
    try:
        return _placed(job, checked(json.loads(at.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return checked({})


def _every(record: dict[str, Any], of: Any) -> dict[str, Any]:
    """The record with ``of`` applied to each mention of a line of the parts list."""
    each = lambda row, *keys: {**row, **{k: [of(x) for x in row[k]] if isinstance(row[k], list) else of(row[k]) for k in keys if row.get(k)}}  # noqa: E731
    return {**record, "links": {k: of(v) for k, v in record["links"].items()}, "made": [each(m, "of") for m in record["made"]], "about": [each(a, "on") for a in record["about"]], "steps": [each(s, "parts") for s in record["steps"]],
            "devices": [{**each(d, "row"), **({"modules": [each(m, "line") if isinstance(m, dict) else m for m in d["modules"]]} if d.get("modules") else {})} for d in record["devices"]], "joins": [each(j, "a", "b", "lines") for j in record["joins"]]}


def _placed(job: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Where a designer counted the lines ("3") of a list whose lines have numbers of their own ("SALV-PSU"), the number that stands in that place. On 26 Dec 2026 a page looked for "1", found none,
    and showed bought screws ("10 x M3 ...") as a part of the person's printer."""
    counted = set()
    _every(record, lambda said: counted.add(str(said)) or said)
    if not any(x.isascii() and x.isdigit() for x in counted):
        return record
    from . import design_papers

    lines = [r for r in design_papers.load(job).parts if isinstance(r, dict)]
    numbers = [str(r.get("part_number") or r.get("number") or "") for r in lines]
    if not all(numbers) or any(n.isdigit() for n in numbers):  # its own numbers are figures, or a line has none: then "3" is not known to be a place
        return record
    return _every(record, lambda said: numbers[int(said) - 1] if str(said).isascii() and str(said).isdigit() and 0 < int(said) <= len(numbers) else said)


def save(job: Path, data: Any) -> dict[str, Any]:
    out = checked(data)
    with _LOCK:
        tmp = job / f".{FILE}.tmp"
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, job / FILE)
    return out


def _keyed(data: dict[str, Any]) -> dict[str, tuple[str, Any]]:
    """Every row of a record under a name of its own: a device, each module of it, a made thing, a join, a link."""
    out: dict[str, tuple[str, Any]] = {}
    for d in data["devices"]:
        who = str(d.get("id") or d["name"])
        out[f"device/{who}"] = ("devices", {k: v for k, v in d.items() if k != "modules"})
        out.update({f"module/{who}/{x.get('module')}": ("modules", x) for x in d.get("modules") or [] if isinstance(x, dict)})
    out.update({f"made/{x['name']}": ("made", x) for x in data["made"]})
    out.update({f"join/{x.get('a')}/{x.get('b')}/{x.get('need') or ''}": ("joins", x) for x in data["joins"]})
    out.update({f"link/{k}": ("links", v) for k, v in data["links"].items()})
    return out


def _mark(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def fill(job: Path, new: dict[str, Any]) -> dict[str, Any]:
    """Write what HS or a designer now says into the record. A row that a person changed stays as the person has it: it is no row HS ever wrote (``.splice_hs.json``).
    A row HS wrote before and does not say any more goes. To hold a module at "not said" a person keeps its row without a ``state``."""
    fresh = checked(new)
    with _LOCK:
        now = load(job)
        try:
            wrote = json.loads((job / OURS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            wrote = {}
        ours, theirs = _keyed(fresh), {k: v for k, v in _keyed(now).items() if _mark(v[1]) not in wrote.get(k, [])}
        rows = {**ours, **theirs}
        out: dict[str, Any] = {**now, "devices": [], "made": [], "joins": [], "links": {}, **({"by": new["by"]} if new.get("by") and not theirs else {})}
        for key, (kind, row) in rows.items():
            if kind == "devices":
                who = key.removeprefix("device/")
                out["devices"].append({**row, "modules": [x for k, (what, x) in rows.items() if what == "modules" and k.startswith(f"module/{who}/")]})
            elif kind == "links":
                out["links"][key.removeprefix("link/")] = row
            elif kind != "modules":
                out[kind].append(row)
        for key, (_, row) in ours.items():
            wrote[key] = [*dict.fromkeys([*wrote.get(key, []), _mark(row)])][-20:]
        out = checked(out)
        for at, data in ((OURS, wrote), (FILE, out)):
            tmp = job / f".{at.lstrip('.')}.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, job / at)
    return out


def numbered(record: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The record with the number of a line where its name stood. ``rows``: the parts list, each row with ``name`` and its ``number``. A name counts for the one line
    that begins with it. Where every name is settled the record says so (``BY_NUMBER``); where one is not, it stays a record that is read by names."""
    numbers, left = {r["number"] for r in rows if r.get("number")}, []
    others = {str(x.get(k)) for x in [*record["devices"], *record["made"]] for k in ("name", "id") if x.get(k)}

    def of(said: Any) -> str:
        said = str(said)
        if said in numbers or said in others or said == "-":
            return said
        meant = [r.get("number") for r in rows if said.strip() and str(r["name"]).strip().lower().startswith(said.strip().lower())]
        if len(meant) == 1 and meant[0]:
            return meant[0]
        left.append(said)
        return said
    each = lambda row, key: {**row, key: [of(x) for x in row[key]]} if row.get(key) else row  # noqa: E731
    out = {**record, "links": {k: of(v) for k, v in record["links"].items()}, "devices": [{**d, **({"row": of(d["row"])} if d.get("row") else {}), "modules": [{**m, "line": of(m["line"])} if m.get("line") else m for m in d.get("modules") or []]} for d in record["devices"]], "made": [each(m, "of") for m in record["made"]],
           "about": [each(a, "on") for a in record["about"]], "steps": [each(s, "parts") for s in record["steps"]], "joins": [j if j.get("need") else {**j, "lines": [of(j.get("a")), of(j.get("b"))]} for j in record["joins"]]}
    return {**out, "schema": BY_NUMBER if numbers and not left else SCHEMA}


def _bodies(job: Path) -> list[dict[str, Any]]:
    """The bodies of the design's models, from the lists beside the models."""
    out: dict[str, dict[str, Any]] = {}
    for at in sorted((job / "design").rglob("*.parts.json"))[:4]:
        try:
            for r in json.loads(at.read_text(encoding="utf-8")).get("parts") or []:
                if isinstance(r, dict) and r.get("name"):
                    out.setdefault(str(r["name"]), r)
        except (OSError, ValueError, AttributeError):
            continue
    return list(out.values())


def drawn(job: Path) -> dict[str, str]:
    """{body in the 3D model: number of its line, or "-" for a body that is in no line}, where a list beside the model says it: that is written down, not matched."""
    return {str(r["label"]): str(r.get("bom") or "-") for r in _bodies(job) if r.get("label")}


def bodies(job: Path) -> list[dict[str, Any]]:
    """Where each body of the model comes from, for the view that shows it come together: [{label, name, number, from: {kind, key?, part?}, ntd}]. ``ntd`` is the price of the whole line ``number``, which
    several bodies may share. ``kind`` is device (``key``: its
    name, ``part``: the module of its map), own, make (sawn, drilled or cast by hand), buy, or unsaid: what no field of the papers says is not worked out from words."""
    from . import design_papers, drilling

    record, papers = load(job), design_papers.load(job)
    lines, cut = papers.numbered(), str((drilling.read(papers.folder) or {}).get("of") or "")
    called = {str(d.get("id") or d["name"]): d["name"] for d in [*((design_papers._json(job / "owned.json")).get("things") or []), *record["devices"]]}
    out = []
    for r in _bodies(job):
        on = lambda patterns: any(fnmatchcase(str(r.get(k) or ""), str(p)) for p in patterns or [] for k in ("name", "label"))  # noqa: B023,E731
        number = next((v for p, v in record["links"].items() if on([p])), None) or str(r.get("bom") or "")
        said, line = lines.get(number, ({}, None))
        inside = next(((d["name"], m) for d in record["devices"] for m in [*(d.get("modules") or []), {"bodies": d.get("bodies")}] if on(m.get("bodies")) or line and m.get("line") == number), None)
        donor = str(said.get("owned") or said.get("donor") or "") if line and line.kind != "buy" else ""
        module = inside[1].get("module") if inside else said["modules"][0] if donor and len(said.get("modules") or []) == 1 else None
        by_hand = number and number == cut or any(on(m.get("bodies")) or number and number in (m.get("of") or []) for m in record["made"] if not m.get("buy"))
        where = {"kind": "make"} if by_hand else {"kind": "device", "key": inside[0] if inside else called.get(donor, donor), **({"part": module} if module else {})} if inside or donor else {"kind": "unsaid" if line is None else "buy" if line.kind == "buy" else "own"}
        out.append({"label": str(r["name"]), "name": re.sub(r"\s*\([^)]*\)", "", line.name).split(",")[0].strip() if line else str(r["name"]).replace("_", " "), "number": number if line else None, "from": where, "ntd": line.price if line and line.kind == "buy" else None})
    return out


def dropped(record: dict[str, Any], bom: Any) -> list[dict[str, str]]:
    """What the person took out of a device and the design has no part from: [{device, module, name}]. Read from the fields of the parts list only, and only where every line of it says where it comes
    from. On 26 Dec 2026 a page went on calling a printer's paper feed "used", with a need still open, in a fan that had nothing of the printer in it."""
    lines = [q for q in bom or [] if isinstance(q, dict)]
    if not lines or not all(q.get("origin") for q in lines):
        return []
    named = {str(q[k]).removeprefix("donor:").strip().lower() for q in lines for k in ("owned", "source", "donor", "thing") if q.get(k)}
    held = {str(x) for j in record["joins"] for x in (j.get("need"),) if x}
    out = []
    for d in record["devices"]:
        if {str(d.get(k) or "").strip().lower() for k in ("id", "name", "map")} & named - {""} or d.get("row"):
            continue
        rows = [*(d.get("modules") or []), *({"module": t.get("module"), "state": "used", "name": t["name"]} for t in record["taken"] if t.get("device") in (d["name"], d.get("id") or d["name"]))]
        out += [{"device": d["name"], "module": str(x["module"]), "name": str(x.get("name") or "")} for x in rows
                if x.get("module") and x.get("state") == "used" and not x.get("line") and not any(h.startswith(f"{d['name']}/{x['module']}/") for h in held)]
    return list({(x["device"], x["module"]): x for x in out}.values())


def as_designed(record: dict[str, Any], bom: Any) -> dict[str, Any]:
    """The record without what the design leaves out: that asks for nothing any more."""
    gone = {(x["device"], x["module"]) for x in dropped(record, bom)}
    if not gone:
        return record
    names = {x for x, _ in gone}
    return {**record, "taken": [t for t in record["taken"] if not any((d["name"], t.get("module")) in gone and t.get("device") in (d["name"], d.get("id") or d["name"]) for d in record["devices"])],
            "devices": [{**d, "modules": rest, **({} if any(x.get("state") for x in rest) else {"aside": True})} if d["name"] in names else d
                        for d in record["devices"] for rest in [[x for x in d.get("modules") or [] if (d["name"], x.get("module")) not in gone]]]}


def shown(job: Path) -> dict[str, Any]:
    """The record with what the design itself says of its bodies, as the page reads it."""
    from . import design_papers

    record = load(job)
    return {**record, "drawn": drawn(job), "bodies": bodies(job), "dropped": dropped(record, design_papers.machine(job).get("bom"))}
