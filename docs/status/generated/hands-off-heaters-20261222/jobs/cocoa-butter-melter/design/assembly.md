# Assembly Guide — Cocoa Butter Melter

## Overview
- **Application:** Patisserie cocoa-butter melter for Singapore (230 V AC 50 Hz mains, BS 1363 13 A fused plug; 30 C ambient, ordinary indoor non-hazardous kitchen environment). Holds 1.5 kg batch at 45.0 C and never exceeds 55.0 C.
- **Total AC Load:** 150 W silicone heater (`SHR-150W-230V`) + 12 W stirrer gearmotor (`JGY370-12V-40RPM`) + ~3 W PSU/electronics = 168 W sustained (180 W peak), well within the 2,990 W (230 V x 13 A) mains limit.
- **Hardwired Safety Chain:** The lid microswitch (`V-156-1C25`) and manual-reset 52 C over-temperature thermostat (`KSD301-M-52C`) are wired in series with the 12 V coil of the DPDT safety interlock relay (`RT424012`), with a `1N4007` flyback diode across the coil. Pole 1 (`COM1–NO1`, rated 8 A @ 250 V AC) physically breaks 230 V AC Live to the `SHR-150W-230V` heater pad whenever the lid opens or the spreader plate reaches 52 C. Pole 2 (`COM2–NC2`) reports the safety chain state to `D2` (`PIN_LID_CLOSED`).

## Wire Sizing & Thermal Isolation
- **230 V AC mains & heater circuit:** `1.0 mm²` PTFE/silicone-insulated copper wire (rated 10 A, 200 C) with insulated crimp ferrules and heat-shrink over all mains terminals.
- **12 V DC stirrer & relay coil:** `0.5 mm²` PVC/silicone copper wire (rated 5 A).
- **5 V logic, NTC probe, OLED I2C:** `0.33 mm²` wire; lid harness (12 V stirrer motor + lid microswitch leads) routed via the rear clamshell rolling-loop channel (`axis [260, 142]`, 0–155 deg swing, `length_mm = 60.0 mm`, `min_bend_radius_mm = 3.0 mm`, `loop_gap_mm = 6.0 mm`, `loop_slot_mm = 25.0 mm`).
- **Thermal separation:** Mount `RS-25-12`, `G3NA-225B-UTU-DC5-24`, `RT424012`, `IRLZ44NPBF` interface board, and Arduino Uno (`arduino_uno`) in the ventilated lower electronics bay separated from the 45 C heated bowl by ceramic/silicone insulation (`effective_r_th_ja = 8.0 K/W`, predicted electronics temp `50.0 C < 85 C` at `30 C` ambient).

## Pin, BOM & EEPROM Allocation (`arduino_uno` / ATmega328P)
Every BOM line is wired as specified below (through-hole interconnects with `KF301-5.0-2P` and `KF301-5.0-3P` screw terminal blocks for off-board harnesses):

| Signal | Pin | Circuit & BOM Parts |
|---|---|---|
| `PIN_TEMP_PROBE` | `A0` | `MFR-25FTE52-10K` (10 kOhm 1%) pull-up to 5 V + `372-NTC-10K-SS` to GND via `KF301-5.0-2P` #1 (2 pins: `A0`, `GND`) |
| `PIN_LID_CLOSED` | `D2` | `INPUT_PULLUP` + external `MFR-25FTE52-4K7` (4.7 kOhm) pull-up to 5 V; `RT424012` Pole 2 (`COM2` to GND, `NC2` to `D2`) pulls `LOW` when lid or `KSD301-M-52C` opens, `HIGH` when closed |
| `PIN_HEATER` | `D3` | Drives `G3NA-225B-UTU-DC5-24` SSR `DC+` (`DC-` to GND) via `KF301-5.0-3P` #2 (pins 1–2: `D3`, `GND`) |
| `PIN_RESET_BTN` | `D4` | `INPUT_PULLUP` + `B3F-1000` momentary pushbutton to GND (edge-triggered fault clear once cause clears) |
| `PIN_STIRRER` | `D5` | `CFR-25JB-52-100R` (100 Ohm) series to `IRLZ44NPBF` TO-220 gate + `MFR-25FTE52-10K` (10 kOhm) gate-to-GND pulldown; Source to GND, Drain to `JGY370-12V-40RPM` `-` via `KF301-5.0-2P` #2 (2 pins: `+12V`, `Drain`) with `1N4007` #1 flyback across motor |
| `PIN_FAULT_LED` | `D6` | `CFR-25JB-52-330R` (330 Ohm) series to `WP7113ID` Red LED anode, cathode to GND |
| `OLED SDA / SCL` | `A4 / A5` | `SH1106-130-I2C` 1.3" OLED (`0x3C`, 4-wire `5V`, `GND`, `A4`, `A5` harness) |
| `12 V Safety Loop` | — | `KF301-5.0-3P` #1 (3 pins: `+12V` out, `KSD301-M-52C`/`V-156-1C25` return to `RT424012` coil `+`, `GND`) + `1N4007` #2 flyback across `RT424012` coil (`KF301-5.0-3P` #2 pin 3 optional 5 V sense tap) |

- **Non-volatile EEPROM (`ATmega328P`):** Target setpoint stored at `0x0000` (4-byte float, default `45.0 C`), magic word `0xCB45` at `0x0004` (2-byte `uint16_t`), and last diagnostic fault code at `0x0008` (1-byte `uint8_t`, cleared on operator reset).

## Step-by-Step Assembly & First Power-Up
1. **Earth & Enclosure:** Bond protective earth (PE) from the 230 V mains inlet to the stainless steel housing and 304 stainless bowl using a star washer and ring terminal.
2. **Thermal Assembly:** Bond `SHR-150W-230V` cleanly to the aluminum heat spreader under the 304 stainless bowl. Bolt `KSD301-M-52C` (with thermal paste) directly to the spreader plate beside the heater. Clamp `372-NTC-10K-SS` into a stainless pocket on the lower bowl wall with thermal compound and strain relief.
3. **Lid & Hinge:** Mount `JGY370-12V-40RPM` and food-grade stainless stirrer paddle in the hinged upper lid (`40 RPM`). Mount `V-156-1C25` microswitch at the front rim so its NO contact closes only when the lid is fully shut. Route the lid harness through the rear rolling-loop slot.
4. **Electronics & Safety Wiring:**
   - **230 V AC path:** Mains Live -> 13 A BS 1363 fuse -> `RT424012` Pole 1 (`COM1–NO1`) -> `G3NA-225B-UTU-DC5-24` (`AC1–AC2`) -> `SHR-150W-230V` -> Mains Neutral. Also wire Mains Live/Neutral to `RS-25-12` `L/N` (and PE to chassis).
   - **12 V Safety Chain:** `RS-25-12` `+12 V` -> `KSD301-M-52C` (NC) -> `V-156-1C25` (COM–NO) -> `RT424012` coil `+` (`1N4007` #2 cathode on coil `+`, anode on coil `-`) -> `RS-25-12` `GND`.
   - **Controller Power:** Wire `RS-25-12` `+12 V` and `GND` to Arduino Uno `VIN`/`GND` (Uno 5 V regulator supplies OLED, NTC divider, `D2` pull-up, LED, and SSR control). Tie `RS-25-12` `GND` to Arduino `GND`.
5. **First Power-Up:** With the bowl empty and lid open, verify `RT424012` is de-energized, `D2` reads `LOW`, `D3` and `D5` are `LOW`, and OLED shows `LID/SAFETY OPEN` and `STIR:OFF`. Close lid briefly to confirm stirrer runs, then proceed to `test_procedure.md`.
