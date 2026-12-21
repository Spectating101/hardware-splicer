# Bench & Acceptance Test Procedure — Bento Warmer Cabinet

Perform all tests in sequence on the first assembled unit before office deployment.

## 1. Salvaged Donor First Tests
### `[FT-SRVFAN-SPIN]` Salvaged 12 V Server Fan Bench Test (`server-rack-fans`)
- **Setup:** Fit both wire finger guards (`08149`). Connect the salvaged fan `+12V`/`GND` to a bench 12.0 V current-limited supply (limit set to 4.5 A), `TACH` to `+5V` via 10 kΩ pull-up, and `PWM` to Arduino Pin D9 (25 kHz).
- **Checks:**
  1. Inspect ball bearings by hand: reject if crunching, scraping, or melted hub is found.
  2. Apply 12.0 V with `PWM = 0%`, `30%`, `50%`, `100%`: confirm smooth speed scaling and clean 2-pulse/rev tachometer output on oscilloscope / OLED RPM readout (`> 800 RPM` at 30% PWM, `<= 4.0 A` steady current at 100% PWM).
  3. Confirm airflow >= 40 CFM at 50–100% PWM and label/rating confirms continuous operation up to >= 70 °C.
- **Pass:** No bearing noise, current <= 4.0 A at 12.0 V, stable tach pulse across 30–100% PWM.

## 2. Electrical Safety & Power Checks
- **Earth Continuity:** Measure resistance from `312007-01` NEMA 5-15P ground pin to stainless cabinet shell (`CABINET-SS304-22L`), PTC frame, and `LRS-50-12` FG: **Pass < 0.5 Ω**.
- **5 V Rail Trim:** With `LRS-50-12` powered at 110 V AC and logic disconnected, measure `LM2596S-5V-MOD` output: **Pass 4.95–5.05 V**.
- **Total Wall Power (`110 V AC`):** Plug into a Kill-A-Watt power meter at 110 V AC during full-power warmup: **Pass <= 500 W** (well below 1650 W / 15 A breaker limit).
- **Electronics Bay Thermal Check:** After 60 min continuous run at 25 °C ambient, measure `SSR-25DA` heatsink and `LRS-50-12` case inside `1591XXDSBK`: **Pass < 65 °C** (limit < 85 °C).

## 3. Probe, Fault & Safety Chain Tests
- **Probe Short (`0 V`):** Briefly jumper `A0` to `GND`. **Pass:** Pin D6 drops LOW immediately (`< 50 ms`), OLED latches `FLT:PROBE SHORT` within 600 ms; pressing `RESET` while shorted does NOT clear; removing short and pressing `RESET` clears fault.
- **Probe Open (`5 V`):** Disconnect `MF52A103F3950-PROBE` from `A0`. **Pass:** Pin D6 drops LOW immediately, OLED latches `FLT:PROBE OPEN` within 600 ms; reconnecting and pressing `RESET` clears fault.
- **Probe Detached / Open Cutout Check:** Hold the NTC probe in 25 °C room air outside the cabinet while commanding `MANUAL` heat. **Pass:** Within ~60 s of >=80% heater duty with `< 0.5 C` probe rise, firmware latches `FLT:PROBE DETACH` and cuts heater OFF.
- **Fan Stall Check:** With `DS3231-RTC-MOD` active and heater running, disconnect fan `TACH` (or lightly stall rotor with plastic tool through guard test slot). **Pass:** Within 12 s, OLED latches `FLT:FAN STALL` and cuts heater OFF.
- **Manual-Reset Cutout (`KSD301-R-75C-10A`):** Verify with hot-air gun (mains unplugged, ohmmeter across KSD301 terminals) that KSD301 opens between 72–78 °C and stays latched open after cooling until its manual reset button is pressed.

## 4. Functional Hold & 11:00 AM Schedule Verification
- **Warmup & 62 °C Hold:** Place 4 water-filled / food-equivalent bento boxes (~2.8 kg water + 1.0 kg stainless containers at 25 °C) inside `CABINET-SS304-22L`, close door, select `MANUAL`.
  - **Pass:** Reaches `60.0 C` within 35 min, settles at `62.0 ± 1.0 C` for 60 min with overshoot `< 64.0 C`.
- **Daily 11:00 AM Auto-Start Test:** Set mode to `AUTO`, send `TIME 10:59:30` over serial (`9600` baud) to `DS3231-RTC-MOD`, verify heater remains `0%` at `10:59:45`, switches ON automatically at `11:00:00`, holds `62.0 ± 1.0 C`, and test `TIME 13:59:45` -> switches OFF at `14:00:00`.
- **Power-Cut Persistence:** Unplug mains for 30 s; replug. **Pass:** Setpoint (`62 C`), mode (`AUTO`), schedule (`11:00-14:00`), and Taipei time (`DS3231` CR2032) are retained without resetting to defaults.
