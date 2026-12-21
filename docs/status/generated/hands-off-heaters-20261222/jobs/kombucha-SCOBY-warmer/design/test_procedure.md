# First-Unit Test Procedure — Kombucha SCOBY Warmer

## 1. Salvaged Donor Pickup & First Tests
- `PICKUP-FFB0812EHE-SALVAGED-I_DRAW_A`: At donor pickup (`donor:server-rack-fans`), inspect the fan nameplate and/or measure steady 12 V current draw to select a unit within `1.0 A - 1.5 A` (reject > 1.5 A high-draw blowers, melted hubs, or noisy bearings).
- `[FT-SRVFAN-SPIN]`: Connect salvaged `FFB0812EHE-SALVAGED` (`donor:server-rack-fans`) to a bench 12 V current-limited supply (limit 2.0 A) with `FG-80MM-WIRE` guard installed. Verify spin without bearing crunching or hub rattle, measure steady current (`1.0 - 1.5 A` at 12 V), sweep 25 kHz / Arduino PWM from 25% to 80% and confirm proportional speed change and open-collector tachometer pulses on Pin 3 (`TACH`). Reject donor if bearings crunch or hub shows heat damage.

## 2. Electrical Safety & Rail Verification
- **Earth continuity**: Measure `< 0.5 Ohm` from IEC C14 PE pin to `LRS-100-12` FG lug and `AL6061-160X160X3` spreader plate.
- **Insulation / isolation**: Confirm open circuit (`> 10 MOhm`) between AC L/N and DC `-V` / spreader plate.
- **Power rails**: With 110 V AC applied and heater disconnected, verify `12.0 V +/- 0.2 V` on PSU output and `5.00 V +/- 0.05 V` on `LM2596` output before attaching Arduino Uno.

## 3. Sensor, Safety Cutoffs & Firmware Functional Tests
- **Probe calibration**: With jar at `22.0 C` ambient, measure `A0` voltage `2.67 V +/- 0.08 V` (`22.0 C +/- 1.0 C`).
- **Stuck-probe fault (open / shorted)**:
  - Unplug NTC probe (`A0` pulled to `5.0 V`): heater MUST turn OFF immediately and `FAULT` LED latches within `1.0 s`.
  - Short NTC probe (`A0` to `0.0 V`): heater MUST turn OFF immediately and `FAULT` LED latches within `1.0 s`.
  - Reconnect probe and press Reset button: `FAULT` clears and normal control resumes.
- **Detached-probe fault**: Leave NTC probe in `22 C` room air while placing jar on plate; verify firmware latches `fault_probe_detached` and shuts heater OFF within `7 min` (`360 s`) when probe fails to rise `>= 0.3 C`.
- **Overtemp software cutoff**: Warm probe in a `40 C` water cup; verify heater shuts OFF immediately and `FAULT` latches (`>= 38.0 C`), remaining latched until cooled below `35.0 C` and Reset pressed.
- **Hardware thermal cutoff**: Heat plate with hot air to `60 C +/- 3 C`; verify `KSD9700-60C-NC` opens and removes 12 V from `KEENOVO-150MM-12V-48W`.

## 4. Overnight Hold & 6:00 AM Check
- Place 2.0 L water-filled glass jar at `22.0 C` on warmer overnight (`>= 8 h`). Log jar water temperature every 5 min: must reach `26.5 C +/- 0.5 C` within 30 min and never drop below `24.0 C` overnight.
- Set `DS3231` clock to `05:59:30`; verify at `06:00:00` the fan ramps to `78%` PWM for `30 s`, `TACH` pulses are counted, and `OK` LED remains solid (`>= 24.0 C`, no faults).
- Unplug AC for 60 s and restore: verify `DS3231` retains time and EEPROM retains `26.5 C` setpoint.
