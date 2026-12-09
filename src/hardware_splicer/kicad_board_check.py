"""Check schematic findings against the KiCad PCB file beside the schematic.

A model read sees only the schematic netlist. On shipped boards the PCB sometimes corrects the schematic (a different
footprint, a rewired pad) or marks a part DNP / excluded from the board. This module reads the PCB's footprints, flags
and pad nets with the parser in ``kicad_diff`` and checks each finding's cited components and connections against them.

Authority is never implicitly upgraded: this check may only demote or annotate a finding, never promote one, and it
says when it cannot tell. It compares pads, nets and footprints in the PCB file only; it does not read the BOM, copper
routing or firmware.

    PYTHONPATH=src python -m hardware_splicer.kicad_board_check BOARD.kicad_pcb
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from .kicad_diff import KicadDiffError, _atom, _child, _pcb_footprint, _properties, parse_kicad_sexp

_UNCONNECTED = re.compile(r"^unconnected-\(", re.I)
_NO_VALUES = frozenset({"no", "false", "0"})


# A layout with fewer footprints than this share of the schematic's fitted parts is read as unfinished.
BOARD_COMPLETE = 0.8


def normalise_net(name: str | None) -> str:
    """Normalise a KiCad net name for comparison between schematic netlist and PCB.

    Strips surrounding whitespace and at most one leading ``/`` (which KiCad prefixes to root-sheet local labels).
    Sheet paths such as ``Power/`` in ``/Power/NMI`` are preserved, so ``/Power/NMI`` and ``NMI`` do not match.
    Case is preserved. Returns ``""`` for ``None`` or an empty string.
    """
    if not name:
        return ""
    cleaned = str(name).strip()
    if cleaned.startswith("/"):
        cleaned = cleaned[1:]
    return cleaned


def _attr_tokens(node: list[Any]) -> set[str]:
    tokens: set[str] = set()
    for item in node[1:]:
        if _atom(item) != "attr":
            continue
        for token in item[1:]:
            if not isinstance(token, list):
                tokens.add(str(token).lower())
    return tokens


def _fp_flag(node: list[Any], props: dict[str, str], attrs: set[str], name: str) -> bool:
    if name in attrs:
        return True
    for key, val in props.items():
        if key.lower() == name:
            return val.strip().lower() not in _NO_VALUES
    for item in node[1:]:
        if not isinstance(item, list) or not item:
            continue
        head = str(item[0]).lower()
        if head == "property" and len(item) == 2 and str(item[1]).lower() == name:
            return True
        if head == name:
            if len(item) < 2:
                return True
            if not isinstance(item[1], list):
                return str(item[1]).strip().lower() not in _NO_VALUES
    return False


def _pad_net(pad_node: list[Any], net_by_code: dict[str, str]) -> str | None:
    net_node = _child(pad_node, "net")
    if net_node is None or len(net_node) < 2:
        return None
    code = str(net_node[1])
    if code == "0":
        return None
    if len(net_node) >= 3 and not isinstance(net_node[2], list):
        name = str(net_node[2])
        return name if name else None
    name = net_by_code.get(code, "")
    return name if name else None


def _merge_pad_value(
    existing: str | None | list[str | None], new_nets: list[str | None]
) -> str | None | list[str | None]:
    combined = list(existing) if isinstance(existing, list) else [existing]
    for net in new_nets:
        if net not in combined:
            combined.append(net)
    return combined[0] if len(combined) == 1 else combined


def board_view(pcb: Path | str, *, source: str | None = None) -> dict[str, Any]:
    """Read footprints, DNP/exclusion flags and pad nets from a ``.kicad_pcb`` path or text."""
    if isinstance(pcb, Path):
        text = pcb.read_text(encoding="utf-8", errors="replace")
        file_name = source if source is not None else pcb.name
    elif isinstance(pcb, str) and (pcb.lstrip().startswith("(") or "\n" in pcb):
        text = pcb
        file_name = source
    else:
        path = Path(pcb)
        text = path.read_text(encoding="utf-8", errors="replace")
        file_name = source if source is not None else path.name

    tree = parse_kicad_sexp(text)
    if not tree or tree[0] != "kicad_pcb":
        raise KicadDiffError("not a KiCad pcb")

    net_by_code: dict[str, str] = {}
    for node in tree[1:]:
        if _atom(node) == "net" and len(node) >= 3 and not isinstance(node[1], list) and not isinstance(node[2], list):
            net_by_code[str(node[1])] = str(node[2])

    refs: dict[str, dict[str, Any]] = {}
    for node in tree[1:]:
        if _atom(node) not in {"footprint", "module"}:
            continue
        parsed = _pcb_footprint(node)
        ref = parsed.get("ref")
        if not ref:
            continue
        props = _properties(node)
        attrs = _attr_tokens(node)
        dnp = _fp_flag(node, props, attrs, "dnp")
        exclude_from_bom = _fp_flag(node, props, attrs, "exclude_from_bom")
        exclude_from_board = _fp_flag(node, props, attrs, "exclude_from_board")

        pad_buckets: dict[str, list[str | None]] = {}
        for item in node[1:]:
            if _atom(item) != "pad" or len(item) < 2 or isinstance(item[1], list):
                continue
            pad_num = str(item[1])
            if not pad_num:
                continue
            net_name = _pad_net(item, net_by_code)
            bucket = pad_buckets.setdefault(pad_num, [])
            if net_name not in bucket:
                bucket.append(net_name)

        pads: dict[str, str | None | list[str | None]] = {
            num: nets[0] if len(nets) == 1 else nets for num, nets in pad_buckets.items()
        }
        if ref in refs:
            entry = refs[ref]
            entry["dnp"] = entry["dnp"] or dnp
            entry["exclude_from_bom"] = entry["exclude_from_bom"] or exclude_from_bom
            entry["exclude_from_board"] = entry["exclude_from_board"] or exclude_from_board
            for num, nets in pad_buckets.items():
                if num in entry["pads"]:
                    entry["pads"][num] = _merge_pad_value(entry["pads"][num], nets)
                else:
                    entry["pads"][num] = nets[0] if len(nets) == 1 else nets
        else:
            refs[ref] = {
                "footprint": parsed["fields"].get("footprint") or "",
                "value": parsed["fields"].get("value") or "",
                "dnp": dnp,
                "exclude_from_bom": exclude_from_bom,
                "exclude_from_board": exclude_from_board,
                "pads": pads,
            }
    return {"refs": refs, "source": file_name}


def _net_pad_counts(board_refs: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for fp in board_refs.values():
        for pad_val in (fp.get("pads") or {}).values():
            nets = pad_val if isinstance(pad_val, list) else [pad_val]
            for norm in {normalise_net(n) for n in nets if n}:
                counts[norm] = counts.get(norm, 0) + 1
    return counts


def _is_unconnected_cited(net: str) -> bool:
    return net in ("", "(unconnected)") or bool(_UNCONNECTED.match(net))


def _is_unconnected_on_board(net: str | None, net_counts: dict[str, int]) -> bool:
    if not net:
        return True
    norm = normalise_net(net)
    return net_counts.get(norm, 0) <= 1


def _mismatch_note(cited: str, board_net: str | None) -> str:
    if not board_net or _is_unconnected_cited(cited):
        return ""
    norm_cited = normalise_net(cited)
    norm_board = normalise_net(board_net)
    if norm_cited.split("/")[-1] == norm_board.split("/")[-1]:
        return " (sheet paths differ; treated as different nets)"
    if norm_cited.lower() == norm_board.lower():
        return " (case differs; treated as different nets)"
    if cited.startswith("Net-(") and board_net.startswith("Net-("):
        return " (generated net names differ; treated as different nets)"
    return ""


def _format_board_nets(pad_nets: list[str | None]) -> str:
    return ", ".join(n if n else "(no net)" for n in pad_nets)


def check_finding(
    finding: dict[str, Any],
    schematic_components: dict[str, dict[str, Any]] | None,
    board: dict[str, Any],
    schematic_nets: dict[str, list[dict[str, str]]] | None = None,
) -> dict[str, Any]:
    """Check one finding against ``board`` (from ``board_view``).

    Returns ``{"status": ..., "details": [...]}`` where ``status`` is one of ``"board agrees"``, ``"board differs"``,
    ``"not on the board"``, or ``"cannot tell"``.
    """
    board_refs: dict[str, dict[str, Any]] = board.get("refs") or {}
    conns = [c for c in (finding.get("connections") or []) if isinstance(c, dict)]
    refs = sorted(
        {str(r) for r in (finding.get("components") or []) if r}
        | {str(c.get("ref")) for c in conns if c.get("ref")}
    )

    if not refs and not conns:
        return {
            "status": "cannot tell",
            "details": ["Finding cites no connections or components to compare against the board."],
        }

    sch = schematic_components or {}
    # An absence is evidence only on a board that is drawn. A PCB file with no footprints (a stub, an unstarted layout)
    # or far fewer than the schematic's fitted parts (an unfinished or older layout) cannot show that a part is left
    # off: read as "not on the board", it would retire every finding on the board unchecked.
    fitted = [r for r, c in sch.items() if not (c or {}).get("not_fitted")]
    if not board_refs or (fitted and len(board_refs) < BOARD_COMPLETE * len(fitted)):
        absent = [r for r in refs if r not in board_refs]
        if absent:
            return {"status": "cannot tell",
                    "details": [f"the PCB file holds {len(board_refs)} footprints against {len(fitted)} fitted parts in "
                                f"the schematic, so it cannot show that {', '.join(absent)} is left off the board"]}

    missing: list[str] = []
    known: list[str] = []
    for ref in refs:
        fp = board_refs.get(ref)
        if fp is None:
            reason = f"{ref} is not on the board"
        elif fp.get("dnp") and fp.get("exclude_from_board"):
            reason = f"{ref} is marked DNP and excluded from the board"
        elif fp.get("dnp"):
            reason = f"{ref} is marked DNP on the board"
        elif fp.get("exclude_from_board"):
            reason = f"{ref} is excluded from the board"
        else:
            continue
        # The model read is shown which parts are not fitted. A finding that names a part the schematic already marks
        # not fitted is built on that absence ("C9 is DNP, so V3 is open"): the board agreeing it is absent supports
        # the finding rather than retiring it. Only an absence the schematic does not show retires a finding, or one
        # whose every named part is absent.
        if (sch.get(ref) or {}).get("not_fitted"):
            known.append(f"{ref} is not fitted in the schematic or on the board, as the finding says")
        else:
            missing.append(reason)
    if missing or (known and len(known) == len(refs)):
        return {"status": "not on the board", "details": missing + known}

    net_counts = _net_pad_counts(board_refs)
    # A demoting check must not demote on doubt: a difference counts only when the board really wires the pin to
    # something else. Names that differ while the pads on the net are the same (a renamed sheet, a net KiCad named
    # from another pin) are the same net; pins the board numbers differently, or nets that cannot be compared, leave
    # the finding as it was ("cannot tell").
    diffs: list[str] = []
    unclear: list[str] = []
    checked_conns = 0
    for c in conns:
        ref = str(c.get("ref") or "")
        pin = str(c.get("pin") or "")
        cited = str(c.get("net") or "")
        if not ref or not pin:
            continue
        checked_conns += 1
        pads = board_refs[ref].get("pads") or {}
        if pin not in pads:
            unclear.append(f"{ref} pin {pin} has no pad of that name on the board (the footprint numbers its pads "
                           f"{', '.join(sorted(pads)[:6]) or 'differently'}), so the connection cannot be compared")
            continue
        pad_val = pads[pin]
        pad_nets: list[str | None] = pad_val if isinstance(pad_val, list) else [pad_val]
        if _is_unconnected_cited(cited):
            if not all(_is_unconnected_on_board(n, net_counts) for n in pad_nets):
                board_desc = _format_board_nets(pad_nets)
                diffs.append(f"schematic: {ref} pin {pin} on (unconnected); board: {ref} pad {pin} on {board_desc}")
            continue
        if all(n is not None and normalise_net(n) == normalise_net(cited) for n in pad_nets):
            continue
        if len(pad_nets) != 1 or pad_nets[0] is None:
            diffs.append(f"schematic: {ref} pin {pin} on {cited}; board: {ref} pad {pin} on {_format_board_nets(pad_nets)}")
            continue
        same = _compare_members(cited, pad_nets[0], schematic_nets, board_refs)
        if same is True:
            continue  # one net under two names
        if same is None:
            unclear.append(f"schematic: {ref} pin {pin} on {cited}; board: {ref} pad {pin} on {pad_nets[0]}; the names "
                           "differ and the pads on the two nets cannot be compared")
        else:
            diffs.append(f"schematic: {ref} pin {pin} on {cited}; board: {ref} pad {pin} on {pad_nets[0]}, and the "
                         f"pads on that net differ ({same})")

    sch_comps = schematic_components or {}
    about_footprint = bool(re.search(r"footprint|package|land pattern|pad|symbol|pinout|pin-?out",
                                     " ".join(str(finding.get(k) or "") for k in ("title", "message", "why")), re.I))
    checked_fps = 0
    notes: list[str] = list(known)
    for ref in refs:
        sch_fp = str((sch_comps.get(ref) or {}).get("footprint") or "").strip()
        pcb_fp = str(board_refs[ref].get("footprint") or "").strip()
        if sch_fp:
            checked_fps += 1
            # The library nickname before ":" is the designer's local library table, and a board often stores the
            # footprint under another nickname or none; the footprint itself is the name after it.
            if _footprint_name(sch_fp) != _footprint_name(pcb_fp):
                line = f"{ref} footprint differs: schematic has {sch_fp}; board has {pcb_fp or '(none)'}"
                # A renamed footprint is a correction only when the finding is about the footprint or pinout.
                (diffs if about_footprint else notes).append(line)

    if diffs:
        return {"status": "board differs", "details": diffs + unclear + notes}
    if unclear:
        return {"status": "cannot tell", "details": unclear + notes}
    if checked_conns == 0 and checked_fps == 0:
        return {
            "status": "cannot tell",
            "details": ["Finding cites no connections and no schematic footprints to compare against the board."],
        }
    parts: list[str] = []
    if checked_conns:
        word = "connection matches" if checked_conns == 1 else "connections match"
        parts.append(f"{checked_conns} cited {word}")
    if checked_fps:
        word = "footprint matches" if checked_fps == 1 else "footprints match"
        parts.append(f"{checked_fps} {word}")
    return {"status": "board agrees", "details": [f"{' and '.join(parts)} on the board."] + notes}


def _compare_members(cited: str, board_net: str, schematic_nets: dict[str, list[dict[str, str]]] | None,
                     board_refs: dict[str, Any]) -> bool | str | None:
    """True when the board net carries exactly the schematic net's pins; a short description of the difference when it
    does not; None when the two cannot be compared (no schematic nets, or a member pin the board numbers otherwise)."""
    if schematic_nets is None or cited not in schematic_nets:
        return None
    sch = {(n["ref"], n["pin"]) for n in schematic_nets.get(cited) or []}
    for ref, pin in sch:
        if ref in board_refs and pin not in (board_refs[ref].get("pads") or {}):
            return None
    board = set()
    for ref, fp in board_refs.items():
        for pad, net in (fp.get("pads") or {}).items():
            nets = net if isinstance(net, list) else [net]
            if board_net in nets:
                board.add((ref, pad))
    sch_on_board = {(r, p) for r, p in sch if r in board_refs}
    if sch_on_board == board:
        return True
    only_sch = sorted(f"{r}.{p}" for r, p in sch_on_board - board)[:4]
    only_board = sorted(f"{r}.{p}" for r, p in board - sch_on_board)[:4]
    return f"only in the schematic: {', '.join(only_sch) or 'none'}; only on the board: {', '.join(only_board) or 'none'}"


# Parts whose absence changes the circuit: resistors, capacitors, inductors, ferrites, diodes, transistors, ICs, fuses,
# crystals. Test points, jumpers, net ties, connectors, switches and plug-in modules are often left off a layout on purpose.
RENUMBERED = 0.15
ELECTRICAL_REF = re.compile(r"^(R|C|L|FB|D|Q|U|IC|F|Y|X)\d+$", re.I)
OPTIONAL_VALUE = re.compile(r"\bDNP\b|\bDNF\b|\bNC\b|\bN/?F\b|do not (fit|place|populate)|net.?tie|\btest.?point\b", re.I)


def missing_parts(schematic_components: dict[str, dict[str, Any]], schematic_nets: dict[str, list[dict[str, str]]],
                  board: dict[str, Any]) -> list[str]:
    """Fitted, wired electrical parts of the schematic that have no footprint on a drawn board. A board made from the
    PCB file is built without them. Empty when the PCB file is a stub or far from complete (it shows nothing then)."""
    on = board.get("refs") or {}
    fitted = [r for r, c in schematic_components.items() if not (c or {}).get("not_fitted")]
    if not on or len(on) < BOARD_COMPLETE * len(fitted):
        return []
    wired = {n["ref"] for nodes in schematic_nets.values() if len(nodes) > 1 for n in nodes}
    missing = sorted(r for r in fitted if r in wired and r not in on and ELECTRICAL_REF.match(r)
                     and not OPTIONAL_VALUE.search(str((schematic_components[r] or {}).get("value", ""))))
    # Many parts missing at once is a layout annotated differently from the schematic (OpenFC's PCB numbers its parts
    # its own way), not parts left off: a designator comparison shows nothing then.
    return [] if len(missing) >= 5 and len(missing) > RENUMBERED * len(fitted) else missing


def _footprint_name(lib_id: str) -> str:
    return lib_id.rpartition(":")[2].strip()


def board_summary(board: dict[str, Any]) -> dict[str, Any]:
    """Counts of footprints, DNP parts, exclusions and pads with no net in a board view."""
    refs = board.get("refs") or {}
    pads = 0
    pads_with_no_net = 0
    for fp in refs.values():
        for val in (fp.get("pads") or {}).values():
            pads += 1
            if val is None or (isinstance(val, list) and None in val):
                pads_with_no_net += 1
    return {
        "source": board.get("source"),
        "footprints": len(refs),
        "dnp": sum(1 for fp in refs.values() if fp.get("dnp")),
        "exclude_from_bom": sum(1 for fp in refs.values() if fp.get("exclude_from_bom")),
        "exclude_from_board": sum(1 for fp in refs.values() if fp.get("exclude_from_board")),
        "pads": pads,
        "pads_with_no_net": pads_with_no_net,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        view = board_view(Path(args[0]))
        print(json.dumps(board_summary(view), indent=2))
    except (KicadDiffError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
