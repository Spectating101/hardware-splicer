# Assembly Guide — Bento Warmer Cabinet

## 1. Safety Warnings (Read First)
- **Mains 110 V AC:** All 110 V AC wiring uses 16 AWG (1.25 mm²) silicone-insulated wire (`WIRE-M4-HARDWARE-KIT`) with insulated crimp spade/ring terminals and heat-shrink tubing. Do not leave bare mains copper exposed.
- **Chassis Grounding:** Bond the green/yellow earth pin from the `703W-00/08` IEC C14 inlet directly to the stainless-steel cabinet shell (`CABINET-SS304-22L`), the `PTC-110V-400W-FIN` metal frame, and the `LRS-50-12` FG terminal using M4 star washers.
- **Salvaged Server Fan Hazard:** High-RPM 12 V Delta server fans draw 1–4 A and can bite fingers. Mount a 120 mm wire finger guard (`08149`) on **both** exposed faces of `PFC1212DE-SALVAGED` before bench or cabinet power-up.

## 2. Mechanical Assembly
1. **Cabinet & Insulation (`CABINET-SS304-22L`):** Verify the 22 L double-wall stainless cabinet has 25 mm mineral-wool insulation in all five walls and the door, and a continuous silicone door gasket. Fit two perforated stainless-steel racks to hold up to four lunchboxes with >= 20 mm airflow clearance around each box.
2. **Rear Plenum & Fan (`PFC1212DE-SALVAGED`):** Mount the salvaged 120 mm 12 V PWM fan on the rear internal plenum baffle using M4 screws, locknuts, and wire finger guards (`08149`) on both faces. Position `PTC-110V-400W-FIN` in the plenum duct directly downstream of the fan so circulated air passes across the fins into the lower and upper shelves.
3. **Thermal Cutouts:**
   - Mount the manual-reset `KSD301-R-75C-10A` bimetallic thermostat flush against the upper inner chamber ceiling wall (away from direct PTC radiant blast, sensing chamber air/wall).
   - Clamp `SF119E-121C` (121 °C thermal fuse, sleeved in fiberglass tubing) onto the downstream aluminum outlet shroud of `PTC-110V-400W-FIN` (not touching the bare ceramic element) using crimped high-temp barrel splices (never solder a thermal fuse).
4. **Chamber Temperature Probe (`MF52A103F3950-PROBE`):** Bond the sealed 10 kΩ NTC probe onto the lower-middle side chamber wall (near the lunchbox zone, shielded from direct heater outlet blast) using thermal epoxy and a stainless P-clamp.
5. **External Electronics Bay (`1591XXDSBK`):** Bolt the ventilated `1591XXDSBK` electronics enclosure to the **outside** of the insulated right side wall (spaced off by 5 mm phenolic washers so control electronics operate at 25 °C room ambient). Mount `LRS-50-12`, `SSR-25DA` (with thermal paste on its aluminum heatsink), `LM2596S-5V-MOD`, `A000066` (Arduino Uno), `DS3231-RTC-MOD` (with fresh CR2032 cell), `SH1106-13-I2C-OLED`, `703W-00/08` IEC C14 inlet, `KCD1-DPST-15A` mains switch, and four `B3F-4055` panel pushbuttons (`MODE`, `UP`, `DOWN`, `RESET`).

## 3. Electrical Wiring
### 3.1 110 V AC Mains Path (16 AWG / 1.25 mm²)
- Plug `312007-01` (NEMA 5-15P to IEC C13 cord) into `703W-00/08` IEC C14 inlet (fitted with 10 A slow-blow fuse).
- `703W-00/08 Line` -> `10 A Fuse` -> `KCD1-DPST-15A (L)` -> splits to:
  1. `LRS-50-12 (L)`
  2. `KSD301-R-75C-10A` (in series) -> `SF119E-121C` (in series) -> `SSR-25DA` Terminal 1 -> `SSR-25DA` Terminal 2 -> `PTC-110V-400W-FIN` Lead 1.
- `703W-00/08 Neutral` -> `KCD1-DPST-15A (N)` -> splits to `LRS-50-12 (N)` and `PTC-110V-400W-FIN` Lead 2.
- `703W-00/08 Earth` -> Star-washer chassis ground stud -> `LRS-50-12 (FG)` + `PTC-110V-400W-FIN` frame + `CABINET-SS304-22L` shell.

### 3.2 Low-Voltage DC & Control (22 AWG)
- `LRS-50-12 (+12 V / V-)` -> Fan Pin 2 Yellow (`+12 V`) and Pin 1 Black (`GND`) + `LM2596S-5V-MOD` input (`IN+` / `IN-`).
- `LM2596S-5V-MOD (+5.00 V / GND)` -> `A000066` (`5V` / `GND`), `SH1106-13-I2C-OLED` (`VCC` / `GND`), `DS3231-RTC-MOD` (`VCC` / `GND`).
- `A000066 Pin D6` -> `SSR-25DA` Terminal 3 (`+`) with a `10 kΩ` pull-down resistor from `D6` to `GND`; `SSR-25DA` Terminal 4 (`-`) -> `GND`.
- `A000066 Pin A0` -> NTC divider midpoint (`+5 V` -> `10 kΩ ±1%` -> `A0` -> `MF52A103F3950-PROBE` -> `GND`, plus `100 nF` ceramic filter capacitor from `A0` to `GND`).
- `A000066 Pin D9` -> Fan Pin 4 Blue (`PWM`).
- `A000066 Pin D2` -> Fan Pin 3 Green (`TACH`) with `10 kΩ` pull-up resistor to `+5 V`.
- `A000066 A4 (SDA) / A5 (SCL)` -> `DS3231-RTC-MOD` and `SH1106-13-I2C-OLED` in parallel (with `4.7 kΩ` pull-ups to `+5 V`).
- `A000066 Pins D4, D5, D7, D8` -> `B3F-4055` pushbuttons `MODE` (`D4`), `UP` (`D5`), `DOWN` (`D7`), `RESET` (`D8`), each wired between pin and `GND` (internal pull-ups enabled).

## 4. First Power-Up
1. Before plugging into 110 V AC, disconnect the `PTC-110V-400W-FIN` lead at `SSR-25DA` Terminal 2 and verify mains continuity/earth resistance (`< 0.5 Ω` from earth prong to cabinet shell) and `L/N` to earth insulation (`> 1 MΩ`).
2. Power `LRS-50-12` at 110 V AC with logic disconnected and trim `LM2596S-5V-MOD` output to `5.00 V ± 0.05 V` (seal trimmer pot with nail polish/threadlocker).
3. Flash `design/firmware/bento_warmer/bento_warmer.ino` via USB (`arduino:avr:uno`), open serial monitor at `9600` baud and send `TIME HH:MM:SS` (Taipei local time, `UTC+8`) to set `DS3231-RTC-MOD`, verify `SH1106-13-I2C-OLED` displays room temperature (`~25 C`) and time, reconnect `PTC-110V-400W-FIN`, and proceed to `design/test_procedure.md`.
