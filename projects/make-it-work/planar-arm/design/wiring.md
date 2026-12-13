# Electrical Wiring & Control Specification

## 1. System Power Architecture
All control, logic, and drive grounds share a single star-point reference (`0V_GND`) inside the control enclosure, isolated from AC mains earth except at the enclosure chassis ground bus.

| Rail | Source | Output | Consumers | Protection |
| :--- | :--- | :--- | :--- | :--- |
| **36 VDC (VM)** | Mean Well `LRS-350-36` | 36.0 V, 9.7 A | 3x Leadshine `DM422S` motor drivers (`+V`, `GND`) | 10 A slow-blow DC fuse + E-stop contactor inline on `+36V` |
| **24 VDC (V24)** | Mean Well `LRS-35-24` | 24.0 V, 1.5 A | AirTAC `4V210-08-DC24V` solenoid coil, 3x Omron `EE-SX670` VCC, `LM2596S` input | 2 A DC fuse |
| **7.5 VDC (VIN)** | `LM2596S-ADJ` buck (from 24 V) | 7.5 V, 2 A | Arduino Mega 2560 `VIN` barrel/pin (feeds onboard 5V LDO cleanly without thermal overload) | Input/output decoupling caps |

---

## 2. Arduino Mega 2560 Pin Allocation (`fqbn: arduino:avr:mega`)

| Function | Arduino Pin | ATmega2560 Port | Direction / Mode | Connected To | Active State |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **J1 STEP** | `2` | `PE4` | `OUTPUT` (initial `LOW`) | J1 `DM422S` `PUL-` (common-anode) or `PUL+` (common-cathode) | Rising edge (`>= 3 us` HIGH) |
| **J1 DIR** | `3` | `PE5` | `OUTPUT` (initial `LOW`) | J1 `DM422S` `DIR+` | `HIGH` = +deg (CCW), `LOW` = -deg (CW) |
| **J2 STEP** | `4` | `PG5` | `OUTPUT` (initial `LOW`) | J2 `DM422S` `PUL+` | Rising edge (`>= 3 us` HIGH) |
| **J2 DIR** | `5` | `PE3` | `OUTPUT` (initial `LOW`) | J2 `DM422S` `DIR+` | `HIGH` = +deg (CCW), `LOW` = -deg (CW) |
| **J3 STEP** | `6` | `PH3` | `OUTPUT` (initial `LOW`) | J3 `DM422S` `PUL+` | Rising edge (`>= 3 us` HIGH) |
| **J3 DIR** | `7` | `PH4` | `OUTPUT` (initial `LOW`) | J3 `DM422S` `DIR+` | `HIGH` = +deg (CCW), `LOW` = -deg (CW) |
| **J1 ENDSTOP** | `22` | `PA0` | `INPUT_PULLUP` | J1 Omron `EE-SX670` `OUT` (NPN) | `LOW` (`0`) at `theta1 <= -120.0 deg` |
| **J2 ENDSTOP** | `23` | `PA1` | `INPUT_PULLUP` | J2 Omron `EE-SX670` `OUT` (NPN) | `LOW` (`0`) at `theta2 <= -145.0 deg` |
| **J3 ENDSTOP** | `24` | `PA2` | `INPUT_PULLUP` | J3 Omron `EE-SX670` `OUT` (NPN) | `LOW` (`0`) at `theta3 <= -25.0 deg` |
| **GRIPPER** | `8` | `PH5` | `OUTPUT` (initial `LOW`) | `AOD4184-OPTO-1CH` MOSFET `IN+` | `HIGH` (`1`) = closed, `LOW` (`0`) = open |
| **SERIAL** | `0` / `1` | `PE0` / `PE1` | `UART0` (`115200` baud) | USB-Serial host (`RUN` command) | ASCII `"RUN"` |

*Note: Pin `13` (onboard LED) is intentionally unused to prevent bootloader blink glitches on outputs.*

---

## 3. Stepper Drivers (`Leadshine DM422S` x 3) & Motor Wiring

### Control Signal Wiring (Common-Cathode)
For each `DM422S`:
- `PUL-`, `DIR-`, `ENA-` -> Arduino `GND`
- `PUL+` -> Arduino `STEP` pin (`2`, `4`, `6`)
- `DIR+` -> Arduino `DIR` pin (`3`, `5`, `7`)
- `ENA+` -> Leave disconnected (driver enabled by default; ensures joints hold position under power)
- `+V`, `GND` (Power connector) -> `36 VDC` (`LRS-350-36`, fused)

### Motor Phase Wiring
Use 4-conductor shielded drag-chain cable (`22 AWG` for J1, `24 AWG` for J2/J3); ground cable shields at the control cabinet end only.

| Joint | Motor | `A+` (Blk) | `A-` (Grn) | `B+` (Red) | `B-` (Blu) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **J1** | `17HS16-2004S1` (2.0 A, 2.6 mH) | Black | Green | Red | Blue |
| **J2** | `14HS11-1004S` (1.0 A, 3.5 mH) | Black | Green | Red | Blue |
| **J3** | `11HS12-0674S` (0.67 A, 4.0 mH) | Black | Green | Red | Blue |

*(Verify motor direction during commissioning: commanding a positive move must rotate the joint counter-clockwise viewed from above. If reversed, swap `A+` and `A-` on that motor.)*

### DM422S DIP Switch Configuration (Set with Power OFF)
All three axes use **8 microsteps/full-step** (`1,600 pulses/motor rev`, `80,000 pulses/output rev` through the `50:1` reducer = `222.222 steps/deg`). `SW4 = OFF` enables 50% standstill current reduction after 1 s idle to keep the NEMA 11/14/17 motors cool.

| Joint | Driver Current (Peak) | SW1 | SW2 | SW3 | SW4 (Idle) | Microsteps (Pulse/Rev) | SW5 | SW6 | SW7 | SW8 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **J1** | **1.90 A** (motor rated 2.0 A) | ON | OFF | OFF | OFF | **8** (`1600`) | OFF | OFF | ON | ON |
| **J2** | **1.00 A** (motor rated 1.0 A) | OFF | OFF | ON | OFF | **8** (`1600`) | OFF | OFF | ON | ON |
| **J3** | **0.50 A** (motor rated 0.67 A) | OFF | ON | ON | OFF | **8** (`1600`) | OFF | OFF | ON | ON |

---

## 4. Homing Switches (`Omron EE-SX670` x 3)
Each `EE-SX670` slotted photomicrosensor uses an `EE-1010` 4-wire mating connector:
- **Pin 1 (`+`, Brown):** `+24 VDC` (sensor accepts 5–24 VDC)
- **Pin 2 (`L`, Pink/White):** Leave **unconnected** -> **Dark-ON mode** (NPN output transistor turns ON when the aluminum optical flag enters the 5 mm slot)
- **Pin 3 (`OUT`, Blue/Black):** Directly to Arduino Mega `ENDSTOP` pin (`22`, `23`, or `24`) configured as `INPUT_PULLUP`
- **Pin 4 (`-`, Black/Blue):** `0V_GND`

Because the output is **NPN open-collector**, when unobstructed the Arduino's internal pull-up holds the pin at `5 V` (`HIGH` = `1`). When the joint reaches `min_deg + 5.0°` (`-120°` on J1, `-145°` on J2, `-25°` on J3), the flag blocks the slot and the NPN transistor pulls the pin to `0 V` (`LOW` = `0`, matching `endstop_active = 0`). Each flag spans `> 5°` angular arc past the trip point so the sensor remains continuously active all the way to `min_deg`.

---

## 5. Pneumatic Gripper & Solenoid Valve (`AirTAC HFZ16` + `4V210-08-DC24V`)
- **Air supply:** Shop compressed air (`0.4–0.6 MPa`) -> `AirTAC GFR200-08` filter-regulator set to **`0.45 MPa`** -> `4V210-08-DC24V` port `P` (1/4" PT). Exhaust ports `R`, `S` fitted with brass mufflers.
- **Pneumatic piping:**
  - `4V210-08` port `A` (normally open / energized-to-close path) -> `HFZ16` **Close** port via `4 mm` PU tubing routed through Link 1/Link 2 drag chain.
  - `4V210-08` port `B` (pressurized when de-energized) -> `HFZ16` **Open** port via `4 mm` PU tubing.
  - Check at commissioning: with valve coil de-energized (`GRIPPER` pin `LOW`), gripper jaws must stay **OPEN**. When `GRIPPER` pin goes `HIGH`, the `4V210-08` shifts and closes the jaws onto the 50 x 30 x 20 mm block.
- **Electrical drive (`AOD4184-OPTO-1CH`):**
  - Arduino Pin `8` (`GRIPPER`) -> Opto-MOSFET `IN+`; Arduino `GND` -> `IN-`.
  - `+24 VDC` -> `4V210-08` coil `+`; coil `-` -> MOSFET `OUT-`; `0V_GND` -> MOSFET `GND`.
  - Install a `1N4007` flyback diode (cathode to `+24 V`, anode to coil `-`) across the solenoid terminals to clamp inductive turn-off spikes.
