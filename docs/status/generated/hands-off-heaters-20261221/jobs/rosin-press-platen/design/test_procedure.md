# Rosin Press Heated Puck Bed (`rosin-press-platen`) — Bench Test & Acceptance Procedure

All measurements and checks below must pass on the first assembled unit before delivery to the client in Kaohsiung.

---

## 1. Salvaged Donor Incoming Checks (`phone-android-cracked`)
Inspect the phone physically **before** applying power: if the battery is swollen (bulging case or lifting screen), **REJECT immediately** and send to battery recycling.

- **`[FT-PHONE-BOOT]`**: Connect `5 V` USB charger; verify phone charges and boots cleanly to Android home screen without boot-looping.
- **`[FT-PHONE-CAM]`**: Open camera app and confirm rear/front camera shows a live image (verifies mainboard health / non-corrupted OS).
- **`[FT-PHONE-WIFI]`**: Join local Wi-Fi network and confirm wireless/Bluetooth radio stack initializes cleanly; pair with `HC-05-BT` at `9600` baud.
- **`[FT-PHONE-SDK]`**: Check Android Settings -> About Phone -> Android Version: **must be Android 7.0 (SDK 24) or newer** (supports Bluetooth SPP kiosk/terminal app and OpenBot-class SDK >= 24 tooling).

---

## 2. Cold Electrical, Insulation & Earth Continuity Checks (Mains Unplugged)
1. **Protective Earth Continuity:** Measure resistance from IEC320-C14 PE pin to `AC-407` chassis AND to the `AL6061` aluminum platen block. **Pass:** `< 0.1 ohm`.
2. **Mains-to-Chassis Isolation:** With DPST rocker switch ON and `5 A` fuse installed, measure resistance between IEC Hot/Neutral and PE/chassis. **Pass:** `> 20 Mohm` (OL on multimeter).
3. **Heater Resistance:** Measure across `CH-110V-300W-10X60` leads (through closed `SDF-DF152S` TCO). At `110 V / 300 W`, nominal resistance $R = V^2/P \approx 40.3\ \Omega$. **Pass:** `36–45 ohm` cold, and infinite to platen body (`> 20 Mohm`).
4. **NTC Divider Check (Unpowered):** Measure resistance from `A0` to `GND` at `~25 °C` (`~10.0 kohm`) and from `A0` to `5V` (`1.50 kohm ±1%`).

---

## 3. Low-Voltage Controller, Sensor & Tip-Over Checks (USB / 5 V Only, SSR AC Disconnected)
1. **5 V Rail (`HLK-10M05`):** Power `HLK-10M05` (with heater disconnected) or check 5 V bus under Uno + HC-05 + phone load. **Pass:** `4.85 V – 5.15 V`, ripple `< 100 mVpp`.
2. **Temp Probe Calibration (`A0`):** Verify `analogRead(A0)` voltage matches `machine.json` `temp_probe.points` (`4.348 V` at `25 °C`, `4.059 V` at `35 °C` ambient) and serial telemetry `t` reads room temperature within `±1.5 °C`.
3. **Tip-Over Detection, Shutdown & EEPROM Fault Log (4-Axis + Broken-Wire Test):**
   - With machine upright and timer started (`START` or `D5`), verify `flt:0`, `D7` Status LED active, `D8` Fault LED `LOW`.
   - Tilt the enclosure `45°` in each of the four horizontal directions (`+X`, `-X`, `+Y`, `-Y`), resetting between tests:
     - **Pass:** Within `<= 200 ms` of reaching `45°`, `PIN_HEATER` (`D3`) drops to `< 0.2 V` (`LOW`), `timerRunning` stops (`tmr:0`), `D7` turns `LOW`, `D8` Fault LED latches `HIGH`, `HMB1206-05` buzzer sounds for `2.0 s`, and `FAULT_LATCHED:1,...` is transmitted to both USB Serial and `phone-android-cracked` over Bluetooth.
   - While still tilted `45°`, press Fault Reset (`D6`): **Pass:** Fault must **stay latched** (`D8` stays `HIGH`, `D3` stays `LOW`).
   - Return upright and press Fault Reset (`D6`): **Pass:** `FAULT_CLEARED` emitted, `D8` turns `LOW`, `D3` remains safe until PID resumes.
   - Unplug one lead of `SW-520D` (simulated wire break): **Pass:** `MMBT3904` fail-safe inverter pulls `D4` `LOW` and latches `FAULT_TIP_OVER` within `200 ms`.
   - Power-cycle the Arduino completely (`10 s` off, then on) and send `LOG?` over Serial / Bluetooth: **Pass:** `LOG_COUNT` incremented and `LOG:1,<uptime_s>,<temp>,...` is intact in ATmega328P EEPROM (`0x10..0x8F`).
4. **Probe Open/Short Faults:**
   - Unplug NTC (open circuit, `A0 > 4.91 V`): **Pass:** `D3` drops `LOW` immediately (`< 10 ms`) and latches `FAULT_PROBE_OPEN` (`code 2`) at `200 ms`.
   - Short NTC (`A0 < 0.29 V`): **Pass:** `D3` drops `LOW` immediately and latches `FAULT_PROBE_SHORT` (`code 3`) at `200 ms`.
5. **Timer & EEPROM Preset Persistence:**
   - Send `TMR:90`, power-cycle the unit, start timer via `D5` button, and confirm `tmr` counts down from `90 s` to `0 s` and triggers `1.0 s` buzzer + `TIMER_DONE` message.

---

## 4. Full 110 VAC Thermal & Functional Acceptance Checks
1. **110 VAC Current & Power Draw:** Connect via plug-in wattmeter on 110 VAC 60 Hz outlet. At 100% duty ramp, **Pass:** `<= 325 W` (`<= 3.0 A`, well within `1650 W / 15 A` limit).
2. **92.0 °C Heat-Up & Hold:** Start from room temperature (`25–35 °C`). Verify:
   - Platen reaches `>= 89.3 °C` within `<= 160 s`.
   - Peak overshoot `<= 94.0 °C` (well below `140 °C` software trip and `152 °C` TCO).
   - Steady-state platen surface (verified with calibrated Type-K surface thermocouple) holds `92.0 °C ± 2.5 °C` (`89.5 – 94.5 °C`) for `>= 10 min`, and **does NOT regulate at `63 °C`**.
   - Status LED (`D7`) transitions from blinking (heating) to steady ON once within `92 ± 2 °C`.
3. **Electronics Bay Thermal Margin:** After `30 min` continuous soak at `92 °C`, measure internal air / `HLK-10M05` case temperature inside `AC-407` with thermocouple. **Pass:** `< 75 °C` (design prediction `65.0 °C` at `35 °C` ambient, limit `< 85 °C`).
4. **Detached Probe Runaway Protection (Controlled Bench Check):** Briefly pull NTC out of pocket while heating at `< 84 °C`: **Pass:** Firmware latches `FAULT_THERMAL_RUNAWAY` (`code 5`) within `<= 6 s`, turns `D3` `LOW`, and logs fault to EEPROM.
