# Bench Test Procedure & Pass Thresholds

Perform all tests on the first assembled unit in a 28 C ambient workspace before spa delivery in Da Nang.

## 1. Pre-Power Electrical Safety & Salvage Verification
- **Note on Salvage:** No salvaged parts are used in this build (`salvage_rejected_because` documented in `machine.json`); no `FT-*` donor tests apply.
- **T1.1 Protective Earth Continuity:** Measure resistance between IEC C14 PE pin and (a) `AL6061` top plate, (b) `SUS304` base tray, (c) `RS-15-5` FG terminal.
  - **Pass:** `< 0.10 Ohm` at all three points.
- **T1.2 Mains-to-Earth Insulation:** With IEC switch ON and heater connected, apply 500 V DC meg-ohmmeter between L+N shorted together and PE.
  - **Pass:** `> 10 MOhm`.
- **T1.3 Low-Voltage Rail Check (Heater Disconnected):** Disconnect `KEENOVO` heater at `TB-1506`, power mains 220 V AC, measure `RS-15-5` output at Uno `5V` / `GND`.
  - **Pass:** `4.95 V to 5.05 V DC`, ripple `< 50 mVpp`.

## 2. Temperature Probe Calibration & Range Fault Checks
- **T2.1 Ambient Probe Reading:** With plate equilibrated at `28.0 +/- 1.0 C` (verify with reference thermocouple), measure `A0` voltage and check LCD readout.
  - **Pass:** `A0` voltage within `3.255 +/- 0.08 V`; LCD reads `28 +/- 1 C`.
- **T2.2 Open-Probe Fault (High-V End):** Disconnect `NTC-100K` connector (`A0` floats to `5.0 V`).
  - **Pass:** SSR control `D3` drops to `0 V` within `100 ms`; after `1.5 s` (`1.0 s` grace + `0.5 s` debounce), `FAULT:PROBE` latches, `D7` Fault LED turns ON, and `D3` stays `0 V` even after reconnecting NTC until Reset (`D2`) is pressed.
- **T2.3 Shorted-Probe Fault (Low-V End):** Jumper `A0` to `GND` (`0.0 V`).
  - **Pass:** `D3` drops to `0 V` within `100 ms`; `FAULT:PROBE` latches and remains latched after jumper removal until Reset (`D2`) is pressed.
- **T2.4 Fallen-Off Probe Watchdog:**
  1. Unbolt `NTC-100K` from a preheated plate (`50 C`) so it falls into `28 C` room air while `MODE_PREP` is active.
     - **Pass:** Rapid-drop detector (`>= 2.5 C` drop below recent heating peak held for `1.0 s`) latches `FAULT:DETCH` within `3.0 s`, `D3` goes to `0 V`, and plate peak stays `< 53 C`.
  2. Start cold (`MODE_PREP`) with `NTC-100K` detached in `28 C` air (no initial drop).
     - **Pass:** Within `18 to 19 s` of `>= 75%` heater duty without `+0.6 C` rise, `FAULT:DETCH` latches, `D3` goes to `0 V`, and plate surface remains `< 35 C`.

## 3. Functional Heating, Hold & Power-Limit Checks
- **T3.1 Cold Heat-Up & Morning Prep Minimum (>= 40 C):** From `28 C` ambient in `MODE_PREP`, connect heater and log plate surface temperature + wall wattage every 15 s for 20 min.
  - **Pass:**
    - Wall power during warm-up `<= 260 W` (`<= 1.2 A` at 220 V, well below `3520 W` / 16 A breaker).
    - Plate reaches `>= 40.0 C` within `180 s` and settles at `50.0 +/- 1.5 C` with zero drop below `40.0 C` over 20 min (and with wet towel/foot-load simulation).
- **T3.2 Hot-Start Behavior:** While plate is at `55 C` (above `50 C` setpoint), cycle mains power OFF for 5 s and back ON.
  - **Pass:** Firmware reloads `SP:50C` from EEPROM, keeps `D3 = LOW` (`0%` duty) while `T > 50 C`, raises no false fault, and resumes steady holding at `50.0 +/- 1.5 C` once cooled to `50 C`.
- **T3.3 Electronics Thermal Envelope:** After 30 min continuous operation at `28 C` ambient, measure `RS-15-5`, `SSR-25DA` heatsink, and `A000066` ATmega328P inside closed `IP65-ABS` enclosure using a thermocouple.
  - **Pass:** All internal component temperatures `< 65 C` (margin `> 20 C` below `85 C` limit).

## 4. Hardwired Safety Chain & 07:30 Morning Schedule Verification (Manual Check Required)
*Note: HS firmware simulation does not simulate wall-clock time-of-day (`07:30`), so T4.1 must be verified on the physical unit.*
- **T4.1 07:30 Daily Start Verification:**
  1. Set `DS3231` clock to `07:29:30` (UTC+7), confirm LCD shows `07:29`.
  2. Press Mode button (`D5`) once so LCD enters `STBY 07:29->07:30` and `D3` is `0 V`.
  3. Wait 35 seconds until `DS3231` rolls to `07:30:00`.
  - **Pass:** At `07:30`, controller automatically transitions from `STBY` to `PREP`, energizes `D3`/`SSR-25DA`, heats plate above `40.0 C`, and holds `50.0 +/- 1.5 C`.
- **T4.2 Hardwired Cutout & Sense Check:** Temporarily replace `KSD301-85C` with an open switch while `D3` is commanding heat (`100%` duty).
  - **Pass:** `D4` (`safety_sense`) drops `LOW`, firmware immediately disables `D3` and latches `FAULT:CUTOT`, remaining latched after closing the switch until Reset (`D2`) is pressed.
