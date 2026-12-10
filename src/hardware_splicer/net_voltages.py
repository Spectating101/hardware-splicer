"""Infer DC voltages of nets a KiCad netlist does not name, from rails, batteries, fixed regulators, and resistor networks.

Hardware-Splicer's design checks start from net names (``+3V3``, ``5V``, ``GND``), which misses pins fed through
series resistors, voltage dividers, battery packs (``+BATT``), and fixed-voltage regulator outputs on generic net names
(``PD_OUT``). This module infers those DC voltages deterministically from the parsed netlist and optional distributor
(LCSC) records:

1. **Named rails** (``kind="rail"``): any net recognized by ``kicad_level_check._rail``.
2. **Batteries** (``kind="battery"``): fitted ``BT<n>`` parts (or ``BAT<n>`` / ``B<n>`` whose value matches a battery
   pattern) wired between a 0 V rail and one other net, giving nominal ``v`` and peak ``max`` (alkaline/NiMH ``NxAA``,
   ``NS`` lithium/LiPo/18650/21700, single-cell lithium, ``LTO``, ``CRxxxx``, ``9V``).
3. **Fixed regulators** (``kind="regulator"``): fitted ``U<n>`` / ``IC<n>`` parts with a power-output pin on an unnamed
   net whose fixed output voltage is read from its LCSC ``Output Voltage`` parameter (single value only, never a range)
   or an explicit suffix in its value (``-3.3``, ``-3V3``, ``-5V``), never guessed from bare digit codes.
4. **Resistor networks** (``kind="pull"`` / ``"divider"``): fitted 2-pin inductors, ferrite beads, net ties, closed
   jumpers, and ``0R`` resistors merge nets into nodes; solvable nodes (only resistors, capacitors, passive test points,
   and non-output IC pins) connected to fixed nodes without touching unknown drivers are solved by linear DC nodal
   analysis, propagating ``max`` when a battery feeds the group.

It ignores diodes, transistors, switching behaviour, IC input/quiescent currents, and adjustable regulators, and never
overwrites a net settled by an earlier step. Every inferred value carries a ``basis`` naming the parts it rests on.

    PYTHONPATH=src python -m hardware_splicer.net_voltages BOARD.net
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
import re
import sys
from typing import Any

from .kicad_design_review import KicadReviewError, parse_netlist
from .kicad_level_check import NAMED_DRIVES, NAMED_RECEIVES, REG_OUT, _rail
from .part_ratings_check import _SWITCH_PIN, _record_params, _res_ohms

MAX_GROUP_UNKNOWNS = 60

_BT_REF = re.compile(r"^BT\d+")
_BAT_REF = re.compile(r"^(?:BAT|B)\d+")
_IC_REF = re.compile(r"^(?:U|IC)\d+")
_SHORT_ALWAYS_REF = re.compile(r"^(?:L|FB|NT)\d+")
_JUMPER_REF = re.compile(r"^(?:JP|SJ)\d+")
_RES_REF = re.compile(r"^R\d+")
_CAP_REF = re.compile(r"^C\d+")
_TP_REF = re.compile(r"^TP\d+")
_NON_SOLVABLE_REF = re.compile(r"^(?:D|Q|LED|ZD|TVS|U?LED|J|P|CN|CON|USB|H)\d+")
_CONN_REF = re.compile(r"^(?:J|P|CN|CON|USB|H)\d+")

_ALKALINE_PAT = re.compile(r"(?<![A-Za-z0-9])(\d+)\s*[x×*]\s*(AAA?)(?![A-Za-z0-9])", re.I)
_LTO_PAT = re.compile(r"(?<![A-Za-z0-9])(?:(\d+)\s*[x×*]\s*)?LTO(?![A-Za-z0-9])", re.I)
_LI_CHEM_PAT = re.compile(r"(?<![A-Za-z0-9])(?:li-?po|li-?ion|lithium|18650|21700|li)(?![A-Za-z0-9])", re.I)
_LI_CELLS_PAT = re.compile(r"(?<![A-Za-z0-9])(\d)\s*S(?:\d+P)?(?![A-Za-z])", re.I)
_LI_ADJ_BEFORE = re.compile(r"(?<![A-Za-z0-9])(\d)\s*S[\s_-]*(li-?po|li-?ion|lithium|18650|21700|li)(?![A-Za-z0-9])", re.I)
_LI_ADJ_AFTER = re.compile(r"(?<![A-Za-z0-9])(li-?po|li-?ion|lithium|18650|21700|li)[\s_-]*(\d)\s*S(?:\d+P)?(?![A-Za-z])", re.I)
_LI_SINGLE_PAT = re.compile(r"(?<![A-Za-z0-9])(?:18650|21700|lipo|li-?ion|li-?po)(?![A-Za-z0-9])", re.I)
_CR_PAT = re.compile(r"(?<![A-Za-z])CR\d{4}(?![A-Za-z0-9])", re.I)
_9V_PAT = re.compile(r"(?<![A-Za-z0-9.])9\s*V(?![A-Za-z0-9])", re.I)

_REG_OUT_FN = re.compile(r"^(V?OUT\d*|VO|V_OUT|OUTPUT|VREG|VREGOUT)$", re.I)
_SINGLE_VOLT = re.compile(r"(\d+(?:\.\d+)?)\s*V?", re.I)
_REG_VAL_DEC = re.compile(r"[-_ ](\d{1,2})[.Vv](\d{1,2})(?![\d.])")
_REG_VAL_INT = re.compile(r"[-_ ](\d{1,2})\.?0?V(?![\d])")

_JUMPER_OPEN = re.compile(r"(?<![A-Za-z])(?:open|unbridged|nc)(?![A-Za-z])", re.I)
_JUMPER_CLOSED = re.compile(r"(?<![A-Za-z])(?:closed?|bridged?|short(?:ed)?|0r|0\s*ohm)(?![A-Za-z])", re.I)

# An open-drain or open-collector output only pulls low; released, its net sits at the pull-up, which is what a
# datasheet limit on the receiving pin is checked against.
_SOLVABLE_IC_TYPES = {"input", "power_in", "passive", "no_connect", "unspecified", "open_collector", "open_emitter"}
# A switching regulator's switch node is driven, whatever the inductor joins it to.
_SWITCH_FN = re.compile(r"^(SW(?:\d+|_[A-Za-z0-9_]+)?|LX\d*|PH\d*|VSW\d*|\w*_LX|BST|BOOT)$", re.I)
_IGNORE_BAT_FIELDS = {"reference", "sheetname", "sheetfile", "dnp", "exclude_from_board", "exclude_from_bom", "exclude_from_sim"}


def _round_v(v: float) -> float:
    return round(v, 3) + 0.0


def _fmt_v(v: float) -> str:
    return f"{_round_v(v):g}"


def _ref_key(ref: str) -> tuple[str, int, str]:
    m = re.match(r"^([A-Za-z]+)(\d+)(.*)$", ref)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (ref, 0, "")


def _is_unconnected(net: str) -> bool:
    return net.lower().startswith("unconnected-(")


def _node_fn(node: dict[str, str], comp: dict[str, Any] | None) -> str:
    fn = str(node.get("function") or "").strip()
    if fn or not comp:
        return fn
    pin = str(node.get("pin") or "")
    for p in comp.get("pins") or []:
        if str(p.get("num") or "") == pin:
            return str(p.get("name") or "").strip()
    return ""


def _node_type(node: dict[str, str], comp: dict[str, Any] | None) -> str:
    ptype = str(node.get("type") or "").strip()
    if ptype or not comp:
        return ptype
    pin = str(node.get("pin") or "")
    for p in comp.get("pins") or []:
        if str(p.get("num") or "") == pin:
            return str(p.get("type") or "").strip()
    return ""


def _wired_by_ref(nets: dict[str, list[dict[str, str]]]) -> dict[str, list[tuple[str, str, dict[str, str]]]]:
    """Map each component ref to its wired (pin, net, node) tuples, excluding unconnected pins."""
    by_ref: dict[str, list[tuple[str, str, dict[str, str]]]] = {}
    for net, nodes in nets.items():
        if _is_unconnected(net):
            continue
        for n in nodes:
            if str(n.get("type") or "").endswith("+no_connect"):
                continue
            by_ref.setdefault(n["ref"], []).append((str(n.get("pin") or ""), net, n))
    return by_ref


def _match_battery_text(text: str) -> tuple[float, float, str] | None:
    s = str(text or "").strip()
    if not s:
        return None
    if m := _ALKALINE_PAT.search(s):
        n = int(m.group(1))
        if n > 0:
            return _round_v(n * 1.5), _round_v(n * 1.65), m.group(0)
    if m := _LTO_PAT.search(s):
        n = int(m.group(1)) if m.group(1) else 1
        if n > 0:
            return _round_v(n * 2.4), _round_v(n * 2.8), m.group(0)
    if m := _LI_ADJ_BEFORE.search(s):
        n = int(m.group(1))
        if n > 0:
            return _round_v(n * 3.7), _round_v(n * 4.2), f"{n}S {m.group(2)}"
    if m := _LI_ADJ_AFTER.search(s):
        n = int(m.group(2))
        if n > 0:
            return _round_v(n * 3.7), _round_v(n * 4.2), f"{n}S {m.group(1)}"
    if (m_chem := _LI_CHEM_PAT.search(s)) and (m_s := _LI_CELLS_PAT.search(s)):
        n = int(m_s.group(1))
        if n > 0:
            return _round_v(n * 3.7), _round_v(n * 4.2), f"{m_s.group(0)} {m_chem.group(0)}"
    if m := _LI_SINGLE_PAT.search(s):
        return 3.7, 4.2, m.group(0)
    if m := _CR_PAT.search(s):
        return 3.0, 3.3, m.group(0)
    if m := _9V_PAT.search(s):
        return 9.0, 9.6, m.group(0)
    return None


def _battery_spec(ref: str, comp: dict[str, Any]) -> tuple[float, float, str] | None:
    if _BT_REF.match(ref):
        field_vals = [str(v or "") for k, v in (comp.get("fields") or {}).items() if str(k).lower() not in _IGNORE_BAT_FIELDS]
        texts = [str(comp.get("value") or ""), *field_vals]
    elif _BAT_REF.match(ref):
        texts = [str(comp.get("value") or "")]
    else:
        return None
    for text in texts:
        if matched := _match_battery_text(text):
            return matched
    return None


def _regulator_voltage(ref: str, comp: dict[str, Any], records: dict[str, dict[str, Any]] | None) -> float | None:
    params = _record_params(records.get(ref) if records else None)
    raw_v = params.get("Output Voltage")
    if raw_v is None:
        raw_v = next((v for k, v in params.items() if str(k).strip().lower() == "output voltage"), None)
    if raw_v is not None and str(raw_v).strip():
        m = _SINGLE_VOLT.fullmatch(str(raw_v).strip())
        if not m:
            return None
        v = float(m.group(1))
        return v if v > 0 else None
    value = str(comp.get("value") or "")
    if m := _REG_VAL_DEC.search(value):
        v = float(f"{m.group(1)}.{m.group(2)}")
        return v if v > 0 else None
    if m := _REG_VAL_INT.search(value):
        v = float(m.group(1))
        return v if v > 0 else None
    return None


def _jumper_state(comp: dict[str, Any]) -> str:
    val = str(comp.get("value") or "").strip()
    meta = f"{comp.get('part') or ''} {comp.get('footprint') or ''} {comp.get('description') or ''}".strip()
    if _JUMPER_OPEN.search(val):
        return "open"
    if _JUMPER_CLOSED.search(val):
        return "closed"
    if _JUMPER_OPEN.search(meta):
        return "open"
    if _JUMPER_CLOSED.search(meta):
        return "closed"
    return "unsure"


def _is_output_fn(fn: str) -> bool:
    if not fn:
        return False
    if _REG_OUT_FN.match(fn) or REG_OUT.search(fn) or _SWITCH_PIN.match(fn):
        return True
    return bool(NAMED_DRIVES.search(fn) and not NAMED_RECEIVES.search(fn))


def _format_links(links: list[tuple[str, str, str]]) -> str:
    """Format sorted (ref, value, far_net) entries, capping at 4 plus '+N more'."""
    ordered = sorted(links, key=lambda item: (_ref_key(item[0]), item[2]))
    parts = [
        f"{ref} {val} to {far}" if val and val != "~" else f"{ref} to {far}"
        for ref, val, far in ordered[:4]
    ]
    if len(ordered) > 4:
        parts.append(f"+{len(ordered) - 4} more")
    return ", ".join(parts)


def _solve_linear(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Solve Ax = b via Gaussian elimination with partial pivoting."""
    n = len(b)
    mat = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(mat[r][col]))
        if abs(mat[pivot][col]) < 1e-18:
            return None
        if pivot != col:
            mat[col], mat[pivot] = mat[pivot], mat[col]
        div = mat[col][col]
        for r in range(col + 1, n):
            factor = mat[r][col] / div
            if factor == 0.0:
                continue
            for c in range(col, n + 1):
                mat[r][c] -= factor * mat[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = mat[r][n] - sum(mat[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / mat[r][r]
    return x


def _add_rails(nets: dict[str, list[dict[str, str]]], out: dict[str, dict[str, Any]]) -> None:
    for net in nets:
        v = _rail(net)
        if v is not None:
            out[net] = {"v": float(v), "max": None, "kind": "rail", "basis": "net name"}


def _add_batteries(
    comps: dict[str, dict[str, Any]],
    by_ref: dict[str, list[tuple[str, str, dict[str, str]]]],
    out: dict[str, dict[str, Any]],
) -> None:
    for ref in sorted(comps, key=_ref_key):
        comp = comps[ref]
        if comp.get("not_fitted"):
            continue
        spec = _battery_spec(ref, comp)
        if spec is None:
            continue
        wired_nets = list(dict.fromkeys(net for _, net, _ in by_ref.get(ref, [])))
        if len(wired_nets) != 2:
            continue
        n0, n1 = wired_nets
        v0 = out[n0]["v"] if n0 in out and out[n0]["kind"] == "rail" else None
        v1 = out[n1]["v"] if n1 in out and out[n1]["kind"] == "rail" else None
        if v0 == 0.0 and n1 not in out:
            target = n1
        elif v1 == 0.0 and n0 not in out:
            target = n0
        else:
            continue
        nom, vmax, label = spec
        out[target] = {"v": nom, "max": vmax, "kind": "battery", "basis": f"{ref} {label}"}


def _add_regulators(
    comps: dict[str, dict[str, Any]],
    by_ref: dict[str, list[tuple[str, str, dict[str, str]]]],
    records: dict[str, dict[str, Any]] | None,
    out: dict[str, dict[str, Any]],
) -> None:
    for ref in sorted(comps, key=_ref_key):
        comp = comps[ref]
        if comp.get("not_fitted") or not _IC_REF.match(ref):
            continue
        reg_v = _regulator_voltage(ref, comp, records)
        if reg_v is None:
            continue
        val = str(comp.get("value") or "").strip()
        basis = f"{ref} {val} output" if val else f"{ref} output"
        for _, net, node in by_ref.get(ref, []):
            if net in out:
                continue
            fn = _node_fn(node, comp)
            base_t = _node_type(node, comp).split("+")[0]
            if (base_t == "power_out" and not _SWITCH_PIN.match(fn)) or _REG_OUT_FN.match(fn):
                out[net] = {"v": _round_v(reg_v), "max": None, "kind": "regulator", "basis": basis}


def _classify_passives(
    comps: dict[str, dict[str, Any]],
    by_ref: dict[str, list[tuple[str, str, dict[str, str]]]],
) -> tuple[list[tuple[str, str, str, str]], list[tuple[str, str, str, str, float]], set[str], set[str], set[str]]:
    shorts: list[tuple[str, str, str, str]] = []
    resistors: list[tuple[str, str, str, str, float]] = []
    short_refs: set[str] = set()
    resistor_refs: set[str] = set()
    open_jumper_refs: set[str] = set()

    for ref, comp in comps.items():
        if comp.get("not_fitted"):
            continue
        pins = comp.get("pins") or []
        wired = by_ref.get(ref, [])
        two_pin_shape = not pins or len(pins) == 2

        if _SHORT_ALWAYS_REF.match(ref):
            if two_pin_shape:
                short_refs.add(ref)
                if len(wired) == 2:
                    shorts.append((ref, str(comp.get("value") or "").strip(), wired[0][1], wired[1][1]))
        elif _JUMPER_REF.match(ref):
            state = _jumper_state(comp)
            if state == "closed" and two_pin_shape:
                short_refs.add(ref)
                if len(wired) == 2:
                    shorts.append((ref, str(comp.get("value") or "").strip(), wired[0][1], wired[1][1]))
            elif state == "open":
                open_jumper_refs.add(ref)
        elif _RES_REF.match(ref):
            ohms = _res_ohms(str(comp.get("value") or ""))
            if ohms is None or not two_pin_shape:
                continue
            if ohms == 0.0:
                short_refs.add(ref)
                if len(wired) == 2:
                    shorts.append((ref, str(comp.get("value") or "").strip(), wired[0][1], wired[1][1]))
            elif ohms > 0.0:
                resistor_refs.add(ref)
                if len(wired) == 2:
                    resistors.append((ref, str(comp.get("value") or "").strip(), wired[0][1], wired[1][1], ohms))

    return shorts, resistors, short_refs, resistor_refs, open_jumper_refs


def _is_node_solvable(
    nets_in_node: list[str],
    nets: dict[str, list[dict[str, str]]],
    comps: dict[str, dict[str, Any]],
    short_refs: set[str],
    resistor_refs: set[str],
    open_jumper_refs: set[str],
) -> bool:
    for net in nets_in_node:
        for n in nets.get(net, []):
            ref = n["ref"]
            comp = comps.get(ref)
            if comp is None or comp.get("not_fitted"):
                continue
            if ref in short_refs or ref in resistor_refs or ref in open_jumper_refs or _CAP_REF.match(ref):
                continue
            if _NON_SOLVABLE_REF.match(ref):
                return False
            base_t = _node_type(n, comp).split("+")[0]
            fn = _node_fn(n, comp)
            is_tp = bool(_TP_REF.match(ref)) or (
                bool(re.search(r"testpoint", f"{comp.get('part', '')} {comp.get('lib', '')}", re.I))
                and not _CONN_REF.match(ref)
            )
            if is_tp:
                if base_t == "passive":
                    continue
                return False
            if _IC_REF.match(ref):
                if base_t not in _SOLVABLE_IC_TYPES:
                    return False
                if base_t in ("passive", "unspecified") and _is_output_fn(fn):
                    return False
                if base_t == "input" and _REG_OUT_FN.match(fn):
                    return False
                continue
            return False
    return True


def _propagate_shorted_fixed(
    fixed_nodes: dict[str, tuple[float, float | None]],
    node_nets: dict[str, list[str]],
    short_adj: dict[str, list[tuple[str, str, str]]],
    out: dict[str, dict[str, Any]],
) -> None:
    for root, (v_fixed, max_fixed) in fixed_nodes.items():
        seeds = [net for net in node_nets[root] if net in out]
        dist: dict[str, int] = {net: 0 for net in seeds}
        preds: dict[str, list[tuple[str, str, str]]] = {}
        queue = deque(seeds)
        while queue:
            cur = queue.popleft()
            for ref, val, far in short_adj.get(cur, []):
                if far not in dist:
                    dist[far] = dist[cur] + 1
                    preds[far] = [(ref, val, cur)]
                    queue.append(far)
                elif dist[far] == dist[cur] + 1:
                    preds.setdefault(far, []).append((ref, val, cur))
        for net in node_nets[root]:
            if net in out or _is_unconnected(net):
                continue
            basis = _format_links(preds[net]) if net in preds else "shorted"
            out[net] = {
                "v": _round_v(v_fixed),
                "max": _round_v(max_fixed) if max_fixed is not None else None,
                "kind": "pull",
                "basis": basis,
            }


def _solve_resistor_network(
    model: dict[str, Any],
    by_ref: dict[str, list[tuple[str, str, dict[str, str]]]],
    out: dict[str, dict[str, Any]],
) -> None:
    comps, nets = model.get("components", {}), model.get("nets", {})
    shorts, resistors, short_refs, resistor_refs, open_jumper_refs = _classify_passives(comps, by_ref)

    parent: dict[str, str] = {net: net for net in nets if not _is_unconnected(net)}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    short_adj: dict[str, list[tuple[str, str, str]]] = {}
    for ref, val, n1, n2 in shorts:
        if n1 in parent and n2 in parent and n1 != n2:
            union(n1, n2)
            short_adj.setdefault(n1, []).append((ref, val, n2))
            short_adj.setdefault(n2, []).append((ref, val, n1))

    node_nets: dict[str, list[str]] = {}
    for net in parent:
        node_nets.setdefault(find(net), []).append(net)

    fixed_nodes: dict[str, tuple[float, float | None]] = {}
    conflicted_nodes: set[str] = set()
    for root, members in node_nets.items():
        fixed_entries = [out[net] for net in members if net in out]
        if not fixed_entries:
            continue
        vs = [e["v"] for e in fixed_entries]
        if max(vs) - min(vs) > 1e-6:
            conflicted_nodes.add(root)
            continue
        maxes = [e["max"] for e in fixed_entries if e["max"] is not None]
        fixed_nodes[root] = (vs[0], max(maxes) if maxes else None)

    _propagate_shorted_fixed(fixed_nodes, node_nets, short_adj, out)

    solvable_nodes: set[str] = {
        root
        for root, members in node_nets.items()
        if root not in fixed_nodes
        and root not in conflicted_nodes
        and _is_node_solvable(members, nets, comps, short_refs, resistor_refs, open_jumper_refs)
    }

    # Build resistor adjacency over solvable, fixed, and unsolvable boundary nodes.
    res_adj: dict[str, list[tuple[str, float, str, str, str]]] = {}
    for ref, val, n1, n2, ohms in resistors:
        if n1 not in parent or n2 not in parent:
            continue
        u, v = find(n1), find(n2)
        if u == v:
            continue
        g = 1.0 / ohms
        res_adj.setdefault(u, []).append((v, g, ref, val, n2))
        res_adj.setdefault(v, []).append((u, g, ref, val, n1))

    visited: set[str] = set()
    for start in sorted(solvable_nodes):
        if start in visited:
            continue
        group: list[str] = []
        queue = deque([start])
        visited.add(start)
        touched_fixed: set[str] = set()
        tainted = False
        while queue:
            u = queue.popleft()
            group.append(u)
            for nb, _, _, _, _ in res_adj.get(u, []):
                if nb in fixed_nodes:
                    touched_fixed.add(nb)
                elif nb in solvable_nodes:
                    if nb not in visited:
                        visited.add(nb)
                        queue.append(nb)
                else:
                    tainted = True

        if tainted or not touched_fixed or len(group) > MAX_GROUP_UNKNOWNS:
            continue

        idx = {u: i for i, u in enumerate(group)}
        n = len(group)
        a = [[0.0] * n for _ in range(n)]
        b_nom = [0.0] * n
        has_max = any(fixed_nodes[f][1] is not None for f in touched_fixed)
        b_max = [0.0] * n if has_max else None

        for i, u in enumerate(group):
            for nb, g, _, _, _ in res_adj.get(u, []):
                a[i][i] += g
                if nb in idx:
                    a[i][idx[nb]] -= g
                else:
                    v_nom, v_max = fixed_nodes[nb]
                    b_nom[i] += g * v_nom
                    if b_max is not None:
                        b_max[i] += g * (v_max if v_max is not None else v_nom)

        sol_nom = _solve_linear(a, b_nom)
        if sol_nom is None:
            continue
        sol_max = _solve_linear(a, b_max) if b_max is not None else None

        distinct_v = {round(fixed_nodes[f][0], 6) for f in touched_fixed}
        kind = "pull" if len(distinct_v) == 1 else "divider"

        for i, u in enumerate(group):
            links = [(ref, val, far) for _, _, ref, val, far in res_adj.get(u, [])]
            basis = _format_links(links)
            v_val = _round_v(sol_nom[i])
            max_val = _round_v(sol_max[i]) if sol_max is not None else None
            for net in node_nets[u]:
                if net not in out and not _is_unconnected(net):
                    out[net] = {"v": v_val, "max": max_val, "kind": kind, "basis": basis}


def infer(model: dict[str, Any], records: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Infer DC voltages for every known or solvable net in a parsed KiCad netlist model."""
    comps = model.get("components", {})
    nets = model.get("nets", {})
    out: dict[str, dict[str, Any]] = {}
    _add_rails(nets, out)
    by_ref = _wired_by_ref(nets)
    _add_batteries(comps, by_ref, out)
    _add_regulators(comps, by_ref, records, out)
    _solve_resistor_network(model, by_ref, out)
    return _drop_misleading(out, nets)


def _drop_misleading(out: dict[str, dict[str, Any]], nets: dict[str, list[dict[str, str]]]) -> dict[str, dict[str, Any]]:
    """Leave out values that would mislead: a switch node (driven, not at its inductor's far end) and a net only pulled to
    0 V (a bias pin such as ISET or PROG is driven by its own part, and a pull-down tells a reader nothing)."""
    kept: dict[str, dict[str, Any]] = {}
    for net, info in out.items():
        if info["kind"] != "rail" and any(_SWITCH_FN.match(str(n.get("function") or "")) for n in nets.get(net, [])):
            continue
        if info["kind"] == "pull" and info["v"] == 0 and not info.get("max"):
            continue
        kept[net] = info
    return kept


def describe(model: dict[str, Any], net: str, voltages: dict[str, dict[str, Any]]) -> str:
    """Format an inferred (non-rail) net voltage and its part basis, or '' for unknown/rail nets."""
    del model  # reserved for callers passing the model alongside voltages
    info = voltages.get(net)
    if not info or info.get("kind") == "rail":
        return ""
    kind = info["kind"]
    basis = info.get("basis", "")
    v_str = _fmt_v(info["v"])
    vmax = info.get("max")
    max_part = f", up to {_fmt_v(vmax)} V" if vmax is not None else ""
    if kind == "battery":
        label = basis.split(" ", 1)[1] if " " in basis else basis
        return f"{label}: {v_str} V{max_part}"
    if kind in ("divider", "pull"):
        return f"about {v_str} V{max_part} ({kind}: {basis})"
    return f"{v_str} V{max_part} ({kind}: {basis})"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m hardware_splicer.net_voltages BOARD.net", file=sys.stderr)
        return 2
    try:
        model = parse_netlist(Path(args[0]).read_text(encoding="utf-8", errors="replace"))
    except (KicadReviewError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    voltages = infer(model)
    for net in sorted(voltages):
        if voltages[net]["kind"] != "rail":
            print(f"{net}: {describe(model, net, voltages)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
