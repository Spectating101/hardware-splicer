# First-Unit Bench Test Procedure — Hot-Melt Potting Cup

## 1. Cold Continuity & Insulation Checks (Unpowered)
- Verify Protective Earth (PE) continuity from the Volex BS 1363 earth pin to the SS304 cup body, SSR heatsink `Y92B-A100`, and `RS-25-24` `FG` terminal (< 0.1 ohm).
- Verify mains L-N resistance with DPST switch ON and SSR off (> 1 Mohm across open SSR) and verify band heater `MBH-10050-230V-300W` cold resistance (~176 ohm for 300 W at 230 V).
- Verify isolation between 230 V mains terminals and 24 V / 12 V / 5 V DC ground (> 10 Mohm).

## 2. Low-Voltage, Stirrer & Sensor Loop Verification
- Power up 24 V / 12 V / 5 V rails (SSR load disconnected or verified off). Confirm `24.0 V +/- 0.4 V` at `RS-25-24` `+V`, `12.0 V +/- 0.3 V` at Pololu `2855` `VOUT`, and `5.00 V +/- 0.10 V` at Pololu `2843` `VOUT`.
- Toggle stirrer switch `M2012SS1W01` ON; verify smooth ~60 RPM rotation and current draw < 0.8 A unloaded.
- Measure voltage at Arduino pin `A0` across `MFR-25FRF52-220R` at 31 C room temperature: expect `~1.43 V` (`6.48 mA`, `0.88 V` at 0 C + `3.52 V * 31 / 200`).
- **Probe open/short-low fault**: Disconnect one PT100 transmitter loop wire; verify `A0` drops `< 0.1 V` (`< 0.792 V` threshold), `D3` turns SSR OFF immediately, and `SC628` alarm sounds (`D4` HIGH) after the 1.0 s startup grace. Reconnect wire and verify fault stays latched until Fault Reset `MB2011SS1W01` (`D5`) is pressed for >= 0.3 s.
- **Probe short-high fault**: Inject `> 4.58 V` at `A0`; verify `D3` goes LOW and `SC628` sounds alarm.

## 3. Closed-Loop Heating, Detached-Probe & Overheat Alarm Tests
- Fill cup with 600 g test compound/oil, switch stirrer ON, enable mains, and log cup temperature from 31 C to 120 C: verify rise without exceeding 125 C and steady hold at `120.0 C +/- 2.0 C` (never exceeding 140 C).
- **Detached-probe check**: Unbolt/lift the PT100 probe off the hot cup (> 55 C) into room air; verify `D3` turns OFF and `SC628` sounds alarm within 2 s (from rapid cooling > 2.5 C/s), and remains latched until reset.
- **Overheat alarm (no mains cut, latched)**: Warm sensor tip externally to `>= 132 C`; verify `D3` turns heater SSR OFF, `D4` drives `SC628` alarm ON, **and mains power remains ON** (12 V stirrer and controller remain powered). Allow sensor to cool below `127 C` and verify the overheat alarm remains latched ON until the technician either presses Fault Reset `MB2011SS1W01` (`D5`) for `>= 0.3 s` or manually switches OFF the `4304.6024` DPST mains cutoff switch.
- Measure `1598EBK` electronics enclosure internal air temperature after 1 hour steady hold at 31 C ambient: verify `< 65 C` (limit `< 85 C`).
