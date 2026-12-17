# Wiring & Electrical Specification

All pin numbers, signal polarities, microstep settings, and driver currents match [`machine.json`](machine.json) and [`firmware/dimm_handler/dimm_handler.ino`](firmware/dimm_handler/dimm_handler.ino).

---

## 1. Power Distribution

1. **Mains AC Input:**
   - Standard Taiwan 110 VAC (or 220 VAC) -> **IEC C14 Inlet** with integrated rocker power switch and **5 A slow-blow fuse**.
   - `L` (Line, 16 AWG Brown/Black) and `N` (Neutral, 16 AWG Blue) route through the **Emergency Stop (E-Stop) NC contact** (or E-Stop cuts the 24 VDC bus via a 10 A rated NC mushroom switch on `+24V` main feed so logic USB remains observable while all motion and pneumatic actuators immediately de-energize). Recommended: E-Stop NC switch interrupts both the `Mean Well LRS-200-24` AC Line input (or 24V main bus) and provides safe hardware stop.
   - `PE` (Earth Ground, 16 AWG Green/Yellow) connects directly to the Mean Well `FG` terminal and the aluminum extrusion frame / baseplate ground lug.
2. **24 VDC Main Power Bus (`Mean Well LRS-200-24`, 24 V / 8.8 A / 200 W):**
   - `24V+` (16 AWG Red) and `24V GND` (16 AWG Black) feed a DIN-rail distribution terminal block:
     - **DM542 Driver X (`+Vdc` / `GND`)**: 18 AWG Red/Black (1.6 A RMS motor load).
     - **DM542 Driver Y (`+Vdc` / `GND`)**: 18 AWG Red/Black (2.5 A RMS motor load).
     - **DM542 Driver Z (`+Vdc` / `GND`)**: 18 AWG Red/Black (2.5 A RMS motor load).
     - **Gripper MOSFET Module (`DC+` / `DC-`)**: 20 AWG Red/Black -> feeds 24 V `4V210-08` solenoid valve (~0.2 A).
     - **Ejector MOSFET Module (`DC+` / `DC-`)**: 20 AWG Red/Black -> feeds 24 V `4V110-06` solenoid valve (~0.2 A).
     - **LM2596S Buck Converter (`IN+` / `IN-`)**: 20 AWG Red/Black.
3. **Controller Logic Supply (`LM2596S` Buck Converter):**
   - Adjust the `LM2596S` trimpot **before** connecting the Arduino so output measures **7.5 VDC** (regulated).
   - Connect `7.5 V` (`OUT+`) -> **Arduino Mega 2560 `VIN`** and `OUT-` -> **Arduino `GND`** (20 AWG).
   - *Why 7.5 V to `VIN` instead of 5 V to the `5V` pin:* Allows the PC USB cable (115200 baud serial `RUN n` link) to be plugged in or unplugged safely at any time without back-feeding 5 V between the PC USB port and the internal DC-DC converter.
   - All signal grounds (`Arduino GND`, `DM542 PUL-/DIR-`, `Endstop COM`, `MOSFET GND`, `Tester DB9 Pin 5`) tie to a single common **0 V Signal Ground bus** tied to `24V GND` at the terminal block.

---

## 2. Arduino Mega 2560 Pin Assignment

| Arduino Pin | Signal Name | Direction | Connected To | Wire Size | Notes |
| :---: | :--- | :---: | :--- | :---: | :--- |
| **2** | `X_STEP` | Output | X DM542 `PUL+` | 22 AWG | Rising edge step pulse (`HIGH` >= 5 us) |
| **3** | `X_DIR` | Output | X DM542 `DIR+` | 22 AWG | `HIGH` = +X, `LOW` = -X (toward home) |
| **4** | `X_ENDSTOP` | Input (`INPUT_PULLUP`) | X Limit Switch `NO` | 22 AWG | `COM` to `GND`; active `LOW` (`0`) at `X <= 0` |
| **5** | `Y_STEP` | Output | Y DM542 `PUL+` | 22 AWG | Rising edge step pulse (`HIGH` >= 5 us) |
| **6** | `Y_DIR` | Output | Y DM542 `DIR+` | 22 AWG | `HIGH` = +Y, `LOW` = -Y (toward home) |
| **7** | `Y_ENDSTOP` | Input (`INPUT_PULLUP`) | Y Limit Switch `NO` | 22 AWG | `COM` to `GND`; active `LOW` (`0`) at `Y <= 0` |
| **8** | `Z_STEP` | Output | Z DM542 `PUL+` | 22 AWG | Rising edge step pulse (`HIGH` >= 5 us) |
| **9** | `Z_DIR` | Output | Z DM542 `DIR+` | 22 AWG | `HIGH` = +Z (down), `LOW` = -Z (up to 0) |
| **10** | `Z_ENDSTOP` | Input (`INPUT_PULLUP`) | Z Limit Switch `NO` | 22 AWG | `COM` to `GND`; active `LOW` (`0`) at `Z <= 0` |
| **22** | `GRIPPER` | Output | MOSFET Ch.1 `SIG` | 22 AWG | `HIGH` = 24V valve ON = gripper closed |
| **23** | `EJECTOR` | Output | MOSFET Ch.2 `SIG` | 22 AWG | `HIGH` = 24V valve ON = socket latches open |
| **24** | `TESTER_START` | Output | DB9 Pin 1 (`START`) | 22 AWG | `HIGH` = start memory test |
| **25** | `TESTER_DONE` | Input | DB9 Pin 2 (`DONE`) | 22 AWG | `HIGH` = test finished (10k pull-down to GND) |
| **26** | `TESTER_PASS` | Input | DB9 Pin 3 (`PASS`) | 22 AWG | `HIGH` = pass while `DONE` high (10k pull-down) |
| **GND** | `SIGNAL_GND` | Common | `PUL-`, `DIR-`, `Endstops`, `MOSFET GND`, `DB9 Pin 5` | 20/22 AWG | Common logic reference |
| **USB** | `UART0 (115200)` | Bidir | Host PC USB-B | USB Cable | Receives `RUN n` commands at 115200 baud |

*(Note: Pins 0/1 are reserved for Serial0 USB communication, and Pin 13 is avoided due to bootloader LED blinking.)*

---

## 3. Stepper Drivers (`DM542`) & Motor Connections

### 3.1 Driver Logic Wiring (Common-Cathode, 5 V Logic)
- Connect Arduino `STEP` pin -> `PUL+`, Arduino `DIR` pin -> `DIR+` (22 AWG twisted pair).
- Connect `PUL-` and `DIR-` -> `SIGNAL_GND`.
- Leave `ENA+` and `ENA-` **unconnected** (DM542 enables output stage automatically when `ENA` is open).

### 3.2 DM542 DIP Switch Settings

| Axis | Motor Model | Rated / Driver Current | SW1–SW3 (Current) | SW4 (Idle) | SW5–SW8 (Microsteps) | Steps/Rev |
| :---: | :--- | :---: | :--- | :---: | :--- | :---: |
| **X** | `17HS8401` | 1.7 A / **1.69 A RMS** (2.37 A Pk) | `OFF, OFF, ON` | `OFF` (50% idle) | `OFF, OFF, ON, ON` (**8x**) | 1600 |
| **Y** | `57HS56-3004` | 3.0 A / **2.69 A RMS** (3.76 A Pk) | `ON, OFF, OFF` | `OFF` (50% idle) | `OFF, OFF, ON, ON` (**8x**) | 1600 |
| **Z** | `57HS56-3004` | 3.0 A / **2.69 A RMS** (3.76 A Pk) | `ON, OFF, OFF` | `ON` (100% hold) | `OFF, ON, ON, ON` (**2x**) | 400 |

*(Note: Setting `SW4 = ON` on Z ensures full holding torque at standstill if needed, though the Tr8x4 screw already resists back-driving; setting X and Y `SW1-SW3` to `2.69 A RMS` closely tracks the `2.5 A` design current, or `2.36 A RMS` (`OFF, ON, OFF`) may be selected for cooler running.)*

### 3.3 Motor Coil Wiring & Aviation Connectors (20 AWG Shielded 4-Core)
- **X Motor (`17HS8401`)** -> routed through Y-axis drag chain via **GX16-4 Connector #1**:
  - Pin 1: `A+` (Black/Red coil A) -> X DM542 `A+`
  - Pin 2: `A-` (Green/Blue coil A) -> X DM542 `A-`
  - Pin 3: `B+` (Red/Yellow coil B) -> X DM542 `B+`
  - Pin 4: `B-` (Blue/White coil B) -> X DM542 `B-`
- **Y Motor (`57HS56-3004`)** -> fixed frame mount, direct 20 AWG 4-core shielded cable to Y DM542 `A+, A-, B+, B-` (shield drain to `PE` at panel end only).
- **Z Motor (`57HS56-3004`)** -> routed through Y + X drag chains via **GX16-4 Connector #2** to Z DM542 `A+, A-, B+, B-`.
- *Direction verification:* If any axis moves away from its endstop during initial homing test, power off and swap `A+` and `A-` on that motor's DM542 terminal.

---

## 4. Endstops, Gripper & Ejector Wiring

### 4.1 Mechanical Endstops (`SS-5GL`, 22 AWG 2-Core Shielded)
- Wired **Normally Open (`NO`)** between the Arduino endstop pin (`INPUT_PULLUP`) and `SIGNAL_GND` (`COM`).
- When the axis reaches `0 mm`, the carriage depresses the switch lever, closing `NO` to `COM` (`GND`) and pulling the Arduino pin `LOW` (`endstop_active = 0`).
- **X Endstop** (Pin 4) & **Z Endstop** (Pin 10) route through the drag chains via **GX16-4 Connector #3** (Pin 1: X Endstop, Pin 2: Z Endstop, Pin 3: Gripper Valve `+`, Pin 4: GND/Common; or separate signal GX16-4 for endstops to keep 24V valve power isolated from 5V switch lines—recommended: separate 22 AWG shielded cable in drag chain).

### 4.2 Pneumatic Gripper & Ejector Solenoid Valves (24 VDC)
- **Gripper (`MHZ2-16D` via `4V210-08` 24V 5/2 valve):**
  - Arduino Pin `22` -> MOSFET Module #1 `SIG` (`GND` -> `SIGNAL_GND`).
  - MOSFET Module #1 `LOAD+` / `LOAD-` -> `4V210-08` coil (20 AWG).
  - Install a **1N4007 flyback diode** across the solenoid coil terminals (cathode to `+24V`, anode to switched `-`) to suppress inductive kickback.
  - Plumbing: `4V210-08` port `A` -> `MHZ2-16D` Open port; port `B` -> `MHZ2-16D` Close port. When Pin 22 is `LOW` (de-energized), air feeds port `A` (gripper OPEN). When Pin 22 is `HIGH` (energized), air feeds port `B` (gripper CLOSED).
- **Socket Ejector (`2x CJ2B6-10` mini cylinders via `4V110-06` 24V 5/2 valve):**
  - Arduino Pin `23` -> MOSFET Module #2 `SIG` (`GND` -> `SIGNAL_GND`).
  - MOSFET Module #2 `LOAD+` / `LOAD-` -> `4V110-06` coil with **1N4007 flyback diode** across coil (20 AWG).
  - Plumbing: `4V110-06` port `A` -> cylinder retract (latches normal/closed); port `B` -> cylinder extend (depresses both DDR4 socket latch ears to open latches). When Pin 23 is `HIGH`, latches are forced OPEN.

---

## 5. Tester Interface Connector (`DB9` Female on Control Box)

All tester handshake lines are 5 V TTL/CMOS logic levels with **10 kOhm pull-down resistors** from `DONE` (Pin 25) and `PASS` (Pin 26) to `GND` inside the control box so disconnected inputs cleanly read `LOW`.

| DB9 Pin | Signal Name | Arduino Pin | Direction (Machine Perspective) | Active State | Wire Size |
| :---: | :--- | :---: | :---: | :--- | :---: |
| **1** | `TESTER_START` | `D24` | Output | `HIGH` (5 V) = Start test | 22 AWG |
| **2** | `TESTER_DONE` | `D25` | Input | `HIGH` (5 V) = Test complete | 22 AWG |
| **3** | `TESTER_PASS` | `D26` | Input | `HIGH` (5 V) = Pass (valid while `DONE` is `HIGH`) | 22 AWG |
| **4** | *(Reserved)* | — | — | Future expansion (e.g., Ready/Busy) | — |
| **5** | `GND` | `GND` | Common | 0 V Reference | 22 AWG |
| **6–9** | *(Spare)* | — | — | Reserved for client future features | — |

*(Note: If the client's tester uses 24 V PLC I/O instead of 5 V TTL, insert 24V-to-5V optocouplers on Pins 24–26 inside the adapter cable.)*
