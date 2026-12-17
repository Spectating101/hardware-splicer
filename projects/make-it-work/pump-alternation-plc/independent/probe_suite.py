"""Measurement probes used to check the review's claims (not a pass/fail suite): pressure range, time under the
band and 60 s restart violations across set pressure and draw, and the peak when a full draw at 4.5 bar stops dead."""
SCENARIOS = [{"name": f"set{sp}_d{q}", "seconds": 300.0, "demand": [(0.0, q)], "script": [[1.0, f"SET P {sp}"]]}
             for sp in (2.0, 4.0, 4.5) for q in (1.0, 2.0, 5.5, 10.0)] + [
    {"name": "ceiling_45_full_then_shut", "seconds": 150.0, "demand": [(0.0, 16.0), (90.0, 0.0)], "script": [[0.5, "SET P 4.5"]]},
]


def check(sc, log, panel):
    if sc["name"].startswith("ceiling"):
        pk = max(log, key=lambda r: r[1])
        return [f"peak {pk[1]:.3f} bar at t={pk[0]:.2f}s"]
    sp = float(sc["script"][0][1].split()[-1]); lo = sp - 0.8
    under, run, worst, mn, mx = 0.0, 0.0, 0.0, 9.0, 0.0
    for r in log:
        if r[0] < 40:
            continue
        mn = min(mn, r[1]); mx = max(mx, r[1])
        if r[1] < lo:
            under += 0.02; run += 0.02; worst = max(worst, run)
        else:
            run = 0.0
    st, bad = {}, 0
    for a, b in zip(log, log[1:]):
        for i in range(3):
            if b[2][i] and not a[2][i]:
                if i in st and b[0] - st[i] < 60:
                    bad += 1
                st[i] = b[0]
    return [f"min {mn:.2f} max {mx:.2f}; under {lo:.1f} total {under:.1f}s longest {worst:.2f}s; 60s-violations {bad}"]
