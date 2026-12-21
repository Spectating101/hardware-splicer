# Assembly, Wiring, and First Power-Up Guide

## 1. Architecture Overview
- **Heated Plate Assembly:** `AL6061-300X250X8` (300 x 250 x 8 mm 6061-T6 aluminum plate, `1500 J/K`) heated from below by `KEENOVO-SRH-250X200-220V-250W` (220 V AC, 250 W silicone pad), backed by `CF-INSUL-300X250X10` ceramic-fiber/silicone insulation and mounted via four M4 ceramic thermal standoffs (`CERAMIC-SO-M4-KIT`) onto the `SUS304-BASE-340X290` stainless base tray.
- **Safety Thermal Chain:** `KSD301-85C-NC-10A` (85 C NC bimetallic switch) and `RY-105C-10A` (105 C one-shot thermal fuse) are bolted/strapped tightly to the aluminum plate underside in series with the heater hot leg. An `LTV-814` AC optocoupler (`LTV814-NTC-DIV-KIT`) wired across the KSD301 + thermal fuse detects if either cutout opens while commanded and pulls `D4` (`safety_sense`) `LOW`.
- **Control Enclosure:** `IP65-ABS-200X120X75` mounted externally beside/behind the heated tray, thermally decoupled from the plate. Houses the `RS-15-5` 5 V PSU, `A000066` Arduino Uno, `DS3231-AT24C32-RTC`, `LCD1602-I2C-PCF8574`, `SSR-25DA` (on its supplied aluminum heatsink bolted inside the sealed enclosure), barrier terminal block `TB-1506`, Reset/Mode IP65 pushbuttons, and Heat/Fault LEDs.

## 2. Mechanical Assembly
1. **Plate Preparation:** Degrease the underside of `AL6061-300X250X8` with isopropyl alcohol. Peel the 3M PSA liner on `KEENOVO-SRH-250X200-220V-250W` and roll flat onto the center of the underside with zero air bubbles.
2. **Sensors & Cutouts on Plate:**
   - Apply a thin film of thermal grease and bolt `NTC-100K-B3950-M4LUG` into its dedicated M4 tapped boss adjacent to the heater pad (`lag_s <= 3.0 s`).
   - Bolt `KSD301-85C-NC-10A` flush to an adjacent M4 boss using thermal paste.
   - Crimp (do NOT solder) `RY-105C-10A` leads with high-temp non-insulated barrel ferrules and fiberglass sleeving, and clamp snugly against the plate underside under a stainless clip.
   - Fasten a green/yellow PE earth ring terminal (`1.31 mm^2` / 16 AWG) to the plate's dedicated M4 ground boss.
3. **Thermal Isolation & Base:** Place `CF-INSUL-300X250X10` below the heater/cutout assembly and bolt the plate to `SUS304-BASE-340X290` through the four `CERAMIC-SO-M4-KIT` ceramic M4 standoffs. Bond the `SUS304-BASE-340X290` PE ground stud to the IEC inlet PE lug with `1.31 mm^2` green/yellow wire.
4. **Control Box:** Machine cutouts in `IP65-ABS-200X120X75` for the `LCD1602-I2C-PCF8574` window (sealed with clear bezel/silicone gasket), `IEC-C14-SW-5A-CORD` inlet, `PANEL-CTRL-TB1506-KIT` IP65 Reset & Mode pushbuttons, 5 mm Heat/Fault LEDs, and two `PG9` cable glands (one for 220 V silicone heater + cutout leads, one for low-voltage NTC probe shielded cable).

## 3. Complete Wiring Schedule

### 3.1 Mains 220 V AC (50 Hz, 1.31 mm^2 / 16 AWG Silicone Wire, Heat-Shrink Over All Crimp Lugs)
| From | To | Wire / Color | Notes |
|---|---|---|---|
| `IEC-C14` PE lug | `SUS304-BASE` PE stud & `AL6061` plate PE lug & `RS-15-5` FG | `1.31 mm^2` Green/Yellow | Star earth bond (< 0.1 Ohm) |
| `IEC-C14` Switched Line (L, post-5A fuse) | `TB-1506` L-bus -> `RS-15-5` L & `SSR-25DA` Term 1 | `1.31 mm^2` Brown | 5 A fast-blow fuse in C14 inlet |
| `SSR-25DA` Term 2 | `KSD301-85C` -> `RY-105C` -> `KEENOVO` Heater Lead 1 | `1.31 mm^2` Brown | Hardwired series safety chain |
| `KEENOVO` Heater Lead 2 & `RS-15-5` N | `TB-1506` N-bus -> `IEC-C14` Switched Neutral (N) | `1.31 mm^2` Blue | Double-pole switched isolation |
| Across `KSD301-85C` + `RY-105C` series pair | `LTV-814` AC opto pins 1-2 via two `47 kOhm 1 W` series resistors (total `94 kOhm`) | `0.5 mm^2` 600 V | 0 V across closed cutouts -> opto OFF; 220 VAC across open cutout -> opto ON (3.3 mA peak) |

### 3.2 Low-Voltage 5 V DC & Controller I/O (`A000066` Arduino Uno Rev3)
| Signal | Uno Pin | Connected Part / Circuit | Notes |
|---|---|---|---|
| +5 V Rail | `5V` | `RS-15-5` `+V`, `LCD1602` VCC, `DS3231` VCC, `47 kOhm` NTC pull-up | `RS-15-5` trimmed to `5.00 V` |
| GND Rail | `GND` | `RS-15-5` `-V`, `SSR-25DA` Term 4 (`-`), `NTC` return, `LTV-814` pin 3, buttons, LED cathodes | Single-point star GND |
| Heater SSR Control | `D3` | `SSR-25DA` Term 3 (`+`) | 1.0 s time-proportioning window (`HIGH` = ON) |
| Temp Probe ADC | `A0` | Junction of `47 kOhm 1%` (to `5V`) & `NTC-100K-B3950-M4LUG` (to `GND`) + `100 nF` cap to `GND` | 0-5 V Uno ADC input stage |
| Safety Chain Sense | `D4` | `LTV-814` pin 4 (`100 kOhm` external pull-up + internal `INPUT_PULLUP` + `1 uF` cap to `GND`) | `HIGH` = cutouts closed; `LOW` = cutout open under load (`1 uF` bridges 10 ms AC zero-crossings; ~26 kOhm net pull-up guarantees `LOW` even at 20% CTR) |
| Fault Reset Button | `D2` | `PANEL-CTRL` Reset pushbutton to `GND` (`INPUT_PULLUP`) | 50 ms debounce; clears latched fault only if cause gone |
| Mode Toggle Button | `D5` | `PANEL-CTRL` Mode pushbutton to `GND` (`INPUT_PULLUP`) | Toggles `PREP` vs `SCHEDULE_WAIT` (07:30 wake) |
| Heating LED | `D6` | `330 Ohm` -> Amber/Green LED to `GND` | Mirrors SSR ON state |
| Fault LED | `D7` | `330 Ohm` -> Red LED to `GND` | Solid ON when fault latched |
| I2C Bus | `A4` (SDA), `A5` (SCL) | `DS3231-AT24C32-RTC` (`0x68`) + `LCD1602-I2C-PCF8574` (`0x27`) | 4.7 kOhm pull-ups on modules |

## 4. Persistence & Restart Behavior
- **EEPROM Addresses (`0x00..0x09`):** `0x00` magic (`0xA5`), `0x01` version (`0x02`), `0x02..0x05` `setpoint_c` (`50.0 C`), `0x06` `start_hour` (`7`), `0x07` `start_min` (`30`), `0x08` `saved_mode` (`0=PREP`, `1=SCHEDULE_WAIT`), `0x09` CRC8.
- **Power-Cut Recovery:** On reboot, config reloads from EEPROM and the controller reads the current plate temperature before driving the SSR. If the plate is already >= 50 C, SSR duty starts at `0%` without slamming full heat.
- **RTC Time Setting:** Before deployment to Da Nang, set `DS3231` registers `0x00..0x06` to local `UTC+7` time with a fresh CR2032 cell installed.

## 5. First Power-Up Checklist
1. Verify continuity from IEC PE prong to `AL6061` plate and `SUS304` base (< 0.1 Ohm).
2. Verify > 10 MOhm insulation resistance between IEC L/N and PE at 500 V DC (mains switch ON, SSR off).
3. With heater disconnected from `TB-1506`, power on `RS-15-5`, verify `5.00 +/- 0.05 V` on Uno `5V` pin, flash `paraffin_foot_plate.ino`, and verify LCD displays `PREP`, RTC time, `SP:50C`, and `T:~28C`.
4. Reconnect heater, verify warm-up to `50.0 C`, and run all bench tests in `test_procedure.md`.
