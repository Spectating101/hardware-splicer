# First-Unit Bench & Functional Test Procedure

## 1. Cold-Check & Insulation Resistance
- With mains unplugged, verify continuity (< 0.5 Ohm) from NEMA 5-15P earth pin to inner pot, outer water jacket, motor frame, and panel enclosure.
- Verify `LRS-60-12` AC input switch is set to **115 V**, and verify the 2 A AC fuse and 5 A DC blade fuse (`FUSE-2A-5A-KIT`) are installed.
- Verify `KSD301-M-125C-15A` manual-reset thermal cutoff is closed (< 0.2 Ohm) in series with the heater hot leg.

## 2. Low-Voltage Rail & Sensor Calibration
- Disconnect 110 V heater load (leave SSR AC side open) and power the control panel from 110 V.
- Measure `LRS-60-12` output: **11.8 - 12.2 V DC**.
- Measure `D24V10F5` 5 V output at Arduino `5V` pin: **4.90 - 5.10 V DC**.
- Measure `A0` voltage in 27 °C room air/water: **4.20 - 4.40 V** (nominal 4.296 V).
- Immerse probe in boiling water (100.0 °C): verify `A0` reads **1.54 - 1.64 V** (nominal 1.587 V).

## 3. Water-Jacket Low-Level Alarm & Dry-Fire Inhibit Test
- With water jacket full: verify `PIN_WATER_LOW` (D2) reads **HIGH (> 4.5 V)**, `AD16-22SM-12V-R` warning lamp is **OFF**, and heater control D9 operates normally.
- Drain water jacket below float switch (`FS-SS304-M10-50`): verify D2 goes **LOW (< 0.5 V)** and within **0.5 - 1.0 s** the red warning lamp & buzzer turn **ON** and heater SSR drive (D9) drops to **LOW (0 V)** (dry-fire inhibit).
- Refill water jacket above float switch: verify warning lamp turns **OFF** and heating resumes after 0.5 s debounce. (Routine pre-batch check: briefly depress/test float stem before filling to confirm float wiring continuity since the NO-when-submerged reed contact is checked by actuation.)

## 4. Stirrer & Probe Fault Safety Tests
- Confirm `GW4632-370-12V-30RPM` (switched by `IRLZ44NPBF` #1) turns smoothly at ~30 RPM with no binding; measure 12 V rail current <= 3.0 A.
- Disconnect NTC probe (open circuit -> `A0` > 4.82 V): within 0.5 s heater SSR turns **OFF**, stirrer stops, and warning lamp turns **ON**. Reconnect probe and press `reset_btn` (D3): fault clears.
- Short NTC probe to GND (`A0` < 0.45 V): within 0.5 s heater SSR turns **OFF** and warning lamp turns **ON**.
- Simulate detached/stuck probe: hold probe in 27 °C air while vessel is hot (> 2.0 °C drop in 15 s) or hold probe fixed at 96.0 °C under >= 60% heater duty; verify controller latches `probeFault` within 45 s, turns heater and stirrer **OFF**, and lights the warning lamp.

## 5. Full Thermal Hold & Mains Load Test
- Fill inner pot with 3.5 kg tallow/water test charge and water jacket to fill line.
- Measure total AC mains draw while heating: **9.4 - 10.2 A** (~1035 - 1120 W, well under 15 A / 1650 W).
- Record pot temperature to steady state: verify temperature reaches >= 95.0 °C, settles near **100.0 °C**, and remains strictly between **95.0 °C and 105.0 °C** over a 60-minute hold.
- Measure external `SSR-25DA-HS` heatsink surface temperature at end of full-power heat-up in 27 °C room air: **< 65 °C** (requirement < 85 °C).
