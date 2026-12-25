"""Check a circuit: one short list of what looks wrong, and who found it.

Four open checkers and HS each read the same KiCad schematic. Alone, each buries its good remarks: KiCad's ERC shows
a few hundred lines a board, kicad-happy 60 to 80. Here every remark about a connection is looked up in HS's own reading of
the netlist (``circuit_facts``): one that is confirmed there becomes a line, with the names of all the tools that saw it;
one that is not is counted, never silently dropped. With ``ask`` a language model reads the whole netlist by itself, every
connection it cites is looked up as well, and both lists become one (``circuit_read``).

* KiCad ERC (kicad-cli, GPL, run as a separate program)
* kicad-happy (MIT, github.com/aklofas/kicad-happy)
* akcli (MIT, github.com/tipoLi5890/akcli)
* pcbkit of pcb-agent-kit (MIT, github.com/aaonhub/pcb-agent-kit)

Measured once on 21 fresh boards with 33 known faults (examples/schematic_bug_benchmark/circuit_check_benchmark_20261224.json):
11 faults named in the first ten lines, against 8 for the best outside checker (hwtool) and 4 for KiCad's ERC, with 1.3 grave
lines on a corrected board against 6 to 10. 19 of the 33 were found by no checker at all: wrong pinouts, swapped signals and
reversed parts need somebody who knows the part. With the reading in the same list 26 of the 33 were named, on that half's second use.

A tool that is not installed or fails is named in ``not_run`` with the reason. A finding is a reason to look; an empty
list does not say the circuit is right, and nothing here approves a design.

    PYTHONPATH=src python -m hardware_splicer.circuit_check board.kicad_sch [--read] [--json]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from .circuit_facts import TIERS, facts
from .circuit_read import READER, add_reading, fresh_claude
from .kicad_design_review import KicadReviewError, parse_netlist
from .part_limits import in_words, review as limits_of

SCHEMA = "hardware_splicer.circuit_check.v1"
BOUNDARY = ("Read from the schematic's netlist by HS and by open checkers. A finding is a reason to look, never a verdict; an empty list "
            "does not say the circuit is right. Nothing was built or measured, and nothing is approved.")
OWN = "HS netlist reader"
TITLES = {"kicad_erc": "KiCad ERC", "kicad_happy": "kicad-happy", "akcli": "akcli", "pcbkit": "pcbkit"}
# Rules of the outside checkers that are about a connection, so HS can look them up in the netlist.
CONNECTION = re.compile(
    r"^(pin_not_connected|pin_not_driven|power_pin_not_driven|label_dangling|global_label_dangling|isolated_pin_label|wire_dangling|"
    r"NT-001|RS-001|PC-\w+|ERC_DANGLING_NET|NET_SINGLE_PIN|ERC_FLOATING_INPUT|ERC_NO_POWER|ERC_NO_GROUND|ERC_POWER_IN_UNDRIVEN|POWER_RAIL_NO_SOURCE|"
    r"NL001|NL003|NL010|NL014|NL015|REVIEW_\w*(POLAR|DIODE)\w*)$")
_PIN = re.compile(r"\b([A-Za-z_]+\d+[A-Z]?)(?: [Pp]in |\.)([A-Z]{0,2}\d+)\b")


def _sandboxed(cmd: list[str], work: Path) -> list[str]:
    """An outside program reading a person's design gets no network."""
    if not shutil.which("bwrap"):
        return cmd
    return ["bwrap", "--unshare-net", "--ro-bind", "/", "/", "--bind", str(work), str(work), "--dev", "/dev", "--proc", "/proc", *cmd]


def _row(rule: Any, severity: Any, text: Any, refs: Any = (), nets: Any = ()) -> dict[str, Any]:
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:400]
    pins = sorted(set(_PIN.findall(text)))
    return {"rule": str(rule or ""), "severity": str(severity or "").lower(), "says": text, "pins": [list(p) for p in pins],
            "refs": sorted({str(r) for r in refs or []} | {r for r, _ in pins}), "nets": [str(n) for n in nets or []]}


def _json_of(run: subprocess.CompletedProcess) -> Any:
    start = min((i for i in (run.stdout.find("{"), run.stdout.find("[")) if i >= 0), default=-1)
    if start < 0:
        raise RuntimeError((run.stderr or run.stdout or "it wrote nothing").strip().splitlines()[-1][:200])
    return json.JSONDecoder().raw_decode(run.stdout[start:])[0]


def _kicad(sheet: Path, work: Path) -> str | None:
    """The kicad-cli that can read this file. A file saved by KiCad 10 needs KiCad 10: where the installed one is older and
    the pinned KiCad 10 container image is here, a wrapper runs that, without network."""
    from .model3d import resolve_kicad_cli

    cli = resolve_kicad_cli()
    made = re.search(r"\(version (\d{8})\)", sheet.read_text(encoding="utf-8", errors="replace")[:400])
    if os.environ.get("HARDWARE_SPLICER_KICAD_CLI") or not made or made.group(1) < "20260101" or not shutil.which("docker"):
        return cli
    if cli:
        version = subprocess.run([cli, "version"], capture_output=True, text=True, timeout=60, check=False).stdout.strip()
        if version.split(".")[0].isdigit() and int(version.split(".")[0]) >= 10:
            return cli
    image = os.environ.get("HARDWARE_SPLICER_KICAD10_IMAGE", "kicad/kicad:10.0.8")
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=60, check=False).returncode:
        return cli
    wrapper = work / "kicad-cli-10"
    folder = sheet.resolve().parent
    wrapper.write_text(f'#!/bin/sh\nexec docker run --rm --pull never --network none -u {os.getuid()}:{os.getgid()} -e HOME=/tmp '
                       f'-v "{folder}:{folder}:ro" -v "{work}:{work}" --entrypoint kicad-cli {image} "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    return str(wrapper)


def _kicad_erc(sheet: Path, netlist: Path, work: Path) -> dict[str, Any]:
    from .kicad_design_review import _kicad_erc as erc

    cli = _kicad(sheet, work)
    if cli is None:
        return {"ran": False, "why": "kicad-cli not found: install KiCad"}
    return _erc_rows(erc(sheet, cli, work))


def _erc_rows(got: dict[str, Any]) -> dict[str, Any]:
    """``kicad_design_review``'s ERC result as rows."""
    if not got.get("ran"):
        return got
    return {"ran": True, "version": got.get("kicad_version"), "findings": [
        _row(f["type"], f["severity"], f"{f['message']}: {'; '.join(w or '' for w in f['where'])}") for f in got["findings"]]}


def _kicad_happy(sheet: Path, netlist: Path, work: Path) -> dict[str, Any]:
    from .kicad_design_review import _kicad_happy as happy

    return _happy_rows(happy(sheet, work))


def _happy_rows(got: dict[str, Any]) -> dict[str, Any]:
    if not got.get("ran"):
        return got
    return {"ran": True, "findings": [_row(f["rule"], f["severity"], f["message"], f["components"]) for f in got["findings"]]}


def _checkout(variable: str, name: str, probe: str) -> Path | dict[str, Any]:
    root = os.environ.get(variable)
    if root and (Path(root) / probe).exists():
        return Path(root)
    return {"ran": False, "why": f"{name} is not set up: run hs-tools install {name}, or set {variable} to a checkout"}


def _akcli(sheet: Path, netlist: Path, work: Path) -> dict[str, Any]:
    root = _checkout("HARDWARE_SPLICER_AKCLI_ROOT", "akcli", "src/akcli")
    if isinstance(root, dict):
        return root
    cmd = [sys.executable, "-m", "akcli", "check", str(sheet), "--erc", "--power", "--nets", "--json", "--exit-zero"]
    data = _json_of(subprocess.run(_sandboxed(cmd, work), capture_output=True, text=True, timeout=300, check=False,
                                   env={**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}, cwd=str(work)))
    rows = data.get("findings") or (data.get("data") or {}).get("findings") or []
    return {"ran": True, "findings": [_row(f.get("code") or f.get("rule"), f.get("severity"), f.get("message") or f.get("summary"), f.get("refs"), f.get("nets")) for f in rows]}


def _pcbkit(sheet: Path, netlist: Path, work: Path) -> dict[str, Any]:
    root = _checkout("HARDWARE_SPLICER_PCBKIT_ROOT", "pcbkit", "pcbkit/__main__.py")
    if isinstance(root, dict):
        return root
    cmd = [sys.executable, "-m", "pcbkit", "netlint", str(netlist), "--json"]
    data = _json_of(subprocess.run(_sandboxed(cmd, work), capture_output=True, text=True, timeout=300, check=False,
                                   env={**os.environ, "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"}, cwd=str(work)))
    rows = data.get("findings") if isinstance(data, dict) else data
    return {"ran": True, "findings": [_row(f.get("code") or f.get("rule"), f.get("severity"), f.get("message"), f.get("refs"), f.get("nets")) for f in rows or []]}


OUTSIDE: dict[str, Callable[[Path, Path, Path], dict[str, Any]]] = {
    "kicad_erc": _kicad_erc, "kicad_happy": _kicad_happy, "akcli": _akcli, "pcbkit": _pcbkit}


def _supports(row: dict[str, Any], fact: dict[str, Any]) -> bool:
    """Whether an outside remark is about the same connection as a fact: the same pin, or the same net by name."""
    if not CONNECTION.match(row["rule"]):
        return False
    if {tuple(p) for p in row["pins"]} & {tuple(p) for p in fact["pins"]}:
        return True
    names = {n.split("/")[-1] for n in fact["nets"][:1] if not re.match(r"(unconnected-|Net-\()", n)}
    said = {n.split("/")[-1] for n in row["nets"]} | set(re.findall(r"[\"'/]([^\"'/\s]{3,})[\"']", row["says"]))
    return bool(names & said or any(len(n) > 3 and re.search(rf"(?<![\w.]){re.escape(n)}(?![\w.])", row["says"]) for n in names))


def _joined_names(model: dict[str, Any], outside: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Two net names on one net, a supply and a signal or two different supplies. The netlist keeps only one of the names, so
    only a checker that reads the drawing can see it: KiCad's ERC or akcli."""
    from .kicad_design_review import GROUND, SUPPLY, rail_voltage

    found: dict[tuple[str, ...], dict[str, Any]] = {}
    for tool, got in outside.items():
        for row in got.get("findings") or []:
            m = (re.match(r".*?Both (\S+) and (\S+) are attached", row["says"]) if row["rule"] == "multiple_net_names" else
                 re.search(r"explicit names \(([^)]*)\)", row["says"]) if row["rule"] == "ERC_NET_ALIAS" else None)
            if not m:
                continue
            names = [n.strip().split("/")[-1] for n in (m.groups() if len(m.groups()) > 1 else m.group(1).split(","))]
            rails = [n for n in names if (SUPPLY.search(n) or GROUND.search(n)) and '.' not in n or re.search(r"VDD_?RF", n, re.I) or re.fullmatch(r"V\dV\d", n)]
            volts = {v for n in rails if (v := rail_voltage(n)) is not None}
            # Tying an enable or a mode pin's net to a rail is ordinary; a data, clock or select line on one is a short.
            others = [n for n in names if n not in rails and re.search(r"(^|[^A-Z])(MOSI|MISO|SCK|SCLK|SCL|SDA|TXD?|RXD?|CS|D[+-]|DP|DM|RESET|RST)\d*(_?N)?($|[^A-Z])", n, re.I)]
            there = [n for n in model["nets"] if n.split("/")[-1] in names]
            net = there[0] if there else None
            # KiCad keeps one name for a joined net, so two of the names still being nets of their own means they are not joined.
            if net is None or len({n.split("/")[-1] for n in there}) > 1 or not rails or not (others or len(volts) > 1):
                continue
            pair = tuple(sorted(rails[:2] if not others else [rails[0], others[0]]))
            row_ = found.setdefault((net,), {"tier": "stop", "rule": "nets_joined", "says": f"{' and '.join(pair)} are drawn as two nets but joined into one: "
                                             + ("a supply is shorted to a signal" if others else "two supplies are shorted together"),
                                             "pins": [], "nets": [net, *names], "found_by": []})
            if TITLES[tool] not in row_["found_by"]:
                row_["found_by"].append(TITLES[tool])
    return list(found.values())


def merge(model: dict[str, Any], outside: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """HS's facts with the names of the tools that saw each, and a count of what else each tool said."""
    lines = [{**f, "found_by": [OWN]} for f in facts(model)]
    lines += _own_rules(model, lines)
    lines += _joined_names(model, outside)
    also: dict[str, dict[str, int]] = {}
    for name, got in outside.items():
        if not got.get("ran"):
            continue
        used = 0
        for row in got["findings"]:
            hit = [f for f in lines if _supports(row, f)]
            for f in hit:
                if TITLES[name] not in f["found_by"]:
                    f["found_by"].append(TITLES[name])
            used += bool(hit)
        connection = sum(bool(CONNECTION.match(r["rule"])) for r in got["findings"])
        also[name] = {"said": len(got["findings"]), "in_the_list": used, "about_connections_not_confirmed": connection - used,
                      "other_advice": len(got["findings"]) - connection}
    for f in lines:
        f["says"] = f["says"].replace("{slash}", "/")  # KiCad's spelling of a stroke inside a name
    lines.sort(key=lambda f: (TIERS.index(f["tier"]), -len(f["found_by"])))
    return {"lines": lines, "also_said": also}


# HS's older rules that say the same as a fact, or that are advice more than a fault.
_COVERED = {"power_pin_unconnected", "input_pin_floating", "input_left_open"}


def _own_rules(model: dict[str, Any], lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from .kicad_design_review import review
    from .kicad_level_check import check as levels

    have = {tuple(p) for f in lines for p in f["pins"]}
    out: list[dict[str, Any]] = []
    seen: dict[tuple, dict[str, Any]] = {}
    reviewed = review(model)["findings"]
    for f in reviewed:
        if f["rule"] in _COVERED or f["rule"] == "unannotated":
            continue
        same = seen.get((f["rule"], tuple(f["components"])))
        if same is not None:  # one part with the same trouble on many pins is one line
            same["more"] = same.get("more", 0) + 1
            continue
        out.append({"tier": {"error": "stop", "warning": "look"}.get(f["severity"], "note"), "rule": f["rule"], "says": f["message"],
                    "pins": [[r, ""] for r in f["components"]], "nets": [f["net"]] if f.get("net") else [], "found_by": [OWN]})
        seen[(f["rule"], tuple(f["components"]))] = out[-1]
    for row in out:
        if row.get("more"):
            row["says"] += f" The same on {row.pop('more')} more of its pins."
    over = {(tuple(sorted(f["components"])), f.get("net")) for f in reviewed if f["rule"] == "signal_above_limit"}
    for f in levels(model):
        pins = [[c["ref"], c["pin"]] for c in f["connections"]]
        if f["rule"] == "input_overdriven" and any((tuple(sorted(f["components"])), c["net"]) in over for c in f["connections"]):
            continue  # said already, with the part's own limit
        if f["rule"] in _COVERED or have & {tuple(p) for p in pins}:
            continue
        out.append({"tier": "look", "rule": f["rule"], "says": f"{f['title']}. {f.get('message', '')}"[:500], "pins": pins,
                    "nets": sorted({c["net"] for c in f["connections"]}), "found_by": [OWN]})
    return out


def check(path: Path | str, *, outside: tuple[str, ...] = tuple(OUTSIDE), ask: Callable[[str], dict[str, Any]] | None = None,
          done: dict[str, dict[str, Any]] | None = None, not_asked: str = "") -> dict[str, Any]:
    """Run every checker that can run on a ``.kicad_sch`` (or a ``.net``, which only HS and pcbkit read). ``done`` holds
    results ``kicad_design_review.review_schematic(also=...)`` already has, so ERC and kicad-happy are not run twice.
    ``ask`` is a model that reads (``circuit_read.fresh_claude``); without one ``not_asked`` says why the circuit was not read."""
    path = Path(path)
    ran: list[dict[str, Any]] = []
    not_run: list[dict[str, str]] = []
    got: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        netlist = work / "board.net"
        if path.suffix == ".net":
            shutil.copyfile(path, netlist)
        elif missing := _export(path, netlist):
            not_run.append({"check": f"{len(missing)} sheet{'s' if len(missing) > 1 else ''} of this drawing", "why": f"not with the file: {', '.join(missing[:6])}. "
                            "What is on them was not read, and wires that lead there look cut off."})
        model = parse_netlist(netlist.read_text(encoding="utf-8", errors="replace"))
        if not model["components"]:
            raise KicadReviewError(f"this drawing's parts are on other sheets ({not_run[0]['why'].split(': ', 1)[-1].split('. ')[0]}): give those files too"
                                   if not_run else "the schematic has no parts in it, so there is nothing to check")
        for name in outside:
            if path.suffix == ".net" and name != "pcbkit":
                got[name] = {"ran": False, "why": "it needs the .kicad_sch, not a netlist"}
                continue
            if name in (done or {}):
                got[name] = {"kicad_erc": _erc_rows, "kicad_happy": _happy_rows}[name](done[name])
                continue
            try:
                got[name] = OUTSIDE[name](path, netlist, work)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                got[name] = {"ran": False, "why": f"it failed: {exc}"[:240]}
        merged = merge(model, got)
        limits = limits_of(model)
    ran.append({"check": OWN, "found": sum(OWN in f["found_by"] for f in merged["lines"])})
    for name, res in got.items():
        if res.get("ran"):
            ran.append({"check": TITLES[name], **({"version": res["version"]} if res.get("version") else {}), **merged["also_said"][name]})
        else:
            not_run.append({"check": TITLES[name], "why": str(res.get("why") or "it did not run")[:240]})
    report = {"schema_version": SCHEMA, "claim_boundary": BOUNDARY, "parts": len(model["components"]), "nets": len(model["nets"]),
              "lines": merged["lines"], "ran": ran, "not_run": not_run, "approved": False,
              "voltage_limits": {**{k: limits[k] for k in ("powered", "unknown", "no_voltage", "only_asked")}, "says": in_words(limits)}}
    if ask is None:
        not_run.append({"check": READER, "why": not_asked or "not asked for"})
    else:
        add_reading(report, model, ask)
    report["counts"] = {t: sum(f["tier"] == t for f in report["lines"]) for t in TIERS}
    return report


def _export(path: Path, out: Path) -> list[str]:
    """Write the netlist; returns the sheets the drawing names that are not there."""
    from .kicad_sheet_files import exportable

    cli = _kicad(path, out.parent)
    if cli is None:
        raise KicadReviewError("kicad-cli not found: install KiCad or set HARDWARE_SPLICER_KICAD_CLI")
    with exportable(path) as (sheet, sheets):
        run = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "--output", str(out), str(sheet)],
                             capture_output=True, text=True, timeout=300, check=False)
    if not out.exists():
        raise KicadReviewError(f"KiCad could not read the schematic: {run.stderr.strip()[:300] or 'it wrote no netlist'}. A file saved by a "
                               "newer KiCad needs that version: hs-tools installs KiCad 10, or HARDWARE_SPLICER_KICAD_CLI can point to one.")
    return list(sheets.get("missing") or [])


def check_text(name: str, text: str, others: dict[str, str] | None = None, *, read: bool = False) -> dict[str, Any]:
    """Check one file's text, as the workbench sends it; ``others`` are the drawing's further sheets by file name. Nothing is kept.
    ``read`` has a fresh Claude read it too, where the owner allows that; ``can_read`` in the report says whether it could."""
    if Path(name).suffix.lower() not in (".kicad_sch", ".net"):
        raise KicadReviewError("this check reads a KiCad schematic (.kicad_sch) or its netlist (.net)")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        for given, body in {**(others or {}), name: text}.items():
            to = (folder / given.replace("\\", "/").lstrip("/")).resolve()
            if folder not in to.parents:
                raise KicadReviewError(f"{given} is not a file name")
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(body, encoding="utf-8")
        ask, why = fresh_claude()
        report = check(folder / name.replace("\\", "/").lstrip("/"), ask=ask if read else None, not_asked=why)
        return {**report, "can_read": ask is not None}


def markdown(report: dict[str, Any]) -> str:
    names = {"stop": "Stop and look", "look": "Worth a look", "note": "Notes"}
    out = [f"{report['parts']} parts, {report['nets']} nets. {report['claim_boundary']}", ""]
    if says := (report.get("voltage_limits") or {}).get("says"):
        out += [says[0].upper() + says[1:] + ".", ""]
    for tier in TIERS:
        rows = [f for f in report["lines"] if f["tier"] == tier]
        if rows:
            out += [f"## {names[tier]} ({len(rows)})", *(f"- {f['says']}  \n  found by: {', '.join(f['found_by'])}" for f in rows), ""]
    out += ["## What ran", *(f"- {r['check']}" + (f": {r['said']} remarks, {r['in_the_list']} confirmed above, {r['about_connections_not_confirmed']} about "
            f"connections HS did not confirm, {r['other_advice']} other advice" if "said" in r else "") for r in report["ran"])]
    out += ["", "## What did not run", *(f"- {r['check']}: {r['why']}" for r in report["not_run"])]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    paths = [a for a in args if not a.startswith("--")]
    ask, why = fresh_claude() if "--read" in args else (None, "not asked for: add --read")
    if len(paths) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        report = check(Path(paths[0]), ask=ask, not_asked=why)
    except (KicadReviewError, OSError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if "--json" in args else markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
