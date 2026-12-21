# First-Unit Test Procedure: Dough Proofer Tray

## 1. Pre-Power Electrical & Safety Checks
- **Earth Bond Continuity**: Measure resistance from IEC C14 PE prong to SS304 water tank and `1590DD-VENTED` enclosure; must be `< 0.1 Ohm`.
- **Insulation Resistance**: Verify `> 10 MOhm` between mains `L/N` and `PE` / 12 V / 5 V buses (with mains switch ON, electronics isolated).
- **Thermal Cutoff Check**: Verify `KSD301-55C-NC-10A` continuity (`< 0.2 Ohm`) at room temperature, and confirm it opens cleanly when heated above 55 C on a bench hotplate before final assembly.
- **No-Salvage Verification**: Confirm all parts are new off-the-shelf components per `design/machine.json`.

## 2. Low-Voltage Rail & Sensor Calibration
- Power `IRM-20-12` and measure 12 V bus: `11.8 V - 12.2 V`.
- Measure `2850` 5 V buck output at Arduino `5V` pin: `4.95 V - 5.05 V`.
- Verify `A0` voltage with NTC probe in 25.0 C reference water bath: `2.47 V - 2.53 V` (nominal `2.500 V`), and at 29.0 C: `2.26 V - 2.31 V` (nominal `2.283 V`).

## 3. Functional Bench Tests
1. **Warm-Up & 29.0 C Hold**:
   - Fill jacket with 3.5 L water at 22 C, place 2x 500 mL levain jars. Power ON.
   - Pass: Stirrer paddle rotates steadily (~60 RPM), heater drives at 100% until approaching 29 C, settles within `28.5 C - 29.5 C` with `< 0.5 C` overshoot, and holds 29.0 C.
2. **25-Minute Warm-Up Cut-to-Idle**:
   - Allow cycle timer to run for 25 minutes (1500 s).
   - Pass: At `25:00`, display switches to `IDLE PRESS START`, SSR heater drops to 0% (`D5 = 0 V`), stirrer stops (`D6 = 0 V`). Pressing START restarts a fresh 25-minute cycle.
3. **Low-Water Alarm & Latched Reset**:
   - Drain water until float switch `RSF54Y100RC` drops below minimum level.
   - Pass: Within `1.5 s - 2.0 s` (debounce window), SSR and stirrer turn OFF, `CB-4B-12VDC` alarm bell rings continuously, LCD shows `ALM: LOW WATER!`. Pressing RESET while still dry does NOT clear fault; refilling water and pressing RESET clears alarm and enters IDLE. Also confirm before each shift that manually depressing/lowering the float triggers the alarm (`D2` transitions 0 V -> 5 V).
4. **Probe Faults (Open, Short, Detached)**:
   - Unplug NTC (open, `A0 = 5.0 V`): heater cuts OFF immediately; fault latches `ERR: PROBE OPEN` after 300 ms and rings bell.
   - Short NTC (`A0 = 0.0 V`): heater cuts OFF immediately; fault latches `ERR: PROBE SHORT` after 300 ms and rings bell.
   - Remove NTC from water jacket into room air during active heating: within `75 s`, detached-probe watchdog latches `ERR: PROBE OFF!`, cuts heater OFF, and rings bell.
5. **Power-Cut Recovery**:
   - Unplug mains mid-cycle and restore power: verify setpoint (`29.0 C`) and warm-up (`25 min`) are intact from EEPROM (`0x0000-0x0007`), actuators remain OFF during 500 ms power-up grace, and unit resumes safely based on live water-level and temperature state.
6. **Mains Power & Control Box Thermal**:
   - Measure total wall AC draw during full-power heating: `<= 325 W` (`< 2200 W` limit).
   - Measure inside electronics enclosure after 30 min at 35 C ambient: `< 65 C` (limit `< 85 C`).
