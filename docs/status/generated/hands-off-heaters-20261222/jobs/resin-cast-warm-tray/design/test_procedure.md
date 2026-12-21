# Test Procedure — Resin-Cast Warm Tray

## 1. Pre-Mains Electrical & Safety Checks
1. **Earth Continuity:** Measure resistance between IEC C14 PE pin and bare aluminum tray (`AL-TRAY-220x160`); pass <= 0.1 ohm.
2. **Insulation Resistance:** With mains unplugged and switch ON, verify > 10 M-ohm between L/N and PE.
3. **5V Rail Verification:** Power via USB or bench 5V, confirm `IRM-05-5` isolated output reads 4.90–5.10 V DC with mains applied (heater disconnected).

## 2. Sensor & Fault Checks
1. **NTC Probe Range & Accuracy:** Compare Arduino serial `T=` against calibrated reference thermometer at ~25 C and ~38 C; pass within +/- 1.0 C.
2. **Probe Open/Short Fault:** Unplug NTC (`V > 4.75 V`) and short NTC (`V < 0.25 V`); verify heater `D3` drops LOW within 100 ms and `FLT=1` latches after 300 ms.
3. **Detached Probe Runaway Check:** Detach NTC into room air while tray heats from 25 C; verify `FLT=2` (`PRB-DET` on OLED) latches and `D3` drops LOW within ~15 s (< 900 J energy threshold) before tray exceeds 43 C.
4. **Tip-Over Detection & EEPROM Log:** Tilt enclosure > 35 deg for > 250 ms; verify heater `D3` turns OFF, `FLT=4` (`TIP-LOG` on OLED) latches, and `TIPS` increments and persists across a full power cycle.
5. **Over-Temp & Operator Reset:** Verify over-temp latches `FLT=3` (`OVERTMP`) at >= 65 C (below 73 C thermal fuse `SF70E`). Return tray upright / cool < 63 C and press `BTN_RESET` (`D4`); verify `FLT` clears to `0` only after fault cause is gone.
6. **Display & Timer:** Confirm SSD1306 OLED (`0x3C`) renders temperature (`T:..C SET:38.0C`), timer (`TMR:MM:SS RUN/PAUSE/DONE`), tip count (`TIPS`), fault code (`FLT`), and heater duty (`PWR`), and verify `BTN_START` (`D2`) pauses/resumes timer while `BTN_MODE` (`D5`) cycles preset (0/30/60/90/120 min).

## 3. Closed-Loop Thermal & Mains Load Test
1. **Warm-Up & Hold:** Starting at room ambient (25–35 C), verify tray reaches 38.0 C without exceeding 40.0 C overshoot and holds 38.0 +/- 0.5 C over 30 min.
2. **Mains Draw:** Measure wall AC power with clamp/wattmeter; peak <= 90 W, steady hold <= 30 W (well below 2200 W / 10 A limit).
3. **Electronics Thermal:** At 35 C ambient, verify ABS enclosure internal air/component temp remains < 65 C (limit < 85 C).
