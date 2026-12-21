# Screen Frame Dry Box — First-Unit Test Procedure

## 1. Salvaged Donor First Tests
All donor components must pass their bench acceptance tests before integration:

- **`[FT-PRINTER3D-PSU]`** (from `printer-3d-broken`): Verify AC input selector switch is set to 230 V. Isolate `LRS-350-24-SALVAGED` on a current-limited bench supply / GFCI mains cord and measure output voltage under a 2 A dummy load. **Pass:** `23.5 V <= V_out <= 24.5 V`, no overheating or audible whine.
- **`[FT-PRINTER3D-STEPPER]`** (from `printer-3d-broken`): Before stripping or storing unused NEMA 17 steppers, check coil continuity across each stepper phase pair (`1-5 Ω` per pair, open between pairs) and verify smooth gantry rolling on the salvaged 2020 aluminum extrusions (`ENDER3-FRAME-2020`) with zero bent rails. **Pass:** All rails straight (< 0.5 mm bow over 400 mm) and T-slot bores clean.
- **`[FT-SRVFAN-SPIN]`** (from `server-rack-fans`): Fit wire finger guard (`FG-120MM`), connect `PFC1212DE-SALVAGED` to a bench 12 V current-limited supply, and verify PWM speed control (`D5` / bench PWM generator) plus tachometer pulse output. **Pass:** Smooth startup at 12.0 V, draw `1.0-4.0 A` at full speed, zero bearing crunch.

## 2. Electrical & Power-Path Bench Tests
1. **5 V Regulated Rail:** Measure 5 V buck (`LM2596-5V-BUCK`) output at idle and under `1.0 A` (5 W) dummy load. **Pass:** `4.75 V <= V_5V <= 5.25 V` (nominal 5.00 V).
2. **12 V Fan Rail:** Measure 12 V buck (`XL4015-12V-BUCK`) output with fan at 100% duty. **Pass:** `11.6 V <= V_12V <= 12.4 V`.
3. **Thermistor Calibration:** Place `NCU18XH103J60RB` probe in a water/air bath at room temp (~25 °C) and ~45 °C against a reference thermometer. **Pass:** `V_A0` matches `2.50 V` at 25 °C and `1.65 V` at 45 °C within `±0.05 V`.

## 3. Firmware Safety & Functional Tests
1. **Normal Heat & Hold & Timer Completion:** Run drying cycle with empty/loaded test frame. **Pass:** Box heats to `44.0 °C ± 1.0 °C`, fan runs continuously, temperature never exceeds `55.0 °C`, timer counts down and at `00:00` (`STATE_DONE`) drops both `D3` (`heater`) and `D4` (`cutoff`) LOW while keeping fan ON until chamber cools below `33.0 °C`.
2. **EEPROM Timer Persistence:** Adjust timer (`T+` / `T-`), power-cycle unit, and verify retained setpoint. **Pass:** Selected duration persists across power loss.
3. **Open / Shorted Probe Fault:** Unplug NTC probe (`V_A0 -> 5.0 V`) and short probe to GND (`V_A0 -> 0.0 V`). **Pass:** Within `< 1 s`, `D3` (`heater`) and `D4` (`cutoff`) drop LOW, fault LED lights, and fault remains latched until `RESET` button is pressed with valid probe restored.
4. **Detached Probe Watchdog:** Remove probe from chamber so it reads room temperature while heater runs. **Pass:** Within `<= 30 s`, firmware trips fault, dropping `heater` and `cutoff` LOW before box reaches `55.0 °C`.
5. **Heater Switch Failed Closed:** Bypass SSR (`SSR-25DA`) with a jumper while heater is commanded OFF. **Pass:** As temperature rises `>= 0.7 °C` while `heater` is OFF (or reaches `50.0 °C`), firmware drops `D4` (`cutoff`) LOW, opening the series safety relay before chamber exceeds `55.0 °C`.
