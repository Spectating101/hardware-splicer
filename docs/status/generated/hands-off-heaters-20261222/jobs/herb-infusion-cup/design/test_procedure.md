# First-Unit Test Procedure — Herb Infusion Cup (`herb-infusion-cup`)

## 1. Pre-Power Checks
1. **Continuity & Isolation**: With the Arduino Uno disconnected from `5V`, verify `> 10 MOhm` between `V24_RAIL` and `GND` (before capacitor charging), `> 10 kOhm` across `V24_RAIL` to `GND` with electronics connected, and `> 10 MOhm` between `24 V` heater wiring and the stainless cup body.
2. **NTC Divider Check**: Measure `A0` voltage at room temperature (~25 C): pass = `2.30 .. 2.70 V`.

## 2. Power-Path & Thermal Electronics Bench Tests
1. **24 V Rail Regulation**: Power from 220 V AC via `GST90A24-P1M`. Measure `V24_RAIL` at idle (`1.2 W`) and under `24 W` / `40 W` heater load: pass = `22.80 .. 25.20 V` (`+/-5%` of `24.0 V`).
2. **5 V Buck Rail**: Measure Pololu `2851` output at `5V` pin: pass = `4.90 .. 5.10 V`, ripple < `50 mVpp`.
3. **Electronics Thermal Soak**: Run `40 W` continuous heat for 30 min in `>= 35 C` ambient; measure internal enclosure air & MOSFET tab temperature: pass = `< 70 C` (target `< 85 C`).

## 3. Functional & Safety Tests (Including Tip-Over & Probe Faults)
1. **165 F (73.9 C) Hold Test**: Fill cup with 150 mL oil/water simulant at ~25 C. Power on. Verify heater reaches `73.9 C +/- 1.0 C` (`165 F +/- 1.8 F`) within 15 min and holds within `+/- 1.5 C` for 30 min.
2. **Timer & Display Check**: Press `BTN_TIMER` (`D4`) to set 15 min; verify OLED updates preset and counts down once holding band is reached, then cuts heater (`D9 = 0 V`) at `00:00`.
3. **Probe Open / Short Faults**:
   - Unplug NTC (open wire, `A0 -> 5.0 V`): heater (`D9`) MUST drop to `0 V` immediately and fault latches within `300 ms`.
   - Short `A0` to `GND` (`0.0 V`): heater (`D9`) MUST drop to `0 V` immediately and fault latches within `300 ms`.
4. **Detached Probe Test**: Detach NTC probe from cup wall into room air while unit is heating cold cup. Verify firmware latches `FAULT_PROBE_DETACHED` and forces `D9 = 0 V` within 30 s.
5. **Tip-Over Detection & Non-Volatile Memory Log**:
   - While running, tilt the unit > 45 deg for 500 ms.
   - Pass: Heater (`D9`) drops to `0 V`, buzzer sounds, OLED indicates tip-over fault, and fault stays latched when set upright until `BTN_START` reset is pressed.
   - Power-cycle (unplug 220 V AC for 10 s, plug back in). Press `BTN_LOG` (`D5`) and verify the tip-over event count and timestamp persisted in ATmega328P EEPROM (`0x0010..0x0011` and `0x0020..0x019F`).
