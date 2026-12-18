"""Reusable physical process and plant models for closed-loop firmware & PLC verification.

Provides deterministic, finite-checked, ``firmware_sim``-compatible building blocks so new
machine acceptance suites can compose standard thermal, hydraulic, motion, energy, and
fault-injected sensor models instead of re-implementing ODEs and fault traps from scratch.

All models enforce finite inputs/parameters (rejecting ``bool``, ``NaN``, and ``Inf``) and
directly support fault modes catalogued in ``src/hardware_splicer/data/fault_catalogue.md``:
  - ``ThermalMass``: lumped heat capacity, heater failure-open, SSR fast-PWM / partial-duty
    detection, relay chatter counting, convective/evaporative losses, thermal cutoff latch.
  - ``LiquidTank``: level/volume balance, supply-cut + leak, overflow standpipe or active
    drain with drain-stall fault, dry-run tracking, level switches & analog readout.
  - ``GearedActuator``: DC gearmotor travel with end-stops, H-bridge shoot-through detection
    (shared 2-step overlap rule), reversible vs permanent jam/stall current spikes.
  - ``EnergyBudget``: battery state-of-charge (Wh), series-resistance sag, low-voltage
    hysteresis cutoff, and solar PV / load power integration.
  - ``AnalogChannel`` & ``BouncingSwitch``: controller-scaled analog inputs with NAMUR NE43
    broken-wire / over-range faults, frozen-sensor / transient-glitch injection, startup
    grace windows, and mechanical switch contact bounce.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from typing import Any


WATER_J_PER_L_K = 4186.0
NAMUR_LOW_MA = 3.6
NAMUR_HIGH_MA = 20.5


def finite(value: Any, name: str = "value", *, lo: float | None = None, hi: float | None = None) -> float:
    """Validate a finite numeric scalar (explicitly rejecting booleans, NaN, and Inf)."""
    if isinstance(value, bool):
        raise ValueError(f"{name}: boolean is not a number")
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}: expected finite number, got {value!r}") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name}: must be finite, got {value!r}")
    if lo is not None and out < lo:
        raise ValueError(f"{name}: {out} is below minimum {lo}")
    if hi is not None and out > hi:
        raise ValueError(f"{name}: {out} exceeds maximum {hi}")
    return out


def clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else (hi if value > hi else value)


def _deterministic_noise(seed_key: str, step_index: int, amplitude: float) -> float:
    """Deterministic uniform noise in ``[-amplitude, +amplitude]`` independent of PYTHONHASHSEED."""
    if amplitude <= 0.0:
        return 0.0
    digest = hashlib.blake2b(f"{seed_key}:{step_index}".encode("utf-8"), digest_size=8).digest()
    unit = int.from_bytes(digest, "big") / float((1 << 64) - 1)
    return (2.0 * unit - 1.0) * amplitude


@dataclass
class ThermalMass:
    """Lumped thermal mass (tank, bath, chamber, or hotplate) with actuator & sensor diagnostics."""

    heat_capacity_j_per_k: float
    ambient_c: float = 25.0
    ua_w_per_k: float = 2.0
    evap_w_per_k2: float = 0.0
    heater_watts: float = 500.0
    temp_c: float = 25.0
    probe_tau_s: float = 1.5
    time_scale: float = 1.0
    cutoff_c: float | None = None
    on_threshold: float = 0.05
    full_threshold: float = 0.95

    # State & diagnostics
    probe_c: float = field(init=False)
    cutoff_tripped: bool = field(default=False, init=False)
    elapsed_s: float = field(default=0.0, init=False)
    heater_toggles: int = field(default=0, init=False)
    partial_duty_steps: int = field(default=0, init=False)
    total_steps: int = field(default=0, init=False)
    last_electrical_w: float = field(default=0.0, init=False)
    last_thermal_w: float = field(default=0.0, init=False)
    _heater_was_on: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.heat_capacity_j_per_k = finite(self.heat_capacity_j_per_k, "heat_capacity_j_per_k", lo=1e-3)
        self.ambient_c = finite(self.ambient_c, "ambient_c", lo=-100.0, hi=300.0)
        self.ua_w_per_k = finite(self.ua_w_per_k, "ua_w_per_k", lo=0.0)
        self.evap_w_per_k2 = finite(self.evap_w_per_k2, "evap_w_per_k2", lo=0.0)
        self.heater_watts = finite(self.heater_watts, "heater_watts", lo=0.0)
        self.temp_c = finite(self.temp_c, "temp_c", lo=-100.0, hi=1000.0)
        self.probe_tau_s = finite(self.probe_tau_s, "probe_tau_s", lo=0.0)
        self.time_scale = finite(self.time_scale, "time_scale", lo=1e-3)
        if self.cutoff_c is not None:
            self.cutoff_c = finite(self.cutoff_c, "cutoff_c", lo=-50.0, hi=1000.0)
        self.probe_c = self.temp_c

    def step(
        self,
        dt_s: float,
        heater_cmd: float,
        *,
        cooling_w: float = 0.0,
        inflow_lpm: float = 0.0,
        inflow_temp_c: float | None = None,
        heater_failed_open: bool = False,
        capacity_scale: float = 1.0,
        heat_transfer: float = 1.0,
    ) -> dict[str, float | bool]:
        """``heat_transfer`` is the share of the element's heat that reaches the mass (an element standing out of
        the water still draws its full power and warms little of it)."""
        dt = finite(dt_s, "dt_s", lo=0.0)
        transfer = finite(heat_transfer, "heat_transfer", lo=0.0, hi=1.0)
        cmd = clamp(finite(heater_cmd, "heater_cmd"), 0.0, 1.0)
        cool = finite(cooling_w, "cooling_w", lo=0.0)
        qin_lpm = finite(inflow_lpm, "inflow_lpm", lo=0.0)
        cap_scale = finite(capacity_scale, "capacity_scale", lo=1e-3)

        self.total_steps += 1
        self.elapsed_s += dt
        is_on = cmd > self.on_threshold
        if is_on != self._heater_was_on:
            self.heater_toggles += 1
            self._heater_was_on = is_on
        if self.on_threshold < cmd < self.full_threshold:
            self.partial_duty_steps += 1

        if self.cutoff_c is not None and self.temp_c >= self.cutoff_c:
            self.cutoff_tripped = True

        active_heat = 0.0 if (heater_failed_open or self.cutoff_tripped) else self.heater_watts * cmd
        self.last_electrical_w = active_heat
        active_heat *= transfer
        self.last_thermal_w = active_heat

        delta_amb = self.temp_c - self.ambient_c
        loss_w = self.ua_w_per_k * delta_amb
        if delta_amb > 0.0 and self.evap_w_per_k2 > 0.0:
            loss_w += self.evap_w_per_k2 * (delta_amb ** 2)
        if qin_lpm > 0.0:
            t_in = self.ambient_c if inflow_temp_c is None else finite(inflow_temp_c, "inflow_temp_c")
            loss_w += (qin_lpm / 60.0) * WATER_J_PER_L_K * (self.temp_c - t_in)

        effective_cap = (self.heat_capacity_j_per_k * cap_scale) / self.time_scale
        net_w = active_heat - loss_w - cool
        if dt > 0.0:
            self.temp_c += (net_w * dt) / effective_cap
            if self.probe_tau_s <= 0.0:
                self.probe_c = self.temp_c
            else:
                alpha = 1.0 - math.exp(-dt / self.probe_tau_s)
                self.probe_c += alpha * (self.temp_c - self.probe_c)
            if self.cutoff_c is not None and self.temp_c >= self.cutoff_c:
                self.cutoff_tripped = True

        return {
            "temp_c": self.temp_c,
            "probe_c": self.probe_c,
            "electrical_w": self.last_electrical_w,
            "net_w": net_w,
            "cutoff_tripped": self.cutoff_tripped,
        }

    @property
    def toggle_rate_hz(self) -> float:
        return self.heater_toggles / self.elapsed_s if self.elapsed_s > 0.0 else 0.0

    @property
    def partial_duty_share(self) -> float:
        return self.partial_duty_steps / self.total_steps if self.total_steps > 0 else 0.0


@dataclass
class LiquidTank:
    """Liquid tank/bath with fill, overflow standpipe or active drain, leaks, and dry-run tracking."""

    capacity_l: float
    level_pct: float = 50.0
    fill_lpm: float = 1.0
    drain_lpm: float = 1.0
    drain_mode: str = "overflow"  # "overflow" | "valve" | "pump"
    overflow_lip_pct: float = 80.0
    overflow_span_pct: float = 3.0
    overflow_limit_pct: float = 95.0
    on_threshold: float = 0.05

    overflowed: bool = field(default=False, init=False)
    dry_run_s: float = field(default=0.0, init=False)
    total_inflow_l: float = field(default=0.0, init=False)
    total_outflow_l: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        self.capacity_l = finite(self.capacity_l, "capacity_l", lo=1e-3)
        self.level_pct = clamp(finite(self.level_pct, "level_pct", lo=0.0, hi=100.0), 0.0, 100.0)
        self.fill_lpm = finite(self.fill_lpm, "fill_lpm", lo=0.0)
        self.drain_lpm = finite(self.drain_lpm, "drain_lpm", lo=0.0)
        if self.drain_mode not in ("overflow", "valve", "pump"):
            raise ValueError(f"drain_mode must be 'overflow', 'valve', or 'pump', got {self.drain_mode!r}")
        self.overflow_lip_pct = finite(self.overflow_lip_pct, "overflow_lip_pct", lo=1.0, hi=99.0)
        self.overflow_span_pct = finite(self.overflow_span_pct, "overflow_span_pct", lo=0.1, hi=50.0)

    def step(
        self,
        dt_s: float,
        fill_cmd: float,
        drain_cmd: float = 0.0,
        *,
        supply_available: bool = True,
        drain_stalled: bool = False,
        leak_lpm: float = 0.0,
        pump_cmd: float = 0.0,
    ) -> dict[str, float | bool]:
        dt = finite(dt_s, "dt_s", lo=0.0)
        f_cmd = clamp(finite(fill_cmd, "fill_cmd"), 0.0, 1.0)
        d_cmd = clamp(finite(drain_cmd, "drain_cmd"), 0.0, 1.0)
        p_cmd = clamp(finite(pump_cmd, "pump_cmd"), 0.0, 1.0)
        leak = finite(leak_lpm, "leak_lpm", lo=0.0)

        q_in = self.fill_lpm if (f_cmd > self.on_threshold and supply_available) else 0.0
        if drain_stalled:
            q_drain = 0.0
        elif self.drain_mode == "overflow":
            head = max(0.0, self.level_pct - self.overflow_lip_pct)
            q_drain = min(self.drain_lpm, (head / self.overflow_span_pct) * self.drain_lpm)
        else:
            q_drain = self.drain_lpm if d_cmd > self.on_threshold else 0.0

        vol_l = (self.level_pct / 100.0) * self.capacity_l
        q_out = q_drain + leak
        if vol_l <= 0.0:
            q_out = 0.0
            if (p_cmd > self.on_threshold or (self.drain_mode == "pump" and d_cmd > self.on_threshold)):
                self.dry_run_s += dt

        dv_in = q_in * (dt / 60.0)
        dv_out = min(vol_l + dv_in, q_out * (dt / 60.0))
        new_vol = clamp(vol_l + dv_in - dv_out, 0.0, self.capacity_l)
        self.total_inflow_l += dv_in
        self.total_outflow_l += dv_out
        self.level_pct = (new_vol / self.capacity_l) * 100.0
        if self.level_pct >= self.overflow_limit_pct:
            self.overflowed = True

        return {
            "level_pct": self.level_pct,
            "volume_l": new_vol,
            "q_in_lpm": q_in,
            "q_out_lpm": q_out,
            "overflowed": self.overflowed,
            "dry_run_s": self.dry_run_s,
        }

    def switch_state(self, trip_pct: float, *, active_when_below: bool = False) -> bool:
        t = finite(trip_pct, "trip_pct", lo=0.0, hi=100.0)
        return self.level_pct <= t if active_when_below else self.level_pct >= t


@dataclass
class GearedActuator:
    """DC gearmotor / linear shuttle with end-stops, jam stall current, and H-bridge shoot-through guard."""

    travel_mm: float = 150.0
    max_speed_mm_s: float = 100.0
    run_current_a: float = 1.2
    stall_current_a: float = 6.0
    position_mm: float = 0.0
    on_threshold: float = 0.05
    shoot_through_consecutive_steps: int = 2

    # State & diagnostics
    current_a: float = field(default=0.0, init=False)
    jammed: bool = field(default=False, init=False)
    shoot_through_events: int = field(default=0, init=False)
    endstop_crash_steps: int = field(default=0, init=False)
    _both_on_streak: int = field(default=0, init=False)
    _reverse_clear_s: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        self.travel_mm = finite(self.travel_mm, "travel_mm", lo=1e-3)
        self.max_speed_mm_s = finite(self.max_speed_mm_s, "max_speed_mm_s", lo=1e-3)
        self.run_current_a = finite(self.run_current_a, "run_current_a", lo=0.0)
        self.stall_current_a = finite(self.stall_current_a, "stall_current_a", lo=self.run_current_a)
        self.position_mm = clamp(finite(self.position_mm, "position_mm", lo=0.0, hi=self.travel_mm), 0.0, self.travel_mm)

    def step(
        self,
        dt_s: float,
        fwd_cmd: float,
        rev_cmd: float = 0.0,
        *,
        jam_active: bool = False,
        jam_clearable_by_reverse_s: float | None = None,
    ) -> dict[str, float | bool | int]:
        dt = finite(dt_s, "dt_s", lo=0.0)
        fwd = clamp(finite(fwd_cmd, "fwd_cmd"), 0.0, 1.0)
        rev = clamp(finite(rev_cmd, "rev_cmd"), 0.0, 1.0)

        both_high = fwd > self.on_threshold and rev > self.on_threshold
        if both_high:
            self._both_on_streak += 1
            if self._both_on_streak >= self.shoot_through_consecutive_steps:
                self.shoot_through_events += 1
            self.current_a = self.stall_current_a
            return {
                "position_mm": self.position_mm,
                "current_a": self.current_a,
                "at_home": self.position_mm <= 0.5,
                "at_end": self.position_mm >= self.travel_mm - 0.5,
                "shoot_through": self.shoot_through_events > 0,
                "jammed": self.jammed,
            }
        self._both_on_streak = 0

        if jam_active:
            self.jammed = True
            if jam_clearable_by_reverse_s is not None and rev > self.on_threshold and fwd <= self.on_threshold:
                self._reverse_clear_s += dt
                if self._reverse_clear_s >= jam_clearable_by_reverse_s:
                    self.jammed = False
            else:
                self._reverse_clear_s = 0.0
        else:
            self.jammed = False
            self._reverse_clear_s = 0.0

        net_cmd = fwd - rev
        if abs(net_cmd) <= self.on_threshold:
            self.current_a = 0.0
        elif self.jammed:
            self.current_a = self.stall_current_a
        else:
            raw_pos = self.position_mm + net_cmd * self.max_speed_mm_s * dt
            if (raw_pos < 0.0 and net_cmd < 0.0) or (raw_pos > self.travel_mm and net_cmd > 0.0):
                self.endstop_crash_steps += 1
                self.current_a = self.stall_current_a
            else:
                self.current_a = self.run_current_a * abs(net_cmd)
            self.position_mm = clamp(raw_pos, 0.0, self.travel_mm)

        return {
            "position_mm": self.position_mm,
            "current_a": self.current_a,
            "at_home": self.position_mm <= 0.5,
            "at_end": self.position_mm >= self.travel_mm - 0.5,
            "shoot_through": self.shoot_through_events > 0,
            "jammed": self.jammed,
        }


@dataclass
class EnergyBudget:
    """Battery state-of-charge & solar/load energy balance with series-resistance voltage sag."""

    capacity_wh: float
    nominal_v: float = 12.0
    v_full: float = 12.8
    v_empty: float = 10.5
    r_internal_ohm: float = 0.08
    soc_pct: float = 100.0
    cutoff_v: float = 10.8
    reconnect_v: float = 11.4
    charge_efficiency: float = 0.90

    cutoff_active: bool = field(default=False, init=False)
    min_soc_pct: float = field(init=False)
    min_bus_v: float = field(init=False)

    def __post_init__(self) -> None:
        self.capacity_wh = finite(self.capacity_wh, "capacity_wh", lo=1e-3)
        self.nominal_v = finite(self.nominal_v, "nominal_v", lo=0.5)
        self.v_full = finite(self.v_full, "v_full", lo=0.5)
        self.v_empty = finite(self.v_empty, "v_empty", lo=0.1, hi=self.v_full)
        self.r_internal_ohm = finite(self.r_internal_ohm, "r_internal_ohm", lo=0.0)
        self.soc_pct = clamp(finite(self.soc_pct, "soc_pct", lo=0.0, hi=100.0), 0.0, 100.0)
        self.cutoff_v = finite(self.cutoff_v, "cutoff_v", lo=0.0)
        self.reconnect_v = finite(self.reconnect_v, "reconnect_v", lo=self.cutoff_v)
        self.charge_efficiency = finite(self.charge_efficiency, "charge_efficiency", lo=0.1, hi=1.0)
        self.min_soc_pct = self.soc_pct
        self.min_bus_v = self.ocv()

    def ocv(self) -> float:
        return self.v_empty + (self.v_full - self.v_empty) * (self.soc_pct / 100.0)

    def step(self, dt_s: float, load_w: float, pv_charge_w: float = 0.0) -> dict[str, float | bool]:
        dt = finite(dt_s, "dt_s", lo=0.0)
        load = finite(load_w, "load_w", lo=0.0)
        pv = finite(pv_charge_w, "pv_charge_w", lo=0.0)

        v_oc = self.ocv()
        effective_load = 0.0 if self.cutoff_active else load
        i_net = (effective_load - pv * self.charge_efficiency) / max(v_oc, 0.5)
        v_bus = max(0.0, v_oc - i_net * self.r_internal_ohm)

        if not self.cutoff_active and (v_bus <= self.cutoff_v or self.soc_pct <= 0.0):
            self.cutoff_active = True
        elif self.cutoff_active and v_oc >= self.reconnect_v and self.soc_pct > 2.0:
            self.cutoff_active = False

        energy_wh = (self.soc_pct / 100.0) * self.capacity_wh
        net_power_w = pv * self.charge_efficiency - (0.0 if self.cutoff_active else load)
        energy_wh = clamp(energy_wh + net_power_w * (dt / 3600.0), 0.0, self.capacity_wh)
        self.soc_pct = (energy_wh / self.capacity_wh) * 100.0
        self.min_soc_pct = min(self.min_soc_pct, self.soc_pct)
        self.min_bus_v = min(self.min_bus_v, v_bus)

        return {
            "soc_pct": self.soc_pct,
            "energy_wh": energy_wh,
            "ocv_v": v_oc,
            "bus_v": v_bus,
            "cutoff_active": self.cutoff_active,
        }


@dataclass
class AnalogChannel:
    """Linear analog sensor channel with NAMUR NE43 wire-break/high-fault, freeze, glitch, and noise."""

    eng_min: float
    eng_max: float
    v_at_min: float
    v_at_max: float
    full_scale_v: float = 5.0
    is_4_20ma: bool = False
    shunt_ohm: float = 250.0
    startup_grace_s: float = 0.0
    noise_v: float = 0.0
    seed_key: str = "analog"

    _step_count: int = field(default=0, init=False)
    _frozen_v: float | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.eng_min = finite(self.eng_min, "eng_min")
        self.eng_max = finite(self.eng_max, "eng_max")
        if self.eng_max == self.eng_min:
            raise ValueError("eng_max must differ from eng_min")
        self.v_at_min = finite(self.v_at_min, "v_at_min", lo=0.0)
        self.v_at_max = finite(self.v_at_max, "v_at_max", lo=0.0)
        self.full_scale_v = finite(self.full_scale_v, "full_scale_v", lo=0.1)
        self.shunt_ohm = finite(self.shunt_ohm, "shunt_ohm", lo=1.0)
        self.startup_grace_s = finite(self.startup_grace_s, "startup_grace_s", lo=0.0)
        self.noise_v = finite(self.noise_v, "noise_v", lo=0.0)

    def read_volts(
        self,
        eng_value: float,
        *,
        t_s: float = 0.0,
        fault: str | None = None,  # None | "open_wire" | "failed_high" | "frozen" | "glitch_zero"
    ) -> float:
        val = finite(eng_value, "eng_value")
        t = finite(t_s, "t_s", lo=0.0)
        self._step_count += 1

        if t < self.startup_grace_s:
            return 0.0
        if fault == "open_wire" or fault == "glitch_zero":
            return 0.0
        if fault == "failed_high":
            if self.is_4_20ma:
                # 21.5 mA across shunt resistor sits squarely inside NAMUR NE43 failed-high band (> 20.5 mA).
                return min(self.full_scale_v, 0.0215 * self.shunt_ohm)
            return self.full_scale_v

        frac = (val - self.eng_min) / (self.eng_max - self.eng_min)
        nominal_v = self.v_at_min + frac * (self.v_at_max - self.v_at_min)
        if fault == "frozen":
            if self._frozen_v is None:
                self._frozen_v = clamp(nominal_v, 0.0, self.full_scale_v)
            return self._frozen_v
        self._frozen_v = None
        noisy = nominal_v + _deterministic_noise(self.seed_key, self._step_count, self.noise_v)
        return clamp(noisy, 0.0, self.full_scale_v)

    def read_adc_ratio(self, eng_value: float, **kwargs: Any) -> float:
        return clamp(self.read_volts(eng_value, **kwargs) / self.full_scale_v, 0.0, 1.0)

    def is_namur_fault(self, volts: float) -> str | None:
        """Classify a 4-20 mA channel reading against NAMUR NE43 limits (< 3.6 mA or > 20.5 mA)."""
        if not self.is_4_20ma:
            return None
        ma = (finite(volts, "volts", lo=0.0) / self.shunt_ohm) * 1000.0
        if ma < NAMUR_LOW_MA:
            return "failed_low"
        if ma > NAMUR_HIGH_MA:
            return "failed_high"
        return None


@dataclass
class BouncingSwitch:
    """Mechanical contact (float switch, limit switch, door button) with transition bounce & stuck faults."""

    bounce_duration_s: float = 0.08
    bounce_period_s: float = 0.02
    initial_state: bool = False

    _stable_state: bool = field(init=False)
    _last_transition_t: float | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.bounce_duration_s = finite(self.bounce_duration_s, "bounce_duration_s", lo=0.0)
        self.bounce_period_s = finite(self.bounce_period_s, "bounce_period_s", lo=1e-4)
        self._stable_state = bool(self.initial_state)

    def read(self, true_state: bool, t_s: float, *, fault: str | None = None) -> bool:
        t = finite(t_s, "t_s", lo=0.0)
        if fault == "stuck_high":
            return True
        if fault == "stuck_low":
            return False
        desired = bool(true_state)
        if desired != self._stable_state:
            self._stable_state = desired
            self._last_transition_t = t
        if self._last_transition_t is not None and self.bounce_duration_s > 0.0:
            dt = t - self._last_transition_t
            if 0.0 <= dt < self.bounce_duration_s:
                phase = int(dt / self.bounce_period_s)
                return not desired if (phase % 2 == 0) else desired
        return self._stable_state


def check_relay_chatter(thermal: ThermalMass, max_toggles_per_s: float = 0.5) -> str | None:
    """Return a failure message if relay switching exceeds ``max_toggles_per_s``."""
    rate = thermal.toggle_rate_hz
    if rate > max_toggles_per_s:
        return (
            f"relay chatter: {thermal.heater_toggles} toggles in {thermal.elapsed_s:.1f} s "
            f"({rate:.2f} Hz > {max_toggles_per_s:g} Hz limit)"
        )
    return None


def check_ssr_pwm(thermal: ThermalMass, max_partial_share: float = 0.05) -> str | None:
    """Return a failure message if fast PWM / partial duty drives a zero-cross mains SSR."""
    share = thermal.partial_duty_share
    if share > max_partial_share:
        return (
            f"SSR fast-PWM violation: {thermal.partial_duty_steps}/{thermal.total_steps} steps "
            f"({share:.1%}) at partial duty (> {max_partial_share:.0%} limit)"
        )
    return None


_THERMAL_KEYS = ("heat_capacity_j_per_k", "ambient_c", "ua_w_per_k", "evap_w_per_k2", "heater_watts", "temp_c",
                 "probe_tau_s", "time_scale", "cutoff_c")
_TANK_KEYS = ("capacity_l", "level_pct", "fill_lpm", "drain_lpm", "drain_mode", "overflow_lip_pct",
              "overflow_span_pct", "overflow_limit_pct")
FAULTS = ("heater_failed_open", "heater_stuck_on", "supply_cut", "drain_stalled", "probe_reads_zero", "probe_open",
          "probe_stuck", "leak", "cold_inlet")


class HeatedTank:
    """A heated mass, with a tank of liquid when ``tank`` is given, described in JSON and wired for
    ``firmware_sim``'s plant exchange: ``step(t, outputs)`` answers the volts and levels the controller reads.

        {"kind": "heated_tank",
         "thermal": {"heat_capacity_j_per_k": 88000, "heater_watts": 900, "ambient_c": 30, "temp_c": 25},
         "tank": {"capacity_l": 20, "level_pct": 70, "fill_lpm": 0.6, "drain_lpm": 0.5, "drain_mode": "overflow"},
         "inlet_c": 22, "dry_below_pct": 10,
         "probe": {"analog": "temp", "volts_at_0c": 0.0, "volts_at_100c": 4.0},
         "level_switches": [{"digital": "low", "trip_pct": 30, "active_when_below": true}],
         "level_analog": {"analog": "level", "volts_empty": 0.5, "volts_full": 4.5},
         "faults": [{"kind": "heater_failed_open", "from_s": 150}, {"kind": "leak", "from_s": 60, "lpm": 3}]}

    The controller's outputs are named ``heater``, ``fill`` and ``drain``. Faults: ``heater_failed_open``,
    ``heater_stuck_on`` (a welded relay or shorted SSR: the element heats whatever the sketch commands),
    ``supply_cut``, ``drain_stalled``, ``leak`` (``lpm``), ``cold_inlet`` (``inlet_c``), ``probe_reads_zero`` (the
    probe answers as at 0 C), ``probe_open`` (0 V at the terminal; a board with a pull-up reads its rail instead, so
    say so with the probe's own voltages) and ``probe_stuck`` (the reading freezes). A fault holds from ``from_s``
    until ``until_s`` (to the end when absent); of two that overlap, the first listed counts. Water that flows in
    is at ``inlet_c``, or at the ambient temperature when that is absent. ``summary()`` says what happened to the
    process; with a ``time_scale`` its seconds and energy are those of the sped-up run.
    """

    def __init__(self, spec: dict[str, Any]):
        if not isinstance(spec, dict) or not isinstance(spec.get("thermal"), dict):
            raise ValueError("heated_tank: thermal must be an object with heat_capacity_j_per_k")
        unknown = sorted(set(spec) - {"kind", "thermal", "tank", "inlet_c", "dry_below_pct", "probe", "level_switches",
                                      "level_analog", "faults"})
        unknown += sorted(f"thermal.{k}" for k in set(spec["thermal"]) - set(_THERMAL_KEYS))
        tank = spec.get("tank")
        if tank is not None and not isinstance(tank, dict):
            raise ValueError("heated_tank: tank must be an object")
        unknown += sorted(f"tank.{k}" for k in set(tank or {}) - set(_TANK_KEYS))
        if unknown:
            raise ValueError(f"heated_tank: unknown field(s) {', '.join(unknown)}")
        self.thermal = ThermalMass(**spec["thermal"])
        self.tank = LiquidTank(**tank) if tank is not None else None
        self.inlet_c = None if spec.get("inlet_c") is None else finite(spec["inlet_c"], "inlet_c", lo=-50.0, hi=150.0)
        self.dry_below_pct = (None if spec.get("dry_below_pct") is None
                              else finite(spec["dry_below_pct"], "dry_below_pct", lo=0.0, hi=100.0))
        probe = self._entry(spec.get("probe") or {}, "probe", ("analog", "volts_at_0c", "volts_at_100c"))
        self.probe_name = self._name(probe.get("analog", "temp"), "probe.analog")
        self.v0 = finite(probe.get("volts_at_0c", 0.0), "probe.volts_at_0c", lo=0.0, hi=50.0)
        self.v100 = finite(probe.get("volts_at_100c", 1.0), "probe.volts_at_100c", lo=0.0, hi=50.0)
        self.switches = []
        for i, sw in enumerate(self._list(spec.get("level_switches"), "level_switches")):
            sw = self._entry(sw, f"level_switches[{i}]", ("digital", "trip_pct", "active_when_below"))
            if self.tank is None:
                raise ValueError(f"heated_tank: level_switches[{i}] needs a tank")
            below = sw.get("active_when_below", False)
            if not isinstance(below, bool):
                raise ValueError(f"heated_tank: level_switches[{i}].active_when_below must be true or false")
            self.switches.append((self._name(sw.get("digital"), f"level_switches[{i}].digital"),
                                  finite(sw.get("trip_pct"), f"level_switches[{i}].trip_pct", lo=0.0, hi=100.0), below))
        self.level_analog = None
        if (la := spec.get("level_analog")) is not None:
            la = self._entry(la, "level_analog", ("analog", "volts_empty", "volts_full"))
            if self.tank is None:
                raise ValueError("heated_tank: level_analog needs a tank")
            self.level_analog = (self._name(la.get("analog"), "level_analog.analog"), finite(la.get("volts_empty", 0.0), "level_analog.volts_empty", lo=0.0, hi=50.0),
                                 finite(la.get("volts_full", 5.0), "level_analog.volts_full", lo=0.0, hi=50.0))
        self.faults = []
        for i, f in enumerate(self._list(spec.get("faults"), "faults")):
            if not isinstance(f, dict) or f.get("kind") not in FAULTS:
                raise ValueError(f"heated_tank: faults[{i}].kind must be one of {', '.join(FAULTS)}")
            f = self._entry(f, f"faults[{i}]", ("kind", "from_s", "until_s") + {"leak": ("lpm",), "cold_inlet": ("inlet_c",)}.get(f["kind"], ()))
            if f["kind"] in ("supply_cut", "drain_stalled", "leak") and self.tank is None:
                raise ValueError(f"heated_tank: faults[{i}] ({f['kind']}) needs a tank")
            start = finite(f.get("from_s", 0.0), f"faults[{i}].from_s", lo=0.0)
            end = math.inf if f.get("until_s") is None else finite(f["until_s"], f"faults[{i}].until_s", lo=start)
            value = None
            if f["kind"] == "leak":
                value = finite(f.get("lpm"), f"faults[{i}].lpm", lo=0.0)
            elif f["kind"] == "cold_inlet":
                value = finite(f.get("inlet_c"), f"faults[{i}].inlet_c", lo=-50.0, hi=150.0)
            self.faults.append((f["kind"], start, end, value))
        self.t = 0.0
        self.steps = 0
        self._held_reading: float | None = None
        self.temp_range = [self.thermal.temp_c, self.thermal.temp_c]
        self.level_range = [self.tank.level_pct, self.tank.level_pct] if self.tank else None
        self.heater_on_dry_s = 0.0
        self.energy_wh = 0.0

    @staticmethod
    def _entry(value: Any, where: str, keys: tuple[str, ...]) -> dict[str, Any]:
        """An object with only the fields HS reads: a misspelt field would otherwise be a fault that never ends."""
        if not isinstance(value, dict):
            raise ValueError(f"heated_tank: {where} must be an object")
        if unknown := sorted(set(value) - set(keys)):
            raise ValueError(f"heated_tank: unknown field(s) {', '.join(f'{where}.{k}' for k in unknown)}")
        return value

    @staticmethod
    def _list(value: Any, where: str) -> list[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError(f"heated_tank: {where} must be a list")
        return value

    @staticmethod
    def _name(value: Any, where: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"heated_tank: {where} must be the name of one of the plant's inputs")
        return value.strip()

    def _fault(self, kind: str, t: float) -> tuple[bool, float | None]:
        for name, start, end, value in self.faults:
            if name == kind and start <= t < end:
                return True, value
        return False, None

    def step(self, t: float, outs: dict[str, Any]) -> dict[str, dict[str, float | int]]:
        dt, self.t = max(0.0, t - self.t), t
        heater = clamp(float(outs.get("heater", 0.0)), 0.0, 1.0)
        q_in, level, transfer = 0.0, None, 1.0
        if self.tank is not None:
            leaking, leak_lpm = self._fault("leak", t)
            res = self.tank.step(dt, float(outs.get("fill", 0.0)), float(outs.get("drain", 0.0)),
                                 supply_available=not self._fault("supply_cut", t)[0],
                                 drain_stalled=self._fault("drain_stalled", t)[0], leak_lpm=leak_lpm if leaking else 0.0)
            q_in, level = float(res["q_in_lpm"]), float(res["level_pct"])
            self.level_range = [min(self.level_range[0], level), max(self.level_range[1], level)]
            if self.dry_below_pct is not None and level < self.dry_below_pct:
                transfer = 0.2  # an element out of the liquid heats little of it
                if heater > self.thermal.on_threshold:
                    self.heater_on_dry_s += dt
        cold, cold_c = self._fault("cold_inlet", t)
        if self._fault("heater_stuck_on", t)[0]:
            heater = 1.0  # the element is live whatever the output says; only a cutoff in the plant can stop it
        th = self.thermal.step(dt, heater, inflow_lpm=q_in, inflow_temp_c=cold_c if cold else self.inlet_c,
                               heater_failed_open=self._fault("heater_failed_open", t)[0], heat_transfer=transfer)
        self.steps += 1
        self.energy_wh += float(th["electrical_w"]) * dt / 3600.0
        self.temp_range = [min(self.temp_range[0], self.thermal.temp_c), max(self.temp_range[1], self.thermal.temp_c)]
        reading = 0.0 if self._fault("probe_reads_zero", t)[0] else clamp(float(th["probe_c"]), 0.0, 100.0)
        if self._fault("probe_stuck", t)[0]:
            self._held_reading = reading if self._held_reading is None else self._held_reading
            reading = self._held_reading
        else:
            self._held_reading = None
        # a probe that reads zero still answers with its 0 C voltage; an open wire leaves the terminal at 0 V
        analog = {self.probe_name: 0.0 if self._fault("probe_open", t)[0]
                  else self.v0 + (self.v100 - self.v0) * reading / 100.0}
        if self.level_analog is not None:
            name, empty, full = self.level_analog
            analog[name] = empty + (full - empty) * level / 100.0
        digital = {name: int(self.tank.switch_state(trip, active_when_below=below)) for name, trip, below in self.switches}
        return {"analog": analog, "digital": digital}

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": "heated_tank", "seconds": round(self.t, 3), "steps": self.steps,
            "time_scale": self.thermal.time_scale,
            "temp_c": {"min": round(self.temp_range[0], 3), "max": round(self.temp_range[1], 3),
                       "end": round(self.thermal.temp_c, 3)},
            "heater": {"toggles": self.thermal.heater_toggles, "toggles_per_s": round(self.thermal.toggle_rate_hz, 4),
                       "partial_duty_share": round(self.thermal.partial_duty_share, 4),
                       "energy_wh": round(self.energy_wh, 3), "cutoff_tripped": self.thermal.cutoff_tripped},
        }
        if self.tank is not None:
            out["level_pct"] = {"min": round(self.level_range[0], 3), "max": round(self.level_range[1], 3),
                                "end": round(self.tank.level_pct, 3)}
            out["overflowed"] = self.tank.overflowed
            out["heater_on_dry_s"] = round(self.heater_on_dry_s, 3)
        out["claim_boundary"] = ("A lumped model: one temperature for the whole mass, flows that switch at once, no "
                                 "stratification, boiling or sensor noise. The figures are the caller's, not measured.")
        return out


def from_spec(spec: Any) -> Any:
    """A plant model from its JSON description, for callers that cannot pass a Python object."""
    if not isinstance(spec, dict) or spec.get("kind") != "heated_tank":
        raise ValueError("plant.library.kind must be 'heated_tank'")
    try:
        return HeatedTank(spec)
    except TypeError as exc:
        raise ValueError(f"heated_tank: {exc}") from exc
