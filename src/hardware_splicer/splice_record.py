"""What a project says about its own splice, beside the design and never in it: which old devices it starts from, which bodies of the 3D
model come out of which, what was taken from a device's map, and how two parts are joined.

``splice.json`` in the job folder. It is a person's or an agent's word about what belongs together. It promotes nothing: a link does not
say that a part fits, and a join carries the verdict of the map or none. Without the file the page matches by name and says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any

FILE = "splice.json"
OURS = ".splice_hs.json"  # marks of the rows HS wrote itself, so that a person's own can be told from them
SCHEMA = "hs.splice_record.v1"
LISTS = ("devices", "made", "taken", "joins", "about", "steps")
MAX_BYTES = 512 * 1024
_LOCK = threading.Lock()


class BadRecord(ValueError):
    pass


def checked(data: Any) -> dict[str, Any]:
    """The record with only what HS knows in it; anything of another form is refused with the reason."""
    if not isinstance(data, dict):
        raise BadRecord("The splice record must be an object.")
    out: dict[str, Any] = {"schema": SCHEMA}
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
        return checked(json.loads(at.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return checked({})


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


def drawn(job: Path) -> dict[str, str]:
    """{body in the 3D model: part number in the list}, where the model was made by HS from the list: that is written down, not matched."""
    out: dict[str, str] = {}
    for at in sorted((job / "design").rglob("*.parts.json"))[:4]:
        try:
            rows = json.loads(at.read_text(encoding="utf-8")).get("parts") or []
            out.update({str(r["label"]): str(r["bom"]) for r in rows if isinstance(r, dict) and r.get("label") and r.get("bom")})
        except (OSError, ValueError, AttributeError):
            continue
    return out
