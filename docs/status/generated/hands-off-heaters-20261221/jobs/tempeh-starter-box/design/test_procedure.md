# First-Unit Bench Test Procedure (`tempeh-starter-box`)

## 1. Salvaged Donor Incoming Tests
- **[FT-SRVFAN-SPIN]** (`server-rack-fans`, `SRV-FAN-12V-PWM`): Power the salvaged 12 V 4-pin PWM server fan from a current-limited 12.0 V bench supply (4.5 A limit) with `FG-120MM-WIRE-GUARD` fitted.
  - **Pass threshold:** Spins smoothly without bearing rattle or hub wobble, draws 1.0–4.0 A at 100% duty, responds linearly to a 25 kHz PWM signal on Pin 4 (from idle ~30% to full 100%), and outputs a clean tachometer pulse train on Pin 3. Reject if bearings crunch or hub shows melt marks.

## 2. Electrical & Safety Bench Tests
1. **Mains Isolation & Fuse Check:**
   - Measure resistance between 220 V AC L/N and 12 V/5 V DC GND with power unplugged: **Pass >= 10 MΩ**.
   - Verify `5F.0010220000R1` (10 A 250 V) fuse and `K2` (`C3032551`, 115 °C 250 V 2 A) thermal cutoff continuity: **Pass < 0.5 Ω**.
2. **Low-Voltage Rails:**
   - Measure `IRM-90-12` output under fan load: **Pass 11.76 V – 12.24 V**.
   - Measure `LM2596SX-5.0/NOPB` output: **Pass 4.85 V – 5.15 V**.
3. **Electronics Thermal Check (30 °C Ambient):**
   - Run chamber at steady 35.0 °C in a 30 °C room for 60 minutes; measure `IRM-90-12` case and `BTA16-600BRG` tab temperatures: **Pass < 85.0 °C** (expected <= 64.0 °C).

## 3. Functional & Safety Verification
1. **Incubation Hold & Minimum Temperature (`>= 31.0 °C`):**
   - Start from 30.0 °C ambient with 1.5 kg water/soybean load. Verify chamber heats to `35.0 °C ± 0.5 °C` and holds **>= 31.0 °C** continuously over 4 hours with circulation fan running and OLED displaying temperature.
2. **Lid-Open Status Light:**
   - Open the clamshell lid (> 10°); verify `59170-1-S-00-D` opens `D2` (`HIGH`) and `334-15SURC-S530-A3` flashes red at **2 Hz ± 10%** within 100 ms. Close lid and verify red LED turns OFF.
3. **Clamshell Hinge & FPC Endurance:**
   - Cycle lid from 0° to 155° 20 times; verify 0 mechanical interference and uninterrupted I2C OLED / LED operation across the rolling-loop FPC.
4. **Daily 06:00 AM Schedule:**
   - Set `DS3231MZ+TRL` time via serial (`115200` baud: `TIME 05:59:50` -> `OK TIME`) with controller in `STANDBY` (long-press `B3F-4055` 2 s), wait 15 seconds; verify `INT#/SQW` triggers at `06:00:00` and incubation heating starts automatically.
   - Power-cycle unit with CR2032 installed; verify EEPROM setpoint (`35.0 °C`) and RTC time are retained (`STATUS` command and OLED display).
5. **Sensor Faults & Reset Latch:**
   - Unplug NTC probe (`V_A0 -> 5.0 V`) and short NTC probe (`V_A0 -> 0 V`): verify heater shuts OFF within 1 scan, fault latches after 300 ms, OLED shows `FAULT: PROBE RANGE`, and red LED flashes.
   - Press `B3F-4055` while faulted -> remains latched; reconnect valid probe and press `B3F-4055` -> fault clears and heating resumes.
   - Detach probe into 30 °C room air (or open `K2` thermal fuse) while chamber is heating -> verify heater cuts OFF within 75 s (60 full-power-seconds watchdog), OLED shows `FAULT: PROBE DETACHED`, and fault latches.
