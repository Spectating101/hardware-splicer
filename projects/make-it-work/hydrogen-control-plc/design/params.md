# Control Parameters, HMI Commands & Customer Tuning Guide

## 1. HMI Commands & Memory Words (Latched Register Mapping)

On the Delta **DVP20EX200R** (`DVP-ES2/EX2` series), the latched data-register areas (`D408`–`D599` and `D2000`–`D3919`) are fixed in hardware and cannot be modified, while `D0`–`D407` are general (unlatched) registers. Map `%MW1` (`load_set`) to `D408` and `%MW2` (`load_in_use`) to `D409` so the operator load setpoint survives any power cut, and keep `%MW0` (`command`) in unlatched `D0` so stale commands never persist across power loss.

| Word | PLC Register | Name | Range / Values | Default | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `%MW0` | `D0` (unlatched) | `command` | `0`, `1`, `2`, `3` | `0` | HMI writes `1` for **START**, `2` for **STOP**, or `3` for **RESET** (clear latched fault once conditions are healthy); the PLC acknowledges by immediately resetting `%MW0 := 0`. |
| `%MW1` | `D408` (latched) | `load_set` | `0`–`100` (%) | Retained (`0` at factory) | Operator load setpoint in percent of `200 A` full stack current. Retained across power cuts in fixed latched register `D408`. |
| `%MW2` | `D409` (latched) | `load_in_use` | `30`–`100` (%) | `30` | Actual load percentage the stack will run. Any `load_set < 30%` is clamped to `min_load_pct` (`30%`) so H2 crossover in O2 stays safely below `2%`. |

## 2. Process & Safety Parameters in `plc/main.st`

| Parameter (`main.st` variable) | Default | Units | Purpose & Customer Adjustment Rule |
| :--- | :--- | :--- | :--- |
| `min_load_pct` | `30.0` | `%` (`60 A`) | Minimum steady operating load to keep H2-in-O2 `< 2%` (`~1.35%` at `8 bar`). Adjust only after verifying diaphragm crossover on the customer's stack; never exceed `30%` unless agreed. |
| `max_step_a` | `0.079` (`3.95 A/s`) | `A / 20 ms` | Current ramp rate up and down (`1.975%/s` of `200 A`, below the `2%/s` limit). Scale with `0.02 * I_MAX * 0.02` if a different rectifier rating is ordered. |
| `cold_cap_a` / Cold threshold | `100.0` / `50.0` | `A` / `°C` | Caps stack current at `50%` (`100 A`) while `temp_c < 50.0 °C` to prevent high cell voltage and diaphragm stress. |
| Cooling ON / OFF (`temp_c`) | `72.0` / `64.0` | `°C` | Hysteresis band holding stack inside `55–80 °C`. Minimum dwell `11.0 s` (`cool_dwell_s`) limits cooling solenoid to `<= 6 ops/min` (override at `>= 79.0 °C`). |
| Software Over-Temp Trip | `81.0` | `°C` | Cuts rectifier and alarms before the `85.0 °C` hardwired `TSW_NC_85C` limit. |
| `tmr_purge` | `T#30s` | `s` | N2 purge duration with H2/O2 vents open (`> 30%`) before enabling rectifier (`air < 1%`). For a real skid (unscaled separator volume ~40x larger), increase `tmr_purge` to match the real N2 sweep time constant (`~5 * tau`) or purge flow totaliser. |
| H2 Delivery Setpoint | `8.0` (`pressurised` at `7.85`) | `bar` | Keeps H2 outlet closed until `7.85 bar`, then regulates `8.0 ± 0.5 bar` via PI (`Kp = 1.0`, `Ki = 0.15`) + current feed-forward `0.5 * (I / 200)`. |
| O2 Differential Pressure Gain | `0.50 * gain_o2` | `bar` | Keeps `|po2 - ph2| <= 0.3 bar` at all times via gain-scheduled PI tracking `ph2_bar`. |
| Depressurise Rate Target / Cap | `0.35` / `0.43` | `bar/s` | Throttles H2 and O2 vents smoothly below the `0.5 bar/s` foaming limit while maintaining `|dp| <= 0.3 bar`. |
| Level Pump ON / OFF | `46.0` / `60.0` | `%` | Maintains separator level inside `40–80%` (and concentration inside `28–33 wt%`). |
| `pump_on_s` Max / Water Fail | `50.0` / `10.0` | `s` | Hard cap `< 60 s` continuous pump run. Triggers orderly shutdown & alarm if level fails to rise by `0.3%` in `10 s` or drops `0.8%` mid-fill. |
| Concentration Alarm Band | `28.0`–`33.0` | `wt%` | Sets `do_alarm` whenever KOH concentration moves outside `28–33 wt%`. |
| Emergency Trip Thresholds | `25.0% LEL`, `1.95% HTO`, `<= 25%` LL, `< 0.9 V` wire | — | Immediate latched shutdown (`rectifier_enable := FALSE`, `h2_outlet := 0`, alarm ON, controlled depressurisation). Live-zero `< 0.9 V` (`< 3.6 mA` NAMUR NE43) activates after transmitter power-on warm-up (`<= 5 s` max, or as soon as all 7 loops read `>= 0.9 V`). |

## 3. Scaling Constants for Future Customer Orders
When tailoring this standardised package for a larger or smaller skid (`I_MAX`, `V_H2`, `V_O2`, valve `Cv`):
1. Update `2.0 * INT_TO_REAL(hmi_load_used)` and `ao_curr_sp` scaling (`200.0`) to the customer's `I_MAX`.
2. Update `max_step_a := 0.0195 * I_MAX * 0.02`.
3. Update `tmr_purge` for the customer's physical separator gas volume and N2 purge flowrate so residual O2/air is verified `< 1%` before current enable.
4. Update the feed-forward valve coefficients (`0.1900`, `0.2516`, `0.0075`, `0.50`) from the customer's control valve `Cv` and separator volumes.
