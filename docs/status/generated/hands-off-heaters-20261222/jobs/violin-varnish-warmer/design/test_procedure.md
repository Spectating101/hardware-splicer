# Test Procedure - Violin Varnish Warming Cabinet

## 1. Donor Salvage First Tests & Fan Bench Check (Before Assembly)
- `[FT-DRYER-COIL]` Inspect `hair-dryer-used` donor on teardown to confirm intact/non-charred internals before harvesting `SALV-DRYER-TCO` (discard bare nichrome coil; use enclosed `OTF-122/120V` instead, verifying cold element resistance 14.5-15.8 Ohm and > 10 MOhm insulation to sheath/ground).
- `[FT-DRYER-CUTOFF]` Verify `SALV-DRYER-TCO` thermal cutoff resistance is **< 0.2 Ohm** at room temperature.
- **Circulation Fan Check (`NF-P12 redux-1700 PWM`):** Spin on 12.0 V DC bench supply; verify smooth rotation, `<= 0.12 A` draw at 100% PWM, and quiet PWM modulation at 27% duty (D3).

## 2. Electrical & Safety Interlock Checks (Mains Unplugged / Low-Voltage Bench)
1. **Earth Bonding:** Measure resistance from IEC C14 PE pin to aluminum plenum, inner aluminum liner, and `LRS-75-12` chassis; pass **< 0.1 Ohm**.
2. **12 V Rail:** Power `LRS-75-12` with heater AC disconnected; verify `12.0 +/- 0.2 V` DC and Arduino Uno `+5V` pin at `4.95 - 5.05 V`.
3. **NTC Calibration & Fault Bounds:** At 25 C room ambient, verify `A0` measures `2.50 +/- 0.05 V`. Temporarily disconnect `MF52A103F3950` (open circuit -> `~5.0 V`) and short to GND (`0.0 V`): in both cases `D9` (heater) must drop `LOW` immediately (< 100 ms) and `D8` (buzzer) must latch `HIGH` after 300 ms. Press Start/Reset (`D2`) to verify fault clears only after reconnecting probe.
4. **Backup Hardware Cutout:** Heat `KSD301-65C-NC` gently with hot air to 68 C; verify series contact opens (`> 1 MOhm`), then closes again below ~55 C.

## 3. Functional Thermal, Timer & Overheat Tests
1. **48 C Hold & 90-Minute Shutoff:** Set timer to `90` min (also test `10` min quick-check via `-10m` button + power-cycle EEPROM persistence). Start from room temperature (20-25 C): verify chamber reaches `48.0 +/- 1.0 C` within 10 minutes, holds within `+/- 1.0 C` for the full 90 minutes, then turns `PIN_HEATER` OFF (`0 W` element draw) and `PIN_ALARM` stays OFF.
2. **Overheat Alarm-Only Test:** Override/simulate SSR shorted or warm probe above `54.0 C` (or verify rising temperature above `50.0 C` with `D9` LOW): verify `PIN_HEATER` commands `LOW`, fan stops (`0%`), and `PIN_ALARM` (`MLT-9650`) rings continuously until temperature drops below `50.0 C` and operator presses Reset (`D2`).
3. **Electronics Thermal Envelope:** After 90 minutes at 48 C chamber hold in >= 35 C ambient, measure `SSR-25DA` heatsink and `A000066` regulator temperature; pass **< 85.0 C**.
