"""Is a board design what its brief asked for? A model reads both, and HS checks what it cites.

The schematic review asks whether a circuit would work. It cannot say whether it is the circuit that was asked for: on
the first design-loop pilot the designer quietly swapped spring terminals for screw terminals and chose half the listed
current, and the review, rightly, had nothing to say. So:

1. HS writes the design as a plain digest: each part with its value, symbol, footprint and part number, and each net.
2. The model lists every requirement the brief states, each with the brief's own words, and judges it ``met``,
   ``not_met`` or ``cannot_tell`` from the design, citing the parts it rests on.
3. HS drops any requirement whose quoted words are not in the brief, and any cited part that is not in the design. A
   ``met`` with no real part left behind it becomes ``cannot_tell``: nothing is met on the model's word alone.

The result is a list to read, not an approval. ``cannot_tell`` rows are where the design JSON does not carry the fact
(a rating, a mechanical dimension); they stay open.

    PYTHONPATH=src python -m hardware_splicer.brief_check brief.md design.json [--notes design_notes.md]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.brief_check.v1"
BOUNDARY = ("A language model's reading of a brief against a design. HS checked that each requirement's words are in the "
            "brief and each cited part is in the design; it did not check the judgement. Nothing is approved.")
STATUSES = ("met", "not_met", "cannot_tell")
SYSTEM = ("You are a senior electronics engineer checking a board design against the brief it was designed from. "
          "You answer only with the JSON asked for.")
PROMPT = """Below are a design brief and the design made from it.

List EVERY requirement the brief states (function, parts to use, voltages, currents, connectors and their type,
indicators, protection, user settings, board size, layers, deliverables about the circuit). One row per requirement;
split a sentence that asks for several things. For each row judge the design:

- "met": the design does it. Cite the parts that show it (cite "BOARD" for the outline or layer count).
- "not_met": the design does something else or leaves it out. Say what it does instead and cite the parts.
- "cannot_tell": the design as given does not carry the fact.

A different type of part than the brief names (screw terminal for spring terminal, another connector family, a lower
current than listed) is "not_met", even if it would work. Do not invent requirements the brief does not state.

Answer with JSON only:
{{"requirements": [{{"quote": "<the brief's own words for this requirement, copied exactly, one phrase or sentence>",
  "requirement": "<the requirement in a few plain words>", "status": "met|not_met|cannot_tell",
  "parts": ["<reference designators>"], "why": "<one or two sentences>"}}]}}

=== BRIEF ===
{brief}

=== DESIGN ===
{digest}
{notes}"""


def digest(spec: dict[str, Any]) -> str:
    lines = [f"name: {spec.get('name')}", "PARTS (ref | value | symbol | footprint | part number)"]
    for part in spec.get("parts", []):
        fields = part.get("fields") or {}
        lines.append(f"{part['ref']} | {part.get('value', '')} | {part.get('lib_id', '')} | {part.get('footprint', '')} | "
                     f"{fields.get('MPN', '')}")
    lines.append("NETS (name: ref.pin ...)")
    lines += [f"{net}: {' '.join(ends)}" for net, ends in (spec.get("nets") or {}).items()]
    board = spec.get("board") or {}
    if board.get("outline_mm"):
        x0, y0, x1, y1 = board["outline_mm"]
        layers = int(board.get("layers", 2))
        lines.append(f"BOARD: {x1 - x0:g} x {y1 - y0:g} mm outline, {layers} copper layers")
    if board.get("net_currents_a"):
        lines.append("DESIGN CURRENTS (A): " + ", ".join(f"{n} {a:g}" for n, a in board["net_currents_a"].items()))
    return "\n".join(lines)


def _flat(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


def _loads(content: str) -> dict[str, Any] | None:
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(content[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def verify(brief: str, spec: dict[str, Any], rows: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(kept, dropped): rows whose quote is in the brief, with only the cited parts the design has."""
    text, refs = _flat(brief), {p["ref"] for p in spec.get("parts", [])}
    if (spec.get("board") or {}).get("outline_mm"):
        refs.add("BOARD")  # the outline and layer count belong to no part
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("status") not in STATUSES:
            dropped.append({"row": row, "why": "not a requirement row with a known status"})
            continue
        quote = _flat(str(row.get("quote") or ""))
        if len(quote) < 8 or quote not in text:
            dropped.append({"row": row, "why": "the quoted words are not in the brief"})
            continue
        cited = [str(r) for r in row.get("parts") or []]
        real = [r for r in cited if r in refs]
        out = {"quote": str(row["quote"]).strip(), "requirement": str(row.get("requirement") or "").strip(),
               "status": row["status"], "parts": real, "why": str(row.get("why") or "").strip()}
        if len(real) < len(cited):
            out["parts_not_in_design"] = [r for r in cited if r not in refs]
        if row["status"] == "met" and not real:
            out.update(status="cannot_tell", downgraded="judged met with no part of the design cited")
        kept.append(out)
    return kept, dropped


def check(brief: str, spec: dict[str, Any], *, notes: str = "", ask: Callable[[str], dict[str, Any]] | None = None,
          model_name: str | None = None, timeout_s: int = 420) -> dict[str, Any]:
    """``ask`` takes the prompt and returns ``{ok, content}``; the default is HS's text model chain. ``notes`` is the
    designer's own account (chosen current, ratings), shown to the model as the designer's claims."""
    if ask is None:
        from .integrations.llm_text_client import call_llm_chat

        chosen = model_name or os.getenv("HARDWARE_SPLICER_REVIEW_MODEL") or "sonnet"

        def ask(prompt: str) -> dict[str, Any]:
            return call_llm_chat(prompt, model=chosen, stage="brief_check", json_mode=True, timeout_s=timeout_s, system=SYSTEM)
    base = {"schema_version": SCHEMA, "claim_boundary": BOUNDARY, "design": spec.get("name")}
    extra = f"\n=== DESIGNER'S NOTES (the designer's claims, not checked) ===\n{notes}" if notes.strip() else ""
    reply = ask(PROMPT.format(brief=brief, digest=digest(spec), notes=extra))
    if not reply.get("ok"):
        return {**base, "ran": False, "why": f"no model answered ({reply.get('error') or 'unknown'})", "requirements": []}
    data = _loads(str(reply.get("content") or ""))
    if data is None or not isinstance(data.get("requirements"), list):
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for", "requirements": []}
    kept, dropped = verify(brief, spec, data["requirements"])
    counts = {s: sum(1 for r in kept if r["status"] == s) for s in STATUSES}
    order = {"not_met": 0, "cannot_tell": 1, "met": 2}
    return {**base, "ran": True, "model": reply.get("model"), "requirements": sorted(kept, key=lambda r: order[r["status"]]),
            "dropped": dropped, "counts": {**counts, "dropped_unverified": len(dropped)},
            "ok": bool(kept) and counts["not_met"] == 0 and counts["cannot_tell"] == 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("brief")
    parser.add_argument("design")
    parser.add_argument("--notes")
    args = parser.parse_args(argv)
    result = check(Path(args.brief).read_text(), json.loads(Path(args.design).read_text()),
                   notes=Path(args.notes).read_text() if args.notes else "")
    print(json.dumps(result, indent=1))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
