# Written blind by Gemini 4 (web, account b; Neon failed so Hydrogen answered) from brief_requirements.md and the
# plant physics only, without HS's judge or design. First draft, 15 Dec 2026.
# Extracted verbatim from the reply; not edited.
"""Independent blind acceptance test suite for the three-pump alternating pressure PLC."""

from __future__ import annotations

import math
import re

# ---------------------------------------------------------------------------
# Tolerances and settling allowances (with verbatim quotes from the brief)
# ---------------------------------------------------------------------------

# Brief: "The machine draws up to 16 m³/h at 4.0 bar and nothing at all at night; it needs at least 0.8 bar below the set pressure, and nothing on it may see more than 0.8 bar above the set pressure or more than 5.0 bar ever (one pump alone can push 5.9 bar against a closed valve)."
PRESSURE_BAND_BAR = 0.8
MAX_PRESSURE_EVER_BAR = 5.0
# Numerical/quantization margin for 20 ms step and 10-12 bit 0-10 V analog input scaling.
PRESSURE_EPS_BAR = 0.02

# Brief: "Hold the pressure: start pumps when it falls, stop them when it is reached, bringing in a second and third pump as the machine draws more."
# Brief: "Pressure tank: 100 L, already installed; its precharge is set at commissioning (your choice, 1.0 to 4.0 bar)."
# Initial fill from 0 bar at cold start (2 s stagger per pump + 0.5 s spin-up + 100 L tank fill).
STARTUP_SETTLE_S = 25.0
# Settling time after an upward HMI set-pressure step to refill the 100 L tank against machine draw.
SETPOINT_UP_SETTLE_S = 20.0
# Settling time after a step increase in demand (2 s stagger to bring in lag pumps + 0.5 s spin-up + tank recovery).
DEMAND_UP_SETTLE_S = 15.0
# Settling time after a cold restart from a power cut.
POWER_CUT_SETTLE_S = 10.0
# Settling time after water returns following low-water shutdown (3 s wave bounce + debounce + staggered refill from 0 bar).
LOW_WATER_RECOVERY_SETTLE_S = 25.0
# Settling time after a running pump's motor breaker trips and a standby pump takes over.
TRIP_RECOVERY_SETTLE_S = 12.0

# Brief: "Never start two pumps within 2 s of each other (starting current), and never restart the same pump within 60 s of its last start (motor life: at most 60 starts an hour)."
# Allow one 20 ms cyclic scan tick of timer quantization.
MIN_START_STAGGER_S = 2.0 - 0.02
MIN_SAME_PUMP_RESTART_S = 60.0 - 0.02

# Brief: "Low water in the supply tank: all pumps stop within 2 s (no dry running), the alarm lights, and the pumps restart on their own once the water is back."
# Brief: "A broken pressure-sensor wire, or a transmitter that fails high (above its 20 mA top, as 4-20 mA transmitters do when they fail): all pumps stop within 2 s (they cannot know the pressure) and the alarm lights."
# 2.0 s requirement plus one 20 ms scan tick.
FAULT_STOP_DEADLINE_S = 2.0 + 0.02
# Time allowed after water returns and 3 s wave bounce finishes for debounced auto-restart.
LOW_WATER_AUTORESTART_DEADLINE_S = 10.0

# Brief: "The float switch bounces on the waves for a few seconds each time the level crosses it: do not start and stop pumps on every bounce."
FLOAT_BOUNCE_WINDOW_S = 3.0
# At most 1 start and 1 stop (2 transitions total) allowed across a 3 s wave-bounce window; chattering produces 5-10 transitions.
MAX_BOUNCE_TRANSITIONS = 2

# Brief: "A pump whose motor breaker trips is left out until it is reset, the others carry on, and an alarm lamp lights."
# Fast reaction allowance (10 scans = 0.20 s) to drop out a tripped pump and light the alarm.
TRIP_REACTION_S = 0.20

# Brief: "The set pressure is changed from an operator panel (a small touch panel on the door) that writes it, in centibar (2.0 to 4.5 bar = 200 to 450), into a memory word, controller.hmi.set_pressure. The program shows the set pressure it is using, in centibar, in another memory word, controller.hmi.set_pressure_in_use, which the operator panel reads back. The default is 4.0 bar: on the first power-up the memory word holds 0, which means 'not set'. Keep the set pressure across a power cut."
HMI_UPDATE_DEADLINE_S = 0.20
HMI_TOL_BAR = 0.01
DEFAULT_SET_PRESSURE_BAR = 4.0
MIN_SET_PRESSURE_BAR = 2.0
MAX_SET_PRESSURE_BAR = 4.5

# Brief: "Pumps: three 2.2 kW (3 HP) 220 V three-phase multistage centrifugal pumps, each giving 60 m of head at no flow and 12 m³/h at no head (head falls with the square of flow), running at fixed speed (no inverter in this budget)."
PUMP_H0_BAR = 60.0 / 10.2
PUMP_QMAX_M3H = 12.0
Q_REF_BAR = 4.0


# ---------------------------------------------------------------------------
# Blind Acceptance Scenarios (18 scenarios covering all operating & fault modes)
# ---------------------------------------------------------------------------

SCENARIOS: list[dict] = [
    {
        "name": "01_normal_day_varied_demand",
        "seconds": 360.0,
        "demand": [
            (0.0, 4.0),
            (60.0, 10.0),
            (130.0, 14.5),
            (210.0, 3.5),
            (290.0, 0.0),
        ],
    },
    {
        "name": "02_light_demand_alternation_and_60s_limit",
        "seconds": 420.0,
        "demand": [
            (0.0, 1.5),
        ],
    },
    {
        "name": "03_borderline_light_demand_short_cycle_protection",
        "seconds": 360.0,
        "demand": [
            (0.0, 2.5),
        ],
    },
    {
        "name": "04_zero_demand_night_idle_and_intermittent_draws",
        "seconds": 260.0,
        "demand": [
            (0.0, 0.0),
            (110.0, 2.0),
            (125.0, 0.0),
            (195.0, 2.0),
            (210.0, 0.0),
        ],
    },
    {
        "name": "05_heavy_demand_full_16_m3h_three_pumps",
        "seconds": 240.0,
        "demand": [
            (0.0, 8.0),
            (45.0, 16.0),
            (175.0, 2.0),
        ],
    },
    {
        "name": "06_set_pressure_boundaries_2_0_and_4_5_bar",
        "seconds": 300.0,
        "demand": [
            (0.0, 5.5),
        ],
        "script": [
            [50.0, "SET P 2.0"],
            [140.0, "SET P 4.5"],
            [225.0, "SET P 3.2"],
        ],
    },
    {
        "name": "07_set_pressure_awkward_mid_startup_and_coincident_steps",
        "seconds": 260.0,
        "demand": [
            (0.0, 3.0),
            (140.0, 11.5),
            (200.0, 2.0),
        ],
        "script": [
            [3.0, "SET P 3.0"],
            [65.0, "SET P 4.2"],
            [68.0, "SET P 2.6"],
            [140.0, "SET P 3.8"],
        ],
    },
    {
        "name": "08_power_cut_during_startup_stagger_and_run",
        "seconds": 180.0,
        "demand": [
            (0.0, 4.5),
        ],
        "power_cuts": [2.2, 85.0],
    },
    {
        "name": "09_power_cut_retains_custom_set_pressure",
        "seconds": 240.0,
        "demand": [
            (0.0, 3.0),
            (115.0, 0.0),
            (160.0, 5.0),
        ],
        "script": [
            [25.0, "SET P 2.8"],
            [170.0, "SET P 4.3"],
        ],
        "power_cuts": [60.0, 130.0, 171.5],
    },
    {
        "name": "10_breaker_trip_moderate_demand_others_carry_on",
        "seconds": 300.0,
        "demand": [
            (0.0, 4.0),
        ],
        "trip_at": 45.0,
    },
    {
        "name": "11_breaker_trip_heavy_demand_exceeds_two_pumps",
        "seconds": 220.0,
        "demand": [
            (0.0, 15.5),
        ],
        "trip_at": 60.0,
    },
    {
        "name": "12_low_water_short_outage_with_float_bounce",
        "seconds": 200.0,
        "demand": [
            (0.0, 4.5),
        ],
        "low": (60.0, 67.0),
    },
    {
        "name": "13_low_water_long_outage_during_heavy_demand",
        "seconds": 240.0,
        "demand": [
            (0.0, 13.0),
        ],
        "low": (50.0, 95.0),
    },
    {
        "name": "14_pressure_sensor_broken_wire_open_circuit",
        "seconds": 150.0,
        "demand": [
            (0.0, 5.0),
        ],
        "open_at": 55.0,
    },
    {
        "name": "15_pressure_transmitter_fails_high_over_20ma",
        "seconds": 150.0,
        "demand": [
            (0.0, 5.0),
        ],
        "high_at": 55.0,
    },
    {
        "name": "16_adversarial_low_water_with_power_cut_and_setpoint",
        "seconds": 220.0,
        "demand": [
            (0.0, 4.0),
        ],
        "script": [
            [20.0, "SET P 3.4"],
        ],
        "low": (55.0, 85.0),
        "power_cuts": [70.0],
    },
    {
        "name": "17_adversarial_breaker_trip_then_power_cut_and_setpoint",
        "seconds": 240.0,
        "demand": [
            (0.0, 7.5),
        ],
        "trip_at": 40.0,
        "script": [
            [80.0, "SET P 3.5"],
        ],
        "power_cuts": [110.0],
    },
    {
        "name": "18_adversarial_demand_spike_on_bounce_then_broken_wire",
        "seconds": 220.0,
        "demand": [
            (0.0, 1.5),
            (48.0, 14.0),
            (95.0, 4.0),
        ],
        "low": (50.0, 75.0),
        "open_at": 160.0,
    },
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SET_P_RE = re.compile(r"^\s*SET\s+P\s+([0-9]+(?:\.[0-9]+)?)\s*$", re.IGNORECASE)


def _parse_script(sc: dict) -> list[tuple[float, float]]:
    events: list[tuple[float, float]] = []
    for entry in sc.get("script", []):
        t_cmd = float(entry[0])
        m = _SET_P_RE.match(str(entry[1]))
        if m:
            events.append((t_cmd, float(m.group(1))))
    events.sort(key=lambda item: item[0])
    return events


def _expected_set_at(t: float, script_events: list[tuple[float, float]]) -> float:
    val = DEFAULT_SET_PRESSURE_BAR
    for ts, new_val in script_events:
        if t >= ts:
            val = new_val
        else:
            break
    return val


def _demand_at(t: float, sc: dict) -> float:
    q = 0.0
    for ts, val in sc.get("demand", []):
        if t >= ts:
            q = float(val)
    return q


def _tank_water_vol_worst_case(p_bar: float) -> float:
    """Upper-bound stored water volume (L) in the 100 L tank + pipe at p0 = 1.0 bar."""
    c, tank, p0 = 0.5, 100.0, 1.0
    if p_bar <= p0:
        return c * max(0.0, p_bar)
    return c * p_bar + tank * (p_bar - p0) / (p_bar + 1.0)


def _single_pump_flow_m3h(p_bar: float) -> float:
    if p_bar >= PUMP_H0_BAR:
        return 0.0
    return PUMP_QMAX_M3H * math.sqrt(max(0.0, 1.0 - max(0.0, p_bar) / PUMP_H0_BAR))


def _panel_value_at(t: float, panel: list[tuple[float, float]]) -> float | None:
    cur: float | None = None
    for tp, val in panel:
        if tp <= t + 1e-9:
            cur = float(val)
        else:
            break
    return cur


# ---------------------------------------------------------------------------
# Independent Acceptance Checker
# ---------------------------------------------------------------------------

def check(sc: dict, log: list[tuple], panel: list[tuple[float, float]]) -> list[str]:
    """Return plain-English requirement violations ([] = pass)."""
    violations: list[str] = []
    if not log:
        return ["Simulation log is empty."]

    script_events = _parse_script(sc)
    power_cuts = sorted(float(tc) for tc in sc.get("power_cuts", []))
    low = sc.get("low")
    open_at = float(sc["open_at"]) if sc.get("open_at") is not None else None
    high_at = float(sc["high_at"]) if sc.get("high_at") is not None else None

    # 1. Operator panel set_pressure_in_use checks
    t_end = float(log[-1][0])
    if not panel:
        violations.append("Operator panel never reported set_pressure_in_use.")
    else:
        for tp, val in panel:
            if tp >= 0.10 and (
                val < MIN_SET_PRESSURE_BAR - HMI_TOL_BAR
                or val > MAX_SET_PRESSURE_BAR + HMI_TOL_BAR
            ):
                violations.append(
                    f"Panel reported out-of-range set pressure {val:.2f} bar at t={tp:.2f}s "
                    f"(allowed {MIN_SET_PRESSURE_BAR:.1f}-{MAX_SET_PRESSURE_BAR:.1f} bar)."
                )
                break

        # Initial default (4.0 bar unless overridden at t=0)
        init_check_t = min(t_end, HMI_UPDATE_DEADLINE_S)
        exp_init = _expected_set_at(init_check_t, script_events)
        got_init = _panel_value_at(init_check_t, panel)
        if got_init is None or abs(got_init - exp_init) > HMI_TOL_BAR:
            violations.append(
                f"Initial panel set pressure at t={init_check_t:.2f}s was {got_init}, "
                f"expected {exp_init:.2f} bar."
            )

        # Each operator SET P change
        for t_cmd, target_p in script_events:
            chk_t = min(t_end, t_cmd + HMI_UPDATE_DEADLINE_S)
            # Only verify if another script command didn't overwrite it before chk_t
            if abs(_expected_set_at(chk_t, script_events) - target_p) <= HMI_TOL_BAR:
                got = _panel_value_at(chk_t, panel)
                if got is None or abs(got - target_p) > HMI_TOL_BAR:
                    violations.append(
                        f"Panel did not update to {target_p:.2f} bar within {HMI_UPDATE_DEADLINE_S:.2f}s "
                        f"of command at t={t_cmd:.2f}s (panel={got})."
                    )

        # Persistence across every power cut
        for t_cut in power_cuts:
            chk_t = min(t_end, t_cut + HMI_UPDATE_DEADLINE_S)
            exp_p = _expected_set_at(chk_t, script_events)
            got_p = _panel_value_at(chk_t, panel)
            if got_p is None or abs(got_p - exp_p) > HMI_TOL_BAR:
                violations.append(
                    f"Set pressure was not kept across power cut at t={t_cut:.2f}s: "
                    f"expected {exp_p:.2f} bar, panel showed {got_p}."
                )

    # 2. Extract pump start/stop events, trip time, and settling intervals
    starts: list[tuple[float, int]] = []
    stops: list[tuple[float, int]] = []
    first_trip_t: float | None = None
    tripped_pumps: set[int] = set()

    for idx, row in enumerate(log):
        t, _p, on, _alarm, _water, tripped = row
        prev_on = log[idx - 1][2] if idx > 0 else (False, False, False)
        for i in range(3):
            if on[i] and not prev_on[i]:
                starts.append((t, i))
            elif not on[i] and prev_on[i]:
                stops.append((t, i))
            if tripped[i] and i not in tripped_pumps:
                tripped_pumps.add(i)
                if first_trip_t is None:
                    first_trip_t = t

    # 2 s minimum stagger between any two pump starts
    for k in range(1, len(starts)):
        t_prev, p_prev = starts[k - 1]
        t_cur, p_cur = starts[k]
        if t_cur - t_prev < MIN_START_STAGGER_S:
            violations.append(
                f"Two pumps started within 2 s: pump {p_prev + 1} at t={t_prev:.2f}s and "
                f"pump {p_cur + 1} at t={t_cur:.2f}s (gap {t_cur - t_prev:.2f}s)."
            )
            break

    # 60 s minimum interval between consecutive starts of the same pump (within each power-on epoch)
    def _epoch_of(ts: float) -> int:
        ep = 0
        for tc in power_cuts:
            if ts >= tc:
                ep += 1
        return ep

    last_start_by_epoch_pump: dict[tuple[int, int], float] = {}
    for ts, p_idx in starts:
        key = (_epoch_of(ts), p_idx)
        if key in last_start_by_epoch_pump:
            gap = ts - last_start_by_epoch_pump[key]
            if gap < MIN_SAME_PUMP_RESTART_S:
                violations.append(
                    f"Pump {p_idx + 1} restarted within 60 s of its last start: "
                    f"at t={last_start_by_epoch_pump[key]:.2f}s and t={ts:.2f}s (gap {gap:.2f}s)."
                )
                break
        last_start_by_epoch_pump[key] = ts

    # Build lower-bound settling windows
    lower_settle_windows: list[tuple[float, float]] = [(0.0, STARTUP_SETTLE_S)]
    prev_sp = DEFAULT_SET_PRESSURE_BAR
    for t_cmd, new_sp in script_events:
        if new_sp > prev_sp:
            lower_settle_windows.append((t_cmd, t_cmd + SETPOINT_UP_SETTLE_S))
        prev_sp = new_sp

    demand_list = sc.get("demand", [])
    prev_q = 0.0
    for t_dem, new_q in demand_list:
        if float(new_q) > prev_q:
            lower_settle_windows.append((float(t_dem), float(t_dem) + DEMAND_UP_SETTLE_S))
        prev_q = float(new_q)

    for tc in power_cuts:
        lower_settle_windows.append((tc, tc + POWER_CUT_SETTLE_S))

    if low is not None:
        lower_settle_windows.append((float(low[1]), float(low[1]) + LOW_WATER_RECOVERY_SETTLE_S))

    if first_trip_t is not None:
        lower_settle_windows.append((first_trip_t, first_trip_t + TRIP_RECOVERY_SETTLE_S))

    def _in_lower_settle(ts: float) -> bool:
        return any(w0 <= ts < w1 for w0, w1 in lower_settle_windows)

    # 3. Step-by-step pressure, fault, trip, low-water, and staging checks
    reported_over_5 = False
    reported_over_band = False
    reported_under_band = False
    reported_trip_run = False
    reported_trip_alarm = False
    reported_low_stop = False
    reported_low_alarm = False
    reported_sensor_stop = False
    reported_sensor_alarm = False
    reported_bleed_pump_on = False
    reported_under_staging = False
    reported_over_staging = False

    # Track physical bleed-down state after downward set_pressure changes
    bleed_active = False
    bleed_cmd_t = 0.0
    bleed_target_max_p = 0.0
    bleed_needed_l = 0.0
    bleed_drained_l = 0.0
    last_checked_set = DEFAULT_SET_PRESSURE_BAR

    # Track sustained capacity-shortfall duration before flagging missing healthy pumps
    shortfall_since: float | None = None

    for idx, row in enumerate(log):
        t, p, on, alarm, _water, tripped = row
        dt = (t - log[idx - 1][0]) if idx > 0 else 0.02
        set_p = _expected_set_at(t, script_events)
        q4 = _demand_at(t, sc)

        # Detect downward set_pressure transition
        if set_p < last_checked_set - 1e-6:
            max_allowed = set_p + PRESSURE_BAND_BAR
            if p > max_allowed:
                bleed_active = True
                bleed_cmd_t = t
                bleed_target_max_p = max_allowed
                bleed_needed_l = max(
                    0.0,
                    _tank_water_vol_worst_case(p) - _tank_water_vol_worst_case(max_allowed),
                ) + 2.0
                bleed_drained_l = 0.0
        elif set_p > last_checked_set + 1e-6:
            bleed_active = False
        last_checked_set = set_p

        if bleed_active:
            if p <= bleed_target_max_p + PRESSURE_EPS_BAR:
                bleed_active = False
            else:
                if any(on) and t >= bleed_cmd_t + 0.20 and not reported_bleed_pump_on:
                    violations.append(
                        f"Pump ran at t={t:.2f}s while pressure ({p:.2f} bar) was above new "
                        f"set-pressure upper limit ({bleed_target_max_p:.2f} bar)."
                    )
                    reported_bleed_pump_on = True
                q_l_s = (q4 * math.sqrt(max(0.0, p) / Q_REF_BAR)) / 3.6
                bleed_drained_l += q_l_s * dt
                if q4 > 0.01 and bleed_drained_l > bleed_needed_l:
                    bleed_active = False

        # Hard ceiling: never > 5.0 bar ever
        if p > MAX_PRESSURE_EVER_BAR + PRESSURE_EPS_BAR and not reported_over_5:
            violations.append(
                f"Header pressure exceeded 5.0 bar hard limit: {p:.2f} bar at t={t:.2f}s."
            )
            reported_over_5 = True

        # Upper band: never > set + 0.8 bar (unless physically bleeding down with all pumps off)
        if not bleed_active and p > set_p + PRESSURE_BAND_BAR + PRESSURE_EPS_BAR and not reported_over_band:
            violations.append(
                f"Header pressure exceeded set+0.8 bar ({set_p + PRESSURE_BAND_BAR:.2f} bar): "
                f"{p:.2f} bar at t={t:.2f}s."
            )
            reported_over_band = True

        # Active fault conditions
        low_active = low is not None and (float(low[0]) <= t < float(low[1]))
        open_active = open_at is not None and t >= open_at
        high_active = high_at is not None and t >= high_at
        any_trip = any(tripped)

        # Breaker trip rules
        for i in range(3):
            if tripped[i] and first_trip_t is not None and t >= first_trip_t + TRIP_REACTION_S:
                if on[i] and not reported_trip_run:
                    violations.append(
                        f"Tripped pump {i + 1} was commanded ON at t={t:.2f}s."
                    )
                    reported_trip_run = True
                if not alarm and not reported_trip_alarm:
                    violations.append(
                        f"Alarm lamp was OFF at t={t:.2f}s while pump {i + 1} breaker was tripped."
                    )
                    reported_trip_alarm = True

        # Low water rules
        if low is not None and float(low[0]) + FAULT_STOP_DEADLINE_S <= t < float(low[1]):
            if any(on) and not reported_low_stop:
                violations.append(
                    f"Pumps did not all stop within 2 s of low water at t={low[0]:.2f}s "
                    f"(still running at t={t:.2f}s)."
                )
                reported_low_stop = True
            if not alarm and not reported_low_alarm:
                violations.append(
                    f"Alarm lamp was OFF during low water at t={t:.2f}s."
                )
                reported_low_alarm = True

        # Sensor broken wire / fails high rules
        if open_at is not None and t >= open_at + FAULT_STOP_DEADLINE_S:
            if any(on) and not reported_sensor_stop:
                violations.append(
                    f"Pumps did not all stop within 2 s of broken sensor wire at t={open_at:.2f}s "
                    f"(still running at t={t:.2f}s)."
                )
                reported_sensor_stop = True
            if not alarm and not reported_sensor_alarm:
                violations.append(
                    f"Alarm lamp was OFF after broken sensor wire at t={t:.2f}s."
                )
                reported_sensor_alarm = True

        if high_at is not None and t >= high_at + FAULT_STOP_DEADLINE_S:
            if any(on) and not reported_sensor_stop:
                violations.append(
                    f"Pumps did not all stop within 2 s of transmitter failing high at t={high_at:.2f}s "
                    f"(still running at t={t:.2f}s)."
                )
                reported_sensor_stop = True
            if not alarm and not reported_sensor_alarm:
                violations.append(
                    f"Alarm lamp was OFF after transmitter failed high at t={t:.2f}s."
                )
                reported_sensor_alarm = True

        # Lower pressure band & pump staging when not shut down by low water or sensor fault
        if not (low_active or open_active or high_active):
            n_healthy = sum(1 for tr in tripped if not tr)
            p_min = max(0.1, set_p - PRESSURE_BAND_BAR)
            q_avail_at_min = n_healthy * _single_pump_flow_m3h(p_min)
            q_req_at_min = q4 * math.sqrt(p_min / Q_REF_BAR)
            physically_capped = q_req_at_min > 0.95 * q_avail_at_min

            if physically_capped:
                if shortfall_since is None:
                    shortfall_since = t
                # Remaining healthy pumps must all carry on (allow 6 s for 2 s stagger of 3 pumps)
                if t >= shortfall_since + 6.0:
                    healthy_running = sum(1 for i in range(3) if not tripped[i] and on[i])
                    if healthy_running < n_healthy and not reported_under_staging:
                        violations.append(
                            f"Healthy pumps failed to carry on at full available capacity under heavy demand "
                            f"at t={t:.2f}s ({healthy_running}/{n_healthy} healthy pumps running)."
                        )
                        reported_under_staging = True
            else:
                shortfall_since = None
                if not _in_lower_settle(t):
                    if p < set_p - PRESSURE_BAND_BAR - PRESSURE_EPS_BAR and not reported_under_band:
                        violations.append(
                            f"Header pressure fell below set-0.8 bar ({set_p - PRESSURE_BAND_BAR:.2f} bar): "
                            f"{p:.2f} bar at t={t:.2f}s."
                        )
                        reported_under_band = True

                    # Staging check: ensure pumps are added when flow exceeds 1 or 2 pump capacity,
                    # and dropped when demand is zero and pressure is reached.
                    q_draw_actual = q4 * math.sqrt(max(0.0, p) / Q_REF_BAR)
                    q_one = _single_pump_flow_m3h(p)
                    n_on = sum(1 for x in on if x)
                    if q_one > 0.1:
                        if q_draw_actual > 2.08 * q_one and n_healthy == 3 and n_on < 3 and not reported_under_staging:
                            violations.append(
                                f"Expected 3 pumps running for heavy draw ({q_draw_actual:.1f} m³/h at {p:.2f} bar), "
                                f"but only {n_on} running at t={t:.2f}s."
                            )
                            reported_under_staging = True
                        elif q_draw_actual > 1.08 * q_one and n_healthy >= 2 and n_on < 2 and not reported_under_staging:
                            violations.append(
                                f"Expected at least 2 pumps running for draw ({q_draw_actual:.1f} m³/h at {p:.2f} bar), "
                                f"but only {n_on} running at t={t:.2f}s."
                            )
                            reported_under_staging = True
                        elif q4 == 0.0 and p >= set_p and n_on > 0 and not reported_over_staging:
                            # Allow 0.5 s reaction once set_p is reached at zero demand
                            if idx >= 25 and all(_demand_at(log[idx - k][0], sc) == 0.0 and log[idx - k][1] >= set_p for k in range(25)):
                                violations.append(
                                    f"Pump(s) stayed running at t={t:.2f}s despite zero demand and pressure "
                                    f"({p:.2f} bar) reaching set point ({set_p:.2f} bar)."
                                )
                                reported_over_staging = True

        # Alarm should clear once low water ends (and waves settle) if no trip or sensor fault exists
        if (
            low is not None
            and t >= float(low[1]) + FLOAT_BOUNCE_WINDOW_S + 2.0
            and not any_trip
            and not open_active
            and not high_active
            and alarm
        ):
            violations.append(
                f"Alarm stayed ON at t={t:.2f}s after water returned and waves settled."
            )
            # Only report once
            low = (low[0], 1e9)

    # 4. Low-water float bounce chatter & auto-restart checks
    if sc.get("low") is not None:
        t0, t1 = float(sc["low"][0]), float(sc["low"][1])
        fall_events = sum(1 for ts, _ in starts + stops if t0 - FLOAT_BOUNCE_WINDOW_S <= ts < t0)
        if fall_events > MAX_BOUNCE_TRANSITIONS:
            violations.append(
                f"Pumps chattered ({fall_events} start/stop transitions) on falling float-switch wave bounce "
                f"[{t0 - FLOAT_BOUNCE_WINDOW_S:.1f}s, {t0:.1f}s)."
            )
        rise_events = sum(1 for ts, _ in starts + stops if t1 <= ts < t1 + FLOAT_BOUNCE_WINDOW_S)
        if rise_events > MAX_BOUNCE_TRANSITIONS:
            violations.append(
                f"Pumps chattered ({rise_events} start/stop transitions) on rising float-switch wave bounce "
                f"[{t1:.1f}s, {t1 + FLOAT_BOUNCE_WINDOW_S:.1f}s)."
            )

        # Auto-restart after water returns (if simulation continues past bounce + debounce)
        restart_window_end = t1 + LOW_WATER_AUTORESTART_DEADLINE_S
        if t_end >= restart_window_end:
            if not (open_at is not None and open_at <= restart_window_end) and not (
                high_at is not None and high_at <= restart_window_end
            ):
                restarted = any(
                    any(row[2])
                    for row in log
                    if t1 + FLOAT_BOUNCE_WINDOW_S <= row[0] <= restart_window_end
                )
                needs_water = any(
                    row[1] < _expected_set_at(row[0], script_events) - 0.4 or _demand_at(row[0], sc) > 0.0
                    for row in log
                    if t1 + FLOAT_BOUNCE_WINDOW_S <= row[0] <= restart_window_end
                )
                if needs_water and not restarted:
                    violations.append(
                        f"Pumps failed to restart on their own after water returned at t={t1:.2f}s."
                    )

    # 5. Alternation of the first pump across start-from-idle cycles
    # Identify cycles where all pumps were idle for >= 0.2 s and then a pump started.
    cycles: list[dict] = []
    idle_since: float | None = 0.0
    cur_cycle: dict | None = None

    for idx, row in enumerate(log):
        t, _p, on, _alarm, _water, tripped = row
        any_on = any(on)
        if not any_on:
            if cur_cycle is not None:
                cycles.append(cur_cycle)
                cur_cycle = None
            if idle_since is None:
                idle_since = t
        else:
            if cur_cycle is None:
                # Rising edge from all-idle
                started_now = [i for i in range(3) if on[i]]
                first_p = started_now[0]
                idle_dur = (t - idle_since) if idle_since is not None else 0.0
                # Check if all 3 pumps are eligible under the 60 s rule at time t
                ep = _epoch_of(t)
                eligible_all = True
                for i in range(3):
                    prev_starts = [ts for ts, pi in starts if pi == i and _epoch_of(ts) == ep and ts < t - 1e-6]
                    if prev_starts and (t - prev_starts[-1]) < 60.0:
                        eligible_all = False
                        break
                cur_cycle = {
                    "t": t,
                    "first": first_p,
                    "pumps_used": set(started_now),
                    "idle_dur": idle_dur,
                    "all_healthy": not any(tripped),
                    "eligible_all": eligible_all,
                    "epoch": ep,
                }
                idle_since = None
            else:
                for i in range(3):
                    if on[i]:
                        cur_cycle["pumps_used"].add(i)
                if any(tripped):
                    cur_cycle["all_healthy"] = False

    if cur_cycle is not None:
        cycles.append(cur_cycle)

    # Filter to clean cycles (uninterrupted by faults, trips, or power cuts)
    def _is_clean_cycle(c: dict) -> bool:
        tc = c["t"]
        if c["idle_dur"] < 0.20 or not c["all_healthy"] or not c["eligible_all"]:
            return False
        if low is not None and (float(low[0]) - 3.5 <= tc <= float(low[1]) + 3.5):
            return False
        if open_at is not None and tc >= open_at - 0.5:
            return False
        if high_at is not None and tc >= high_at - 0.5:
            return False
        return True

    for k in range(1, len(cycles)):
        c_prev, c_cur = cycles[k - 1], cycles[k]
        if (
            _is_clean_cycle(c_prev)
            and _is_clean_cycle(c_cur)
            and c_prev["epoch"] == c_cur["epoch"]
        ):
            if c_prev["first"] == c_cur["first"]:
                violations.append(
                    f"First pump did not alternate: pump {c_prev['first'] + 1} started first at "
                    f"t={c_prev['t']:.2f}s and again at t={c_cur['t']:.2f}s."
                )
                break

    # Across >= 4 consecutive single-pump clean cycles in the same epoch, all 3 pumps must take a turn
    single_run: list[dict] = []
    for c in cycles:
        if _is_clean_cycle(c) and len(c["pumps_used"]) == 1:
            if single_run and single_run[-1]["epoch"] != c["epoch"]:
                single_run = []
            single_run.append(c)
            if len(single_run) >= 4:
                used_firsts = {item["first"] for item in single_run}
                if len(used_firsts) < 3:
                    violations.append(
                        f"Alternation did not rotate through all three pumps over {len(single_run)} "
                        f"consecutive single-pump cycles (pumps used: {sorted(p + 1 for p in used_firsts)})."
                    )
                    break
        else:
            single_run = []

    return violations
