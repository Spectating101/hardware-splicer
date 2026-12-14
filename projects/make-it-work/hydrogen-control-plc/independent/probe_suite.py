# Diagnostic probe: check() always returns measurements so run_independent prints them.
S = lambda load: [[1.0, f"SET LOAD {load}"], [2.0, "START"]]
SCENARIOS = [{"name": f"stop_at_{t}", "seconds": t + 90, "script": S(100) + [[float(t), "STOP"]]} for t in (90, 120, 150, 170, 190, 210)]
SCENARIOS += [{"name": "long_full_load", "seconds": 900, "script": S(100)},
              {"name": "long_low_load", "seconds": 900, "script": S(30)}]
def check(sc, log, panel):
    out = []
    ts = [r[0] for r in log]; ph = [r[3] for r in log]; po = [r[4] for r in log]; amps = [r[1] for r in log]
    pump = [bool(r[10]) for r in log]; lvl = [r[5] for r in log]
    stop = [t for t, c in sc["script"] if c == "STOP"]
    if stop:
        k = next(i for i, t in enumerate(ts) if t >= stop[0])
        out.append(f"at STOP: PH2={ph[k]:.2f} I={amps[k]:.0f}A; after: max PH2={max(ph[k:]):.2f} max PO2={max(po[k:]):.2f} "
                   f"max|dp|={max(abs(a-b) for a,b in zip(ph[k:],po[k:])):.3f}")
    # pump runs, merging off-gaps shorter than 1 s
    runs, start, last_on = [], None, None
    for t, p in zip(ts, pump):
        if p:
            if start is None or (last_on is not None and t - last_on > 1.0): 
                if start is not None: runs.append((start, last_on))
                start = t
            last_on = t
    if start is not None: runs.append((start, last_on))
    raw_max = 0; s0 = None
    for t, p in zip(ts, pump):
        if p and s0 is None: s0 = t
        if not p and s0 is not None: raw_max = max(raw_max, t - s0); s0 = None
    out.append(f"pump runs={len(runs)} longest(gaps<1s merged)={max((b-a for a,b in runs), default=0):.1f}s raw longest={raw_max:.1f}s "
               f"level min={min(lvl):.1f} max={max(lvl):.1f}")
    return out
