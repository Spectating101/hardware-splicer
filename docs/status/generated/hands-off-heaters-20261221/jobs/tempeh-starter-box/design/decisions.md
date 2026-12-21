# Design Decisions (`tempeh-starter-box`)

No `inventory.json` was provided for this job (fresh build from salvage-first + new BOM). Each salvage vs. buy decision is recorded below:

1. **Circulation Fan (`cooling_blower`) -> SALVAGED (`server-rack-fans`, NT$150 / $4.69):**
   - Selected pulled 12 V 4-pin PWM server fan (`SRV-FAN-12V-PWM`), rated 12 V, 1.0–4.0 A, 60–252.85 CFM.
   - Cheaper than a comparable new high-static-pressure 12 V PWM fan ($12–$20), directly provides PWM speed control, and fits the 12 V 6.7 A `IRM-90-12` rail. Paired with a new `FG-120MM-WIRE-GUARD` ($0.90) for finger safety.
2. **Digital Display (`display`) -> BOUGHT NEW (`X096-2864KSWPG01-H30`, C18723026, $1.86):**
   - Rejected `phone-android-cracked` (NT$100–340 / $3.13–$10.63) because it costs more than the $1.86 I2C OLED, introduces a cracked screen and Li-ion pouch cell thermal/swelling hazard next to a heated chamber, and requires USB/Wi-Fi host software bridging instead of a direct 2-wire I2C bus.
3. **12 V Power Supply (`psu_12v`) -> BOUGHT NEW (`IRM-90-12`, C6577385, $15.94):**
   - Rejected `server-psu-12v` (NT$300–650 / $9.38–$20.31) because 50–62 A (500–750 W) is massive overkill for a <= 4.5 A 12 V bus, introduces severe short-circuit/arc hazards, requires noisy fan cooling and custom breakout harnessing, and offers no cost advantage over an enclosed CE/UL-certified 80 W Mean Well module.
4. **5 V Logic Supply (`charger_5v`) -> BOUGHT NEW (`LM2596SX-5.0/NOPB`, C10002, $1.12):**
   - Rejected `phone-android-cracked` / `power-bank` because an on-board 5 V 3 A buck IC off the 12 V bus costs $1.12, avoids worn USB connectors and Li-ion cells, and cleanly supplies the MCU, OLED, and RTC.
5. **Heater, Thermal Cutoff & AC Switch -> BOUGHT NEW (`KN-SIL-150X200-220V-100W` + `MOC3063S-TA1` + `BTA16-600BRG` + `K2`):**
   - Driving a 100 W 220 V AC silicone heater via zero-cross opto-triac + 16 A TRIAC (`C9100`, $0.85) keeps the 12 V DC PSU small (80 W) while drawing only 0.45 A AC (165 W total peak vs 3520 W breaker limit).
   - Series thermal fuse `K2` (`C3032551`, 91 °C hold / 115 °C open, 250 V 2 A, $0.1041) provides >15 °C margin above peak spreader warm-up temperature (~75 °C) to prevent nuisance tripping while protecting the PIR foam and silicone pad.
6. **Controller (`ATMEGA328P-AU`, C14877, $2.31) + `DS3231MZ+TRL` (C107410, $3.27):**
   - 5 V AVR MCU provides native 0–5 V 10-bit ADC for the NTC divider, internal EEPROM for setpoint/schedule persistence, and reliable I2C + hardware interrupt support for the daily 06:00 AM DS3231 alarm.
