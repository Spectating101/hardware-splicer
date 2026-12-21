# Bench Test Procedure — Camera Lens Warming Pad

Perform every test below on the first assembled unit before delivery to the client.

## 1. Pre-Power & Continuity Checks (Mains Unplugged)

1. **[TP-CONT-01] Power Rail Isolation**: Measure resistance across `PJ-002A` (`V12_RAW` to `GND`) and on `+5V` to `GND` (`D24V5F5` output).
   - **Pass**: `> 100 ohm` on 12 V rail (charging cap rises > 1 kOhm), `> 1 kOhm` on 5 V rail. No shorts.
2. **[TP-CONT-02] Fuse & Gate Pulldown**: Verify `0217002.HXP` 2 A fuse continuity `< 0.2 ohm`. Measure resistance from `IRLZ44NPBF` Gate to `GND`.
   - **Pass**: `10.0 kOhm +/- 5%` (ensures MOSFET stays OFF during reset/boot).
3. **[TP-CONT-03] Heater Resistance**: Measure `SRFG-105/10-12V` pad resistance disconnected from board.
   - **Pass**: `11.4 .. 12.6 ohm` (~12 W at 12.0 V).
4. **[TP-CONT-04] Sensor Open-Wire Pulldown**: With `TMP36GT9Z` disconnected, measure `A0` to `GND`.
   - **Pass**: `100 kOhm +/- 5%` (forces `0.0 V` open-wire fault instead of floating).

## 2. Power-Path & Regulation Tests (240 V Mains Connected)

5. **[TP-PWR-01] Adapter & Rail Voltage (No-Load & Full 12 W Load)**:
   - Connect `GST25B12-P1J` via `394001-01` to 240 V AC mains. Measure `V12_RAIL` with heater OFF and with heater ON (`1.0 A`).
   - **Pass**: `11.40 V <= V12_RAIL <= 12.60 V` under both states (expected `11.95 .. 12.20 V`).
6. **[TP-PWR-02] 5 V Logic Rail**: Measure `D24V5F5` output at Arduino `5V` pin.
   - **Pass**: `4.85 V <= V5 <= 5.15 V`, ripple `< 50 mVpp`.
7. **[TP-PWR-03] Mains Wall Power Draw**: Measure total 240 V AC wall power with a plug-in wattmeter while heater is ON.
   - **Pass**: `<= 16.5 W` active heating (`~14.5 W` nominal), `<= 3.0 W` steady-state holding at 32 C ambient.

## 3. Closed-Loop Thermal & Display Verification

8. **[TP-FUNC-01] Startup Grace & OLED Readout**:
   - Wrap pad around test lens at room temperature (~25-32 C) and apply 12 V power.
   - **Pass**: OLED displays `LENS WARMER`, ambient temperature within `+/- 2.0 C` of reference thermocouple, `SET : 40.0C`, and keeps `HEAT: OFF` for the first `2.0 s` before switching to `HEAT: ON`.
9. **[TP-FUNC-02] Warm-Up & Hold (>= 32.0 C Guarantee)**:
   - Monitor lens barrel temperature with an independent reference thermocouple for 15 minutes from room temp (~22-32 C).
   - **Pass**: Lens reaches `39.5 .. 41.5 C` within 10 minutes, cycles smoothly in `[39.0, 42.0] C`, and **never drops below 32.0 C** once warmed.
10. **[TP-FUNC-03] Hot-Start Verification**:
    - Pre-warm test lens to `50 C`, then power on the controller.
    - **Pass**: Controller keeps `HEAT: OFF` while cooling from `50 C` down to `39.5 C`, does not trip a fault, and resumes regulation at `40.0 C` without dipping under `32.0 C`.

## 4. Fault Detection, Latching & Reset Tests

11. **[TP-FLT-01] Sensor Open / Short-to-GND (`< 0.45 V`)**:
    - Disconnect `TMP36` `VOUT` wire (pulling `A0` to `0.0 V`) or short `A0` to `GND`.
    - **Pass**: Heater turns OFF immediately (`< 50 ms`), latched fault `FLT LOW` + `D13` LED asserts after `500 ms` debounce, and **remains latched** when wire is reconnected until `B3F-1000` Reset (`D2`) is pressed.
12. **[TP-FLT-02] Sensor Short-to-VCC / Overtemp (`> 1.25 V` / `>= 70 C`)**:
    - Apply `> 1.30 V` (or `5 V` via 1k resistor) to `A0`.
    - **Pass**: Heater turns OFF immediately, `FLT HI` latches after `500 ms`, remains latched until fault condition is removed and Reset (`D2`) is pressed.
13. **[TP-FLT-03] Detached Probe / Runaway Watchdog**:
    - Detach `TMP36` probe from the warming pad so it reads constant room air (~25-32 C) while pad is powered.
    - **Pass**: Within `35 s` (`30 s` no-rise watchdog window, or `< 2 s` via `1.5 C` drop detector when detached hot), controller detects the detached probe, shuts heater OFF, and latches `FLT DETACHED`.

## 5. Enclosure Thermal Soak (32 C Ambient)

14. **[TP-THERM-01] Electronics Thermal Headroom**:
    - Run unit continuously for 30 minutes inside a `32 C` chamber (or verify delta-T above ambient `< 20 K`).
    - **Pass**: Highest electronics component temperature (MCU, `D24V5F5`, `IRLZ44N`) remains `< 60 C` (well below `85.0 C` design ceiling).
