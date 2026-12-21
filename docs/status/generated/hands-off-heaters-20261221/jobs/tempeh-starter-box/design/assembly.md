# Assembly, Wiring, and Commissioning Notes (`tempeh-starter-box`)

## 1. Mechanical & Enclosure Assembly
1. **Insulated Box (`BOX-PIR-360X260X200`):**
   - Base cavity internal dimensions: 310 × 210 × 150 mm, 25 mm PIR foam walls, outer dimensions 360 × 260 × 200 mm.
   - Hinged clamshell lid: 360 × 260 × 44 mm with a 2 mm food-grade silicone perimeter gasket (`y = 200..202 mm` gap) and rear hinge pins at `[263, 201]` (260 mm depth profile) allowing 0° to 155° opening without collision.
2. **Heater & Heat Spreader:**
   - Bond the 220 V AC 100 W silicone heating pad (`KN-SIL-150X200-220V-100W`) underneath the 2 mm anodized aluminum spreader plate (`AL-SPREADER-200X250X2`) on the floor of the fermentation chamber, raised 15 mm on ceramic/silicone standoffs so airflow circulates under and around the soybean trays.
   - Clamp the `K2` (`C3032551`, 115 °C open / 91 °C hold, 250 V 2 A) one-shot thermal cutoff directly against the aluminum spreader plate in series with the heater Live wire.
3. **Circulation Fan (`SRV-FAN-12V-PWM` from `server-rack-fans`):**
   - Mount the salvaged 12 V 4-pin PWM fan vertically on the rear internal baffle ducting air across the aluminum heat spreader and up through the perforated tempeh trays.
   - **Mandatory Safety Guard:** Fasten `FG-120MM-WIRE-GUARD` over the fan intake/outlet with four `M4X45-SCREW-NUT-KIT` fasteners so fingers cannot reach the blades.
4. **Electronics Bay & Lid UI:**
   - Mount the control PCB and `IRM-90-12` PSU inside the ventilated rear aluminum electronics bay (outside the insulated thermal chamber) to keep electronics temperature at ~64 °C (< 85 °C limit at 30 °C ambient).
   - Route the 10-pin 0.5 mm pitch rolling-loop FPC (`FFC-10P-0.5MM-50MM-A`, 50 mm length between anchors `[244, 198]` and `[244, 204]`, `AFC07-S10FCC-00` connectors at each end) around the 3.0 mm hinge barrel through the 14 mm rear hinge slot (`8.0 mm` loop gap, minimum bend radius >= 3.0 mm per IPC-2223) into the hinged lid to connect the `X096-2864KSWPG01-H30` I2C OLED, `334-15SURC-S530-A3` red status LED, `B3F-4055` Reset/Mode button, and `59170-1-S-00-D` reed switch.
   - Glue `MAG-N35-10X5X2` on the base front lip aligned with `59170-1-S-00-D` inside the lid so closing the lid pulls the reed switch closed (`D2 = LOW`).

## 2. Wiring & Pinout
| Signal / Rail | Wire / Trace | From | To |
|---|---|---|---|
| Mains L (220 V AC) | 0.75 mm² Brown | `IEC-C14-INLET-SW` -> `5F.0010220000R1` (10 A fuse) | `IRM-90-12` AC/L & `BTA16-600BRG` MT1 |
| Mains N (220 V AC) | 0.75 mm² Blue | `IEC-C14-INLET-SW` | `IRM-90-12` AC/N & `KN-SIL-150X200-220V-100W` N |
| Switched Heater L | 0.75 mm² Red | `BTA16-600BRG` MT2 -> `K2` (115 °C thermal fuse) | `KN-SIL-150X200-220V-100W` L |
| +12 V DC Bus | 0.33 mm² (22 AWG) | `IRM-90-12` +V / -V | `SRV-FAN-12V-PWM` Pin 2 (+12 V) & Pin 1 (GND); `LM2596SX-5.0/NOPB` VIN + `ERS1EM221F12OT` (220 µF) |
| +5 V DC Logic | 0.33 mm² (22 AWG) | `LM2596SX-5.0/NOPB` VOUT via `SMDRI127-330MT` (33 µH), `SS34`, `ERS1EM221F12OT` | `ATMEGA328P-AU` VCC/AVCC (`CC0805KRX7R9BB104` 100 nF bypass), `DS3231MZ+TRL`, OLED (FPC), pull-ups |
| Heater SSR Gate | 0.14 mm² (26 AWG) | `ATMEGA328P` D4 -> 330 Ω (`RC0805FR-07330RL`) | `MOC3063S-TA1` anode (isolates 220 V AC TRIAC `BTA16-600BRG`) |
| Temp Probe (`A0`) | 0.14 mm² shielded | 5 V -> 10.0 kΩ 1% (`0805W8F1002T5E`) -> `A0` | `MF52A103F3950 (A1)` to GND (attached to tray air/mass) |
| Fan PWM (`D9`) | 0.14 mm² | `ATMEGA328P` D9 (Timer 1, 25.0 kHz) -> `NDS331N` inverting open-drain | `SRV-FAN-12V-PWM` Pin 4 (PWM; firmware sets `255 - duty`) |
| Fan Tach (`TP1`) | 0.14 mm² | `SRV-FAN-12V-PWM` Pin 3 (Tach) | Test point `TP1` (10 kΩ `0805W8F1002T5E` pull-up to +5 V for `FT-SRVFAN-SPIN`) |
| Lid Reed (`D2`) | 0.14 mm² via FPC | `ATMEGA328P` D2 (`INPUT_PULLUP`) | `59170-1-S-00-D` to GND |
| Red Status LED (`D5`) | 0.14 mm² via FPC | `ATMEGA328P` D5 -> 330 Ω (`RC0805FR-07330RL`) | `334-15SURC-S530-A3` anode to GND |
| Reset/Mode Btn (`D3`) | 0.14 mm² via FPC | `ATMEGA328P` D3 (`INPUT_PULLUP`) | `B3F-4055` to GND |
| I2C Bus (`A4`/`A5`) | 0.14 mm² via FPC | `ATMEGA328P` SDA/SCL + 2× 4.7 kΩ (`0805W8F4701T5E`) pull-ups | `DS3231MZ+TRL` (`0x68`) & OLED (`0x3C`) |
| RTC Alarm (`D6`) | 0.14 mm² | `ATMEGA328P` D6 (`INPUT_PULLUP`) | `DS3231MZ+TRL` `INT#/SQW` |
| RTC Backup (`VBAT`) | PCB trace | `MY-2032-16` (`CR2032-3V-CELL` +) | `DS3231MZ+TRL` `VBAT` |

## 3. First Power-Up Procedure
1. Verify mains insulation and zero continuity between 220 V Live/Neutral and chassis earth / 5 V GND.
2. Bench-test the salvaged `server-rack-fans` unit (`FT-SRVFAN-SPIN`) with the finger guard installed before mounting.
3. Insert `CR2032-3V-CELL` into `MY-2032-16` and set the `DS3231MZ+TRL` clock over USB-UART (`115200` baud, send `TIME HH:MM:SS` and optionally `SCHED 06:00` / `SET 35.0`) so Alarm 1 triggers daily at `06:00:00`.
4. Power on with lid closed: verify fan spins smoothly at 25 kHz PWM, OLED displays RTC time, measured & target temperature (`35.0 C`), heater/lid state, and `RUN ALM 06:00`, red LED stays OFF, and chamber heats to 35.0 °C (staying >= 31.0 °C).
5. Open lid: verify red status LED flashes at 2 Hz within 100 ms and OLED displays `LID OPEN`; close lid and verify LED turns OFF.
