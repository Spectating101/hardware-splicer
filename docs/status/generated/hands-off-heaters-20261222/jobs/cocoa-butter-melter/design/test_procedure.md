# Test Procedure — Cocoa Butter Melter

## Bench & Safety Checks
1. **Protective Earth & Insulation:** Measure resistance from mains plug Earth pin to stainless bowl and chassis (`< 0.1 Ohm`). Verify `> 10 MOhm` insulation between 230 V Live/Neutral and Earth before connecting mains.
2. **Lid Open Cuts Heater (Brief Requirement — Not Covered by HS Auto-Suite):**
   - Power on with lid open (or open the lid during active heating at 35 C).
   - **Pass threshold:** `V-156-1C25` opens the 12 V coil circuit so `RT424012` drops out immediately (0 V AC across `SHR-150W-230V` even if SSR control `D3` is forced HIGH), `D2` (`PIN_LID_CLOSED`) reads `LOW`, `D3` (SSR) and `D5` (stirrer `IRLZ44NPBF`) go `LOW`, and OLED (`SH1106-130-I2C`) displays `LID/SAFETY OPEN` and `STIR:OFF`.
   - Close lid and verify 200 ms debounce (`LID_CLOSE_DEBOUNCE`) before stirrer and controlled heating resume.
3. **Thermal Hold & Overshoot (30 C Ambient):**
   - Fill bowl with 1.5 kg cocoa butter at 30 C, close lid, and power on.
   - **Pass threshold:** Batch stabilizes at `45.0 C +/- 1.0 C` and never exceeds `50.0 C` (strictly `< 55.0 C` limit). OLED updates `TEMP`, `SET:45.0C`, `PWR%`, `HEATING`/`HOLDING`, and `STIR:ON`.
4. **Starting Hot Test:**
   - Pre-warm batch to 50–51 C (below `52 C` `KSD301-M-52C` trip and `< 55 C`) and power on controller.
   - **Pass threshold:** Heater remains OFF (`0%` duty) until batch cools naturally to 45.0 C, then holds `45.0 C +/- 1.0 C` without latching a false fault.
5. **Probe Open / Short Faults & Edge-Triggered Reset Latch:**
   - Disconnect `A0` probe (`> 4.75 V`) and repeat with `A0` shorted to GND (`< 0.25 V`).
   - **Pass threshold:** Heater cuts off immediately (`< 100 ms`), latches `FAULT_SENSOR_RANGE` after 300 ms debounce (post 500 ms power-up grace), lights `WP7113ID` fault LED (`D6`), stops stirrer, and displays `FLT: PROBE RNG`. Pressing `B3F-1000` Reset (`D4`) while fault persists (or holding it down continuously) does NOT clear the latch; reconnecting probe and pressing Reset clears it on the falling edge.
6. **Detached Probe Watchdog:**
   - With bowl at 30 C (and repeated at 45 C), remove `372-NTC-10K-SS` from the bowl wall into 30 C room air while closed.
   - **Pass threshold:** After `8000 J` (~53 s at 150 W) without `>= 0.6 C` rise, firmware latches `FAULT_PROBE_DETACHED` (`FLT: DETACHED`) and cuts heater well before batch exceeds `50 C` (`< 55 C`).
7. **Hardware 52 C Cutout:**
   - Warm `KSD301-M-52C` test point to 52 C (`+/- 2 C`).
   - **Pass threshold:** Cutout opens below 55 C, dropping `RT424012` coil and breaking 230 V Live to `SHR-150W-230V`, pulling `D2` `LOW` and stopping stirrer; stays latched open until manual physical reset after cooling.
8. **EEPROM Persistence:**
   - Power-cycle unit and confirm `0x0000` setpoint (`45.0 C`) and `0xCB45` magic (`0x0004`) are retained across power loss.
