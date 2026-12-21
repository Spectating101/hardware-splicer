# First-Unit Bench Test Procedure

1. **Salvaged Fan Bench Screening (`FT-SRVFAN-SPIN`)**:
   - `[FT-SRVFAN-SPIN]` spin on bench 12 V current-limited supply and verify PWM speed control + tach pulse; reject if crunching ball bearings or melted hub; confirm current draw <= 4.0 A at 12.0 V, airflow >= 50 CFM, and fit `FAN-GUARD-120` finger guards on both sides.
2. **Electrical Safety, Power Rail & Electronics Thermal Check**:
   - With heater disconnected, verify protective earth bond resistance < 0.1 Ohm from IEC C14 Earth pin to inner and outer aluminum enclosures.
   - Power `LRS-75-12` on 110 V AC; verify 12.0 V +/- 0.2 V DC and Arduino 5.0 V +/- 0.1 V rail.
   - Verify OLED (`0x3C`) initializes cleanly and displays `PREHEAT`, temperature, `TIME 40:00`, and fan RPM.
   - During a 60-minute thermal run at 26 C room ambient, verify the electronics compartment temperature stays below 60 C (margin < 85 C limit).
3. **Temperature Probe Calibration & Fault Checks**:
   - Verify `A0` voltage matches NTC divider table (`2.500 V +/- 0.03 V` at 25.0 C, `0.863 V +/- 0.02 V` at 65.0 C) against a calibrated reference thermocouple.
   - **Open probe**: unplug `MF52A103F3950` (`A0` ~5.0 V); verify `D3` (SSR) drops to 0 V immediately (< 10 ms), `STATE_FAULT` latches within 350 ms, `HMB1206-05` buzzer sounds, and heater stays off even if probe is reconnected until Reset (`D7`) is pressed.
   - **Shorted probe**: short `A0` to `GND` (~0.0 V); verify `D3` drops to 0 V immediately and `STATE_FAULT` latches within 350 ms.
   - **Detached probe**: unclip probe from chamber into 26 C room air while heater is driven >= 75%; verify firmware trips `STATE_FAULT` within 25 s and chamber temperature does not exceed 75 C.
4. **Hardware Safety Chain & Panel Controls**:
   - Heat `KSD301-85C-MR` with hot-air gun to 85 C +/- 3 C; verify continuity opens, `MY2N-J-110VAC` drops out pulling `D4` LOW, firmware latches `STATE_FAULT`, and heater remains off even after cooling until both `KSD301-85C-MR` manual reset button and front-panel Reset (`D7`) are pressed.
   - Test `PBS-110-B` Start/Pause (`D6`): verify pressing during preheat/hold enters `PAUSED` (`D3` = 0 V, timer holds) and pressing again resumes without resetting elapsed hold time.
5. **65 C +/- 1 C Hold & 40-Minute Auto-Off Verification**:
   - Place a calibrated independent thermocouple next to the PCB shelf center; run full bake cycle from ~26 C room temperature with a test PCB inside.
   - Verify chamber reaches 65.0 C without overshooting above 66.0 C, holds within **65.0 C +/- 1.0 C (64.0 C to 66.0 C)** continuously for **40.0 minutes (+/- 2 s)** while the OLED counts down `40:00 -> 00:00`, then automatically transitions to `DONE`, switches `D3` (SSR) OFF, sounds the 1.5 s completion tone, and cools the chamber below 40 C before stopping the fan.
   - Verify peak 110 V AC wall current draw during preheat is <= 2.5 A (<= 275 W, well within 10 A / 1100 W limit).
