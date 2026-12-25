"""What HS's own simulation of a design did, moment by moment, in one file that a 3D view can play.

``behaviour_checks`` runs the compiled firmware against the rules of the request and keeps only the verdict. This keeps the runs: when each output
went on and off, what each quantity was, what HS did to the machine, and when something broke which rule. They are the very runs the verdict rests on.

Nothing is drawn from anywhere else. A body stands beside a signal only where the design says so (the signal's ``part_number`` is the body's line in
the parts list, or the signal names its ``bodies``); every other body is listed under ``not_simulated``. The one motion in this file is that of a
stepper: ``half_steps``, counted from every switching of its four coils, and ``turns`` where the design names, with its basis, how many of them make one
turn of what hangs on it. That the shaft follows the coils is the motor's to show, not HS's. No other position of a body is computed anywhere in HS.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import behaviour_checks as bc, coil_steps, rule_timeline, signal_paths

SCHEMA = "hs.playback.v1"
FILE = "playback.json"
SKIPPED_S = 0.05     # two looks further apart than this were joined by a time-lapse jump
PART_ON = 0.05       # shares of the time are kept in steps of this
FINE = 0.004         # a curve is thinned until it strays this far of its range from what was computed
STEP_STRAY = 1.0     # a stepper's way is thinned until it strays this many half steps
MOST_BROKEN = 3      # runs kept of a rule that is broken
BOUNDARY = ("Computed by HS from the design's compiled firmware in a simulated controller. The world round it (how fast a level falls, what a sensor reads) is what the design "
            "declares, not a measurement. Nothing was built or run for real. What is not in a track was not computed.")


def _r(t: float) -> float:
    return round(float(t), 3)


def _steps(points: list[tuple[float, float]]) -> list[list[float]]:
    """Only where the value changes; it holds until the next entry."""
    out: list[list[float]] = []
    for t, v in points:
        if not out or out[-1][1] != v:
            out.append([_r(t), v])
    return out


def _settled(steps: list[list[float]]) -> list[list[float]]:
    """A contact that bounces is one change."""
    out: list[list[float]] = []
    for t, v in steps:
        if out and t - out[-1][0] <= rule_timeline.SAME_MOMENT_S and len(out) > 1:
            out[-1][1] = v
        else:
            out.append([t, v])
    return _steps([(t, v) for t, v in out])


def _thin(points: list[tuple[float, float]], stray: float) -> list[list[float]]:
    """A curve with the points left out that lie on the line between their neighbours, within ``stray``."""
    if len(points) < 3:
        return [[_r(t), round(v, 5)] for t, v in points]
    keep, todo = {0, len(points) - 1}, [(0, len(points) - 1)]
    while todo:
        a, b = todo.pop()
        (t0, v0), (t1, v1) = points[a], points[b]
        far, at = stray, None
        for i in range(a + 1, b):
            t, v = points[i]
            off = abs(v - (v0 + (v1 - v0) * (t - t0) / (t1 - t0) if t1 > t0 else v0))
            if off > far:
                far, at = off, i
        if at is not None:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [[_r(points[i][0]), round(points[i][1], 5)] for i in sorted(keep)]


def _track(seen: bc.Seen, hw: dict[str, Any], name: str) -> dict[str, Any]:
    """One signal over one run. ``steps`` hold until the next entry, ``line`` goes straight from one to the next."""
    kind = seen.kinds[name]
    if kind == "quantity":
        state = hw["states"][hw["quantities"][name]["state"]]
        return {"line": _thin([(t, row[1][name]) for t, row in zip(seen.t, seen.rows)], FINE * abs(state["max"] - state["min"]))}
    if kind == "event":
        return {"steps": _settled(_steps([(t, int(row[2][name])) for t, row in zip(seen.t, seen.rows)]))}
    if kind == "report" or name in seen.told:
        return {"steps": _steps([(0.0, 0.0), *((t, round(v, 3)) for t, v in seen.lines.get(name) or [])])}
    on = {"signal": name, "op": "on"}
    out: dict[str, Any] = {"steps": _steps([(t, int(seen.true(on, i))) for i, t in enumerate(seen.t)])}
    share = _steps([(t, round(round(v / PART_ON) * PART_ON, 2)) for t, v in zip(seen.t, seen.fed(name)[0])])
    if any(0 < v < 1 and b - a > 3 * bc.DT for (a, v), (b, _) in zip(share, share[1:])):  # held in between, not one look that caught the edge
        out["share"] = share
    if stepped := _stepped(seen, hw, name):
        out.update(stepped)
    return out


def _stepped(seen: bc.Seen, hw: dict[str, Any], name: str) -> dict[str, Any] | None:
    """The way of a stepper that this output stands for, counted from its coils. None for anything else, and where the count was not kept whole."""
    of = (hw["outputs"].get(name) or {}).get("any_of") or []
    if len(of) != 4 or any(n not in seen.edges for n in of):
        return None
    got = coil_steps.half_steps([[[t, v ^ int(hw["outputs"][n]["low"])] for t, v in ((t, int(v)) for t, v in seen.edges[n])] for n in of])
    if not got:
        return None
    end = seen.t[-1] if seen.t else got["track"][-1][0]
    line = _thin([(0.0, 0.0), *((t, float(n)) for t, n in got["track"]), (end, float(got["track"][-1][1]))], STEP_STRAY)
    return {"half_steps": line, "lost_steps": got["lost"], "made_up": [_r(t) for t in got["made_up"]]}


def _skipped(times: list[float]) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in zip(times, times[1:]):
        if b - a > SKIPPED_S:
            if out and out[-1][1] == _r(a):
                out[-1][1] = _r(b)
            else:
                out.append([_r(a), _r(b)])
    return out


def _faults(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], seen: bc.Seen) -> list[dict[str, Any]]:
    """What broke in this run, each with its moment where there is one: a thing that never came is a fault when its time was up."""
    out: list[dict[str, Any]] = []
    checks, before, found = sc.get("checks") or [], [], None
    for n, c in enumerate(checks):
        now = bc.judge(spec, {**sc, "checks": checks[:n + 1]}, seen)
        cond, t = c.get("cond"), None
        if c["do"] == "becomes":
            came, t = seen.first(cond, c["after"], c["by"]), c["by"]
            found = found if c.get("keep") and came is not None else came
        elif c["do"] == "is":
            t = c["at"]
        elif c["do"] == "stays" and (a := c.get("from", found)) is not None:
            t = seen.broken(cond, a, a + c["for"])
        elif c["do"] in ("not", "not_yet") and c["to"] > c["from"]:
            t = seen.first(cond, c["from"], c["to"])
        for says in now[len(before):]:
            if not says.startswith(bc.UNSHOWN):
                out.append({"t": None if t is None else _r(t), "rule": sc["rule"], "says": says, "signals": [a["signal"] for a in bc.atoms(cond)] if cond else []})
        before = now
    for r in spec["rules"]:
        if r["type"] == "never" and (t := bc.never_broken_at(spec, hw, sc, seen, r)) is not None:
            out.append({"t": _r(t), "rule": r["id"], "says": bc.broke_never(spec, hw, sc, seen, r), "signals": [a["signal"] for a in bc.atoms(r["cond"])]})
    return out


def _run(spec: dict[str, Any], hw: dict[str, Any], sc: dict[str, Any], seen: bc.Seen, faults: list[dict[str, Any]]) -> dict[str, Any]:
    did = rule_timeline._done(sc, spec["signals"]) + [{"t": _r(t), "what": "the power is cut and comes back"} for t in sc.get("power_cuts") or []]
    out = {"rule": sc["rule"], "says": bc.label(sc), "seconds": _r(seen.t[-1]), "hs_did": sorted(did, key=lambda e: e["t"]),
           "tracks": {n: _track(seen, hw, n) for n in seen.kinds if n in hw["outputs"] or n in spec["signals"]}, "faults": faults}
    if gaps := _skipped(seen.t):
        out["skipped"] = gaps
    if changed := {k: sc[k] for k in ("speed", "drive") if sc.get(k, 1.0) != 1.0}:
        out["world"] = changed
    return out


def _signals(spec: dict[str, Any], hw: dict[str, Any], mj: dict[str, Any], bodies: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Each signal: what it is, where its values come from, and the bodies of the model that stand for it."""
    world = (mj.get("function") or {}).get("behaviour") or {}
    bound, there = world.get("signals") or {}, {str(b.get("name")): b for b in bodies}
    out: dict[str, dict[str, Any]] = {}
    odd: list[str] = []
    for name in dict.fromkeys([*spec["signals"], *hw["outputs"]]):
        row, asked = bound.get(name) if isinstance(bound.get(name), dict) else {}, spec["signals"].get(name) or {}
        kind = asked.get("kind") or "output"
        # the body of an event or a quantity is the button or sensor that reads it, never the water or the cat it is about
        mine: dict[str, Any] = {"kind": kind, "body": "reads" if kind in ("event", "quantity") else "acts", "says": str(asked.get("what") or name.replace("_", " ")), "part_number": row.get("part_number"), "how": str(row.get("how") or "")[:300]}
        if kind == "quantity":
            mine["unit"] = asked.get("unit")
            state = hw["quantities"][name]["state"]
            moved = any(f["state"] == state or f["from"] == state for f in hw["flows"])
            mine["from"] = "world" if moved or hw["states"][state]["leak"] or hw["states"][state]["drain"] else "hs"
            mine["basis"] = [str(x.get("basis")) for x in [(world.get("states") or {}).get(state) or {}, *(f for f in world.get("flows") or [] if isinstance(f, dict) and f.get("state") == state)] if x.get("basis")]
        elif kind == "event":
            mine["from"] = "world" if hw["events"].get(name, {}).get("state") else "hs"
        else:
            mine["from"] = "told" if name in hw["told"] else "firmware"
        named = row.get("bodies")
        if isinstance(named, list):
            odd += [f"{name}: the model has no body called {b}" for b in named if str(b) not in there]
            mine["bodies"] = [str(b) for b in named if str(b) in there]
        else:
            mine["bodies"] = [n for n, b in there.items() if row.get("part_number") and b.get("bom") == row["part_number"]]
        if not mine["bodies"]:
            mine["no_body"] = "the design names no part for it" if not row.get("part_number") else f"{row['part_number']} is not drawn in the model"
        out[name] = mine
    for name, mine in out.items():
        if also := [n for n, m in out.items() if n != name and set(m["bodies"]) & set(mine["bodies"])]:
            mine["shares_bodies_with"] = also  # one relay board, three relays: the model does not say which body is whose
    return out, odd


def made_from(design: Path, spec: dict[str, Any]) -> dict[str, str]:
    """What this was computed from, so that an older file is seen to be older."""
    firmware = hashlib.sha256()
    for p in sorted(p for p in (design / "firmware").rglob("*") if p.is_file()):
        firmware.update(p.relative_to(design).as_posix().encode() + b"\0" + p.read_bytes())
    machine = design / "machine.json"
    return {"rules": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16], "firmware": firmware.hexdigest()[:16],
            "machine": hashlib.sha256(machine.read_bytes() if machine.is_file() else b"").hexdigest()[:16]}


def _bodies(design: Path) -> tuple[list[dict[str, Any]], list[str], str | None]:
    side = next(iter(sorted(design.rglob("assembly.parts.json"))), None)
    if side is None:
        return [], [], None
    said = json.loads(side.read_text(encoding="utf-8"))
    return [b for b in said.get("parts") or [] if isinstance(b, dict)], [str(m) for m in said.get("moves") or []], str(said.get("model") or "")


def make(spec: dict[str, Any], design: Path, mj: dict[str, Any]) -> dict[str, Any]:
    """The playback of a design. ``ran`` is False, with why, where nothing was simulated; then there are no tracks at all."""
    design, bom = Path(design), mj.get("bom") or mj.get("bom_lines") or []
    bodies, movers, model = _bodies(design)
    # a view finds a body by its label: a node of the model is called "assembly/label/material", and the second of several alike "label-2"
    called = {str(b.get("name")): {"label": str(b.get("label") or b.get("name")), "count": int(b.get("count") or 1), "bom": b.get("bom")} for b in bodies}
    out: dict[str, Any] = {"schema": SCHEMA, "of": str(mj.get("name") or ""), "model": model, "bodies": called, "made_from": made_from(design, spec), "boundary": BOUNDARY}
    none = {"ran": False, "signals": {}, "rules": [], "runs": [], "not_simulated": {"bodies": [{"name": str(b.get("name")), "why": "nothing was simulated"} for b in bodies], "rules": [], "other": []}}
    if spec.get("class") != bc.CLASS:
        return {**out, **none, "why": "HS has no rules for this design that it can run"}
    resolved, open_, _ = bc.resolve(spec, mj)
    hw, wrong = (None, open_) if open_ else bc.hardware(resolved, mj, bom)
    if hw is None:
        return {**out, **none, "why": "; ".join(map(str, wrong))[:600]}
    whole: dict[str | None, list[dict[str, Any]]] = {}
    broken: dict[str | None, list[dict[str, Any]]] = {}

    def watch(sc: dict[str, Any], seen: bc.Seen, found: list[str]) -> None:
        faults = _faults(resolved, hw, sc, seen)
        for rule in dict.fromkeys(f["rule"] for f in faults):
            if len(broken.setdefault(rule, [])) < MOST_BROKEN:
                broken[rule].append(_run(resolved, hw, sc, seen, faults))
        if not faults and not found and sc["rule"] not in whole:
            whole[sc["rule"]] = [_run(resolved, hw, sc, seen, [])]

    fails, report = bc.check(spec, design, mj, bom, watch=watch)
    if not report.get("ran"):
        return {**out, **none, "why": "; ".join(map(str, fails))[:600]}
    runs: list[dict[str, Any]] = []
    rules = []
    for r in report["rules"]:
        # a run may fall short where another of the same rule shows it: the verdict over all of them is HS's, and a rule that holds has no fault
        mine = broken.get(r["id"], []) if r["result"] == "failed" else whole.get(r["id"], [])
        for run in mine:
            if run not in runs:
                runs.append(run)
        rules.append({"id": r["id"], "says": r["says"], "result": r["result"], "runs": r["runs"], **({"why": r["why"]} if r.get("why") else {}), "played": [runs.index(run) for run in mine]})
    failed = {r["id"] for r in report["rules"] if r["result"] == "failed"} | {None}
    for run in runs:
        run["faults"] = [f for f in run["faults"] if f["rule"] in failed]
    signals, odd = _signals(resolved, hw, mj, bodies)
    bound = ((mj.get("function") or {}).get("behaviour") or {}).get("signals") or {}
    figures = ((mj.get("function") or {}).get("behaviour") or {}).get("figures") or {}
    for name, row in signals.items():  # how many half steps make one turn of what hangs on the shaft: the design's word, with its basis, never HS's guess
        gear = figures.get(f"{name}.half_steps_a_turn")
        if isinstance(gear, dict) and isinstance(gear.get("value"), (int, float)) and gear["value"] > 0 and str(gear.get("basis") or "").strip():
            row["half_steps_a_turn"] = {"value": gear["value"], "basis": str(gear["basis"])[:400]}
    for name, way in signal_paths.Paths(design, mj, bodies).of_signals(bound, {n: s["kind"] for n, s in signals.items()}).items():
        signals[name].update(way)
    for run in runs:
        for f in run["faults"]:
            f["bodies"] = list(dict.fromkeys(b for n in f["signals"] for b in (signals.get(n) or {}).get("bodies") or []))
    shown = {b for s in signals.values() for b in s["bodies"]}
    away = [{"name": n, "why": "the model can show it in more than one place; HS computes no place for it" if n in movers else "no signal of the design stands for it"}
            for n in (str(b.get("name")) for b in bodies) if n not in shown]
    return {**out, "ran": True, "signals": signals, "rules": rules, "runs": runs,
            "not_simulated": {"bodies": away, "rules": [r["id"] for r in rules if r["result"] == "not tested"],
                              "other": [{"what": str(n.get("quote") or ""), "why": str(n.get("why") or "")} for n in report.get("not_checked") or [] if n.get("kind") != "rule"] + [{"what": "bodies", "why": o} for o in odd]}}


def _design(folder: Path) -> Path:
    """Where the design lies: a project brought into the app has it one folder further in."""
    inner = Path(folder) / "design/design"
    return inner if (inner / "machine.json").is_file() else Path(folder) / "design"


def home_of(folder: Path) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    """(rules, design folder, machine.json) of a job folder."""
    folder = Path(folder)
    design = _design(folder)
    try:
        spec, mj = json.loads((folder / "function_spec.json").read_text(encoding="utf-8")), json.loads((design / "machine.json").read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"{Path(str(exc.filename)).name} is not in this folder: without rules and a design nothing can be simulated") from None
    if not isinstance(spec, dict) or not isinstance(mj, dict):
        raise ValueError("function_spec.json and design/machine.json have to hold an object each")
    return spec, design, mj


def write(folder: Path) -> dict[str, Any]:
    spec, design, mj = home_of(folder)
    got = make(spec, design, mj)
    (Path(folder) / FILE).write_text(json.dumps(got, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return got


def kept(folder: Path) -> dict[str, Any] | None:
    """The file beside a design, with ``older`` true where the design, its firmware or its rules are not the ones it was computed from. None without one."""
    at = Path(folder) / FILE
    if not at.is_file():
        return None
    got = json.loads(at.read_text(encoding="utf-8"))
    if not isinstance(got, dict) or got.get("schema") != SCHEMA:
        raise ValueError(f"{FILE} is not of the form {SCHEMA}")
    spec_at = Path(folder) / "function_spec.json"
    now = made_from(_design(Path(folder)), json.loads(spec_at.read_text(encoding="utf-8")) if spec_at.is_file() else {})
    then = got.get("made_from") or {}
    if not spec_at.is_file():  # a project kept without its rules: the design and its firmware are what can be compared
        now["rules"] = then.get("rules")
    return {**got, "older": now != then}


def say(got: dict[str, Any]) -> str:
    if not got["ran"]:
        return f"Nothing was simulated: {got['why']}"
    faults = sum(len(r["faults"]) for r in got["runs"])
    return (f"{len(got['runs'])} runs of {len(got['rules'])} rules in {FILE}, {faults} fault{'' if faults == 1 else 's'}; {sum(1 for s in got['signals'].values() if s['bodies'])} of {len(got['signals'])} signals "
            f"have bodies in the model, {len(got['not_simulated']['bodies'])} bodies are not simulated")
