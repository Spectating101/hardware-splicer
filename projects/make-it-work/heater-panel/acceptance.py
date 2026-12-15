"""Acceptance suite for the water-heater load-sharing panel (Tasker, 21 October 2026, NT$120,000-150,000).

    PYTHONPATH=src python projects/make-it-work/heater-panel/acceptance.py <design_dir>

The controller program runs in a simulated ATmega2560 (firmware_sim, simavr) against six simulated water heaters: a
heater heats only while it calls for heat and its output is on, its current-sensor input follows 0.3 s later, and it
stops calling once it has heated as long as it needs (firmware_sim gates). HS replays the run: how many heaters heat
at each moment, who waits while a slot is free, the order paused heaters resume in, how often each contactor
switches, whether every heater got its heat, and whether the serial limit command works. The panel circuit runs in
ngspice (circuit_acceptance) on a 220 V feed with six 4 kW heaters, with the simulation standing in for the
controller. Prints JSON {"ok", "failures", "report"}; exit 0 only when ok.
"""
from __future__ import annotations

import bisect
import json
import re
import sys
from pathlib import Path

from hardware_splicer import circuit_acceptance as ca
from hardware_splicer import firmware_sim

LABOUR_RATE_NTD = 600
LABOUR_HOURS = 60
BUDGET_NTD = 150_000
N = 6
HEATER_W, VOLTS = 4000.0, 220.0
R_HEATER = VOLTS ** 2 / HEATER_W          # 12.1 ohm
I_HEATER = HEATER_W / VOLTS               # 18.2 A rms
FEED_A = 50.0
SENSE_DELAY = 0.3
OVER_LIMIT_S = 1.5
# two or more over the limit: the current relays need about one sense delay to report a heater that starts
# by itself (a thermostat closing behind a closed contactor); 4 x 18.2 A = 1.45x the 50 A main breaker for 0.5 s is
# far inside a C-curve breaker's no-trip region (thermal trip takes minutes there, magnetic needs 5-10x)
FAR_OVER_S = 0.5
WAIT_S = 7.0
TOGGLES_PER_MIN = 12
LIMIT_GRACE_S = 2.0
GRID = 0.05
CONTINUOUS_SHARE = 0.8
KIT = ("wiring.md", "panel_layout.svg", "params.md", "test_procedure.md")
PORTS = ("l n pe p24 v0 " + " ".join(f"q{k}" for k in range(1, 7)) + " " + " ".join(f"i{k}" for k in range(1, 7)) + " "
         + " ".join(f"h{k}l h{k}n" for k in range(1, 7)))
WORLD = [".subckt WORLD_CONTACT a b ctl", "S1 a b ctl 0 HS_SW_LOGIC", ".ends"]

# demand per heater: [[t_s, v]] with v = 0 (not calling), 1 (calling until switched off), >1 (seconds of heat needed)
FW_SCENARIOS = [
    {"name": "heaters call one after another, after a quiet start", "seconds": 200.0, "script": [],
     "demand": [[[40, 30]], [[41, 45]], [[50, 30]], [[54, 25]], [[58, 20]], [[0, 0], [110, 15]]]},
    {"name": "power returns with all six calling", "seconds": 150.0, "script": [],
     "demand": [[[0, 25]]] * 6},
    {"name": "a paused heater stops calling; the limit goes to one and back", "seconds": 200.0,
     "script": [[100.0, "SET MAX 1"], [160.0, "SET MAX 2"]],
     "demand": [[[1, 40]], [[1.5, 60]], [[5, 1], [20, 0]], [[8, 30]], [[0, 0], [88, 40]], [[0, 0], [85, 40]]]},
    # heaters 3 and 4 heat first and are satisfied; 1 and 2 then take both places; at 40 s 3 and 4 call again together
    {"name": "two satisfied heaters call again together while two heat", "seconds": 120.0, "script": [],
     "demand": [[[12, 60]], [[12.5, 60]], [[0, 6], [40, 20]], [[0.3, 6], [40, 20]], [[0, 0]], [[0, 0]]]},
]


def _level(states: list[list[float]], t: float) -> int:
    i = bisect.bisect_right([s[0] for s in states], t) - 1
    return int(states[i][1]) if i >= 0 else 0


def _limit_at(script: list, t: float) -> int:
    limit = 2
    for ts, line in script:
        m = re.match(r"SET MAX (\d+)", line)
        if m and t >= ts + LIMIT_GRACE_S:
            limit = int(m.group(1))
    return limit


def replay(run: dict, sc: dict) -> tuple[list[str], dict]:
    """Rebuild heating, calling and waiting on a 50 ms grid from the output and sensor pin histories."""
    pins = run["pins"]
    outs = [pins[f"out{k}"]["states"] for k in range(1, N + 1)]
    sens = [pins[f"s{k}"]["states"] for k in range(1, N + 1)]
    end = sc["seconds"] - SENSE_DELAY - 0.1
    steps = int(end / GRID)
    heated = [0.0] * N
    idx = [-1] * N
    fails: list[str] = []
    over_since = None
    far_since = None
    waiting_since = [None] * N
    reported_wait = [False] * N
    worst_over, worst_wait = 0.0, [0.0] * N
    max_heat = 0
    for s in range(steps):
        t = s * GRID
        limit = _limit_at(sc["script"], t)
        heating = [_level(sens[k], t + SENSE_DELAY) for k in range(N)]
        n_heat = sum(heating)
        max_heat = max(max_heat, n_heat)
        calling = []
        for k in range(N):
            ev = sc["demand"][k]
            j = max([i for i, (ts, _) in enumerate(ev) if ts <= t], default=-1)
            if j != idx[k]:
                idx[k], heated[k] = j, 0.0
            v = ev[j][1] if j >= 0 else 0
            call = v == 1 or (v > 1 and heated[k] < v)
            calling.append(call)
            if call and _level(outs[k], t):
                heated[k] += GRID
        if n_heat >= limit + 2:
            far_since = t if far_since is None else far_since
            if t - far_since > FAR_OVER_S:
                fails.append(f"t={t:.1f}s: {n_heat} heaters have heated at once for over {FAR_OVER_S:g} s (limit {limit})")
                break
        else:
            far_since = None
        if n_heat > limit:
            over_since = t if over_since is None else over_since
            worst_over = max(worst_over, t - over_since)
            if t - over_since > OVER_LIMIT_S:
                fails.append(f"t={t:.1f}s: {n_heat} heaters have heated together for over {OVER_LIMIT_S:g} s "
                             f"(limit {limit}): the one that started last was not paused")
                break
        else:
            over_since = None
        for k in range(N):
            if calling[k] and not heating[k] and n_heat < limit:
                waiting_since[k] = t if waiting_since[k] is None else waiting_since[k]
                worst_wait[k] = max(worst_wait[k], t - waiting_since[k])
                if t - waiting_since[k] > WAIT_S and not reported_wait[k]:
                    reported_wait[k] = True
                    fails.append(f"t={t:.1f}s: heater {k + 1} has called for heat for {WAIT_S:g} s without heating "
                                 f"while only {n_heat} heated (limit {limit})")
            else:
                waiting_since[k] = None
    # every call satisfied
    for k in range(N):
        ev = sc["demand"][k]
        if ev and ev[-1][1] > 1 and heated[k] < ev[-1][1] - 0.5:
            fails.append(f"heater {k + 1} got {heated[k]:.0f} s of the {ev[-1][1]:g} s of heating it needed by the end")
    # resume order: an output falling while its heater calls is a pause; the next rise of a paused heater is its resume
    events = []
    for k in range(N):
        prev = 0
        for t, v in outs[k]:
            if v != prev:
                events.append((t, k, v))
                prev = v
    events.sort()
    queue: list[int] = []
    order_bad = False
    for t, k, v in events:
        ev = sc["demand"][k]
        j = max([i for i, (ts, _) in enumerate(ev) if ts <= t], default=-1)
        calls_now = j >= 0 and ev[j][1] != 0
        if v == 0 and calls_now and k not in queue and t > 0.5:
            queue.append(k)
        elif v == 1 and k in queue:
            if queue[0] != k and not order_bad:
                order_bad = True
                fails.append(f"t={t:.1f}s: heater {k + 1} resumed before heater {queue[0] + 1}, which was paused first")
            queue.remove(k)
    # contactor life
    for k in range(N):
        rises = [t for t, v in outs[k] if v == 1]
        for i, t in enumerate(rises):
            n = bisect.bisect_right(rises, t + 60.0) - i
            if n > TOGGLES_PER_MIN:
                fails.append(f"output {k + 1} switches on {n} times within a minute from t={t:.1f}s "
                             f"(at most {TOGGLES_PER_MIN})")
                break
    return fails, {"most_heating_at_once": max_heat, "longest_over_limit_s": round(worst_over, 2),
                   "longest_wait_s": [round(w, 1) for w in worst_wait]}


def firmware(mj: dict, design_dir: Path, failures: list[str], report: dict) -> None:
    c = mj.get("controller") or {}
    try:
        outs = [firmware_sim.arduino_port("arduino:avr:mega", p) for p in c["outputs"]]
        sens = [firmware_sim.arduino_port("arduino:avr:mega", p) for p in c["sense"]]
    except (KeyError, TypeError):
        failures.append("controller: give outputs and sense, 6 Arduino Mega pin numbers each")
        return
    if len(outs) != N or len(sens) != N or None in outs or None in sens or len(set(outs + sens)) != 2 * N:
        failures.append("controller: outputs and sense must be 6 distinct Arduino Mega pins each")
        return
    if c.get("fqbn") != "arduino:avr:mega":
        failures.append("controller.fqbn must be arduino:avr:mega (an ATmega2560 controller)")
        return
    sketch = design_dir / str(c.get("sketch", ""))
    if not sketch.is_file():
        failures.append(f"controller.sketch {c.get('sketch')} not found in design/")
        return
    report["firmware"] = {}
    for sc in FW_SCENARIOS:
        pins = {f"out{k + 1}": outs[k] for k in range(N)} | {f"s{k + 1}": sens[k] for k in range(N)}
        spec = {"sketch": str(sketch), "fqbn": "arduino:avr:mega", "seconds": sc["seconds"], "keep_run": True,
                "script": sc["script"], "pins": pins,
                "gates": [{"in": sens[k], "out": outs[k], "delay_s": SENSE_DELAY, "demand": sc["demand"][k]}
                          for k in range(N)]}
        sim = firmware_sim.simulate(spec, design_dir)
        if "run" not in sim:
            failures.append(f"program, {sc['name']}: did not run: {'; '.join(sim.get('problems', []))[:400]}")
            report["firmware"][sc["name"]] = "FAIL"
            continue
        fails, rep = replay(sim["run"], sc)
        for ts, line in sc["script"]:
            m = re.match(r"SET MAX (\d+)", line)
            if m and f"MAX {m.group(1)}" not in sim["run"]["uart"]:
                fails.append(f"'{line}' at {ts:g} s was not answered 'MAX {m.group(1)}'")
        failures += [f"program, {sc['name']}: {f}" for f in fails]
        report["firmware"][sc["name"]] = ("pass" if not fails else "FAIL") + f" {rep}"


def _rating(model: str) -> float | None:
    m = re.search(r"_(\d+)A(\d*)$", model.upper())
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def _pwl(*pairs: tuple[float, float]) -> str:
    out, last = ["0", str(pairs[0][1])], pairs[0][1]
    for t, lvl in pairs[1:]:
        out += [f"{t}", f"{last}", f"{t + 0.001}", f"{lvl}"]
        last = lvl
    return " ".join(out)


def bench(on: set[int], thermo_open: set[int] = frozenset(), short_at: float | None = None,
          windows: dict[int, tuple[float, float]] | None = None) -> list[str]:
    lines = ["Vsrc lsrc 0 SIN(0 311 60)", "Rsrc lsrc lfeed 0.05", "Vfeed lfeed l 0", "Rn n 0 1m", "Rpe pe 0 1m",
             "Rctl p24 v0 96", "Rv0 v0 0 1meg"]
    for k in range(1, N + 1):
        q = _pwl((0, 0), (0.2, 1)) if k in on else "0 0"
        if windows and k in windows:
            q = _pwl((0, 0), (windows[k][0], 1), (windows[k][1], 0))
        th = "0 0" if k in thermo_open else "0 1"
        lines += [f"XQ{k} p24 q{k} q{k}c WORLD_CONTACT", f"Vq{k}c q{k}c 0 PWL({q})", f"Rin{k} i{k} v0 8.2k",
                  f"Vh{k} h{k}l h{k}a 0", f"XT{k} h{k}a h{k}b t{k}c WORLD_CONTACT", f"Vt{k}c t{k}c 0 PWL({th})",
                  f"Rh{k} h{k}b h{k}n {R_HEATER:.3f}"]
    if short_at is not None:
        lines += ["XSH h4l shm shc WORLD_CONTACT", "Vsh shm h4n 0", f"Vshc shc 0 PWL({_pwl((0, 0), (short_at, 1))})"]
    return lines + [f"XDUT {PORTS} PANEL"] + WORLD


def circuit_scenarios() -> list[dict]:
    i_pk = I_HEATER * 1.414
    two = [{"vector": f"i(vh{k})", "from_s": 0.6, "to_s": 1.5, "peak_above": 0.9 * i_pk, "why": f"heater {k} heats"}
           for k in (1, 2)]
    two += [{"vector": f"i(vh{k})", "from_s": 0.6, "to_s": 1.5, "abs_below": 0.5, "why": f"heater {k} off"}
            for k in (3, 4, 5, 6)]
    two += [{"vector": f"v(i{k},v0)", "from_s": 0.9, "to_s": 1.5, "above": 18, "why": f"sensor {k} reads 24 V"}
            for k in (1, 2)]
    two += [{"vector": f"v(i{k},v0)", "from_s": 0.9, "to_s": 1.5, "below": 5, "why": f"sensor {k} reads 0"}
            for k in (3, 4, 5, 6)]
    two += [{"vector": "v(p24,v0)", "from_s": 0.3, "to_s": 1.5, "above": 21.6, "why": "controller supply holds 24 V"}]
    # each heater alone in turn: only its own sensor may answer (two heaters on together cannot tell 1 from 2);
    # 1 s each, judged from 0.7 s in, since a current relay releases about 0.5 s after its heater stops
    win = {k: (0.2 + 1.0 * (k - 1), 0.2 + 1.0 * k) for k in range(1, N + 1)}
    turn = []
    for k, (a, b) in win.items():
        turn.append({"vector": f"v(i{k},v0)", "from_s": a + 0.7, "to_s": b, "above": 18,
                     "why": f"heater {k} alone on: its own sensor {k} reads 24 V"})
        turn += [{"vector": f"v(i{j},v0)", "from_s": a + 0.7, "to_s": b, "below": 5,
                  "why": f"heater {k} alone on: sensor {j} (another heater's) reads 0"} for j in range(1, N + 1) if j != k]
    return [
        {"name": "each heater on alone, in turn", "tran": {"step": "0.2m", "stop": 0.2 + 1.0 * N},
         "bench": bench(set(), windows=win), "expect": turn, "rated": False},
        {"name": "two heaters switched on", "tran": {"step": "0.1m", "stop": 1.5}, "bench": bench({1, 2}),
         "expect": two, "rated": True},
        {"name": "output on, thermostat open", "tran": {"step": "0.1m", "stop": 1.5}, "bench": bench({3}, {3}),
         "expect": [{"vector": "i(vh3)", "from_s": 0.5, "to_s": 1.5, "abs_below": 0.5, "why": "no current"},
                    {"vector": "v(i3,v0)", "from_s": 0.9, "to_s": 1.5, "below": 5, "why": "sensor 3 reads 0"}],
         "rated": True},
        {"name": "short across heater 4", "tran": {"step": "0.05m", "stop": 1.3}, "bench": bench({4}, short_at=0.8),
         "expect": [{"vector": "i(vsh)", "from_s": 0.9, "to_s": 1.3, "abs_below": 1, "why": "short cleared in 0.1 s"},
                    {"vector": "i(vh4)", "from_s": 0.9, "to_s": 1.3, "abs_below": 1, "why": "heater 4 branch cut"}],
         "rated": False},
        {"name": "controller fails with all six on", "tran": {"step": "0.5m", "stop": 6.0},
         "bench": bench({1, 2, 3, 4, 5, 6}),
         "expect": [{"vector": "i(vfeed)", "from_s": 5.0, "to_s": 6.0, "abs_below": 1,
                     "why": "the main breaker opened, protecting the 50 A feed"}],
         "rated": False},
    ]


def rating_rules(netlist: str) -> list[dict]:
    rules = [{"match": r"^i\(vfeed\)$", "max_rms": CONTINUOUS_SHARE * FEED_A, "rms_over_s": 0.5, "from_s": 0.6,
              "what": f"the {FEED_A:g} A feed, continuous load at most {CONTINUOUS_SHARE:.0%}"}]
    for line in netlist.splitlines():
        w = line.split()
        if not w or w[0][0].upper() != "X":
            continue
        model, x = w[-1].upper(), re.escape(w[0].lower())
        r = _rating(model)
        if r is None:
            continue
        if model.startswith("BREAKER_"):
            rules.append({"match": rf"\.{x}\.vsl\)", "max_rms": CONTINUOUS_SHARE * r, "rms_over_s": 0.5,
                          "from_s": 0.6, "what": f"{w[0].lower()} ({model}): continuous load at most "
                                                f"{CONTINUOUS_SHARE:.0%} of {r:g} A"})
        elif model.startswith("CTR_"):
            rules.append({"match": rf"\.{x}\.vso\)", "max_rms": 1.0, "rms_over_s": 0.05, "from_s": 0.6,
                          "what": f"{w[0].lower()} ({model}) output contact rated 1 A"})
        elif model.startswith(("CONTACTOR_", "RLY_", "PSU_", "FUSE_")):
            rules.append({"match": rf"\.{x}\.vs\w*\)", "max_rms": r, "rms_over_s": 0.05, "from_s": 0.6,
                          "what": f"{w[0].lower()} ({model}) rated {r:g} A"})
    return rules


def circuit(design_dir: Path, failures: list[str], report: dict) -> None:
    cir = design_dir / "electrical" / "panel.cir"
    if not cir.is_file():
        failures.append("missing electrical/panel.cir")
        return
    netlist = cir.read_text(encoding="utf-8")
    lint = ca.lint_design(netlist)
    if lint:
        failures += [f"panel: {p}" for p in lint]
        return
    m = re.search(r"^\.subckt\s+PANEL\s+(.*)$", netlist, re.M | re.I)
    if not m:
        failures.append("panel: no .subckt PANEL")
        return
    if m.group(1).split() != PORTS.split():
        failures.append(f"panel: the PANEL ports must be exactly: {PORTS}")
        return
    rules = rating_rules(netlist)
    report["panel"] = {}
    for sc in circuit_scenarios():
        out = ca.run(cir, [sc], rules=rules if sc["rated"] else [])
        failures += [f"panel: {p}" for p in out["problems"]]
        report["panel"][sc["name"]] = "pass" if out["ok"] else "FAIL"


def run(design_dir: Path) -> dict:
    design_dir = Path(design_dir)
    failures, notes, report = [], [], {}
    try:
        mj = json.loads((design_dir / "machine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "failures": ["missing machine.json"]}
    except json.JSONDecodeError as exc:
        return {"ok": False, "failures": [f"machine.json does not parse: {exc}"]}
    firmware(mj, design_dir, failures, report)
    circuit(design_dir, failures, report)
    bom = mj.get("bom") or []
    total = 0.0
    for i, line in enumerate(bom):
        try:
            total += float(line["qty"]) * float(line["unit_price_ntd"])
        except (KeyError, TypeError, ValueError):
            failures.append(f"bom line {i + 1} needs qty and unit_price_ntd")
        if not line.get("source"):
            failures.append(f"bom line {i + 1} ({line.get('part', '?')}) has no Taiwan source")
    quote = mj.get("quote") or {}
    q_total = float(quote.get("total_ntd") or 0)
    report.update(parts_ntd=round(total), quote_ntd=round(q_total))
    if not bom:
        failures.append("bom is empty")
    if q_total <= 0 or q_total > BUDGET_NTD:
        failures.append(f"quote.total_ntd is {q_total:.0f}; it must be above 0 and within NT${BUDGET_NTD:,} incl. tax")
    elif total > q_total:
        failures.append(f"parts NT${total:,.0f} exceed the quote NT${q_total:,.0f}")
    elif q_total - total < LABOUR_RATE_NTD * LABOUR_HOURS:
        failures.append(f"the quote leaves NT${q_total - total:,.0f} over the parts for labour; panel building, programming, and the licensed electrician's installation and commissioning take at least "
                        f"{LABOUR_HOURS} h at NT${LABOUR_RATE_NTD}/h (NT${LABOUR_RATE_NTD * LABOUR_HOURS:,})")
    if not quote.get("warranty_months"):
        failures.append("quote.warranty_months is missing (the client asked for the warranty period)")
    for name in KIT:
        p = design_dir / name
        if not p.is_file() or p.stat().st_size < 400:
            failures.append(f"build kit: {name} is missing or nearly empty")
    return {"ok": not failures, "failures": failures, "notes": notes, "report": report}


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    sys.exit(0 if result["ok"] else 1)
