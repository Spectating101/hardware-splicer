"""An independent model reviews whether each declared salvage mate is physically real.

The deterministic checks prove a gauge fits a donor feature; they cannot tell whether the part the designer
named actually engages that feature (a linear rail does not go into an extrusion's end bore) or whether the
declared mate dimensions are that part's real ones. This judge answers only that, from the parts list and the
declarations, without the designer's reasoning.

It can only block: an objection, a missing verdict or an unreadable reply adds a failure; it never removes
one, and it is asked only after the acceptance suite has passed.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Callable

from . import salvage_fit

# ask(prompt) -> reply text, or {"text": ..., "usd": ...}
Ask = Callable[[str], "str | dict"]


def _feature_note(records: dict, donor: str, decl: dict) -> tuple[str, dict | None]:
    rec = (records.get(donor) or {}).get(decl.get("part_key")) or {}
    for variant in (rec.get("variants") or {"_": rec}).values():
        std = (variant.get("interfaces") or {}).get(decl.get("interface"))
        if std:
            return std.get("notes") or std.get("note") or decl["interface"], std.get("fastener")
    return decl.get("interface") or f"explicit {decl.get('kind')} at {decl.get('origin_mm')}", None


def judge_items(machine: dict, records: dict | None = None) -> list[dict]:
    """One item per declared salvage interface: the salvaged part, its feature, and what is said to mate with it."""
    if records is None:
        records = json.loads(salvage_fit.DATA.read_text())["donors"]
    bom = {str(b.get("part_number")): b for b in machine.get("bom", []) if isinstance(b, dict)}
    items: list[dict] = []
    for part, decls in (machine.get("salvage_interfaces") or {}).items():
        line = bom.get(str(part), {})
        for decl in decls if isinstance(decls, list) else []:
            if not isinstance(decl, dict):
                continue
            mate = bom.get(str(decl.get("mates_with")), {})
            note, fastener = _feature_note(records, line.get("donor") or "", decl)
            item = {"id": len(items) + 1, "salvaged_part": part, "salvaged_text": line.get("part") or line.get("item"),
                    "donor": line.get("donor"), "feature": decl.get("interface") or decl.get("kind"),
                    "feature_note": note, "mate_part": decl.get("mates_with"),
                    "mate_text": mate.get("part") or mate.get("item"),
                    "declared_mate_dims_mm": decl.get("mate") or {k: decl.get(k) for k in ("diameter_mm", "length_mm")}}
            if fastener:
                item["threaded_feature"] = fastener
                item["declared_fastener"] = decl.get("fastener")
            items.append(item)
    return items


def judge_prompt(title: str, items: list[dict]) -> str:
    return f"""You are an independent mechanical reviewer. A design for "{title}" declares that salvaged parts
mate with other parts at the features below. For EACH item decide, from physical reality:
(a) engages: does the named mate part actually engage that feature of the salvaged part in a plausible build
(a screw goes into a tapped hole; a motor plate is bolted to a motor face; a linear rail does NOT go into an
extrusion's end bore; a rod does not go into a frame)?
(b) dims_real: are the declared mate dimensions that mate part's real dimensions? Exception: where an item has
"threaded_feature", the declared dimensions are a placement pin by design; judge instead whether
"declared_fastener" is the real thread of that feature and whether the mate is fastened with it.
Answer ONLY a JSON list: [{{"id": n, "engages": true|false, "dims_real": true|false, "reason": "<one sentence>"}}].
Items:
{json.dumps(items, indent=1, ensure_ascii=False)}"""


def parse_verdicts(text: str, items: list[dict]) -> list[str]:
    """Objections from the reply; an item with no clear verdict is an objection too."""
    by_id = {i["id"]: i for i in items}
    try:
        verdicts = json.loads(text[text.index("["): text.rindex("]") + 1])
    except ValueError:
        return ["salvage judge HOLD: the reply had no readable verdict list"]
    seen, objections = set(), []
    for v in verdicts if isinstance(verdicts, list) else []:
        item = by_id.get(v.get("id")) if isinstance(v, dict) else None
        if item is None:
            continue
        seen.add(item["id"])
        if v.get("engages") is True and v.get("dims_real") is True:
            continue
        what = "does not engage" if v.get("engages") is not True else "mate dimensions not real"
        objections.append(f"{item['salvaged_part']} {item['feature']} <- {item['mate_part']}: {what}: "
                          f"{str(v.get('reason') or '').strip()}")
    for i in items:
        if i["id"] not in seen:
            objections.append(f"salvage judge HOLD: no verdict for {i['salvaged_part']} {i['feature']}")
    return objections


def judge_design(design_dir: Path | str, ask: Ask) -> dict:
    """{"items", "objections", "usd"}; any failure to judge is itself an objection (HOLD), never a pass."""
    try:
        machine = json.loads((Path(design_dir) / "machine.json").read_text())
        items = judge_items(machine)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"items": 0, "objections": [f"salvage judge HOLD: could not read the design ({exc})"], "usd": 0.0}
    if not items:
        return {"items": 0, "objections": [], "usd": 0.0}
    try:
        reply = ask(judge_prompt(str(machine.get("title") or machine.get("name") or "machine"), items))
    except Exception as exc:  # noqa: BLE001 - any judge failure must block, whatever raised it
        return {"items": len(items), "objections": [f"salvage judge HOLD: the judge did not answer ({exc})"], "usd": 0.0}
    text, usd = (reply.get("text", ""), float(reply.get("usd") or 0)) if isinstance(reply, dict) else (str(reply), 0.0)
    return {"items": len(items), "objections": parse_verdicts(text, items), "usd": usd}


def claude_ask(model: str = "claude-sonnet-5-5", budget_usd: float = 1.0, timeout_s: int = 600,
               env: dict | None = None) -> Ask:
    """Ask through ``claude -p`` with no tools. The caller supplies credentials in ``env`` (never read here)."""
    def ask(prompt: str) -> dict:
        proc = subprocess.run(["claude", "-p", "--bare", "--model", model, "--max-budget-usd", str(budget_usd),
                               "--output-format", "json", "--no-session-persistence", "--tools", ""],
                              input=prompt, capture_output=True, text=True, timeout=timeout_s,
                              env=env if env is not None else dict(os.environ))
        out = json.loads(proc.stdout or "{}")
        if out.get("is_error"):
            raise RuntimeError(str(out.get("result") or "judge error")[:300])
        return {"text": str(out.get("result") or ""), "usd": float(out.get("total_cost_usd") or 0)}
    return ask
