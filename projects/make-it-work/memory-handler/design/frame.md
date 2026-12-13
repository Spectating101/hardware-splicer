# Frame, Mechanics & Assembly Guide

This document describes the mechanical construction, cut list, axis builds, gripper head, and station fixtures matching [`machine.json`](machine.json) and [`layout.svg`](layout.svg).

---

## 1. Machine Envelope & Coordinate Convention

- **Overall Footprint:** `520 mm (X) x 400 mm (Y) x 320 mm (Z)` desktop Cartesian gantry on an 8 mm aluminum/phenolic baseplate (`520 x 400 mm`) with rubber leveling feet.
- **Usable Axis Travel:**
  - **X:** `0 .. 390 mm` (GT2 belt, 20T pulley, 40 mm/rev, 40 steps/mm)
  - **Y:** `0 .. 250 mm` (GT2 belt, 20T pulley, 40 mm/rev, 40 steps/mm)
  - **Z:** `0 .. 95 mm` (Tr8x4 trapezoidal lead screw, 4 mm/rev, 100 steps/mm)
- **Axis Origin (`0, 0, 0`):**
  - `X = 0`: Leftmost head position (X endstop at left gantry plate).
  - `Y = 0`: Frontmost gantry position (Y endstop at front-left Y extrusion).
  - `Z = 0`: Topmost Z carriage position (Z endstop at top Z plate); `+Z` increases **downward**.
- **Safe Travel Height:**
  - Lowest module top edge is `z = 55.0 mm` (trays). With DDR4 UDIMM height `31.25 mm` and `2.0 mm` clearance:
    $$z_{\text{safe}} = 55.0 - 31.25 - 2.0 = 21.75\text{ mm}$$
  - Firmware travels across XY at `z = 15.0 mm` (`<= 21.75 mm`).

---

## 2. Aluminum Extrusion Cut List (2040 & 2020 European Standard)

| Item | Profile | Length (mm) | Qty | Purpose |
| :---: | :--- | :---: | :---: | :--- |
| **F1** | 2040 Extrusion | `520` | 2 | Base front and rear cross-rails |
| **F2** | 2040 Extrusion | `320` | 2 | Base left and right side-rails (bolted between F1/F1 -> total `400 mm` Y depth) |
| **F3** | 2040 Extrusion | `180` | 4 | Vertical corner columns supporting upper Y-axis rails |
| **F4** | 2040 Extrusion | `400` | 2 | Left and right elevated Y-axis support beams (top rails) |
| **F5** | 2040 Extrusion | `480` | 1 | Moving X-axis gantry bridge (spans across Y carriages) |
| **F6** | 2020 Extrusion | `220` | 1 | Vertical Z-axis backbone plate/rail carrier on X carriage |
| **F7** | 2020 Extrusion | `320` | 2 | Sub-base station mounting crossbars inside base frame |

Total extrusion length: `2*520 + 2*320 + 4*180 + 2*400 + 480 + 220 + 2*320 = 4,540 mm` (allowance in BOM: `7,500 mm` covers spares, electronics bay frame, and cutting kerf).

**Corner Joints & Brackets:**
- Use heavy-duty cast aluminum **2020/2040 L-corner gusset brackets** (`M5 x 10 mm` button-head screws + T-nuts) on every orthogonal joint, plus 4 laser-cut 6061-T6 aluminum **corner reinforcement plates** on the gantry uprights (`F3–F4`) to eliminate racking.

---

## 3. Axis-by-Axis Mechanical Build

### 3.1 Y Axis (Base Gantry Motion, `0 .. 250 mm`)
- **Guides:** Two `MGN12H-350L` linear rails mounted flat on the top faces of the two elevated `F4` (`2040 x 400 mm`) side beams, aligned parallel within `0.1 mm` using an alignment jig.
- **Drive:** `NEMA 23 (57HS56-3004)` mounted at the rear-left corner (`Y = max`) driving a `20T GT2` pulley (`8 mm` bore or `6.35 mm` shaft pulley—verify shaft diameter `6.35 mm` / `8 mm` on ordered motor) and a `6 mm` steel-core GT2 belt running along the left `F4` beam to a front tensioner idler.
  - *Dual-side sync (optional / recommended):* Either drive the left `F4` belt with a rigid `6 mm` aluminum gantry cross-brace + dual wide-spaced MGN12H blocks (`F5` bolted via `100 mm` wide laser-cut Y-carriage plates to resist yaw), OR couple left and right `20T` pulleys with an `8 mm` rear timing shaft and KFL08 bearings so both sides are driven symmetrically.
- **Endstop:** `SS-5GL` switch mounted at the front-left `F4` stop block, triggered at `Y = 0`.

### 3.2 X Axis (Bridge Motion, `0 .. 390 mm`)
- **Guides:** One `MGN12H-500L` linear rail mounted on the front vertical face of the `F5` (`2040 x 480 mm`) gantry bridge.
- **Drive:** `NEMA 17 (17HS8401)` mounted on the left Y-carriage laser-cut plate with a `20T GT2` pulley (`5 mm` bore), driving a `6 mm` GT2 belt across `F5` to an adjustable idler pulley on the right Y-carriage plate. Both belt ends clamp directly to the X-carriage `6061-T6` aluminum plate.
- **Endstop:** `SS-5GL` switch mounted on the left Y-carriage plate, triggered by the X-carriage plate at `X = 0`.

### 3.3 Z Axis (Vertical Insertion Stage, `0 .. 95 mm`)
- **Guides:** `MGN12H-200L` linear rail mounted vertically to the `F6` (`2020 x 220 mm`) Z backbone, bolted rigidly to the X-carriage plate.
- **Drive:** `NEMA 23 (57HS56-3004)` mounted on top of `F6` via a laser-cut `6 mm` 6061-T6 top motor bracket.
  - Coupled via a `6.35 x 8 mm` (or `8 x 8 mm`) jaw coupling to a **`Tr8x4` trapezoidal lead screw** (`lead = 4.0 mm`, `pitch_diameter = 7.0 mm`, `200 mm` long).
  - Top and bottom of the lead screw are supported by **`KFL08`** flange pillow-block bearings (top bearing carries the **> 133 N axial insertion thrust**!).
  - A flanged brass `Tr8x4` nut bolts directly to the sliding Z-head plate (`6061-T6`, `6 mm` thick) attached to the `MGN12H` carriage block.
- **Endstop:** `SS-5GL` switch mounted on the upper Z-stop bracket just below the top `KFL08` bearing, triggered when the Z-head reaches `Z = 0` (top of travel).

---

## 4. End-Effector (DDR4 Gripper Head)

- **Actuator:** `MHZ2-16D` pneumatic parallel gripper mounted vertically downward on the bottom face of the Z-head plate.
- **Fingers:** Custom CNC-machined **POM (Delrin)** ESD-safe / non-marring fingers with a stepped groove (`1.5 mm` deep, `2.0 mm` wide) that grips the DDR4 UDIMM along its **top edge** (avoiding any components or gold fingers) and provides a flat vertical **push shoulder** directly above the module's top edge!
  - *Crucial mechanical detail:* Because DDR4 socket mating force reaches up to `106.8 N`, the gripper fingers include an integrated top-edge **hard stop shelf**. When the Z axis pushes downward into the socket, the `106.8 N` insertion load is carried **axially through the POM hard-stop shelf into the Z-head plate** rather than relying solely on finger clamping friction!
- **Calibration Height:** At `Z = 55.0 mm`, the closed finger groove centers on the top edge of a module standing in an input/output tray. At `Z = 62.0 mm`, the module's gold fingers are bottomed out inside the `TE 2308107-6` socket.

---

## 5. Station Fixtures & Mounting (on 8 mm Baseplate)

All stations bolt to the baseplate (`Z_base = 93.25 mm` below `Z = 0` at the socket floor, raised/shimmed cleanly on `6061-T6` riser blocks):

1. **Input Tray (`X = 100.0 mm`, `Y = 40.0 .. 115.0 mm`, `Z = 55.0 mm`):**
   - CNC-machined POM block (`150 x 95 x 16 mm`) on aluminum risers so the slot floor sits at `z = 86.25 mm` (`55.0 + 31.25 mm`).
   - 6 vertical guide slots (`134.5 mm` long x `2.0 mm` wide x `8 mm` deep) at `15.0 mm` Y pitch (`Y = 40, 55, 70, 85, 100, 115 mm`) with `1 mm` lead-in chamfers.
2. **DDR4 Test Socket & Pneumatic Ejector (`X = 100.0 mm`, `Y = 185.0 mm`, `Z = 62.0 mm`):**
   - Client's tester adapter board (carrying `TE Connectivity 2308107-6` 288-pin vertical DDR4 UDIMM socket, footprint `~145 x 12 mm` centered at `(100.0, 185.0)`) bolted over an aluminum support bolster directly under the socket so the PCB does not flex under `106.8 N` insertion load.
   - Seated module top edge sits at `z = 62.0 mm`.
   - **Socket Ejector Assembly:** Two `CJ2B6-10` miniature air cylinders mounted vertically on an aluminum bridge flanking both ends of the socket (`X = 27 mm` and `X = 173 mm`, `Y = 185 mm`), with POM striker tips positioned directly over the two DDR4 socket latch ears. Energizing `4V110-06` (Pin 23 `HIGH`) extends both cylinders simultaneously, pressing both latch ears open and unseating the module prior to extraction.
3. **Output Tray (`X = 285.0 mm`, `Y = 40.0 .. 115.0 mm`, `Z = 55.0 mm`):**
   - Identical 6-slot CNC POM tray to the Input Tray, bolted at `X = 285.0 mm`, `Y = 40.0 .. 115.0 mm`.
4. **Reject Bin (`X = 205.0 .. 365.0 mm`, `Y = 165.0 .. 225.0 mm`, `z_floor = 90.0 mm`):**
   - Machined/folded aluminum & ESD-liner open-top bin (`160 mm x 60 mm` inside dimensions, `35 mm` wall height: top rim at `z = 55.0 mm`, inside floor at `z = 90.0 mm`).
   - Centered at `(285.0, 195.0)`. The head descends to `z = 50.0 mm` (module bottom at `81.25 mm`, `8.75 mm` above bin floor) before opening the gripper.
5. **Control & Pneumatics Bay:**
   - Mounted inside a DIN-rail / polycarbonate side enclosure outside the `520 x 400 mm` gantry footprint (or beneath a raised sub-plate) containing the `LRS-200-24` PSU, 3x `DM542` drivers, `Arduino Mega 2560`, `LM2596S` buck, 2x MOSFET modules, `AFR-2000` air regulator, and 2x solenoid valves.
