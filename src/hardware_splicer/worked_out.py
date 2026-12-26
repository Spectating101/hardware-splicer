"""What can be wrong with a kind of device, kept from the one time it was worked out.

A strong agent works out for a printer that takes no paper what to look at first. HS forgot it again, and the next person with the same trouble stood before a list of places and a button for an
agent (27 Dec 2026). Now the answer is kept by the map of the device and the parts that do not work, in the same fields and under the same rules (``find_fault_ask``), and is used where nobody has been
asked. Nothing of the person's goes in: an answer that was made from photographs is not kept. For another model only the steps that open nothing are taken, and the page says for which it was made.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from . import find_fault as ff
from .project_store import _atomic_write_json
from .state_paths import state_dir

SCHEMA = "hs.worked_out.v1"
SHIPPED = Path(__file__).resolve().parent / "data" / "worked_out"
MOST = 40  # answers kept for one kind of device
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")


def _rows(at: Path) -> list[dict[str, Any]]:
    try:
        got = json.loads(at.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in got.get("answers") or [] if isinstance(r, dict) and r.get("dead") and r.get("steps") and r.get("faults")] if isinstance(got, dict) and got.get("schema") == SCHEMA else []


def _own() -> Path:
    return state_dir() / "worked_out"


def keep(map_id: str | None, model: str, dead: list[str], got: dict[str, Any], by: str) -> bool:
    """The answer of an agent, for the next one of its kind. The newest for the same model and the same parts stands."""
    if not map_id or not _ID.fullmatch(map_id) or not dead or not got.get("steps") or not got.get("faults"):
        return False
    row = {"id": f"{map_id}-{int(time.time())}", "model": model.strip()[:120], "dead": sorted(dead), "by": by, "on": time.strftime("%Y-%m-%d"), **{k: got.get(k) for k in ("faults", "steps", "whole")}}
    at = _own() / f"{map_id}.json"
    at.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(at, {"schema": SCHEMA, "answers": [row, *(r for r in _rows(at) if (r["model"].lower(), r["dead"]) != (row["model"].lower(), row["dead"]))][:MOST]})
    return True


def of(map_id: str | None, model: str, dead: list[str]) -> dict[str, Any] | None:
    """What is known of such a device with just these parts dead, for this very model first."""
    if not map_id or not _ID.fullmatch(map_id) or not dead:
        return None
    rows = [r for at in (_own(), SHIPPED) for r in _rows(at / f"{map_id}.json") if r["dead"] == sorted(dead)]
    if not rows:
        return None
    same = next((r for r in rows if ff.same_model(r["model"], model)), None)
    if same:
        return {**same, "same": True}
    row = rows[0]
    steps = [s for s in row["steps"] if not s.get("opens")]
    faults = [{**f, "mend": {**f["mend"], "buy": None}} if (f.get("mend") or {}).get("buy") else f for f in row["faults"]]  # the part it names is for the other model
    return {**row, "faults": faults, "whole": {}, "steps": steps, "same": False} if steps else None


def adopt(record: dict[str, Any], map_id: str | None, model: str, dead: list[str], lasting: Any) -> None:
    """Lay what is known into a repair nobody has been asked about; what an agent worked out for this very thing is never touched. ``lasting``: the answers that outlive a change of the steps."""
    now = record.get("causes")
    if now and not now.get("remembered"):
        return
    got = of(map_id, model, dead)
    if (now or {}).get("remembered", {}).get("id") == (got or {}).get("id") and bool(now) == bool(got):
        return
    record["causes"] = None if got is None else {"schema": "hs.fault_causes.v1", "faults": got["faults"], "steps": got["steps"], "known": [], "whole": got.get("whole") or {}, "left_out": [], "for": map_id,
                                                 "remembered": {k: got.get(k) for k in ("id", "model", "by", "on", "same")}}
    record["answers"] = lasting(record.get("answers") or [])
