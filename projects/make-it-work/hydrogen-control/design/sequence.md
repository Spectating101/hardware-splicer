# Operating Sequence & Safety Interlocks (`sequence.md`)

## 1. Pre-Start Checks (`STATE_IDLE`)

At power-up (or after a completed `STOP`), the controller is in `STATE_IDLE`:
- `rectifier_enable` (`D22`) = `LOW` (`K1` open), `current_setpoint` (`D5`) = `0%` (`0 A`).
- `h2_outlet` (`D6`), `h2_vent` (`D7`), `o2_vent` (`D8`), `cooling_valve` (`D9`) = `0%` (closed).
- `makeup_pump` (`D23`) = `LOW`, `pump_enable` (`D25`) = `LOW`, `alarm` (`D24`) = `LOW`.

When `START` is received over serial:
1. **Level Interlock:** `40.0% <= level <= 80.0%` **AND** `low_low_level` (`D26`) is `HIGH` (`> 25%`).
2. **Fault & Safety Interlock:** `faultFlags == 0`, `h2_detector <= 25.0% LEL`, `temperature < 79.0 °C`, `28.0 <= concentration <= 33.0 wt%`.
3. **Hardwired Interlocks (Panel):** Door E-stop NC (`estop_a–estop_b`), H2 detector NC (`h2ok_a–h2ok_b`), stack `TSW1` 85 °C NC thermostat, and `Q3` MPCB auxiliary contact must all be closed for power contactors `K1` and `K2` to pull in.
4. If software checks pass, controller replies `STARTING` and enters `STATE_RUNNING`. Otherwise it remains in `STATE_IDLE` and replies `FAULT CANNOT START`.

---

## 2. Start-Up, Warm-Up & Pressurisation (`STATE_RUNNING`)

1. **Enable Auxiliary & Power:** `pump_enable` (`D25`) = `HIGH` (`K2` closes, circulating 30 wt% KOH) and `rectifier_enable` (`D22`) = `HIGH` (`K1` closes).
2. **Cold-Stack Current Limit (`T <= 50.5 °C`):**
   - While `temperature <= 50.5 °C`, effective current target is capped at `min(targetLoadPct, 49.5%)` (`<= 99 A`, strictly `<= 50%` of 200 A).
   - `current_setpoint` ramps up from `0%` at **`1.8%/s`** (`<= 2.0%/s` limit).
   - `cooling_valve` stays **`0%` (closed)** below `64.0 °C` so stack heat warms the electrolyte rapidly.
3. **Pressurisation (`0 -> 8 bar`):**
   - `h2_outlet` stays **`0%` (closed)** until `h2_pressure >= 7.85 bar(g)`.
   - `o2_vent` runs PI control tracking `o2_pressure = h2_pressure`, holding `|P_H2 - P_O2| <= 0.30 bar` at all times.
   - If `h2_pressure` leads `o2_pressure` by `> 0.08 bar`, `h2_vent` proportionally trims the excess (`dP/dt` rate-limited above `-0.35 bar/s`).
4. **Warm Ramp & Hydrogen Delivery (`T > 50.5 °C`, `P_H2 >= 7.85 bar`):**
   - Once `temperature > 50.5 °C`, the 49.5% cap is lifted and `current_setpoint` ramps smoothly to `targetLoadPct` at `1.8%/s`.
   - Once `h2_pressure >= 7.85 bar(g)`, `pressurised` latches `true` and `h2_outlet` opens smoothly (slew-rate and `dP/dt` limited) under PI control to hold **`8.0 ± 0.5 bar(g)`** while delivering hydrogen into the 4 bar customer line (`h2_vent` remains `0%` closed so `>= 90%` — nominally `100%` — of produced H2 is delivered).

---

## 3. Steady Running & Load Changes

- **Load Changes (`SET LOAD <0-100>`):** Controller immediately replies `LOAD <n>`, saves to EEPROM, and ramps `current_setpoint` up or down toward `<n>%` at `1.8%/s` (clamped at `49.5%` if cold).
- **Temperature Control:** Above `64.0 °C`, `cooling_valve` modulates under PI control around **`68.0 °C`**, holding stack temperature safely inside **`55–80 °C`** across 30–100% load changes.
- **Level & KOH Concentration Management:**
  - When `level <= 49.5%`, `makeup_pump` turns ON until `level >= 53.5%`, keeping concentration tightly near `30 wt%` (`28–33 wt%` band).
  - Hard run timer stops `makeup_pump` at **`55 s`** (`< 60 s` limit) with a `10 s` cooldown.
  - **No-Water Fault Detection:** While pumping, if `level` drops `>= 0.6%` below its pumping peak (after `1.5 s`) or rises `< 0.3%` over any `7.0 s` window, the controller latches `FAULT_NO_WATER`, stops `makeup_pump`, lights `alarm` (`D24`), and executes an **ordered shutdown** (`STOPPING_RAMP -> STOPPING_DEPRESS`) well before reaching the `25%` low-low switch.

---

## 4. Normal Ordered Shutdown (`STOP` -> `STATE_STOPPING_RAMP` -> `STATE_STOPPING_DEPRESS`)

When `STOP` is received (or `FAULT_NO_WATER` / `FAULT_LOW_LOW` triggers):
1. Controller replies `STOPPING` (on `STOP` command) and enters `STATE_STOPPING_RAMP`.
2. **Step 1 — Current Ramp-Down:** `rectifier_enable` stays `HIGH` while `current_setpoint` ramps down to `0%` at `1.8%/s`. `h2_outlet` and `o2_vent` continue holding `8.0 bar` and `|P_H2 - P_O2| <= 0.3 bar` as gas production tapers off.
3. **Step 2 — Rectifier Disable:** Once `current_setpoint == 0%` for `300 ms` (allowing the rectifier's `0.2 s` ramp to settle at `0 A`), `rectifier_enable` (`D22`) is set `LOW` (`K1` opens) and `h2_outlet` closes (`0%`).
4. **Step 3 — Coordinated Depressurisation (`STATE_STOPPING_DEPRESS`):**
   - A shared `depressTarget` starts at `0.5 * (P_H2 + P_O2)` and ramps downward at **`0.30 bar/s`** (safely below the **`0.50 bar/s`** foaming limit, enforced by a `160 ms` filtered `dP/dt >= -0.35 bar/s` guard).
   - Both `h2_vent` and `o2_vent` track `depressTarget` with cross-differential feedback so `|P_H2 - P_O2| <= 0.30 bar` throughout.
5. **Step 4 — Completion:** Once both `P_H2 < 0.15 bar` and `P_O2 < 0.15 bar` for `1.0 s`, vents close and state returns to `STATE_IDLE` (or `STATE_FAULT_LOCKOUT` if a fault caused the stop).

---

## 5. Emergency Shutdown (`STATE_EMERGENCY_DEPRESS` -> `STATE_FAULT_LOCKOUT`)

Triggered immediately on **Enclosure H2 > 25% LEL**, **Stack Temperature >= 79.0 °C** (cooling failure), or **Separator Pressure >= 9.5 bar(g)**:

1. **Software Action (`<= 20 ms`, rectifier off `< 0.2 s` << `1 s`):**
   - `rectifier_enable` (`D22`) -> `LOW`, `current_setpoint` -> `0%`.
   - `h2_outlet` -> `0%` (closed), `makeup_pump` -> `LOW`, `alarm` (`D24`) -> `HIGH`.
   - Enters `STATE_EMERGENCY_DEPRESS`: depressurises H2 and O2 together at `<= 0.30 bar/s` (`< 0.50 bar/s`) with `|P_H2 - P_O2| <= 0.30 bar` down to `< 0.15 bar`, then locks out in `STATE_FAULT_LOCKOUT` (requiring `RESET` after fault clears).
2. **Parallel Hardwired Panel Interlocks (`< 10 ms`, independent of MCU):**
   - **Door E-Stop (`ESTOP`):** Drops `K_ESTOP_R` and `K_ESTOP_P`, opening both `K1` (rectifier) and `K2` (pump).
   - **H2 Detector Relay (`h2ok_a–h2ok_b`):** Opens `K1` coil circuit directly, cutting rectifier 3-phase power.
   - **Stack Thermostat (`TSW1`, 85 °C NC):** Opens `K1` coil circuit directly if stack reaches 85 °C, cutting rectifier 3-phase power while leaving `K2` (pump) able to circulate if `en_pump` is active.
