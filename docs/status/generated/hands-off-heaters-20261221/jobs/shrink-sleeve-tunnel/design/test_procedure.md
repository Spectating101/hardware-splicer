# First-Unit Bench Test Procedure

## 1. Salvaged Donor Acceptance Tests
- **[FT-SRVFAN-SPIN]** (`server-rack-fans`): Before mounting the salvaged `Delta PFC1212DE-F00` 12 V 4-pin PWM server fan:
  1. Inspect rotor hub, blades, and bearings; reject if bearings crunch or hub is melted/cracked.
  2. Fit temporary `Qualtek 08125` wire finger guards before powering.
  3. Power from a current-limited 12.0 V bench supply (current limit 4.5 A): verify steady draw between `1.0 A` and `4.0 A`, smooth ramp across `20%–100%` PWM (`976 Hz` on `D5` or `25 kHz` bench PWM on Pin 4), and clean open-collector tach pulses on Pin 3 (`2 pulses/rev`).
  4. **Pass threshold**: Spins freely with no bearing rattle, responds to PWM duty changes, tach pulse frequency matches `RPM * 2 / 60` within 5%, draw `<= 4.0 A` at 12.0 V.

## 2. Electrical & Safety Interlock Checks (Cold)
1. **Earth Continuity & Insulation**: Measure resistance from IEC C14 earth pin to metal chassis, hood shroud, and heater sheath: must be `< 0.1 ohm`. Confirm `> 10 MOhm` (500 V DC megger) between shorted 220 V L+N and PE chassis.
2. **Thermal Cutout (`Cantherm R2213505`)**: Verify continuity (`< 0.1 ohm`) at 25 °C. Heat cutout face gently in calibration oven/hot-air rig to `135 °C +/- 5 °C`: verify it snaps open (`> 10 MOhm`) and remains latched open after cooling to 25 °C until the manual reset pin is pressed.
3. **12 V & 5 V Rails**: Power 220 V mains with heater disconnected:
   - `Mean Well RS-75-12` output: `11.8 V – 12.2 V` at no-load and with fan running at PWM `200/255`.
   - `Pololu 2850` output: `4.90 V – 5.10 V`.
4. **Mains Current & Power Limit**: With heater connected and running at 100% duty on 220 V AC, measure clamp-meter AC RMS current: must be `<= 3.2 A` (`<= 704 W`), well under the `16 A` (`3520 W`) client breaker limit.

## 3. Sensor Calibration & Fault Injection Checks
1. **NTC Probe Curve (`MF52A103F3950` + 2.2 kΩ divider at `A0`)**:
   - At `25.0 °C` reference bath: `A0` reads `0.86 V – 0.94 V` (nominal `0.902 V`), LCD displays `77.0 F +/- 2 F`.
   - At `85.0 °C` reference bath: `A0` reads `3.28 V – 3.41 V` (nominal `3.347 V`), LCD displays `185.0 F +/- 2 F`.
2. **Stuck-Low / Open-Wire Probe Fault**: Disconnect NTC probe (`A0` = `0.00 V`):
   - **Pass**: `D3` (heater SSR) drops to `0 V` on the next control scan (`< 20 ms`), LCD displays `FLT:PROBE OPEN` after 300 ms debounce, `EVENTS.CSV` logs `FAULT_PROBE_OPEN`.
3. **Stuck-High / Shorted Probe Fault**: Short `A0` to `5.0 V`:
   - **Pass**: `D3` drops to `0 V` immediately (`< 20 ms`), LCD displays `FLT:PROBE SHORT` after 300 ms, `EVENTS.CSV` logs `FAULT_PROBE_SHORT`.
4. **Detached Probe Watchdog**: Hold thermistor outside the hood at room temperature while hood heats from cold (or pull probe from hot 85 °C hood into room air):
   - **Pass**: Within `0.3 s` of rapid probe cooling (`>= 2.0 °C` drop in `300 ms`) or within `7 s` of `>= 80%` heater drive without `>= 0.8 °C` rise, firmware latches `FLT:PROBE DETACH`, turns `D3` LOW, and logs `FAULT_PROBE_DETACHED` to `EVENTS.CSV`.
5. **Fault Reset**: Press Start/Reset (`D6`) while fault cause remains -> must stay latched. Restore probe and press Start/Reset -> clears fault and logs `FAULT_RESET`.

## 4. Functional Thermal, Cycle Timer, and Door-Ajar Tests
1. **185 °F (85.0 °C) Heat-Up & Hold**:
   - Close hood door, power on. Verify LCD shows `S:185F`, heater reaches `85.0 °C +/- 2.0 °C` (`185.0 F +/- 3.6 F`) within 60 s and holds within `+/- 1.5 °C` over 5 minutes with no thermal cutout trip.
2. **Start-Hot Behavior**:
   - Pre-warm chamber to `95 °C` (`203 °F`) and power-cycle controller: verify `D3` stays `0 V` while above 85 °C, blower fan cools chamber down to `85.0 °C`, and no false fault is latched.
3. **Cycle Timer & EEPROM Persistence**:
   - Press Cycle Time (`A5`) to set `15 s`, power-cycle unit, confirm LCD still shows `S:185F` and `CYC:15s`. Press Start (`D6`), verify timer counts down `15 -> 0 s` and sounds completion beep (`CYCLE_DONE` logged).
4. **Door-Ajar Pause & SD Card Logging**:
   - Start a `15 s` cycle; at `T-10 s` remaining, open the hood door (`> 3 mm`).
   - **Pass**: `D3` heater SSR drops to `0 V` immediately, blower stops (`D5 = 0`), LCD shows `PAUSE:DOOR 10s`, timer holds remaining `10 s` without decrementing, and `EVENTS.CSV` on the microSD card appends a `DOOR_AJAR` row with timestamp, temperature (°F), and remaining cycle seconds. Close door and press Start to confirm timer resumes from `10 s` (`CYCLE_RESUME` logged).

## 5. Electronics Compartment Thermal Test
- Run the unit holding `185 °F` (`85.0 °C`) continuously for 30 minutes at `35 °C` room/chamber ambient: measure SSR heatsink, `RS-75-12` case, and Arduino regulator temperatures with a thermocouple.
- **Pass**: All electronics compartment component temperatures remain `< 75 °C` (below the `85 °C` limit).
