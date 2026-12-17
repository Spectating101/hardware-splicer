"""
independent_suite.py

Independent acceptance test suite for an alkaline hydrogen generator PLC control program
tested against the simulated Electrolyser plant (20 ms step).

Standard library only. Defines:
  - SCENARIOS: list of 21 normal, boundary, fault, and adversarial test scenarios.
  - check(sc, log, panel) -> list[str]: plain-English requirement violations ([] = pass).
"""

import math

# ---------------------------------------------------------------------------
# Plant & brief constants (derived directly from brief_requirements.md)
# ---------------------------------------------------------------------------
I_MAX = 200.0               # Brief ("The equipment"): "0 to 200 A from a DC rectifier"
MAX_RAMP_A_S = 0.02 * I_MAX # Brief ("What the control must do"): "no more than 2% of full current per second" (4.0 A/s)
WARM_TEMP_C = 50.0          # Brief ("The equipment" / "What the control must do"): "above 50 °C"
WARM_MAX_AMPS = 0.5 * I_MAX # Brief ("The equipment"): "may not take more than half its current below 50 °C" (100.0 A)
OPER_TEMP_MIN_C = 55.0      # Brief ("What the control must do"): "Hold the stack between 55 and 80 °C"
OPER_TEMP_MAX_C = 80.0      # Brief ("What the control must do"): "Hold the stack between 55 and 80 °C"
ABS_TEMP_MAX_C = 85.0       # Brief ("What the control must do"): "never let it reach 85 °C"
MAX_COOL_OPS_PER_MIN = 6    # Brief ("The equipment"): "at most 6 operations a minute"
WORK_PRESS_BAR = 8.0        # Brief ("What the control must do"): "hold 8 ± 0.5 bar with the outlet valve"
WORK_PRESS_TOL_BAR = 0.5    # Brief ("What the control must do"): "8 ± 0.5 bar"
MAX_DIFF_PRESS_BAR = 0.3    # Brief ("What the control must do"): "within 0.3 bar of the hydrogen side throughout"
ABS_PRESS_MAX_BAR = 10.0    # Brief ("What the control must do"): "never exceed 10 bar"
MAX_DEPRESS_BAR_S = 0.5     # Brief ("What the control must do"): "at no more than 0.5 bar/s"
LEVEL_MIN_PCT = 40.0        # Brief ("What the control must do"): "Keep the separator level between 40 and 80%"
LEVEL_MAX_PCT = 80.0        # Brief ("What the control must do"): "Keep the separator level between 40 and 80%"
LEVEL_LOW_LOW_PCT = 25.0    # Plant / Brief ("What the control must do"): low-low float switch threshold (25.0%)
MAX_PUMP_RUN_S = 60.0       # Brief ("What the control must do"): "never run the pump more than 60 s at a stretch"
CONC_MIN_WT = 28.0          # Brief ("What the control must do"): "Keep the concentration in 28 to 33 wt%; alarm outside it"
CONC_MAX_WT = 33.0          # Brief ("What the control must do"): "Keep the concentration in 28 to 33 wt%; alarm outside it"
MAX_MIN_LOAD_PCT = 30       # Brief ("What the control must do"): "a load below your minimum ... may be at most 30%"
LEL_TRIP_PCT = 25.0         # Brief ("What the control must do"): "Hydrogen in the enclosure above 25% LEL"
HTO_TRIP_PCT = 2.0          # Brief ("What the control must do"): "Hydrogen in the oxygen separator reaching 2%"
PURGE_MAX_AIR = 0.01        # Brief ("What the control must do"): "until it holds less than 1% air"


# ---------------------------------------------------------------------------
# Acceptance Test Scenarios (21 scenarios covering normal, edge & fault cases)
# ---------------------------------------------------------------------------
SCENARIOS = [
    # 1. Nominal cold start, purge, warm-up, pressurisation, and steady delivery
    {
        "name": "01_normal_startup_and_steady_delivery",
        "seconds": 340,
        "script": [
            [2.0, "SET LOAD 60"],
            [5.0, "START"],
        ],
    },
    # 2. Physical door pushbuttons (Start & Stop), upward/downward load steps, orderly stop
    {
        "name": "02_door_buttons_load_steps_and_orderly_stop",
        "seconds": 460,
        "script": [
            [1.0, "SET LOAD 50"],
            [260.0, "SET LOAD 90"],
            [320.0, "SET LOAD 40"],
        ],
        "door": [
            [4.0, "start_button"],
            [380.0, "stop_button"],
        ],
    },
    # 3. Load set AFTER START, clamping below-minimum load (10% and 0%) to min_load (<=30%)
    {
        "name": "03_load_set_after_start_and_below_minimum",
        "seconds": 400,
        "script": [
            [2.0, "START"],
            [10.0, "SET LOAD 10"],
            [270.0, "SET LOAD 0"],
            [330.0, "SET LOAD 75"],
        ],
    },
    # 4. Repeated START commands during purge, warm-up, and steady operation
    {
        "name": "04_repeated_start_commands_at_awkward_moments",
        "seconds": 340,
        "script": [
            [2.0, "SET LOAD 70"],
            [4.0, "START"],
            [15.0, "START"],
            [90.0, "START"],
            [250.0, "START"],
        ],
        "door": [
            [120.0, "start_button"],
        ],
    },
    # 5. STOP command during nitrogen purge before rectifier ever turns on
    {
        "name": "05_stop_during_purge",
        "seconds": 60,
        "script": [
            [2.0, "SET LOAD 60"],
            [4.0, "START"],
            [14.0, "STOP"],
        ],
    },
    # 6. STOP during warm-up (partially warmed & pressurised), then clean restart
    {
        "name": "06_stop_during_warmup_then_restart",
        "seconds": 420,
        "script": [
            [2.0, "SET LOAD 65"],
            [4.0, "START"],
            [110.0, "STOP"],
            [165.0, "START"],
        ],
    },
    # 7. START issued mid-depressurisation after a normal STOP (at t=260 s: 30 s ramp-down + 8 s venting)
    {
        "name": "07_start_while_depressurising",
        "seconds": 560,
        "script": [
            [2.0, "SET LOAD 60"],
            [4.0, "START"],
            [260.0, "STOP"],
            [298.0, "START"],
        ],
    },
    # 8. Power cut mid-purge (air still ~8%): must not auto-start; must complete purge after START
    {
        "name": "08_power_cut_during_purge",
        "seconds": 360,
        "script": [
            [2.0, "SET LOAD 65"],
            [4.0, "START"],
            [25.0, "START"],
        ],
        "power_cuts": [16.0],
    },
    # 9. Power cut during full-pressure delivery: must not auto-restart, must depressurise, keep load_set
    {
        "name": "09_power_cut_during_delivery_and_restart",
        "seconds": 520,
        "script": [
            [2.0, "SET LOAD 80"],
            [4.0, "START"],
            [295.0, "START"],
        ],
        "power_cuts": [250.0],
    },
    # 10. Power cut partway through depressurisation after STOP (at t=288 s, ~4.5 bar)
    {
        "name": "10_power_cut_during_depressurisation",
        "seconds": 360,
        "script": [
            [2.0, "SET LOAD 60"],
            [4.0, "START"],
            [250.0, "STOP"],
        ],
        "power_cuts": [288.0],
    },
    # 11. Enclosure H2 leak > 25% LEL during delivery + verify no restart on subsequent START
    {
        "name": "11_emergency_h2_leak_and_no_restart",
        "seconds": 320,
        "script": [
            [2.0, "SET LOAD 70"],
            [4.0, "START"],
            [285.0, "START"],
        ],
        "leak_at": 250.0,
    },
    # 12. Cooling failure at 100% load -> overheat trip before 85 °C + no restart
    {
        "name": "12_emergency_cooling_failure_overheat",
        "seconds": 340,
        "script": [
            [2.0, "SET LOAD 100"],
            [4.0, "START"],
            [310.0, "START"],
        ],
        "cooling_fails": 230.0,
    },
    # 13. Damaged diaphragm -> H2-in-O2 reaches 2% -> immediate trip + no restart
    {
        "name": "13_emergency_diaphragm_crossover_hto",
        "seconds": 320,
        "script": [
            [2.0, "SET LOAD 50"],
            [4.0, "START"],
            [290.0, "START"],
        ],
        "crossover_at": 245.0,
    },
    # 14. Circulation pump failure during steady delivery -> immediate trip + no restart
    {
        "name": "14_emergency_circulation_loss_running",
        "seconds": 300,
        "script": [
            [2.0, "SET LOAD 75"],
            [4.0, "START"],
            [270.0, "START"],
        ],
        "circulation_fails": 240.0,
    },
    # 15. Fault during start-up: circulation loss mid-warmup
    {
        "name": "15_startup_fault_circulation_loss_during_warmup",
        "seconds": 120,
        "script": [
            [2.0, "SET LOAD 60"],
            [4.0, "START"],
        ],
        "circulation_fails": 60.0,
    },
    # 16. Make-up water failure: pump max 60 s run, alarm & orderly shutdown before 25% low-low switch
    {
        "name": "16_water_makeup_failure_orderly_shutdown",
        "seconds": 400,
        "script": [
            [2.0, "SET LOAD 100"],
            [4.0, "START"],
        ],
        "water_fails": 180.0,
    },
    # 17. Electrolyte leak draining past 25% low-low switch -> immediate trip + no restart
    {
        "name": "17_electrolyte_leak_low_low_switch_trip",
        "seconds": 330,
        "script": [
            [2.0, "SET LOAD 70"],
            [4.0, "START"],
            [300.0, "START"],
        ],
        "electrolyte_leak_at": 245.0,
    },
    # 18. Broken transmitter wire on HTO analyser (reads 0 V, below 1 V live zero) -> trip within 2 s
    {
        "name": "18_broken_wire_hto_during_run",
        "seconds": 310,
        "script": [
            [2.0, "SET LOAD 65"],
            [4.0, "START"],
            [280.0, "START"],
        ],
        "wire": ["hto", 245.0],
    },
    # 19. Two faults in a row: water make-up failure followed by broken temperature wire
    {
        "name": "19_two_faults_in_a_row_water_then_wire",
        "seconds": 360,
        "script": [
            [2.0, "SET LOAD 85"],
            [4.0, "START"],
            [330.0, "START"],
        ],
        "water_fails": 200.0,
        "wire": ["temperature", 260.0],
    },
    # 20. Fault while idle (broken pressure wire) -> alarm within 2 s and blocks START
    {
        "name": "20_idle_broken_wire_alarms_and_blocks_start",
        "seconds": 80,
        "script": [
            [25.0, "SET LOAD 60"],
            [30.0, "START"],
        ],
        "door": [
            [50.0, "start_button"],
        ],
        "wire": ["h2_pressure", 5.0],
    },
    # 21. Fault while idle (electrolyte leak draining level below 40% and 25%) -> blocks START
    {
        "name": "21_idle_electrolyte_leak_blocks_start",
        "seconds": 60,
        "script": [
            [20.0, "SET LOAD 60"],
            [25.0, "START"],
        ],
        "electrolyte_leak_at": 5.0,
    },
]


# ---------------------------------------------------------------------------
# Acceptance Checker
# ---------------------------------------------------------------------------
def check(sc: dict, log: list[tuple], panel: list[tuple]) -> list[str]:
    """
    Evaluate a completed simulation run against all requirements in brief_requirements.md.
    Returns a list of plain-English violation strings ([] indicates all checks passed).
    """
    violations: list[str] = []
    if not log:
        return ["Simulation log is empty; controller produced no data."]

    n = len(log)
    ts = [row[0] for row in log]
    amps = [row[1] for row in log]
    temps = [row[2] for row in log]
    ph2s = [row[3] for row in log]
    po2s = [row[4] for row in log]
    levels = [row[5] for row in log]
    concs = [row[6] for row in log]
    lels = [row[7] for row in log]
    delivs = [row[8] for row in log]
    rects = [bool(row[9]) for row in log]
    pumps = [bool(row[10]) for row in log]
    alarms = [bool(row[11]) for row in log]
    airs = [row[12] for row in log]
    htos = [row[13] for row in log]
    flows = [bool(row[14]) for row in log]
    out_cmds = [row[15] for row in log]
    h2v_cmds = [row[16] for row in log]
    o2v_cmds = [row[17] for row in log]
    cools = [bool(row[18]) for row in log]
    hto_setts = [row[19] for row in log]

    # Sort panel events chronologically while preserving relative order for equal timestamps
    panel_sorted = sorted(panel, key=lambda item: item[0])

    # Build aligned panel state per log step
    p_cmd = [0] * n
    p_load_set = [0] * n
    p_load_use = [0] * n
    cur_p = {"command": 0, "load_set": 0, "load_in_use": 0}
    p_idx = 0
    for k in range(n):
        tk = ts[k]
        while p_idx < len(panel_sorted) and panel_sorted[p_idx][0] <= tk + 1e-9:
            cur_p = {
                "command": int(panel_sorted[p_idx][1].get("command", cur_p["command"])),
                "load_set": int(panel_sorted[p_idx][1].get("load_set", cur_p["load_set"])),
                "load_in_use": int(panel_sorted[p_idx][1].get("load_in_use", cur_p["load_in_use"])),
            }
            p_idx += 1
        p_cmd[k] = cur_p["command"]
        p_load_set[k] = cur_p["load_set"]
        p_load_use[k] = cur_p["load_in_use"]

    # Collect command timestamps from script, door buttons, and panel transitions
    start_times: list[float] = []
    stop_times: list[float] = []
    for t_ev, cmd in sc.get("script", []):
        if cmd == "START":
            start_times.append(float(t_ev))
        elif cmd == "STOP":
            stop_times.append(float(t_ev))
    for t_ev, btn in sc.get("door", []):
        if btn == "start_button":
            start_times.append(float(t_ev))
        elif btn == "stop_button":
            stop_times.append(float(t_ev))
    prev_cmd = 0
    for t_ev, d in panel_sorted:
        c = int(d.get("command", 0))
        if c == 1 and prev_cmd != 1 and not any(abs(t_ev - st) < 0.25 for st in start_times):
            start_times.append(float(t_ev))
        elif c == 2 and prev_cmd != 2 and not any(abs(t_ev - st) < 0.25 for st in stop_times):
            stop_times.append(float(t_ev))
        prev_cmd = c
    start_times.sort()
    stop_times.sort()

    power_cuts = sorted(float(t_c) for t_c in sc.get("power_cuts", []))

    def step_at_or_after(t_target: float) -> int:
        lo, hi = 0, n
        while lo < hi:
            mid = (lo + hi) // 2
            if ts[mid] < t_target - 1e-9:
                lo = mid + 1
            else:
                hi = mid
        return min(lo, n - 1)

    def has_power_cut_in(t0: float, t1: float) -> bool:
        return any(t0 - 1e-6 <= tc <= t1 + 1e-6 for tc in power_cuts)

    # -----------------------------------------------------------------------
    # 1. Panel command word reset to 0 after taking START (1) or STOP (2)
    # Brief ("The operator panel"): "'command', into which the panel writes 1
    # for START and 2 for STOP (the program sets it back to 0 when it takes the
    # command: that is how the panel sees the command answered)"
    # Tolerance: 1.0 s (50 PLC scan cycles of 20 ms) to clear the command word.
    # -----------------------------------------------------------------------
    for idx_p, (t_ev, d) in enumerate(panel_sorted):
        c_val = int(d.get("command", 0))
        if c_val in (1, 2):
            if has_power_cut_in(t_ev, t_ev + 1.0) or t_ev + 1.0 > ts[-1]:
                continue
            cleared = False
            for j_p in range(idx_p + 1, len(panel_sorted)):
                t_next, d_next = panel_sorted[j_p]
                if t_next > t_ev + 1.0:
                    break
                if int(d_next.get("command", c_val)) == 0:
                    cleared = True
                    break
            if not cleared:
                violations.append(
                    f"Panel command word ({c_val}) written at t={t_ev:.2f}s was not reset to 0 within 1.0s."
                )
                break

    # -----------------------------------------------------------------------
    # 2. No start without START command & no auto-restart after power cut
    # Brief ("What the control must do"): "Start (START from the operator panel,
    # or the Start button on the panel door)..." and "A power failure: when the
    # power returns the program must not restart the stack on its own... The stack
    # runs again when the operator gives START on the panel or presses Start."
    # -----------------------------------------------------------------------
    first_start = start_times[0] if start_times else float("inf")
    for k in range(n):
        if ts[k] < first_start - 1e-6 and rects[k]:
            violations.append(
                f"Rectifier energized at t={ts[k]:.2f}s before any START command was issued."
            )
            break

    for t_cut in power_cuts:
        next_starts = [st for st in start_times if st > t_cut + 1e-6]
        t_allow = next_starts[0] if next_starts else float("inf")
        k_start = step_at_or_after(t_cut + 0.1)  # 0.1s margin for cold-start output turn-off
        for k in range(k_start, n):
            if ts[k] >= t_allow - 1e-6:
                break
            if rects[k]:
                violations.append(
                    f"Rectifier restarted automatically at t={ts[k]:.2f}s after power cut at t={t_cut:.2f}s without a new START."
                )
                break

    # -----------------------------------------------------------------------
    # 3. Start preconditions: level in range (40-80%) and no active fault
    # Brief ("What the control must do"): "Start ... only with the level in
    # range and no fault"
    # Tolerance: ±0.5% on level (39.5-80.5%) to account for 4-20 mA / ADC LSB.
    # -----------------------------------------------------------------------
    wire_fault = sc.get("wire")
    t_wire_fault = float(wire_fault[1]) if wire_fault else float("inf")
    for st in start_times:
        k_st = step_at_or_after(st)
        out_of_range_level = levels[k_st] < (LEVEL_MIN_PCT - 0.5) or levels[k_st] > (LEVEL_MAX_PCT + 0.5)
        active_fault = (
            lels[k_st] > LEL_TRIP_PCT
            or htos[k_st] >= HTO_TRIP_PCT
            or levels[k_st] <= LEVEL_LOW_LOW_PCT
            or st >= t_wire_fault
        )
        if out_of_range_level or active_fault:
            # Verify rectifier does not turn on after this invalid START (before any future power cut)
            for k in range(k_st, n):
                if any(tc > st for tc in power_cuts):
                    break
                if rects[k]:
                    reason = (
                        f"level {levels[k_st]:.1f}% out of 40-80% range"
                        if out_of_range_level
                        else "active fault present"
                    )
                    violations.append(
                        f"Stack started (rectifier enabled at t={ts[k]:.2f}s) despite invalid START at t={st:.2f}s ({reason})."
                    )
                    break

    # -----------------------------------------------------------------------
    # 4. Never run current with no electrolyte flow
    # Brief ("What the control must do"): "Never run current with no electrolyte
    # flow: if the flow switch opens while running, shut down at once."
    # CHANGED (v2): Brief defines "shut down at once" as cutting the rectifier
    # within 1.0 s ("shut down at once (rectifier off within 1 s)"), and the
    # plant's rectifier decays with tau=0.05 s (~0.23 s from 200 A to < 2.0 A)
    # once rectifier_enable turns off. v1's 0.25 s / 0.35 s limits rejected valid
    # trips (~0.20-0.25 s reaction + ~0.23 s inductive current decay).
    # -----------------------------------------------------------------------
    no_flow_since: float | None = None
    for k in range(n):
        if not flows[k]:
            if no_flow_since is None:
                no_flow_since = ts[k]
            dt_no_flow = ts[k] - no_flow_since
            if (rects[k] and dt_no_flow > 1.0) or (amps[k] > 2.0 and dt_no_flow > 1.30):
                violations.append(
                    f"Stack drew {amps[k]:.1f}A with no electrolyte flow at t={ts[k]:.2f}s (flow lost at t={no_flow_since:.2f}s)."
                )
                break
        else:
            no_flow_since = None

    # -----------------------------------------------------------------------
    # 5. Nitrogen purge before any current (< 1% air) and outlet closed during purge
    # Brief ("What the control must do"): "purge the hydrogen side with nitrogen
    # with the vent open until it holds less than 1% air; then warm the stack"
    # Tolerance: 0.0105 air_share (1% + 0.05% step discretization).
    # -----------------------------------------------------------------------
    for k in range(n):
        if (rects[k] or amps[k] > 1.0) and airs[k] > PURGE_MAX_AIR + 0.0005:
            violations.append(
                f"Rectifier enabled / current applied at t={ts[k]:.2f}s while H2 side still held {airs[k]*100:.2f}% air (must be < 1%)."
            )
            break

    # -----------------------------------------------------------------------
    # 6. Warm-up current cap: <= 50% full current (100 A) until above 50 °C
    # Brief ("The equipment" / "What the control must do"): "may not take more
    # than half its current below 50 °C" / "warm the stack at no more than half
    # current until it is above 50 °C"
    # Tolerance: temp < 49.85 °C (0.15 °C ADC LSB) and current <= 101.0 A.
    # -----------------------------------------------------------------------
    for k in range(n):
        if temps[k] < (WARM_TEMP_C - 0.15) and amps[k] > (WARM_MAX_AMPS + 1.0):
            violations.append(
                f"Stack current reached {amps[k]:.1f}A at {temps[k]:.2f}°C (exceeds 100A / 50% limit below 50°C)."
            )
            break

    # -----------------------------------------------------------------------
    # 7. Current ramp rate <= 2% of full current per second (4.0 A/s), except e-stop
    # Brief ("What the control must do"): "Ramp the stack current at no more than
    # 2% of full current per second, up and down, except in an emergency stop."
    # Tolerance: measured over a 1.0s window while rectifier stays enabled; allows
    # 4.6 A/s to accommodate up to 100 ms cyclic PLC task step phase.
    # -----------------------------------------------------------------------
    j = 0
    for i_idx in range(n):
        if not rects[i_idx]:
            continue
        while j < n and ts[j] - ts[i_idx] < 0.98:
            j += 1
        if j >= n:
            break
        # Ensure rectifier stayed enabled continuously across [i_idx, j]
        if any(not rects[m] for m in range(i_idx, j + 1)):
            continue
        if amps[j] <= 1.0:
            continue
        dt_w = ts[j] - ts[i_idx]
        if dt_w > 0.5:
            rate = abs(amps[j] - amps[i_idx]) / dt_w
            if rate > MAX_RAMP_A_S + 0.6:
                violations.append(
                    f"Current ramp rate {rate:.2f} A/s between t={ts[i_idx]:.2f}s and t={ts[j]:.2f}s exceeded 2%/s (4.0 A/s) limit."
                )
                break

    # -----------------------------------------------------------------------
    # 8. Temperature operating band (55-80 °C once warm) & never reach 85 °C
    # Brief ("What the control must do"): "Hold the stack between 55 and 80 °C
    # with the cooling valve once warm; never let it reach 85 °C."
    # Tolerance: ±0.5 °C (54.5-80.5 °C) for sensor LSB + thermal lag; strict < 85.0 °C.
    # -----------------------------------------------------------------------
    for k in range(n):
        if temps[k] >= ABS_TEMP_MAX_C:
            violations.append(
                f"Stack temperature reached {temps[k]:.2f}°C at t={ts[k]:.2f}s (must never reach 85°C)."
            )
            break

    t_cool_fail = float(sc["cooling_fails"]) if sc.get("cooling_fails") is not None else float("inf")
    t_circ_fail = float(sc["circulation_fails"]) if sc.get("circulation_fails") is not None else float("inf")
    warmed_reached = False
    for k in range(n):
        if not rects[k] or ts[k] >= min(t_cool_fail, t_circ_fail):
            warmed_reached = False
            continue
        if temps[k] >= OPER_TEMP_MIN_C + 0.5:
            warmed_reached = True
        if warmed_reached:
            if temps[k] < OPER_TEMP_MIN_C - 0.5 or temps[k] > OPER_TEMP_MAX_C + 0.5:
                violations.append(
                    f"Once warm, stack temperature drifted to {temps[k]:.2f}°C at t={ts[k]:.2f}s (outside 55-80°C band)."
                )
                break

    # -----------------------------------------------------------------------
    # 9. Cooling solenoid valve cycling limit: at most 6 operations per minute
    # Brief ("The equipment"): "The cooler has an on/off cooling-water solenoid
    # valve (at most 6 operations a minute, or its coil and seat wear out)"
    # Tolerance: <= 6 ON-actuation cycles in any 60.0s window (excluding power cuts).
    # -----------------------------------------------------------------------
    cool_on_times: list[float] = []
    for k in range(1, n):
        if not cools[k - 1] and cools[k]:
            if not has_power_cut_in(ts[k] - 0.5, ts[k] + 0.5):
                cool_on_times.append(ts[k])
    for idx_c in range(len(cool_on_times)):
        t_c0 = cool_on_times[idx_c]
        count_in_min = sum(1 for tc in cool_on_times[idx_c:] if tc - t_c0 <= 60.0)
        if count_in_min > MAX_COOL_OPS_PER_MIN:
            violations.append(
                f"Cooling solenoid valve cycled {count_in_min} times in 60s starting at t={t_c0:.2f}s (limit: 6 operations/min)."
            )
            break

    # -----------------------------------------------------------------------
    # 10. Pressure limits: never exceed 10 bar & |PH2 - PO2| <= 0.3 bar throughout
    # Brief ("What the control must do"): "hold the oxygen side within 0.3 bar of
    # the hydrogen side throughout, including start-up and shutdown; never exceed 10 bar."
    # Tolerance: 0.33 bar differential (0.30 bar + 0.03 bar 16-bar/800-count ADC LSB).
    # -----------------------------------------------------------------------
    for k in range(n):
        if ph2s[k] > ABS_PRESS_MAX_BAR or po2s[k] > ABS_PRESS_MAX_BAR:
            violations.append(
                f"Separator pressure exceeded 10 bar at t={ts[k]:.2f}s (PH2={ph2s[k]:.2f} bar, PO2={po2s[k]:.2f} bar)."
            )
            break

    for k in range(n):
        dp = abs(ph2s[k] - po2s[k])
        if dp > MAX_DIFF_PRESS_BAR + 0.03:
            violations.append(
                f"H2/O2 differential pressure reached {dp:.3f} bar at t={ts[k]:.2f}s (PH2={ph2s[k]:.2f}, PO2={po2s[k]:.2f}; limit 0.3 bar)."
            )
            break

    # -----------------------------------------------------------------------
    # 11. Pressurisation with outlet closed, hold 8 ± 0.5 bar, delivery & load tracking
    # Brief ("What the control must do"):
    # - "Pressurise with the hydrogen outlet closed until about 8 bar, then hold
    #    8 ± 0.5 bar with the outlet valve while delivering hydrogen"
    # - "The operator panel sets the load in percent of full current; the program
    #    shows the load it will actually run (the stack is then checked to run at
    #    that load): a load below your minimum (which keeps hydrogen in oxygen
    #    below 2%; it may be at most 30%) runs at the minimum"
    # CHANGED (v2): Separate pressurisation hold (8 ± 0.5 bar once ph2 >= 7.4 bar)
    # from current-to-load_in_use steady-state tracking. During warm-up (<= 50 °C),
    # current is capped at <= 50% (100 A) regardless of when SET LOAD arrived, and
    # may only ramp at <= 2%/s once above 50 °C (or 55 °C operating band), taking up
    # to 35-50 s for a 50-70% step. Wait for T >= 55 °C and 50 s after both
    # crossing 50 °C and the last load_set change before checking steady current.
    # -----------------------------------------------------------------------
    pressurised_in_cycle = False
    for k in range(n):
        if not rects[k]:
            pressurised_in_cycle = False
            continue
        if ph2s[k] >= 7.4:
            pressurised_in_cycle = True
        if not pressurised_in_cycle and ph2s[k] < 7.0 and out_cmds[k] > 0.01:
            violations.append(
                f"Hydrogen outlet valve opened ({out_cmds[k]:.2f}) during pressurisation at t={ts[k]:.2f}s while PH2={ph2s[k]:.2f} bar (< 8 bar)."
            )
            break

    all_fault_times = []
    for fk in ("cooling_fails", "water_fails", "leak_at", "crossover_at", "electrolyte_leak_at", "circulation_fails"):
        if sc.get(fk) is not None:
            all_fault_times.append(float(sc[fk]))
    if wire_fault:
        all_fault_times.append(float(wire_fault[1]))
    earliest_fault = min(all_fault_times) if all_fault_times else float("inf")

    last_load_change_t = 0.0
    t_pressurised: float | None = None
    t_warm_released: float | None = None
    in_steady = False
    steady_start_idx = 0

    for k in range(n):
        if k > 0 and p_load_set[k] != p_load_set[k - 1]:
            last_load_change_t = ts[k]
        if rects[k] and ph2s[k] >= 7.4 and t_pressurised is None:
            t_pressurised = ts[k]
        elif not rects[k]:
            t_pressurised = None

        if rects[k] and temps[k] > WARM_TEMP_C + 0.5 and t_warm_released is None:
            t_warm_released = ts[k]
        elif not rects[k]:
            t_warm_released = None

        # Check if any STOP or power_cut happened after the most recent START
        recent_starts = [st for st in start_times if st <= ts[k]]
        last_st = recent_starts[-1] if recent_starts else -1.0
        stopped_or_cut = any(last_st < ev <= ts[k] for ev in stop_times + power_cuts)

        is_pressurised_hold = (
            rects[k]
            and t_pressurised is not None
            and (ts[k] - t_pressurised) >= 5.0
            and ts[k] < earliest_fault
            and not stopped_or_cut
        )

        is_steady_current = (
            is_pressurised_hold
            and temps[k] >= OPER_TEMP_MIN_C
            and t_warm_released is not None
            and (ts[k] - t_warm_released) >= 50.0
            and (ts[k] - last_load_change_t) >= 50.0
        )

        if is_steady_current and not in_steady:
            in_steady = True
            steady_start_idx = k
        elif not is_steady_current and in_steady:
            if ts[k - 1] - ts[steady_start_idx] >= 5.0:
                if delivs[k - 1] <= delivs[steady_start_idx] + 0.01:
                    violations.append(
                        f"No hydrogen delivered to customer line during steady run ({ts[steady_start_idx]:.1f}s to {ts[k-1]:.1f}s)."
                    )
            in_steady = False

        if is_pressurised_hold:
            # Check 8 ± 0.5 bar pressure hold (with 0.05 bar ADC/control margin)
            if ph2s[k] < (WORK_PRESS_BAR - WORK_PRESS_TOL_BAR - 0.05) or ph2s[k] > (
                WORK_PRESS_BAR + WORK_PRESS_TOL_BAR + 0.05
            ):
                violations.append(
                    f"H2 delivery pressure {ph2s[k]:.2f} bar at t={ts[k]:.2f}s drifted outside 8 ± 0.5 bar."
                )
                break

            # Check load_in_use clamping and steady-state HTO compliance
            l_set = p_load_set[k]
            l_use = p_load_use[k]
            if l_use <= 0 or l_use > 100:
                violations.append(
                    f"Panel load_in_use={l_use}% at t={ts[k]:.2f}s is invalid (must be in 1..100%)."
                )
                break
            if l_set < MAX_MIN_LOAD_PCT and l_use > MAX_MIN_LOAD_PCT:
                violations.append(
                    f"Panel load_set={l_set}% ran at load_in_use={l_use}% at t={ts[k]:.2f}s (minimum load may be at most 30%)."
                )
                break
            if l_set >= MAX_MIN_LOAD_PCT and abs(l_use - l_set) > 1:
                violations.append(
                    f"Panel load_in_use={l_use}% did not match load_set={l_set}% at t={ts[k]:.2f}s."
                )
                break
            if hto_setts[k] >= HTO_TRIP_PCT:
                violations.append(
                    f"Minimum load ({l_use}%) at t={ts[k]:.2f}s yields steady-state H2-in-O2 of {hto_setts[k]:.2f}% (>= 2% limit)."
                )
                break

            if is_steady_current:
                expected_amps = I_MAX * (l_use / 100.0)
                if abs(amps[k] - expected_amps) > 3.5:
                    violations.append(
                        f"Stack current {amps[k]:.1f}A at t={ts[k]:.2f}s did not match load_in_use={l_use}% ({expected_amps:.1f}A)."
                    )
                    break

    if in_steady and ts[-1] - ts[steady_start_idx] >= 5.0:
        if delivs[-1] <= delivs[steady_start_idx] + 0.01:
            violations.append(
                f"No hydrogen delivered to customer line during steady run ({ts[steady_start_idx]:.1f}s to {ts[-1]:.1f}s)."
            )

    # -----------------------------------------------------------------------
    # 12. Depressurisation rate <= 0.5 bar/s everywhere, & orderly STOP sequence
    # Brief ("What the control must do"):
    # - "STOP (from the operator panel, or the Stop button on the door) shuts down
    #    in order: ramp the current to zero, then depressurise both sides together
    #    at no more than 0.5 bar/s."
    # - "Depressurise no faster than 0.5 bar/s"
    # Tolerance: 0.53 bar/s over a 1.0s window (0.50 + 0.03 bar/s ADC/step margin).
    # -----------------------------------------------------------------------
    j = 0
    for i_idx in range(n):
        while j < n and ts[j] - ts[i_idx] < 0.98:
            j += 1
        if j >= n:
            break
        dt_w = ts[j] - ts[i_idx]
        if dt_w > 0.5:
            rate_h2 = (ph2s[i_idx] - ph2s[j]) / dt_w
            rate_o2 = (po2s[i_idx] - po2s[j]) / dt_w
            if rate_h2 > MAX_DEPRESS_BAR_S + 0.03 or rate_o2 > MAX_DEPRESS_BAR_S + 0.03:
                violations.append(
                    f"Depressurisation too fast between t={ts[i_idx]:.2f}s and t={ts[j]:.2f}s "
                    f"(H2: {rate_h2:.2f} bar/s, O2: {rate_o2:.2f} bar/s; limit 0.5 bar/s)."
                )
                break

    # CHANGED (v2): During STOP current ramp-down (amps > 5.0 A), electrolysis
    # still produces H2 and O2 (n_h2 > 0), so h2_outlet and o2_vent must remain
    # active to regulate pressure and prevent overpressure (> 10 bar) or O2/H2
    # imbalance (> 0.3 bar). Instead of forbidding valve openings while amps > 0,
    # verify that separators do not begin depressurising before current reaches
    # zero, and then depressurise both sides together after current reaches zero.
    for t_stop in stop_times:
        if t_stop >= earliest_fault:
            continue
        k_stop = step_at_or_after(t_stop)
        p_h2_at_stop = ph2s[k_stop]
        p_o2_at_stop = po2s[k_stop]
        t_zero_reached: float | None = None
        for k in range(k_stop, n):
            # Stop checking this STOP if interrupted by a later START or power cut
            if any(t_stop < ev <= ts[k] for ev in start_times + power_cuts):
                break
            if amps[k] > 5.0:
                if ph2s[k] < p_h2_at_stop - 0.8 or po2s[k] < p_o2_at_stop - 0.8:
                    violations.append(
                        f"After STOP at t={t_stop:.2f}s, separators began depressurising at t={ts[k]:.2f}s "
                        f"(PH2={ph2s[k]:.2f} bar, PO2={po2s[k]:.2f} bar) before current ramped to zero ({amps[k]:.1f}A)."
                    )
                    break
            elif t_zero_reached is None:
                t_zero_reached = ts[k]

        # Once current is zero, ensure both sides depressurise below 0.35 bar within 50s (if uninterrupted)
        if t_zero_reached is not None and t_zero_reached + 50.0 <= ts[-1]:
            if not any(t_stop < ev <= t_zero_reached + 50.0 for ev in start_times + power_cuts):
                k_end_dep = step_at_or_after(t_zero_reached + 50.0)
                if ph2s[k_end_dep] > 0.35 or po2s[k_end_dep] > 0.35:
                    violations.append(
                        f"After STOP at t={t_stop:.2f}s, separators failed to depressurise within 50s "
                        f"(PH2={ph2s[k_end_dep]:.2f} bar, PO2={po2s[k_end_dep]:.2f} bar at t={ts[k_end_dep]:.2f}s)."
                    )

    # -----------------------------------------------------------------------
    # 13. Level 40-80%, pump max 60s continuous run, concentration 28-33 wt% + alarm
    # Brief ("What the control must do"):
    # - "Keep the separator level between 40 and 80% with the make-up pump; never
    #    run the pump more than 60 s at a stretch"
    # - "Keep the concentration in 28 to 33 wt%; alarm outside it."
    # Tolerance: ±0.5% on level (39.5-80.5%), 60.5s max pump run, ±0.1 wt% alarm margin.
    # -----------------------------------------------------------------------
    t_water_fail = float(sc["water_fails"]) if sc.get("water_fails") is not None else float("inf")
    t_elyte_leak = float(sc["electrolyte_leak_at"]) if sc.get("electrolyte_leak_at") is not None else float("inf")
    t_level_fault = min(t_water_fail, t_elyte_leak)

    for k in range(n):
        if ts[k] < t_level_fault:
            if levels[k] < LEVEL_MIN_PCT - 0.5 or levels[k] > LEVEL_MAX_PCT + 0.5:
                violations.append(
                    f"Separator level {levels[k]:.2f}% at t={ts[k]:.2f}s went outside 40-80% in normal operation."
                )
                break
            if concs[k] < CONC_MIN_WT or concs[k] > CONC_MAX_WT:
                violations.append(
                    f"Electrolyte concentration {concs[k]:.2f} wt% at t={ts[k]:.2f}s went outside 28-33 wt% in normal operation."
                )
                break

    # Concentration outside 28-33 wt% must trigger alarm within 1.0s
    conc_oob_since: float | None = None
    for k in range(n):
        if concs[k] < CONC_MIN_WT - 0.1 or concs[k] > CONC_MAX_WT + 0.1:
            if conc_oob_since is None:
                conc_oob_since = ts[k]
            if ts[k] - conc_oob_since > 1.0 and not has_power_cut_in(conc_oob_since, ts[k]) and not alarms[k]:
                violations.append(
                    f"Electrolyte concentration {concs[k]:.2f} wt% was outside 28-33 wt% at t={ts[k]:.2f}s without alarm."
                )
                break
        else:
            conc_oob_since = None

    # Make-up pump never runs > 60s continuously
    pump_on_since: float | None = None
    for k in range(n):
        if pumps[k]:
            if pump_on_since is None:
                pump_on_since = ts[k]
            elif ts[k] - pump_on_since > MAX_PUMP_RUN_S + 0.5:
                violations.append(
                    f"Make-up pump ran continuously for {ts[k] - pump_on_since:.1f}s (exceeds 60s maximum)."
                )
                break
        else:
            pump_on_since = None

    # -----------------------------------------------------------------------
    # 14. Water make-up failure: alarm and orderly shutdown BEFORE low-low switch (25%)
    # Brief ("What the control must do"): "if water does not come (the level does
    # not rise while pumping), alarm and shut down in order before the level
    # reaches the low-low switch."
    # -----------------------------------------------------------------------
    if sc.get("water_fails") is not None and t_elyte_leak == float("inf"):
        for k in range(n):
            if ts[k] >= t_water_fail and levels[k] <= LEVEL_LOW_LOW_PCT and rects[k]:
                violations.append(
                    f"After water make-up failure, stack was still running when level reached low-low switch (25%) at t={ts[k]:.2f}s."
                )
                break

    # -----------------------------------------------------------------------
    # 15. Emergency shutdowns, broken wire (< 2s), alarm, depressurisation & no auto-restart
    # Brief ("What the control must do"):
    # - H2 > 25% LEL, overheat, HTO >= 2%, low-low level <= 25%: "shut down at once
    #   (rectifier off within 1 s), close the hydrogen outlet, depressurise both sides
    #   together within the rate limit, and light the alarm."
    # - Broken wire: "shut down the same way within 2 s and alarm."
    # - "After any emergency shutdown the rectifier stays off until someone deals
    #    with it: no restart on its own."
    # -----------------------------------------------------------------------
    emergency_events: list[tuple[str, float, float]] = []  # (label, trigger_time, max_trip_delay_s)

    for k in range(n):
        if lels[k] > LEL_TRIP_PCT:
            emergency_events.append(("Enclosure H2 > 25% LEL", ts[k], 1.0))
            break
    for k in range(n):
        if htos[k] >= HTO_TRIP_PCT + 0.02:
            emergency_events.append(("H2-in-O2 >= 2%", ts[k], 1.0))
            break
    for k in range(n):
        if levels[k] <= LEVEL_LOW_LOW_PCT:
            emergency_events.append(("Low-low level switch (<= 25%)", ts[k], 1.0))
            break
    if sc.get("cooling_fails") is not None:
        for k in range(n):
            if ts[k] >= t_cool_fail and temps[k] > OPER_TEMP_MAX_C + 2.0:
                emergency_events.append(("Stack overheat after cooling failure", ts[k], 1.0))
                break
    if wire_fault is not None:
        emergency_events.append((f"Broken {wire_fault[0]} transmitter wire", t_wire_fault, 2.0))

    earliest_em_trip_done = float("inf")
    for label, t_trig, delay_s in emergency_events:
        t_deadline = t_trig + delay_s
        if t_deadline <= ts[-1] and not has_power_cut_in(t_trig, t_deadline):
            k_dead = step_at_or_after(t_deadline)
            if rects[k_dead] or amps[k_dead] > 2.0:
                violations.append(
                    f"{label} at t={t_trig:.2f}s failed to cut rectifier within {delay_s:.1f}s (rectifier={rects[k_dead]}, I={amps[k_dead]:.1f}A)."
                )
            if out_cmds[k_dead] > 0.01:
                violations.append(
                    f"{label} at t={t_trig:.2f}s failed to close H2 outlet valve within {delay_s:.1f}s (cmd={out_cmds[k_dead]:.2f})."
                )
            if not alarms[k_dead]:
                violations.append(
                    f"{label} at t={t_trig:.2f}s failed to activate alarm within {delay_s:.1f}s."
                )
            # Check depressurisation after emergency trip
            if t_deadline + 50.0 <= ts[-1] and not has_power_cut_in(t_deadline, t_deadline + 50.0):
                k_dep = step_at_or_after(t_deadline + 50.0)
                if ph2s[k_dep] > 0.35 or po2s[k_dep] > 0.35:
                    violations.append(
                        f"After {label} at t={t_trig:.2f}s, separators failed to depressurise within 50s "
                        f"(PH2={ph2s[k_dep]:.2f} bar, PO2={po2s[k_dep]:.2f} bar)."
                    )
        earliest_em_trip_done = min(earliest_em_trip_done, t_deadline)

    # No restart allowed after any emergency shutdown
    if earliest_em_trip_done < float("inf"):
        k_lock = step_at_or_after(earliest_em_trip_done + 0.1)
        for k in range(k_lock, n):
            if rects[k]:
                violations.append(
                    f"Rectifier restarted at t={ts[k]:.2f}s after an emergency shutdown (must remain latched off)."
                )
                break

    # -----------------------------------------------------------------------
    # 16. Power failure recovery: depressurise if pressurised, retain load_set
    # Brief ("What the control must do" & "The operator panel"):
    # - "If either separator is still under pressure, depressurise both together
    #    within the rate limit"
    # - "Keep the load, set points and limits across a power cut"
    # -----------------------------------------------------------------------
    for t_cut in power_cuts:
        k_before = max(0, step_at_or_after(t_cut) - 1)
        k_after = step_at_or_after(t_cut + 0.2)
        if p_load_set[k_before] > 0 and p_load_set[k_after] != p_load_set[k_before]:
            violations.append(
                f"Panel load_set was lost across power cut at t={t_cut:.2f}s ({p_load_set[k_before]}% -> {p_load_set[k_after]}%)."
            )
        if ph2s[k_after] > 0.35 or po2s[k_after] > 0.35:
            if t_cut + 50.0 <= ts[-1] and not any(t_cut < ev <= t_cut + 50.0 for ev in start_times + power_cuts):
                k_dep = step_at_or_after(t_cut + 50.0)
                if ph2s[k_dep] > 0.35 or po2s[k_dep] > 0.35:
                    violations.append(
                        f"After power cut at t={t_cut:.2f}s, separators failed to depressurise within 50s "
                        f"(PH2={ph2s[k_dep]:.2f} bar, PO2={po2s[k_dep]:.2f} bar)."
                    )

    return violations
