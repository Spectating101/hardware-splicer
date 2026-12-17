# Commissioning & Acceptance Test Procedure

## 1. Salvaged Donor Inspection & First Tests (`printer-3d-broken`)

Before dismantling or mounting parts from the salvaged Ender-3 class 3D printer (`printer-3d-broken`), execute the pickup selection check (`PICKUP-ENDER3-NEMA17-MOTORS-V_NOM`), verify skip conditions (reject if aluminum extrusions are bent, PSU is missing, or steppers are missing), and execute every catalogue first test:

0. **`[PICKUP-ENDER3-NEMA17-MOTORS-V_NOM]` — Donor Voltage Class & Motor Selection at Pickup (`select: v_nom = [24, 24]`)**:
   - At pickup, inspect the donor 3D printer rating plate and enclosed switching PSU label to confirm it is a **24 V DC** printer platform (e.g., Creality Ender-3 / Mean Well LRS-350-24 class, rejecting 12 V printer clones).
   - Inspect all four NEMA 17 stepper motors (`ENDER3-NEMA17-MOTORS`): confirm motors are present, unburnt, matched to the 24 V printer donor, and free of bent shafts or seized bearings before purchase.
   - Confirm skip conditions: reject the donor if aluminum extrusions (`2040`/`2020`) are bent, the 24 V PSU is missing, or fewer than 3 healthy NEMA 17 motors are intact.

1. **`[FT-PRINTER3D-PSU]` — 24 V PSU Isolation & Load Test**:
   - Unplug mains, inspect for burnt smell or swollen capacitors, and verify the PSU AC voltage selector switch is set to **115 V** (Taiwan mains) with the mains terminal cover intact.
   - Disconnect all printer loads (discard frayed heated-bed leads and thermistors).
   - Power the isolated PSU through a 5 A fused IEC cord; measure `24.0 V ± 0.3 V` DC at no-load and confirm stability under a `3–5 A` resistive dummy load (`>= 23.5 V`, ripple `< 150 mVpp`).
2. **`[FT-PRINTER3D-STEPPER]` — Stepper Coil Continuity & Mechanical Inspection**:
   - Measure DC resistance across all four motor connector pins to identify the two bipolar coil pairs (`~2–10 ohm` per pair, infinite resistance between pairs and to motor chassis).
   - Spin each 5 mm motor shaft by hand to verify smooth bearing rotation without grinding or bent shafts.
   - Select the 3 healthiest NEMA 17 steppers (`ENDER3-NEMA17-MOTORS`), verify `31.0 mm` M3 face-mount thread engagement (`FASTENER-M3X10-SHCS`), and check 5 mm shaft runout (`< 0.03 mm` TIR) and coupling fit into `NEMA17-PILOT-SPACER`.
3. **Extrusion Geometry & Interface Check (`ENDER3-FRAME-2040`, `ENDER3-FRAME-2020`)**:
   - Check straightness of the `2040` (`330 mm`) and `2020` (`345 mm`) V-slot beams on a granite surface plate (`< 0.1 mm` bow over length).
   - Chase factory M5 end bores (`extrusion2040.center_bore_1`, `extrusion2040.center_bore_2`, `extrusion2020.center_bore`) with an M5x0.8 tap if paint/burrs are present, and verify clean seating against `J1-LINK1-ENDPLATE` and `J2-LINK2-ENDPLATE` using `FASTENER-M5X20-SHCS`.

## 2. Electrical, Driver & Pneumatic Pre-Power Bench Checks

1. **DC-DC Logic Rail (`LM2596-BUCK-9V`)**: Power `ENDER3-PSU-24V` with Mega disconnected; trim buck output to `9.0 V ± 0.1 V`. Power off, connect to Mega `VIN`/`GND`.
2. **Stepper Driver Settings (`DM542-DRIVER` × 3)**:
   - Confirm DIP switches on all three drivers: `SW1–SW3 = ON` (`1.00 A` peak / `0.71 A` RMS <= `0.8 A` conservative motor rating), `SW4 = OFF`, `SW5 = OFF`, `SW6–SW8 = ON` (`8` microsteps = `1,600` pulses/rev).
   - Confirm 5 A inline fuse is installed on the `+24 V` distribution bus.
3. **Pneumatics (`SMC-AW20-02BG`, `SMC-SY3120-5LZD`, `SMC-MHZ2-20D`)**:
   - Connect shop air and adjust `AW20-02BG` regulator to `0.50 MPa`.
   - Command Mega pin `28` `LOW` -> verify `MHZ2-20D` jaws open to `32 mm` (clears `30 mm` block).
   - Command Mega pin `28` `HIGH` -> verify jaws close solidly onto a `50 x 30 x 20 mm` (`0.8 kg`) test block without slipping when lifted/rotated.

## 3. Homing, Direction & Range Verification

1. With compressed air OFF and test parts removed, upload `firmware/scara_pick_place/scara_pick_place.ino` (`arduino:avr:mega`) and open serial monitor at `115200 baud` (confirm `READY`).
2. Manually check each `OMRON-SS5GL` switch pulls Mega pins `30, 31, 32` `LOW` (`0`) when depressed, and reads `HIGH` (`1`) when released.
3. Jog each joint slowly (`+` command) and verify CCW rotation viewed from above; if any joint moves CW, power off and swap `A+`/`A-` on that `DM542-DRIVER`.
4. Position the arm manually at **Start Pose A** `(-80°, +90°, 0°)` and trigger homing; verify J2 homes first (`-140.0°`), then J3 (`-15.0°`), then J1 (`-105.0°`), with zero intrusion into the `(430, 0)` `R = 40 mm` column keep-out cylinder.
5. Repeat homing test from **Start Pose B** `(+60°, -90°, 0°)`.

## 4. Static Alignment & Column Clearance Dry-Run

1. Step through all 6 input nest poses (`y = -230 mm`, `x = 200..450 mm`, heading `0° ± 1°`) and all 6 output nest poses (`y = +230 mm`, `x = 200..450 mm`, heading `90° ± 1°`) without parts.
2. Verify with feeler gauges/calipers that grip center aligns within `±0.5 mm` of each nest center and jaw fingers parallel the nest orientation within `±1°`.
3. During dry-run transitions via the folded inner-corridor transits (`theta2 <= -132 deg`, including `South Transit (+15 deg, -132 deg, +100 deg)` and `North Transit (+68 deg, -132 deg, +100 deg)` for outer nests), measure minimum distance from any link/tool edge to the `(430, 0)` `R = 40 mm` column and confirm `>= 28 mm` edge clearance throughout (`0 mm` intrusion).

## 5. Repeatability Measurement (`<= ±0.1 mm`)

1. Mount two orthogonal `0.001 mm` dial test indicators (X and Y axes) on a rigid magnetic stand beside **Output Nest 6** `(450, +230)` (worst-case extended reach, `R_eff = 505.4 mm`) and **Input Nest 6** `(450, -230)`.
2. Place a ground steel reference gauge block in the gripper fingers (or touch a datum pin on the finger body).
3. Cycle the arm `30` times between `South Transit`, `North Transit`, and `Output Nest 6` (dwelling 1 s at the indicator each cycle).
4. Record `X_i` and `Y_i` indicator readings for all 30 cycles; compute unidirectional repeatability `R_xy = sqrt((max X - min X)^2 + (max Y - min Y)^2) / 2` and `3 * sigma_xy`.
5. **Pass criterion**: `R_xy <= ±0.10 mm` (expected design value `<= 0.080 mm` from `10 arcsec` reducers and `8`-microstep resolution).

## 6. Full Pick-and-Place Production Acceptance Test

1. Load 6 `50 x 30 x 20 mm` (`0.8 kg`) parts into Input Nests 1–6 (long side along X, `0°`).
2. Position arm at Start Pose A `(-80°, +90°, 0°)`; send `RUN` over `115200 baud` serial and start stopwatch.
3. Verify:
   - Gripper pauses `>= 0.25 s` (`0.26 s` programmed) before and after every open/close transition.
   - All 6 parts are transferred to Output Nests 1–6 rotated to `90°` within `85.5 s` simulated (`90 s` client limit, expected `~58–60 s`) and firmware prints `DONE`.
   - Zero contact with `(430, 0)` column.
4. Repeat the full `RUN` acceptance test starting from Start Pose B `(+60°, -90°, 0°)`.
