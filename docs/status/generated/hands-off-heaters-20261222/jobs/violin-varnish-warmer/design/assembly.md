# Assembly Guide - Violin Varnish Warming Cabinet

## 1. Overview & Cabinet Layout
- **Purpose:** Compact upright warming cabinet for curing one full-size (4/4) violin in Miaoli (110 V AC 60 Hz, 15 A breaker). Holds **48.0 C for 90 minutes** (adjustable 10-240 min), then shuts off automatically. If it overheats or a sensor fault occurs, it cuts power to the heater/fan and **rings the buzzer only**.
- **External Dimensions:** 340 mm (W) x 320 mm (D) x 900 mm (H).
- **Internal Heated Chamber:** 280 mm (W) x 260 mm (D) x 720 mm (H), lined with 25 mm XPS foam (`XPS-FOAMULAR-25MM`) and 1.0 mm 5052 aluminum sheet (`AL5052-1MM-SHEET`), inside 9 mm Baltic birch plywood (`PLY-BIRCH-9MM-CAB`).
- **Separate Bottom Electronics & Heater Bay (150 mm H):**
  - Left side (airtight metal heater plenum): `OTF-122/120V` enclosed finned tubular air heater, `SALV-DRYER-TCO`, and `NF-P12 redux-1700 PWM` fan, separated from the violin above by a perforated 1.0 mm aluminum diffuser baffle (prevents direct radiant heating or varnish drips onto the heater).
  - Right side (ventilated ambient electronics bay at <= 35 C ambient): `LRS-75-12`, `A000066` (Arduino Uno R3), `SSR-25DA` mounted to aluminum heatsink plate, `MLT-9650` buzzer, and front panel (`ADA-326` OLED + 3x `B3F-4055` buttons).

## 2. Salvage Preparation & Mechanical Assembly
1. **Strip `hair-dryer-used` (`SALV-DRYER-TCO`) & Mount Heater (`OTF-122/120V`):**
   - Extract the 110 V AC thermal cutoff (`SALV-DRYER-TCO`) from the hair dryer nozzle housing; discard the bare nichrome coil safely (not reused due to exposed mains/spark risk near varnish vapors).
   - Mount `OTF-122/120V` inside the grounded 1.0 mm aluminum plenum using 2x M4x20 mm stainless screws and ceramic standoffs (`M4-20-SS-HARDWARE`) with >= 15 mm air clearance from metal walls.
   - Bolt `SALV-DRYER-TCO` directly to the plenum outlet bracket immediately downstream of the finned heater.
2. **Mount Circulation Fan (`NF-P12 redux-1700 PWM`):**
   - Mount the 120x120x25 mm 12 V 4-pin PWM fan in the lower plenum partition (105 mm square pitch) using 4x M4x45 mm screws (`M4-20-SS-HARDWARE`) with `08149-W` wire finger guards fitted on both intake and exhaust faces.
3. **Chamber & Door Hardware (`CAB-DOOR-HW-KIT`):**
   - Fit full-height stainless piano hinge, silicone perimeter seal, toggle latch, and top scroll hook (hanging violin vertically with >= 40 mm clearance from all walls).
   - Drill two 15 mm vent holes (bottom fresh-air intake into plenum, top exhaust with sliding aluminum damper) so solvent vapors and Miaoli humidity vent gently.
   - Mount `KSD301-65C-NC` backup thermostat thermally bonded to the **outer face** of the upper aluminum chamber liner (inside a routed pocket of the XPS insulation, outside the solvent-vapor chamber).
   - Mount `MF52A103F3950` NTC probe mid-height on the inner chamber wall (thermally bonded with Kapton/silicone sleeve, away from direct heater blast).

## 3. Complete Wiring & Pinout Table (Zero Unwired Parts)
All 110 V AC heater wiring uses **16 AWG (1.31 mm2) UL1015** (`WIRE-KIT-16-22AWG`); all 12 V / 5 V / signal wiring uses **22 AWG (0.33 mm2)** (`WIRE-KIT-16-22AWG`).

| BOM Part Number | Connection / Pinout |
|---|---|
| `DD11.0113.1111` | Mains 110 V AC 60 Hz inlet (10 A fuse, 15 A breaker branch). Earth (PE) bonded to aluminum plenum, `LRS-75-12` FG, and `AL5052-1MM-SHEET` liner via M4 star washer & ring terminal. |
| `SALV-DRYER-TCO` | Wired in series on 110 V AC Live line immediately after fuse/switch (16 AWG). |
| `KSD301-65C-NC` | Wired in series on 110 V AC Live line after `SALV-DRYER-TCO` (16 AWG). |
| `SSR-25DA` | AC output (pins 1-2) switches 110 V AC Live from `KSD301-65C-NC` to `OTF-122/120V`; Neutral returns directly to `DD11.0113.1111` via Wago 221-413. DC input: pin 3 (+) to Arduino `D9`, pin 4 (-) to `GND`. |
| `OTF-122/120V` | 110 V AC switched Live from `SSR-25DA` and Neutral from Wago 221-413 (16 AWG); chassis tab bonded to PE. |
| `LRS-75-12` | AC input L/N from `DD11.0113.1111` fused switch (16 AWG). Output `+V` (12 V) to Arduino `VIN` and `NF-P12 redux-1700 PWM` pin 2 (+12V); `-V` (GND) common to Arduino `GND` and fan pin 1. |
| `NF-P12 redux-1700 PWM` | Pin 1 (Black) -> `GND`; Pin 2 (Yellow) -> `+12V` from `LRS-75-12`; Pin 4 (Blue PWM) -> Arduino `D3` (22 AWG); Pin 3 (Green tach) insulated/unused. |
| `A000066` | Powered via `VIN` (+12 V) / `GND`. Provides regulated `+5V` rail for NTC divider, OLED, and buzzer. |
| `MF52A103F3950` + `MF1/4W-10K±1%-ST52` | Voltage divider: `+5V` -> `10k` resistor -> node `A0` -> `10k NTC` -> `GND` (22 AWG twisted pair). |
| `MLT-9650` | `+` terminal -> Arduino `D8`; `-` terminal -> `GND`. |
| `ADA-326` | `VCC` -> `+5V`, `GND` -> `GND`, `SDA` -> `A4`, `SCL` -> `A5` (4-pin I2C, 22 AWG). |
| `B3F-4055` (x3) | Start/Reset -> `D2` to `GND`; `-10m` -> `D4` to `GND`; `+10m` -> `D5` to `GND` (internal pull-ups enabled). |

## 4. First Power-Up Procedure
1. Complete all resistance, continuity, and donor checks in `test_procedure.md` before connecting mains.
2. Flash `firmware/warmer/warmer.ino` to `A000066` via USB (disconnect 12 V / 110 V first).
3. Verify OLED shows chamber temperature (`~25 C`), timer (`90:00`), and `NF-P12 redux-1700 PWM` spins quietly at ~27% PWM.
4. Confirm chamber stabilizes at `48.0 +/- 1.0 C` and shuts off after 90 minutes before placing a violin inside.
