# Operating Sequences & Safety Interlocks

## 1. Cold Power-Up & Residual Pressure Check
1. Apply `220 VAC` 3-phase supply (`CB_MAIN`, `CB_RECT`, `MPCB_PUMP`, `CB_CTL`).
2. `PSU_24V_5A` establishes `24 VDC` across `p24` (`F_24`, PLC/HMI/AI/DO bus) and `p24_safe` (`F_SAFE`, safety latch/permissive bus). The hardwired safety relay `K_SAFE` remains **de-energised** (`K_RECT` locked out) until the operator presses the door **RESET** button (`rst_a`–`rst_b`), provided E-stop (`estop`), enclosure H2 relay (`h2ok`), and stack `85 °C` over-temp switch (`TSW_NC_85C`) are all healthy.
3. On PLC cold start (`init_done = FALSE`), all outputs start `FALSE` and `%MW0` (`command`, `D0`) is cleared; `%MW1` (`load_set`, `D20000`), `%MW2` (`load_in_use`, `D20001`), and all setpoints/limits (`%MW3`–`%MW27` mapped to `D20002`–`D20026`) are retained across power loss (`D20000`–`D23999` default latched range on `AS218RX-A`). A `5 s` transmitter power-on warm-up window (cleared immediately once all 7 analog loops read `0.92–5.20 V`) gates both wire-fault and process-limit trips while transmitters boot, while still alarming within `<= 5 s` if a loop remains faulted from power-on.
4. Once transmitters are online, if either separator holds residual pressure (`> 0.20 bar`), the PLC enters `STATE 4 (DEPRESS)` automatically to bleed both sides together under closed-loop `dP/dt` rate control (`~0.35 bar/s`, `<= 0.5 bar/s`, `|dp| <= 0.3 bar`) down to `< 0.05 bar`, **without** restarting the stack, before entering `STATE 0 (IDLE)`.

## 2. Normal Start-Up Sequence (`IDLE -> PURGE -> RUN`)
1. **Start Permissives**: Operator sends `START` (`%MW0 := 1` on HMI or presses door **START** `%IX0.2`). Allowed **only** when `state = IDLE`, `safety_ok` (`%IX0.4`) is `TRUE`, no fault is latched, `low_low_level` (`%IX0.0`) is `TRUE`, and separator level is in `40–80%`.
2. **N2 Purge (`STATE 1: PURGE`, `30 s`)**:
   - Start electrolyte circulation pump (`%QX0.3`); verify `flow_ok` (`%IX0.1`) after `0.5 s` spin-up grace.
   - Open `n2_purge` solenoid (`%QX0.4`) and ramp `h2_vent` (`%QW2`) and `o2_vent` (`%QW3`) to `100%` (`h2_outlet = 0%`).
   - Hold for `30 s` (`> 4.6` purge time constants) until residual air in the H2 separator is `< 1%`.
3. **Warm-Up & Pressurise (`STATE 2: RUN`)**:
   - Close `n2_purge`, close `h2_vent` and `o2_vent`, and set `rectifier_enable` (`%QX0.0`) `TRUE`.
   - Ramp `current_setpoint` (`%QW0`) at `<= 3.94 A/s` (`1.97%/s < 2%/s`), capped at `100 A` (`50%`) while `temp_c < 50 °C`.
   - Keep `h2_outlet` (`%QW1`) closed while pressurising; regulate `o2_vent` to track `ph2_bar` within `±0.3 bar`.
   - When `ph2_bar >= 7.85 bar`, latch `pressurised := TRUE` and regulate `h2_outlet` at `8.0 ± 0.5 bar` via PI + feed-forward.
4. **Full Load & Thermal/Level Regulation**:
   - Once `temp_c >= 50.0 °C`, lift the `50%` cap and ramp smoothly at `<= 3.94 A/s` to `load_in_use` (`30–100%`).
   - Cooling solenoid (`%QX0.1`) cycles ON at `72 °C` and OFF at `64 °C` (`>= 11 s` dwell) only while `flow_ok` is `TRUE`, holding `55–80 °C`.
   - Make-up pump (`%QX0.2`) turns ON at `level <= 46%` and OFF at `level >= 60%` (max `50 s` run), holding level in `40–80%` and KOH concentration in `28–33 wt%`.

## 3. Normal Load Changes & Orderly Stop (`RUN -> RAMPDOWN -> DEPRESS -> IDLE`)
1. **Load Change**: HMI writes `load_set` (`%MW1`). PLC updates `load_in_use := MAX(MIN(load_set, 100), 30)` and ramps `current_setpoint` at `<= 3.94 A/s`.
2. **Orderly Stop**: HMI sends `STOP` (`%MW0 := 2`) or operator presses door **STOP** (`%IX0.3`).
   - `STATE 3 (RAMPDOWN)`: Ramp stack current to `0 A` at `<= 3.94 A/s` while running the same H2 pressure regulation (`h2_outlet` closed below `4.2 bar`, H2 vent relief above `8.7 bar`) and O2 differential tracking (`|ph2 - po2| <= 0.3 bar`).
   - `STATE 4 (DEPRESS)`: Disable rectifier (`%QX0.0 := FALSE`), close `h2_outlet`, and open `h2_vent` + `o2_vent` under closed-loop `dP/dt` rate control (`~0.35 bar/s <= 0.5 bar/s`, `|dp| <= 0.3 bar`) until both sides are `< 0.05 bar`, then stop `circulation_pump` and return to `IDLE`.

## 4. Faults & Hardwired / Software Emergency Interlocks

| Fault / Condition | Detection | Action & Latched State |
| :--- | :--- | :--- |
| **Hardwired E-Stop / H2 Relay / 85 °C Over-Temp** | `estop_a-b`, `h2ok_a-b`, or `TSW_NC_85C` (JUMO `605055/0020`, `24 VDC` `36.9 mA` gold contacts) opens | `K_SAFE` drops immediately, cutting `K_RECT` coil via `safe_perm` + diode-resistor fast drop-out (`< 35 ms`, `< 0.1 s` limit) independently of PLC, and `K_SAFE_AUX` drops `safety_ok` (`%IX0.4`) to `FALSE`. PLC latches `STATE 5 (FAULT)` (`rectifier_enable := FALSE`, `circulation_pump := FALSE`, `h2_outlet := 0`, alarm ON, depressurise `<= 0.5 bar/s`). Hardware latch stays off until fault clears AND door **RESET** is pressed; PLC `FAULT` clears only when panel **RESET** (`%MW0 := 3`) is also sent with all fault conditions healthy. |
| **No Electrolyte Flow** | `NOT flow_ok` (`%IX0.1`) for `0.2 s` while pump running | Immediate `do_cool_valve := FALSE` (`0 ms` when `flow_ok` opens) and `STATE 5 (FAULT)` after `0.2 s` debounce: rectifier OFF, circulation pump OFF, cooling OFF, alarm ON, depressurise within `0.5 bar/s`. |
| **Enclosure H2 >= 25% LEL** | `h2_detector` (`%IW5`) `>= 25.0%` | Immediate `STATE 5`: rectifier OFF (`< 0.1 s`), circulation pump OFF, `h2_outlet := 0`, alarm ON, depressurise (`<= 0.5 bar/s`). Hardwired `h2ok` contact also drops `K_SAFE`. |
| **H2-in-O2 >= 1.95%** | `hto` (`%IW6`) `>= 1.95%` | Immediate `STATE 5`: rectifier OFF, circulation pump OFF, `h2_outlet := 0`, alarm ON, depressurise (`<= 0.5 bar/s`). |
| **Cooling Failure / Over-Temp** | `temperature` (`%IW0`) `>= 81.0 °C` | Immediate `STATE 5`: rectifier OFF before `85 °C`, circulation pump OFF, `h2_outlet := 0`, alarm ON, depressurise. |
| **Low-Low Level (`<= 25%`)** | `NOT low_low_level` (`%IX0.0`) or `level <= 25%` | Immediate `STATE 5`: rectifier OFF, make-up pump OFF, circulation pump OFF immediately (prevents pumping KOH out a leak), alarm ON, depressurise. |
| **Broken Transmitter Wire / Fail-Low or Fail-High** | Any `%IW0`–`%IW6` `< 0.92 V` (`< 3.68 mA`) or `> 5.20 V` (`> 20.8 mA`) after warm-up | Immediate `STATE 5`: rectifier OFF within `20 ms` (`< 2 s`), circulation pump OFF, alarm ON, closed-loop `dP/dt` depressurisation on remaining healthy PT down to `<= 0.05 bar` (or `cfg_blind_dep_s` `55 s` dual-PT blowdown at `<= 0.43 bar/s`). Ignored by **RESET** / **START** while fault remains active; if residual pressure `> 0.10 bar` remains when restored, **RESET** enters `DEPRESS` before `IDLE`. |
| **Make-Up Water Failure** | Level fails to rise `> 0.15%` in `12 s` or drops `0.8%` while pumping | Stop make-up pump, light alarm, execute orderly `RAMPDOWN` then `DEPRESS` -> latched `FAULT` before reaching `25%` LL switch. |
| **KOH Conc Out of Range** | `concentration < 28%` or `> 33 wt%` | Light `do_alarm` (`%QX0.5`). |
