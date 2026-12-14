"""Run a design's control and power circuit against acceptance scenarios in ngspice, and say whether it does its job.

A machine's electrical behaviour (close the door and the fans start; plug a motor in and its lamp turns green; short
one motor and only its slot goes dead) is checked here by simulation instead of by reading the schematic. The design
is an ngspice netlist built from HS's world models (``data/circuit_world/world_models.lib``: relays, contactors,
supplies, fuses, thermostats, with the loads and sensors the scenarios attach). Each scenario is a test bench: the
lines that place the design in its world (mains, motors plugged or shorted, a door switch closing at a time, a
temperature rising) and the readings expected of it (a lamp current at a time, a motor voltage over a window). Rules
apply to every scenario: no relay contact or supply carries more than its rating.

The result names each failed expectation with the value measured, so a designer can fix the circuit and run it again.
ngspice runs as a separate program (``ngspice -b``).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from bisect import bisect_left
from pathlib import Path
from typing import Any

WORLD_LIB = Path(__file__).with_name("data") / "circuit_world" / "world_models.lib"
DEFAULT_TIMEOUT_S = 600


def ngspice_path() -> str | None:
    return shutil.which("ngspice")


def parse_raw_ascii(text: str) -> dict[str, list[float]]:
    """Vectors of an ngspice ASCII raw file (one plot), by name."""
    lines = text.splitlines()
    try:
        n_vars = int(next(line for line in lines if line.startswith("No. Variables:")).split(":")[1])
        start = next(i for i, line in enumerate(lines) if line.startswith("Variables:"))
        values_at = next(i for i, line in enumerate(lines) if line.startswith("Values:"))
    except StopIteration as exc:
        raise ValueError("not an ngspice ASCII raw file") from exc
    names = [lines[start + 1 + k].split()[1] for k in range(n_vars)]
    tokens = " ".join(lines[values_at + 1:]).split()
    stride = n_vars + 1  # each point: its index, then every variable
    points = len(tokens) // stride
    data = {name: [0.0] * points for name in names}
    for p in range(points):
        row = tokens[p * stride + 1:(p + 1) * stride]
        for name, value in zip(names, row):
            data[name][p] = float(value.split(",")[0])
    return data


def _at(time: list[float], values: list[float], t: float) -> float:
    i = bisect_left(time, t)
    if i <= 0:
        return values[0]
    if i >= len(time):
        return values[-1]
    t0, t1 = time[i - 1], time[i]
    return values[i - 1] if t1 == t0 else values[i - 1] + (values[i] - values[i - 1]) * (t - t0) / (t1 - t0)


def _window(time: list[float], values: list[float], lo: float, hi: float) -> list[float]:
    picked = [v for t, v in zip(time, values) if lo <= t <= hi]
    return picked or [_at(time, values, (lo + hi) / 2)]


def _vector(data: dict[str, list[float]], name: str) -> list[float] | None:
    key = name.strip().lower()
    if key in data:
        return data[key]
    if key.startswith("v(") and "," in key:  # a difference v(a,b)
        a, b = key[2:-1].split(",", 1)
        va, vb = data.get(f"v({a.strip()})"), data.get(f"v({b.strip()})")
        if va is not None and vb is not None:
            return [x - y for x, y in zip(va, vb)]
    return None


def check(data: dict[str, list[float]], expect: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one expectation: ``vector`` with ``at_s`` (a reading) or ``from_s``/``to_s`` (every reading in the
    window), compared with ``above``, ``below``, ``abs_below`` or ``peak_above`` (an AC reading's largest swing)."""
    out = {k: v for k, v in expect.items()}
    values = _vector(data, expect["vector"])
    if values is None:
        out.update(ok=False, measured=None, why_failed=f"no vector {expect['vector']} in the simulation")
        return out
    time = data["time"]
    if "at_s" in expect:
        readings = [_at(time, values, float(expect["at_s"]))]
    else:
        readings = _window(time, values, float(expect.get("from_s", 0)), float(expect.get("to_s", time[-1])))
    ok = True
    measured: float | None = None
    checked = False
    if "above" in expect:
        checked = True
        low = min(readings)
        passed = low > float(expect["above"])
        if not passed or measured is None:
            measured = low
        ok = ok and passed
    if "below" in expect:
        checked = True
        high = max(readings)
        passed = high < float(expect["below"])
        if (not passed and ok) or measured is None:
            measured = high
        ok = ok and passed
    if "abs_below" in expect:
        checked = True
        peak = max(abs(r) for r in readings)
        passed = peak < float(expect["abs_below"])
        if (not passed and ok) or measured is None:
            measured = peak
        ok = ok and passed
    if "peak_above" in expect:  # an AC quantity: its largest swing in the window
        checked = True
        peak = max(abs(r) for r in readings)
        passed = peak > float(expect["peak_above"])
        if (not passed and ok) or measured is None:
            measured = peak
        ok = ok and passed
    if not checked:
        out.update(ok=False, measured=None, why_failed="expectation has no comparator (above, below, abs_below, peak_above)")
        return out
    out.update(ok=bool(ok), measured=round(measured, 6))
    return out


def _worst_rms(time: list[float], values: list[float], lo: float, hi: float, span: float) -> float:
    """Highest RMS over any ``span``-second stretch between lo and hi (trapezoidal on the solver's time grid)."""
    pts = [(t, v) for t, v in zip(time, values) if lo <= t <= hi]
    if len(pts) < 2:
        return abs(pts[0][1]) if pts else 0.0
    cum = [0.0]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        cum.append(cum[-1] + (v0 * v0 + v1 * v1) / 2 * (t1 - t0))
    worst, j = 0.0, 0
    for i in range(len(pts)):
        while j < len(pts) - 1 and pts[j][0] - pts[i][0] < span:
            j += 1
        dt = pts[j][0] - pts[i][0]
        if dt >= span * 0.999:
            worst = max(worst, ((cum[j] - cum[i]) / dt) ** 0.5)
    if worst == 0.0:  # window shorter than the span
        worst = ((cum[-1]) / max(pts[-1][0] - pts[0][0], 1e-12)) ** 0.5
    return worst


def apply_rules(data: dict[str, list[float]], rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every vector whose name matches a rule's ``match`` (a regular expression) must stay under ``max_abs``, over
    the whole run or between ``from_s`` and ``to_s`` (a steady rating, after a start's surge). A thermal rating is
    better given as ``max_rms`` with ``rms_over_s``: the RMS over any stretch of that length (an AC or DC current
    held above a part's rating), so a capacitor's charging pulse or a coil's inrush is not read as an overload."""
    broken = []
    for rule in rules:
        pattern = re.compile(rule["match"], re.I)
        lo, hi = float(rule.get("from_s", 0)), float(rule.get("to_s", data["time"][-1]))
        for name, values in data.items():
            if name == "time" or not pattern.search(name):
                continue
            if "max_rms" in rule:
                rms = _worst_rms(data["time"], values, lo, hi, float(rule.get("rms_over_s", 0.05)))
                if rms > float(rule["max_rms"]):
                    broken.append({"vector": name, "rms": round(rms, 4), "max_rms": rule["max_rms"],
                                   "what": rule.get("what", "")})
                continue
            peak = max(abs(v) for v in _window(data["time"], values, lo, hi))
            if peak > float(rule["max_abs"]):
                broken.append({"vector": name, "peak": round(peak, 4), "max_abs": rule["max_abs"],
                               "what": rule.get("what", "")})
    return broken


ALLOWED_ELEMENTS = "RCLDX"  # resistors, capacitors, inductors, diodes, and subcircuits (world models or the design's own)
ALLOWED_DOT_COMMANDS = {".subckt", ".ends"}


def _join_continuations(text: str) -> list[tuple[int, str]]:
    """Join SPICE '+' continuation lines onto the preceding logical line, keeping the starting line number."""
    logical: list[tuple[int, str]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+"):
            if logical:
                prev_n, prev = logical[-1]
                logical[-1] = (prev_n, prev + " " + line[1:].strip())
            else:
                logical.append((n, line))
        else:
            logical.append((n, line))
    return logical


def lint_design(text: str, library: Path | str = WORLD_LIB, allowed: str = ALLOWED_ELEMENTS) -> list[str]:
    """Problems with a design netlist that would make its simulation say nothing about the bought parts: an element
    outside ``allowed`` (an ideal source, behavioural source or bare switch can do anything), a dot-command other than
    ``.subckt``/``.ends`` (``.model``, ``.ic``, ``.include``, ``.control``), a subcircuit shadowing a world model or
    naming one that does not exist, or a diode on a model the library does not give."""
    lib_names = {m.group(1).upper() for m in re.finditer(r"^\.subckt\s+(\S+)", Path(library).read_text(), re.M | re.I)}
    logical = _join_continuations(text)
    own: set[str] = set()
    problems = []
    for n, line in logical:
        if not line.startswith("."):
            continue
        words = line.split()
        cmd = words[0].lower()
        if cmd not in ALLOWED_DOT_COMMANDS:
            problems.append(f"line {n}: '{words[0]}' is not allowed in a design (only .subckt and .ends)")
        elif cmd == ".subckt" and len(words) >= 2:
            name = words[1].upper()
            if name in lib_names:
                problems.append(f"line {n}: .subckt '{words[1]}' redefines a world-model part")
            else:
                own.add(name)
    for n, line in logical:
        if line.startswith("."):
            continue
        letter = line[0].upper()
        if letter not in allowed:
            problems.append(f"line {n}: '{line.split()[0]}' is not allowed in a design (only {', '.join(allowed)}: build "
                            "sources, switches and logic from world-model parts)")
            continue
        words = line.split()
        if letter == "X":
            ref = next((w for w in reversed(words) if "=" not in w), "").upper()
            if ref not in lib_names | own:
                problems.append(f"line {n}: '{words[0]}' uses subcircuit {ref}, which is neither a world model nor "
                                "defined in the design")
        if letter == "D" and len(words) >= 4 and words[3].upper() not in {"HS_D_GEN", "HS_D_LED"}:
            problems.append(f"line {n}: diode '{words[0]}' uses model {words[3]}; a D line takes the model HS_D_GEN "
                            f"(or HS_D_LED), or place a library diode as a subcircuit: X{words[0]} {words[1]} "
                            f"{words[2]} {words[3]}" if words[3].upper() in lib_names else
                            f"line {n}: diode '{words[0]}' uses model {words[3]}; a D line takes the model HS_D_GEN "
                            "(or HS_D_LED), or use a library diode subcircuit such as DIODE_1N4007 on an X line")
    return problems


def world_models(library: Path | str = WORLD_LIB) -> set[str]:
    """The subcircuit names the world library defines."""
    return {ln.split()[1].upper() for ln in Path(library).read_text(encoding="utf-8").splitlines()
            if ln.strip().lower().startswith(".subckt") and len(ln.split()) > 1}


def bom_covers_netlist(netlist: str, bom: list[dict[str, Any]], library: Path | str = WORLD_LIB) -> list[str]:
    """What the parts list lacks: every world part the netlist places must be bought. A BOM line names the world
    model it fills in ``model`` (one model, or a list when one product fills several, such as a breaker and its
    aux block), and its ``qty`` must cover every placement of that model."""
    known = world_models(library)
    placed: dict[str, int] = {}
    for _, line in _join_continuations(netlist):
        w = line.split()
        if w and w[0][0].upper() == "X" and w[-1].upper() in known:
            placed[w[-1].upper()] = placed.get(w[-1].upper(), 0) + 1
    bought: dict[str, float] = {}
    for item in bom:
        models = item.get("model") or []
        for m in [models] if isinstance(models, str) else models:
            try:
                bought[str(m).upper()] = bought.get(str(m).upper(), 0.0) + float(item.get("qty", 0))
            except (TypeError, ValueError):
                pass
    return [f"the panel places {n} x {m} but the parts list buys {bought.get(m, 0):g} (give each BOM line the "
            f"world model it fills in \"model\")" for m, n in sorted(placed.items()) if bought.get(m, 0) < n]


def _netlist(design: Path, scenario: dict[str, Any], raw: Path, library: Path) -> str:
    tran = scenario.get("tran") or {}
    step, stop = tran.get("step", "0.5m"), tran.get("stop", 1.0)
    bench = "\n".join(scenario["bench"]) if isinstance(scenario["bench"], list) else str(scenario["bench"])
    return (f"* HS acceptance scenario: {scenario['name']}\n.include {library}\n.include {design}\n{bench}\n"
            f".options reltol=0.003 itl4=200\n.tran {step} {stop} uic\n.control\nset filetype=ascii\nrun\n"
            f"write {raw} all\n.endc\n.end\n")


def run_scenario(design: Path | str, scenario: dict[str, Any], *, rules: list[dict[str, Any]] | None = None,
                 library: Path | str = WORLD_LIB, timeout_s: int = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    exe = ngspice_path()
    if exe is None:
        return {"name": scenario["name"], "ok": False, "ran": False, "problems": ["ngspice is not installed"]}
    design = Path(design).resolve()
    with tempfile.TemporaryDirectory(prefix="hs_accept_") as tmp:
        raw = Path(tmp) / "out.raw"
        deck = Path(tmp) / "deck.cir"
        deck.write_text(_netlist(design, scenario, raw, Path(library).resolve()), encoding="utf-8")
        try:
            proc = subprocess.run([exe, "-b", str(deck)], capture_output=True, text=True, timeout=timeout_s,
                                  stdin=subprocess.DEVNULL, cwd=tmp)
        except subprocess.TimeoutExpired:
            return {"name": scenario["name"], "ok": False, "ran": False,
                    "problems": [f"ngspice did not finish in {timeout_s} s"]}
        log = (proc.stdout or "") + (proc.stderr or "")
        errors = [line.strip() for line in log.splitlines()
                  if re.search(r"\berror\b|unknown subckt|could not find|singular matrix|timestep too small", line, re.I)]
        if not raw.is_file():
            return {"name": scenario["name"], "ok": False, "ran": False,
                    "problems": errors[:6] or [f"ngspice wrote no results (exit {proc.returncode})"]}
        data = parse_raw_ascii(raw.read_text(encoding="utf-8", errors="replace"))
    results = [check(data, e) for e in scenario.get("expect", [])]
    broken = apply_rules(data, rules or [])
    failed = [r for r in results if not r["ok"] and r.get("required", True)]
    missed = [r for r in results if not r["ok"] and not r.get("required", True)]
    problems = [f"{r.get('why', r['vector'])}: expected {_expect_text(r)}, measured {r['measured']}" for r in failed]
    problems += [(f"{b['vector']} peaks at {b['peak']} (limit {b['max_abs']}" if "peak" in b else
                  f"{b['vector']} carries {b['rms']} rms (limit {b['max_rms']}")
                 + f"{', ' + b['what'] if b['what'] else ''})" for b in broken]
    notes = [f"(not required) {r.get('why', r['vector'])}: expected {_expect_text(r)}, measured {r['measured']}"
             for r in missed]
    return {"name": scenario["name"], "ok": not problems, "ran": True, "checks": results, "rules_broken": broken,
            "problems": problems, "notes": notes, "warnings": errors[:6]}


def _expect_text(r: dict[str, Any]) -> str:
    where = f"at {r['at_s']} s" if "at_s" in r else f"from {r.get('from_s', 0)} to {r.get('to_s', 'end')} s"
    parts = [f"{op.replace('_', ' ')} {r[op]}" for op in ("above", "below", "abs_below", "peak_above") if op in r]
    return f"{r['vector']} {' and '.join(parts)} {where}"


def run(design: Path | str, scenarios: list[dict[str, Any]], *, rules: list[dict[str, Any]] | None = None,
        library: Path | str = WORLD_LIB, timeout_s: int = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    """Run every scenario. ``ok`` only when each ran and met every expectation and rule."""
    rows = [run_scenario(design, s, rules=rules, library=library, timeout_s=timeout_s) for s in scenarios]
    passed = sum(r["ok"] for r in rows)
    return {"ok": passed == len(rows) and bool(rows), "passed": passed, "scenarios": len(rows), "results": rows,
            "problems": [f"{r['name']}: {p}" for r in rows for p in r["problems"]],
            "summary": f"{passed} of {len(rows)} scenarios pass"}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("design", help="the design's ngspice netlist")
    ap.add_argument("scenarios", help="JSON file: {scenarios: [...], rules: [...]}")
    args = ap.parse_args(argv)
    spec = json.loads(Path(args.scenarios).read_text(encoding="utf-8"))
    out = run(args.design, spec["scenarios"], rules=spec.get("rules"))
    print(json.dumps(out, indent=1))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
