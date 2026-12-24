"""One command before a board or a harness is built: every check HS can run on a KiCad project or harness, in one report.

    hs-preflight [PROJECT | BOARD.kicad_sch | BOARD.kicad_pro] [--harness FILE] [--model-read] [--settle] [--offline]
                 [--out FOLDER]

It runs, where the inputs and tools exist:

* the schematic review: HS's rules, KiCad's ERC and kicad-happy;
* the parts check: every part with an LCSC code against LCSC's listing (package against footprint, R/C/L value);
* the board check: KiCad's DRC with schematic parity, when a ``.kicad_pcb`` sits beside the schematic;
* with ``--model-read``, a language model's read of the netlist, with each cited connection checked against the netlist
  and, when there is a ``.kicad_pcb``, against the board;
* with ``--settle``, the model read and then, for each finding it upheld, a research agent's datasheet quotes, kept only
  when HS finds them on the page it fetches (finding_evidence); a finding stays in "stop and look" only as a confirmed
  defect or while it is unconfirmed;
* with ``--harness FILE``, a standalone point-to-point wiring harness check (works with or without KiCad files).

The report sorts what was found into "stop and look" and "worth a look", then lists what ran, what did not run and why,
and what no check here covers. It never says a board or harness is good: a short list means the checks that ran found
little.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.preflight.v1"
BOUNDARY = ("A list of things to look at before ordering, from static checks and (when asked) a model's reading. Nothing was "
            "simulated, measured or built; nothing is approved. An empty list means only that these checks found nothing.")
NEVER_CHECKED = [
    "footprint pads against each part's datasheet land pattern (only the package name is compared, and only for parts with an LCSC code)",
    "anything that is not in the netlist: firmware, mechanical fit, connectors' mating parts, cable pinouts",
    "analogue behaviour, timing, signal integrity, thermal limits and EMC",
    "whether the circuit does what you intend: the checks see wiring, not purpose",
]


class PreflightError(ValueError):
    pass


def find_project(target: Path) -> dict[str, Path | None]:
    """The root schematic and, when present, the board beside it."""
    target = Path(target).expanduser().resolve()
    if target.is_dir():
        pros = sorted(target.glob("*.kicad_pro"))
        roots = [p.with_suffix(".kicad_sch") for p in pros if p.with_suffix(".kicad_sch").is_file()]
        if not roots:
            schs = sorted(target.glob("*.kicad_sch"))
            if len(schs) != 1:
                raise PreflightError(f"{target} holds {len(schs)} schematics and no project file naming the root sheet: pass the root .kicad_sch")
            roots = schs
        if len(roots) > 1:
            raise PreflightError(f"{target} holds {len(roots)} KiCad projects: pass one of {', '.join(r.name for r in roots)}")
        sch = roots[0]
    elif target.suffix in (".kicad_pro", ".kicad_pcb"):
        sch = target.with_suffix(".kicad_sch")
    else:
        sch = target
    if sch.suffix != ".kicad_sch" or not sch.is_file():
        raise PreflightError(f"no schematic at {sch}")
    pcb = sch.with_suffix(".kicad_pcb")
    return {"schematic": sch, "pcb": pcb if pcb.is_file() else None}


def _row(tier: str, source: str, title: str, detail: str = "", parts: list[str] | None = None) -> dict[str, Any]:
    return {"tier": tier, "source": source, "title": " ".join(str(title).split())[:240], "detail": " ".join(str(detail).split())[:500],
            "components": sorted(set(parts or []))[:12]}


def _circuit_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    return [_row(f["tier"], ", ".join(f["found_by"]), f["says"], "", [r for r, _ in f["pins"]]) for f in res.get("lines", []) if f["tier"] in ("stop", "look")]


def _schematic_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [_row("stop" if f.get("severity") == "error" else "look", "HS rules", f.get("message") or f.get("rule"), f.get("basis", ""), f.get("components"))
            for f in res.get("findings", []) if f.get("severity") in ("error", "warning")]
    also = res.get("also") or {}
    for f in (also.get("kicad_erc") or {}).get("findings", []):
        rows.append(_row("stop" if f.get("severity") == "error" else "look", "KiCad ERC", f.get("message") or f.get("type"), "; ".join(map(str, f.get("where") or []))))
    for f in (also.get("kicad_happy") or {}).get("findings", []):
        if f.get("severity") in ("error", "warning"):
            rows.append(_row("stop" if f.get("severity") == "error" else "look", "kicad-happy", f.get("message") or f.get("rule"), "", [str(c) for c in f.get("components") or []]))
    return rows


def _model_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for f in res.get("findings", []):
        standing = f.get("standing")
        upheld = standing == "upheld"
        schematic_only = standing == "schematic only"
        wires = "; ".join(f"{c['ref']} pin {c['pin']} on {c['net']}" for c in f.get("connections", [])[:6])
        note = f"{f.get('message', '')} Why: {f.get('why', '')} Wiring checked in the netlist: {wires}."
        if standing == "disputed" and f.get("second_look"):
            note += f" A second look disputed it: {f['second_look']}"
        if schematic_only:
            bc = f.get("board_check") or {}
            details = "; ".join(str(d).rstrip(".") for d in (bc.get("details") or []) if d)
            if details:
                status = bc.get("status")
                prefix = f"Board check ({status})" if status else "Board check"
                note += f" {prefix}: {details}."
            elif bc.get("status"):
                note += f" Board check: {bc['status']}."
        title = str(f.get("title", ""))
        if schematic_only and not title.startswith("Schematic only: "):
            title = f"Schematic only: {title}"
        settled = f.get("settled") or {}
        verdict = settled.get("verdict")
        if verdict:
            proof = "; ".join(f"{s['url']}: \"{s['quote']}\"" for s in settled.get("sources", []) if s.get("verified"))
            note += f" Settled: {verdict} ({settled.get('why', '')})" + (f". Verified quotes: {proof}" if proof else "") + "."
            margin = settled.get("margin") or {}
            if margin:
                note += " Margin: " + "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in margin.items()) + "."
            check = settled.get("bench_check") or {}
            if check:
                note += (f" Bench check ({check.get('status', 'proposed')}): " +
                         "; ".join(f"{k.replace('_', ' ')} {check[k]}" for k in ("setup", "measure", "pass_if") if check.get(k)) + ".")
            title = f"{verdict[0].upper()}{verdict[1:]}: {title}" if verdict != "unconfirmed" else title
            # Only a defect HS has a verified source for (or a failed bench check) stays in "stop and look"; the rest is
            # worth a look, a reduced margin and a clearance without proof ("probably fine, unproven") included, never
            # dropped. A disputed finding that the evidence confirms is a defect all the same.
            from .finding_evidence import stops
            upheld = stops(settled) or (upheld and verdict in ("unconfirmed", "decide on the bench"))
        if upheld:
            source = "model read, upheld on a second look"
        elif schematic_only:
            source = "model read, schematic only"
        else:
            source = "model read, disputed"
        rows.append(_row("stop" if upheld else "look", source, title, note, f.get("components")))
    return rows


def _parts_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    return [_row("stop" if f["severity"] == "error" else "look", "parts check (LCSC listing)", f["message"], f.get("basis", ""), f.get("components"))
            for f in res.get("findings", []) if f["severity"] in ("error", "warning")]


def _board_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for key, label in (("violations", "KiCad DRC"), ("unconnected_items", "KiCad DRC, unconnected"), ("schematic_parity", "KiCad DRC, board differs from schematic")):
        for item in (res.get(key) or {}).get("items", []):
            stop = item.get("severity") == "error" or key != "violations"
            rows.append(_row("stop" if stop else "look", label, item.get("description") or item.get("type"), "; ".join(map(str, item.get("where") or []))))
    return rows


def _harness_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in (res.get("report") or {}).get("issues", []):
        severity = item.get("severity")
        if severity not in ("blocked", "unresolved"):
            continue
        if item.get("code") in (res.get("inherent_codes") or ()):
            continue  # what a standalone check never assesses is listed once, under "never checked"
        tier = "stop" if severity == "blocked" else "look"
        code = str(item.get("code") or "")
        target = str(item.get("target") or "")
        extra = []
        for key, val in item.items():
            if key in ("severity", "code", "target"):
                continue
            if isinstance(val, list):
                extra.append(f"{key}: {'; '.join(map(str, val))}")
            else:
                extra.append(f"{key}={val}")
        title = f"{code}: {target}" if target else code
        rows.append(_row(tier, "wiring harness", title, "; ".join(extra), [target] if target else []))
    return rows


def run(target: Path | str | None, *, model_read: bool = False, settle: bool = False, offline: bool = False,
        out_dir: Path | str | None = None, steps: dict[str, Callable[..., dict[str, Any]]] | None = None,
        harness: str | Path | None = None) -> dict[str, Any]:
    """Run every check that can run. ``steps`` replaces a check by name (schematic, parts, board, model, harness)."""
    sch: Path | None = None
    pcb: Path | None = None
    sch_why: str | None = None
    if target is None:
        if harness is None:
            raise PreflightError("pass a KiCad project folder, .kicad_sch, .kicad_pro or --harness FILE")
        sch_why = "no KiCad project or schematic given"
    elif harness is None:
        found = find_project(Path(target))
        sch, pcb = found["schematic"], found["pcb"]
    else:
        try:
            found = find_project(Path(target))
            sch, pcb = found["schematic"], found["pcb"]
        except PreflightError as exc:
            sch_why = str(exc)[:240]
    steps = steps or {}
    ran: list[dict[str, Any]] = []
    not_run: list[dict[str, str]] = []
    rows: list[dict[str, Any]] = []
    raw: dict[str, Any] = {}
    never_checked = list(NEVER_CHECKED)

    def attempt(name: str, label: str, fn: Callable[[], dict[str, Any]], to_rows: Callable[[dict[str, Any]], list[dict[str, Any]]]) -> dict[str, Any] | None:
        try:
            res = fn()
        except Exception as exc:  # one check failing must not hide the others
            not_run.append({"check": label, "why": f"{type(exc).__name__}: {exc}"[:240]})
            return None
        if res.get("ran") is False:
            not_run.append({"check": label, "why": str(res.get("why") or "it did not run")[:240]})
            return None
        raw[name] = res
        found_rows = to_rows(res)
        rows.extend(found_rows)
        ran.append({"check": label, "found": len(found_rows)})
        return res

    if sch is None:
        reason = sch_why or "no schematic"
        not_run.append({"check": "HS schematic rules", "why": reason})
        not_run.append({"check": "parts check (LCSC listing)", "why": reason})
        not_run.append({"check": "KiCad DRC with schematic parity", "why": reason})
        not_run.append({"check": "model read of the netlist",
                        "why": reason if model_read else "not asked for: add --model-read (it uses your model plan)"})
    else:
        def schematic() -> dict[str, Any]:
            from . import kicad_design_review as kdr

            return kdr.review_schematic(sch, None, kdr.ALSO)

        res = attempt("schematic", "HS schematic rules", steps.get("schematic", schematic), _schematic_rows)
        if res is not None:
            ran[-1]["found"] = sum(r["source"] == "HS rules" for r in rows)
            for name, label in (("kicad_erc", "KiCad ERC"), ("kicad_happy", "kicad-happy")):
                other = (res.get("also") or {}).get(name) or {}
                if other.get("ran"):
                    ran.append({"check": label, "found": sum(r["source"] == label for r in rows)})
                else:
                    not_run.append({"check": label, "why": str(other.get("why") or "it did not run")[:240]})

        def confirmed() -> dict[str, Any]:
            from . import circuit_check as cc

            return cc.check(sch, done={k: v for k, v in ((res or {}).get("also") or {}).items() if k in cc.OUTSIDE})

        # What HS confirms in the netlist comes first, whoever saw it; every tool's own list follows it whole.
        if "circuit" in steps or "schematic" not in steps:
            before = len(rows)
            short = attempt("circuit", "circuit check, confirmed in the netlist", steps.get("circuit", confirmed), _circuit_rows)
            rows[:] = rows[before:] + rows[:before]
            for missing in (short or {}).get("not_run") or []:
                if missing["check"] in ("akcli", "pcbkit"):
                    not_run.append(missing)

        def parts() -> dict[str, Any]:
            from . import distributor_check as dc

            cache = Path(out_dir) / "lcsc_cache.json" if out_dir else None
            return dc.check_netlist(sch, dc.lcsc_fetcher(cache, offline))

        res = attempt("parts", "parts check (LCSC listing)", steps.get("parts", parts), _parts_rows)
        if res is not None:
            ran[-1]["note"] = f"{res.get('parts_with_codes', 0)} parts had an LCSC code and were compared; {res.get('parts_without_codes', 0)} were not"
            if not res.get("parts_with_codes"):
                ran.pop()
                not_run.append({"check": "parts check (LCSC listing)", "why": "no part carries an LCSC code that could be looked up" + (" offline" if offline else "")})

        if pcb is None:
            not_run.append({"check": "KiCad DRC with schematic parity", "why": f"no {sch.with_suffix('.kicad_pcb').name} beside the schematic"})
        else:
            def board() -> dict[str, Any]:
                from .kicad_component_board import run_drc

                with tempfile.TemporaryDirectory() as tmp:
                    return run_drc(pcb, Path(out_dir) if out_dir else Path(tmp))

            attempt("board", "KiCad DRC with schematic parity", steps.get("board", board), _board_rows)

        if model_read:
            def model() -> dict[str, Any]:
                from . import kicad_model_review as kmr

                return kmr.review_schematic(sch, board_path=pcb, settle=settle)

            res = attempt("model", "model read of the netlist", steps.get("model", model), _model_rows)
            if res is not None:
                counts = res.get("counts") or {}
                note = (f"{res.get('model') or 'a model'}; {counts.get('dropped_unverified', 0)} findings dropped for "
                        "citing connections the netlist does not have")
                moved_findings = sum(f.get("standing") == "schematic only" for f in res.get("findings", []))
                if res.get("board_checked") or "schematic_only" in counts or moved_findings:
                    moved = counts.get("schematic_only", moved_findings)
                    note += f"; {moved} moved to schematic only by the board check"
                settled = [f["settled"]["verdict"] for f in res.get("findings", []) if f.get("settled")]
                if settled:
                    note += "; settled on verified sources: " + ", ".join(
                        f"{settled.count(v)} {v}" for v in dict.fromkeys(settled))
                ran[-1]["note"] = note
        else:
            not_run.append({"check": "model read of the netlist", "why": "not asked for: add --model-read (it uses your model plan)"})

    if harness is not None:
        harness_path = Path(harness).expanduser().resolve()
        if sch is None and target is None and not harness_path.is_file():
            raise PreflightError(f"{harness_path} is not a harness file, and nothing else was given to check")

        def wiring() -> dict[str, Any]:
            from . import wiring_harness as wh

            data = json.loads(harness_path.read_text(encoding="utf-8"))
            return wh.assess_standalone(data)

        res = attempt("harness", "wiring harness", steps.get("harness", wiring), _harness_rows)
        if res is not None:
            summary = (res.get("report") or {}).get("summary") or {}
            own = res.get("harness_issues") or []
            every = (res.get("report") or {}).get("issues") or []
            counts = {
                "endpoints": summary.get("endpoint_count", 0),
                "wires": summary.get("wire_count", 0),
                "nets": summary.get("net_count", 0),
                "blocked": sum(i.get("severity") == "blocked" for i in own),
                "unresolved": sum(i.get("severity") == "unresolved" for i in own),
                "not_assessed_by_a_standalone_check": len(every) - len(own),
            }
            ran[-1]["counts"] = counts
            ran[-1]["status"] = res.get("status")
            ran[-1]["note"] = (
                f"{counts['endpoints']} endpoints, {counts['wires']} wires, {counts['nets']} nets; {counts['blocked']} "
                f"blocked and {counts['unresolved']} unresolved of the harness's own; its materials and contract "
                f"sources were not assessed, so the check is {res.get('status')} whatever else it found"
            )
            for item in res.get("not_assessed") or []:
                if item not in never_checked:
                    never_checked.append(item)

    stop = [r for r in rows if r["tier"] == "stop"]
    look = [r for r in rows if r["tier"] == "look"]
    if rows:
        headline = f"{len(stop)} to stop and look at, {len(look)} worth a look"
    elif any(r.get("check") == "wiring harness" for r in ran):
        headline = ("The checks that ran listed nothing specific, and the wiring harness check stays unresolved because "
                    "its materials and contract sources were not assessed. That is not a statement that the board or "
                    "harness is right")
    elif ran:
        headline = "The checks that ran found nothing. That is not a statement that the board is right"
    else:
        headline = "No checks ran. That is not a statement that the board or harness is right"
    if known := str(((raw.get("schematic") or {}).get("voltage_limits") or {}).get("says") or ""):
        headline += ". " + known[0].upper() + known[1:]
    report = {"schema_version": SCHEMA, "claim_boundary": BOUNDARY, "schematic": sch.name if sch else None,
              "board": pcb.name if pcb else None, "harness": Path(harness).name if harness is not None else None,
              "headline": headline, "stop_and_look": stop, "worth_a_look": look, "ran": ran, "not_run": not_run,
              "never_checked": never_checked, "approved": False}
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "preflight.json").write_text(json.dumps({**report, "raw": raw}, indent=1, ensure_ascii=False), encoding="utf-8")
        (out / "preflight.md").write_text(markdown(report), encoding="utf-8")
        report["files"] = ["preflight.md", "preflight.json"]
    return report


def markdown(report: dict[str, Any]) -> str:
    subject = " + ".join(p for p in (report.get("schematic"), report.get("harness")) if p) or "project"
    lines = [f"# Preflight: {subject}", "", f"**{report['headline']}.**", "", report["claim_boundary"], ""]

    def section(title: str, rows: list[dict[str, Any]]) -> None:
        lines.append(f"## {title} ({len(rows)})")
        lines.append("")
        if not rows:
            lines.append("Nothing.")
        for i, r in enumerate(rows, start=1):
            parts = f" ({', '.join(r['components'])})" if r["components"] else ""
            lines.append(f"{i}. **{r['title']}**{parts}  ")
            lines.append(f"   Source: {r['source']}." + (f" {r['detail']}" if r["detail"] else ""))
        lines.append("")

    section("Stop and look", report["stop_and_look"])
    section("Worth a look", report["worth_a_look"])
    lines += ["## What ran", ""]
    lines += [f"- {r['check']}: {r['found']} found" + (f" ({r['note']})" if r.get("note") else "") for r in report["ran"]] or ["- Nothing ran."]
    lines += ["", "## What did not run", ""]
    lines += [f"- {r['check']}: {r['why']}" for r in report["not_run"]] or ["- Every check ran."]
    lines += ["", "## What no check here covers", ""]
    lines += [f"- {item}" for item in report["never_checked"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    model_read = "--model-read" in args or "--settle" in args
    settle = "--settle" in args
    offline = "--offline" in args
    as_json = "--json" in args
    args = [a for a in args if a not in ("--model-read", "--settle", "--offline", "--json")]
    out_dir = None
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            print(__doc__, file=sys.stderr)
            return 2
        out_dir, args = Path(args[i + 1]), args[:i] + args[i + 2:]
    harness = None
    if "--harness" in args:
        i = args.index("--harness")
        if i + 1 >= len(args):
            print(__doc__, file=sys.stderr)
            return 2
        harness, args = Path(args[i + 1]), args[:i] + args[i + 2:]
    if len(args) > 1 or (len(args) == 0 and harness is None):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        target = Path(args[0]) if args else None
        report = run(target, model_read=model_read, settle=settle, offline=offline, out_dir=out_dir, harness=harness)
    except PreflightError as exc:
        print(f"hs-preflight: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=1, ensure_ascii=False) if as_json else markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
