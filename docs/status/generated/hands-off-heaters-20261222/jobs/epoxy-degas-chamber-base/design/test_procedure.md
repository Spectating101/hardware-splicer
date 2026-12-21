# Bench Test & Acceptance Procedure — Epoxy Cup Heated Base Plate

## 1. Pre-Power Electrical & Safety Checks
1. **110 V Mains Selector Check**: Confirm `Mean Well LRS-150-24` AC selector switch is set to **115 V**. Pass: visually verified on 115 V before applying mains.
2. **Protective Earth (PE) Continuity**: Measure resistance from NEMA 5-15P ground pin (`17250-10-B1`) to the `Hammond 1590Z166` enclosure chassis and to the `AL6061-150-150-8` heated aluminum plate. Pass: `< 0.10 Ohm`.
3. **Insulation & Wiring Verification**: Confirm no short between Mains L/N and PE (`> 10 MOhm`), and no short between `+24V` and `GND` (`> 1 kOhm` with heater unplugged).

## 2. Power Rail Verification (No Heater Load -> Full Heater Load)
1. **24 V Bus**: Power on via `Schurter 6200.2100` (110 V AC, 60 Hz). Measure `LRS-150-24` output. Pass: `23.5 V .. 24.5 V` at idle and under 100 W heater load.
2. **5 V Logic Rail**: Measure `RECOM R-78E5.0-1.0` output at Arduino `5V` and `GND`. Pass: `4.75 V .. 5.25 V` (nominal `5.00 V +/- 5%`), ripple `< 50 mVpp`.
3. **Mains Power Draw**: Measure wall draw with wattmeter during full heating. Pass: `<= 130 W` (`<= 1.2 A` at 110 V AC), well below the 15 A (1650 W) circuit limit.

## 3. Temperature Control & Ceiling Tests
1. **Cold-Start Heat & Hold (52 C)**: Place a small cup with 100 g epoxy resin on the plate at room temperature (~25 C) and monitor with an independent calibrated K-type thermocouple bonded beside `103AT-2-M4`.
   - Pass: Reaches `52.0 C +/- 1.0 C` within 5 minutes, holds within `51.0 C .. 53.0 C` steady state, and peak plate temperature never exceeds `56.0 C` (strictly `< 68.0 C`).
2. **Hot-Start Test**: Pre-warm plate to `60 C`, power-cycle the controller.
   - Pass: Heater PWM (`D9`) remains `0%` (`0.0 V`) until plate cools below `53.8 C`, never exceeds `60 C`, then smoothly regulates `52.0 C`.
3. **Electronics Thermal Envelope**: Run continuously at `52 C` for 60 minutes in `35 C` ambient (or measure rise above ambient and add to `35 C`).
   - Pass: Internal enclosure electronics temperature `< 85.0 C` (predicted `66.2 C`).

## 4. Sensor Dropout & Over-Temperature Safety Tests
1. **Open-Wire Sensor Dropout**: While heating below `45 C`, unplug the `103AT-2-M4` connector (`A0` pulled to `5.0 V`, `> 3.80 V`).
   - Pass: `D9` drops to `0 V` within `< 200 ms`, buzzer `D8` sounds, fault latches (`FAULT_SENSOR_RANGE`). Reconnecting sensor does NOT resume heating until `Reset` (`D4`) is pressed.
2. **Shorted Sensor Dropout**: Short `A0` to `GND` (`0.0 V`, `< 0.32 V`).
   - Pass: `D9` drops to `0 V` within `< 200 ms`, buzzer sounds, fault latches until cleared + `Reset` pressed.
3. **Detached Probe Test**: Unbolt `103AT-2-M4` from the cold plate onto the bench while heating from `25 C`.
   - Pass: Watchdog detects `< 0.55 C` rise in `18 s` at `>= 65%` drive (or `>= 2.8 C` drop if detached hot) and cuts `D9` to `0 V` before the unmeasured plate exceeds `62.0 C` (`< 68.0 C`).
4. **Hardware Thermal Cutoff (`KSD301-M-60C-NC`)**: Bypass MOSFET drain to `GND` in controlled bench test to simulate shorted MOSFET; monitor plate temperature.
   - Pass: `KSD301-M-60C-NC` opens at `57 .. 63 C` (strictly `< 68.0 C`), remains latched open until manual reset button on switch is pressed, and MCU latches `FAULT_SENSOR_DETACHED` when plate stops heating.

## 5. Timer & EEPROM Persistence Tests
1. **Timer Increment & EEPROM Storage**: Press `Timer +15m` (`D3`) to set `30 min`, power-cycle unit.
   - Pass: On reboot, `OLED` and countdown resume with `30 min` preset loaded from EEPROM (`0x0000..0x0002`).
2. **Timer Expiry Shutoff**: Set shortest timer (`15 min`), allow countdown to reach `00:00`.
   - Pass: Heater `D9` immediately goes to `0 V`, buzzer sounds, plate cools to ambient.
