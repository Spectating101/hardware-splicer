# First-Unit Bench Test Procedure: `seedling-heat-mat-box`

## 1. Salvaged Donor Inspection & Pickup Selection Checks
Run every donor first-test and pickup check before assembling into the box:

- **[FT-SRVFAN-SPIN]** (`server-rack-fans` / `SRV-FAN-12V`): Inspect bearings and hub (reject if crunching bearings or melted hub). Spin on bench 12 V current-limited supply; verify current draw is `1.0 - 4.0 A` (size PSU >= 5 A), verify PWM speed control responds from 25% to 100% duty on `D9`, and verify tach pulse is present. Fit `FG-120MM` finger guard immediately after bench spin test.
- **[PICKUP-DRYER-HTR-110V-POWER_W]** (`hair-dryer-used` / `DRYER-HTR-110V`, `select: {"power_w": [800, 1200]}`): Measure cold coil resistance across each tap with a DMM and compute 110 V AC power `P = 110^2 / R_warm` (accounting for ~1.08x nichrome hot-resistance factor, select a coil/tap measuring `10.1 - 15.1 Ohm` at 25 C so rated 110 V power is `800 - 1200 W`). Reject any unit > 1200 W on the wired tap so total wall load never approaches the 1650 W (15 A) breaker limit.
- **[FT-DRYER-COIL]** (`hair-dryer-used` / `DRYER-HTR-110V`): Verify nichrome coil continuity across its taps (`10.1 - 15.1 Ohm` for selected tap), zero touching turns, intact mica frame with zero cracks, and zero hair/lint debris. Megger / insulation check coil-to-mounting frame `> 10 MOhm` at 500 V DC.
- **[FT-DRYER-CUTOFF]** (`hair-dryer-used` / `DRYER-TCO-110V`): Verify thermal cutoff continuity `< 0.5 Ohm` closed at room temperature (25 C), rated 110 V AC, trip temperature `110 - 220 C`.

## 2. Sub-Assembly & Electrical Safety Checks
1. **5 V Buck Trim**: Power `LRS-75-12` at 110 V AC (heater disconnected). Measure `LM2596S-5V` output: must be `4.95 - 5.05 V DC`.
2. **Protective Earth & Isolation**: Measure resistance from `IS-034-14AWG` earth pin to `AL5052-350x250x2` and `HS-SSR-40`: `< 0.5 Ohm`. Verify Line/Neutral to Earth resistance `> 10 MOhm` with `LRS-75-12` unplugged.
3. **NTC Divider Calibration**: At `25.0 C` water bath, measure `A0` pin voltage: must be `2.50 V +/- 0.05 V`. At `28.0 C` water bath, `A0` must be `2.335 V +/- 0.05 V`.
4. **EEPROM Persistence Check**: Power cycle controller; confirm target `28.0 C` is retained in ATmega328P EEPROM (`0x0000-0x0007`) with valid CRC.

## 3. Functional & Fault-Handling Acceptance Tests
1. **Cold Start & 28 C Hold**: Start box at ~20 C ambient with damp seedling mat. Confirm heater engages (`D6` HIGH / time-proportioned), plate rises smoothly to `28.0 C` with overshoot `<= 1.0 C`, and holds within `27.5 - 28.5 C` for 30 minutes.
2. **Hot Start Check**: Pre-warm plate to `36 C` and boot controller. Confirm heater duty stays `0%` (`D6` stays LOW) and fan ramps to 100% until temperature cools to `28.0 C`, then resumes normal hold.
3. **Probe Open / Short Faults (Immediate Stop)**:
   - Disconnect `NTC-10K-3950-SS` (`A0` pulled to `5.0 V > 4.40 V`): heater (`D6`) must drop LOW within `< 50 ms` and latch `FAULT_PROBE_RANGE` (`D13` LED ON) within `250 ms`.
   - Short `A0` to `GND` (`0.0 V < 0.40 V`): heater (`D6`) must drop LOW within `< 50 ms` and latch `FAULT_PROBE_RANGE`.
   - Reconnect probe and press `PBS-16MM-NO` (`D2`): fault clears only when probe is back in valid range.
4. **Detached Probe Watchdog**: Unclip `NTC-10K-3950-SS` from `AL5052-350x250x2` into 22 C room air while box is cold. Confirm controller detects `< 0.35 C` rise after `6.5 s` equivalent full-power heating, latches `FAULT_PROBE_DETACHED`, ramps the fan to 100%, and forces heater OFF (`D6` LOW).
5. **05:30 AM Daily Schedule & RTC Battery Check (Manual Verification — Not Simulated by HS)**:
   - Set `DS3231-ZS042` to `05:29:45` (24-hour mode) and clear status register `0x0F` OSF bit 7 (`0`); verify OSF reads `0`. Confirm heater remains OFF (`schedule_active == false`) in standby.
   - Wait 15 seconds until `05:30:00`: confirm controller transitions to active heating and holds `28.0 C`.
   - Cut 110 V mains for 60 s at `06:00:00` and restore power: confirm `DS3231-ZS042` retains time via CR2032 (`OSF == 0`) and heating resumes immediately.
   - **Hardwired Thermal Cutoff Check**: Simulate an open `DRYER-TCO-110V` (disconnect heater tap while cold): confirm controller detects no rise after `6.5 s` equivalent full-power seconds, latches `FAULT_PROBE_DETACHED`, cuts `D6` LOW, and ramps fan to 100%.
6. **Mains Load & Controller Thermal Envelope**:
   - Measure total wall current with clamp meter during full heat: `<= 11.5 A` (`<= 1265 W <= 1650 W` breaker limit).
   - Measure `HS-SSR-40` and `G212C` interior temperature after 1 h at 35 C ambient: must remain `< 85.0 C`.
