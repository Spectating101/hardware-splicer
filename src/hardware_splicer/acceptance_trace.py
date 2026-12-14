"""Process traces from an acceptance suite's closed-loop runs, for people to look at.

A suite that simulates a program against a plant keeps a row per plant step. ``lanes`` turns those rows into a few
named lanes sampled once a second (analog values with the band the suite holds them to, and on/off signals), and
``write`` stores every scenario's lanes with its verdict and failures in one JSON file next to the job. The file is a
record of what the suite saw; nothing reads it to decide a verdict.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable, Sequence

FORMAT = "hs-acceptance-trace/1"


def suite_fingerprint(path: Path | str) -> str | None:
    """A short hash of an acceptance suite's file, so a verdict can say which version of the suite gave it.

    A suite that imports another names it on a line ``# suite builds on: <path relative to this file>``; that file's
    bytes are hashed in too, so a change to either marks earlier verdicts as older."""
    try:
        data = Path(path).read_bytes()
        h = hashlib.sha256(data)
        for rel in re.findall(rb"^# suite builds on: (\S+)", data, re.M):
            h.update((Path(path).parent / rel.decode()).read_bytes())
        return h.hexdigest()[:12]
    except OSError:
        return None


def sample(rows: Sequence[Sequence[Any]], dt_s: float, every_s: float = 1.0) -> list[Sequence[Any]]:
    """Every row about ``every_s`` apart (rows are ``dt_s`` apart), and always the last."""
    step = max(1, int(round(every_s / dt_s)))
    picked = list(rows[::step])
    if rows and picked[-1] is not rows[-1]:
        picked.append(rows[-1])
    return picked


def _num(v: Any) -> float | int:
    if isinstance(v, bool):
        return int(v)
    return round(float(v), 3)


def analog(key: str, label: str, unit: str, get: Callable[[Sequence[Any]], float], *,
           band: tuple[float, float] | None = None, band_of: Callable[[Sequence[Any]], tuple[float, float]] | None = None,
           limit: float | None = None) -> dict[str, Any]:
    """An analog lane: ``band`` (or ``band_of`` per row) is the range the suite holds it to; ``limit`` a hard ceiling."""
    return {"key": key, "label": label, "unit": unit, "kind": "analog", "get": get, "band": band, "band_of": band_of,
            "limit": limit}


def digital(key: str, label: str, get: Callable[[Sequence[Any]], bool]) -> dict[str, Any]:
    return {"key": key, "label": label, "unit": "", "kind": "digital", "get": get}


def lanes(rows: Sequence[Sequence[Any]], specs: list[dict[str, Any]]) -> dict[str, Any]:
    """The sampled time axis and one entry per lane spec."""
    out = []
    for s in specs:
        lane = {k: s[k] for k in ("key", "label", "unit", "kind")}
        lane["values"] = [_num(s["get"](r)) for r in rows]
        if s.get("band") is not None:
            lane["band"] = [_num(x) for x in s["band"]]
        if s.get("band_of") is not None:
            pairs = [s["band_of"](r) for r in rows]
            lane["band_lo"] = [_num(p[0]) for p in pairs]
            lane["band_hi"] = [_num(p[1]) for p in pairs]
        if s.get("limit") is not None:
            lane["limit"] = _num(s["limit"])
        out.append(lane)
    return {"t": [_num(r[0]) for r in rows], "lanes": out}


def scenario(name: str, failures: list[str], rows: Sequence[Sequence[Any]], specs: list[dict[str, Any]],
             events: list[tuple[float, str]] | None = None) -> dict[str, Any]:
    return {"name": name, "ok": not failures, "failures": failures,
            "events": [{"t": _num(t), "label": label} for t, label in (events or [])], **lanes(rows, specs)}


def write(path: Path | str, job: str, scenarios: list[dict[str, Any]], *, note: str = "",
          suite: Path | str | None = None) -> Path:
    path = Path(path)
    path.write_text(json.dumps({"format": FORMAT, "job": job, "note": note,
                                "suite": suite_fingerprint(suite) if suite else None, "scenarios": scenarios},
                               ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return path
