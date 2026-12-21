# Epoxy Degassing Heat Tray — Assembly & Wiring Manual

## 1. Architecture Overview
- **Heated Tray**: 200 x 200 x 6 mm 6061-T6 aluminum plate (`AL6061-200X200X6`) supported above a vented `210 x 210 x 70 mm` enclosure (`1456RL1BKBU`) on four M4 thermally-insulating phenolic/nylon standoffs, with a 6 mm ceramic-fiber/silicone insulation pad (`93315K41`) underneath the heater.
- **Thermal Actuation**: 110 V AC 150 W silicone rubber heater pad (`KN-150X150-110V-150W`, 150 x 150 mm) bonded to the plate center, switched by a zero-cross SSR (`G3MB-202P-DC5`, 2 A 240 VAC) in series with a **manual-reset** `75 C` NC thermal cutoff (`KSD301-75C-MR-NC`).
- **Controller & UI**: Arduino Uno Rev3 (`A000066`) powered by an isolated 5 V 1 A AC-DC module (`IRM-05-5`), driving a front-panel 4-digit TM1637 7-segment display (`104030003`), two tactile pushbuttons (`B3F-4055`), and an 85 dB 5 V active buzzer (`MLT-9650`).
- **Persistent Settings (EEPROM)**: Setpoint (`57.5 C`, 4-byte float at `0x01..0x04`), timer preset minutes (default `15`, `uint16_t` at `0x05..0x06`), and magic tag (`0xA5` at `0x00`) are stored in ATmega328P internal EEPROM so settings survive power cuts.

## 2. Mechanical Assembly
1. **Heater Pad Bonding**: Degrease the underside of `AL6061-200X200X6` with isopropyl alcohol. Peel the 3M PSA liner from `KN-150X150-110V-150W` and press firmly onto the center of the aluminum plate, rolling out air bubbles.
2. **Sensor & Cutoff Mounting (Direct Plate Contact)**:
   - Pot the `MF52A103F3950 (A1)` 10 k NTC thermistor bead inside an M3 ring lug with thermal epoxy/compound and bolt to a tapped M3 hole 15 mm from the heater pad edge on the plate underside.
   - Bolt the `KSD301-75C-MR-NC` manual-reset thermal cutoff flat against the aluminum plate underside using two M3 screws and thermal paste, keeping its manual reset button accessible from a side/rear service cutout or recessed underside access hole.
   - Bond an M4 green/yellow Protective Earth (PE) ring lug directly to a scraped bare-metal spot on the aluminum plate underside (with star lockwasher).
3. **Thermal Insulation & Tray Mounting**:
   - Place the 6 mm `93315K41` ceramic-fiber insulation pad directly beneath the heater pad inside the tray pocket so heat flows upward into the epoxy vessel rather than into the electronics bay.
   - Mount the aluminum plate onto the top flange of the `1456RL1BKBU` enclosure using four M4 insulating standoffs so the electronics stay below 55 C at 35 C ambient.
4. **Front & Rear Panel Cutouts**:
   - **Rear panel**: IEC C14 mains inlet (`703W-00-08-CORD`) and strain-relieved mains ground lug to enclosure chassis.
   - **Front panel**: Rectangular window for `104030003` 4-digit LED display, two 12 mm button holes/bezels for `B3F-4055` (`START/PAUSE` and `+5 MIN / FAULT RESET`), rectangular cutout for `MR1-110-C5N-BBAA` mains rocker switch, and sound aperture for `MLT-9650`.
5. **Carrier Perfboard (`ADA-1606`)**:
   - Mount `IRM-05-5`, `G3MB-202P-DC5`, `BLX-A-XC7` fuse holder (with `T2.5AL250V` fuse), three `WJ500V-5.08-2P` 2-pin 5.08 mm screw terminals (`J1` Mains AC In, `J2` Heater Out, `J3` KSD301 Cutoff Loop), `0603WAF1002T5E` (10 kΩ pull-up), and two `CC0603KRX7R9BB104` (100 nF) capacitors.
   - Cut/route a >= 6 mm air/creepage isolation slot in the perfboard between the 110 V AC primary zone (`IRM-05-5` AC pins, `G3MB-202P` load pins, `J1`/`J2`/`J3`, fuse) and the 5 V secondary/logic zone.

## 3. Complete Wiring Table

### 3.1 110 V AC Mains & Safety Chain (18 AWG UL1015, >= 6 mm creepage to 5 V)
| From | To | Wire / Rating | Notes |
|---|---|---|---|
| IEC C14 `PE` (Earth) | Enclosure chassis lug + Aluminum Plate M4 PE lug | 18 AWG Green/Yellow | Star washers on bare metal (< 0.1 ohm) |
| IEC C14 `L` (Line) | `MR1-110-C5N-BBAA` Switch Terminal 1 | 18 AWG Brown/Black | Main power disconnect |
| `MR1-110-C5N-BBAA` Terminal 2 | `J1-1` (`WJ500V-5.08-2P` #1 `L_SW`) | 18 AWG Brown/Black | Switched AC hot to perfboard |
| `J1-1` (Perfboard) | `BLX-A-XC7` Fuse Holder (`T2.5AL250V` 2.5 A) | 18 AWG / PCB Bus | Overcurrent protection (behind 20 A breaker) |
| Fuse Holder Output | `IRM-05-5` `AC/L` & `J3-1` (`WJ500V-5.08-2P` #3) | 18 AWG / PCB Bus | Feeds isolated 5 V PSU & heater safety chain |
| `J3-1` -> `KSD301-75C-MR-NC` Term 1 | `KSD301-75C-MR-NC` Term 2 -> `J3-2` | 18 AWG Silicone | Hardwired 75 C manual-reset cutoff in series with SSR |
| `J3-2` (Perfboard) | `G3MB-202P-DC5` AC Load Pin 1 | 18 AWG / PCB Bus | Protected hot feed into SSR |
| `G3MB-202P-DC5` AC Load Pin 2 | `J2-1` (`WJ500V-5.08-2P` #2) -> `KN-150X150-110V-150W` Lead 1 | 18 AWG Silicone | Switched AC hot to heater pad |
| `KN-150X150-110V-150W` Lead 2 | `J2-2` -> `J1-2` (`N`) -> IEC C14 `N` (Neutral) | 18 AWG Blue/White | Neutral return |
| `IRM-05-5` `AC/N` | `J1-2` (Neutral) | 18 AWG / PCB Bus | Isolated 5 V PSU return |

### 3.2 5 V DC Low-Voltage Control & UI (22 AWG)
| BOM Part | Signal / Pin | Arduino Uno Rev3 (`A000066`) Pin | Notes |
|---|---|---|---|
| `IRM-05-5` | `+Vo` (5 V DC) / `-Vo` (GND) | `5V` / `GND` | Also decouple `5V` to `GND` with `CC0603KRX7R9BB104` (C1) |
| `G3MB-202P-DC5` | DC+ (Pin 3) / DC- (Pin 4) | `D3` / `GND` | Active HIGH SSR drive (`SSR_TICK_MS = 1100 ms`) |
| `MF52A103F3950 (A1)` | Lead 1 / Lead 2 | `A0` / `GND` | `0603WAF1002T5E` (10 kΩ 1%) from `5V` to `A0`; `CC0603KRX7R9BB104` (C2, 100 nF) from `A0` to `GND` |
| `B3F-4055` (#1 Start) | Switch NO | `D4` / `GND` | Internal `INPUT_PULLUP`, active LOW, 50 ms debounce |
| `B3F-4055` (#2 Adj/Reset) | Switch NO | `D5` / `GND` | Internal `INPUT_PULLUP`, active LOW, +5 min / 1 s fault reset |
| `MLT-9650` | `+` / `-` | `D6` / `GND` | Active 5 V buzzer (timer done & fault alarm) |
| `104030003` (TM1637) | `VCC`, `GND`, `CLK`, `DIO` | `5V`, `GND`, `D7`, `D8` | Alternates `57.5C` and `MM:SS`; shows `Er 1`–`Er 4` on fault |

## 4. First Power-Up Procedure
1. **Unpowered continuity & insulation check**: Verify IEC `PE` to aluminum plate and chassis `< 0.1 ohm`; verify open circuit (`> 10 MOhm`) between `L`/`N` and `PE`, and between `110VAC` and `5V` / `GND`.
2. **Firmware flash**: Flash `design/firmware/epoxy_tray/epoxy_tray.ino` (`arduino:avr:uno`) via USB before applying mains power.
3. **5 V rail bring-up**: With `G3MB-202P-DC5` heater load disconnected, apply 110 V AC via the power switch and verify `IRM-05-5` outputs `4.85–5.15 V DC` and display reads ambient room temperature (`~25.0C`).
4. **Heater & timer operation**: Connect heater load. At power-up, countdown timer is paused (`timerRunning = false`); tray immediately heats smoothly to `57.5 C`. Press `START` (`D4`) to start countdown (`15:00` default; `ADJ` `D5` increments +5 min when paused).
5. **Fault codes**:
   - `Er 1`: Probe out of range (`< 0.15 V` short or `> 4.60 V` open wire).
   - `Er 2`: Probe detached during heating (sudden temperature drop `>= 1.8 C` while SSR duty `>= 50%`).
   - `Er 3`: Stalled heating (`>= 90%` duty for `25 s` with `< 0.35 C` rise — detached probe at ambient or open `KSD301`).
   - `Er 4`: Software over-temperature latch (`>= 62.0 C`).
   - To clear any fault after fixing the probe/cause, hold `ADJ` (`D5`) or `START` (`D4`) for `>= 1.0 s` (hardware `KSD301-75C-MR-NC` trips must also be manually reset on the thermostat body).
