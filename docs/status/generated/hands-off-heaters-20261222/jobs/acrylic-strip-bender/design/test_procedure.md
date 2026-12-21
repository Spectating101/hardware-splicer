# Acrylic Strip Bender — Bench Test Procedure

## 1. Salvaged Donor First Tests
### `server-rack-fans` (`PFC1212DE-salvaged`)
- **`[FT-SRVFAN-SPIN]`**: Power the salvaged 12 V server fan on a bench 12 V current-limited supply (4.5 A limit). Verify steady draw within 1.0-4.0 A, no bearing crunching or hub wobble, PWM speed response from Arduino pin 9 (40% to 100% duty), and valid tachometer pulse output. Reject unit if bearing noise or melted hub is present. Fit `Qualtek 08125` finger guards before enclosed operation.

## 2. Pre-Power Electrical & Safety Checks
1. **Earth Continuity:** Measure resistance from IEC C14 PE pin to enclosure chassis and aluminum heating bar. **Pass:** `< 0.1 ohm`.
2. **Insulation Resistance:** Measure resistance between mains L/N and PE / aluminum heating bar (with switch ON and heater connected). **Pass:** `> 10 Mohm` at 500 V DC megger (or `> 20 Mohm` on DMM).
3. **Heater Cold Resistance:** Measure across parallel `CIR-2061/120V` heaters (through `BF192` thermal fuse). **Pass:** `~24.0 ohm` (`+/- 10%`, corresponding to `~504 W` at `110 V AC`).

## 3. Low-Voltage Controller & Probe Checks (Heater Disconnected)
1. **12 V Rail:** Power `LRS-75-12` from 110 V AC. **Pass:** `11.8 V <= V_12 <= 12.2 V`.
2. **Probe Calibration at Room Temp (~25 C):** Measure `AD8495 OUT` (`A0`). **Pass:** `1.35 V` to `1.42 V` (`20 C` to `34 C`).
3. **Open / Unplugged Probe Fault:** Unplug thermocouple from AD8495 terminal. **Pass:** `AD8495 OUT` rises above `4.5 V`, Arduino pin 3 drops to `0 V` within `100 ms`, and `VCC 1091QM1-5V` Fault LED (`D13`) latches ON. Reconnecting the thermocouple does NOT restart the heater until `PV6F240SS` Reset is pressed.
4. **Shorted Probe Input Fault:** Jumper `A0` briefly to `GND` (`0 V`). **Pass:** Pin 3 drops to `0 V` immediately and Fault LED latches ON.

## 4. Full-Power Thermal & Functional Qualification
1. **Heat-Up and Hold (`160 C` Working Setpoint):** Reconnect heater, run from ~25 C room temperature. **Pass:** Heating bar reaches `160 C +/- 4.8 C` within `210 s` (`<= 300 s` under worst-case `1.6x` thermal mass/loss), holds steady without exceeding `170 C` peak, and total wall current stays `<= 5.8 A` (`<= 640 W`, well below `15 A / 1650 W` breaker).
2. **Detached Probe Test:** While cold (`25 C`), unmount `WT4-K-48-TT` from the heating bar (leave reading room temp) and power on. **Pass:** Within `15 s`, firmware latches `FAULT_PROBE_DETACHED`, Fault LED turns ON, fan ramps to 100%, and heater SSR turns OFF (`0 W`) while bar remains well below `210 C`.
3. **Software Over-Temp Latch Test:** Inject `2.18 V` (`186 C`, above `185 C` `HARD_OVER_TEMP_C`) on `A0` (with heater disconnected). **Pass:** Pin 3 drops to `0 V` immediately, Fault LED latches ON, and pressing `PV6F240SS` Reset does NOT clear the fault until voltage drops below `2.075 V` (`165 C`).
4. **Electronics Thermal Envelope:** After 30 minutes at `160 C` steady hold in `>= 25 C` workshop, measure `Y92B-N50` heatsink and `LRS-75-12` case temperature. **Pass:** Temperature rise above ambient `<= 35 C` (extrapolated `< 70 C` at `35 C` ambient, well below `85 C` limit).
5. **Hardware Thermal Fuse Verification:** Bench-test one spare `AUPO BF192` from the same lot in a temperature-controlled oil/hot-air bath with continuity meter. **Pass:** Opens cleanly between `187 C` and `196 C` (strictly below `210 C` max).
