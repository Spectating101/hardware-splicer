# Commissioning, Verification & Repeatability Test Procedure (`test_procedure.md`)

## 1. Pre-Power Mechanical & Electrical Inspection
1. **Fastener Torque & Alignment:**
   - Verify all `THK RU66UUCC0`, `THK RU42UUCC0`, and `Leaderdrive LHSG/LCS` mounting bolts are torqued to spec with medium-strength threadlocker (Loctite 243).
   - Confirm S45C baseplate dowel pins seat cleanly onto the machine bed datum at `(0, 0)`, and verify with a steel tape/CMM that the `(430, 0)` column center is within `±0.5 mm` and Input/Output nest centers (`x = 200..450, y = ±230`) match datum.
2. **DIP Switch & Wiring Verification (Power OFF):**
   - Inspect all three `Leadshine DM422S` drivers:
     - All axes: `SW4 = OFF` (idle reduction), `SW5=OFF, SW6=OFF, SW7=ON, SW8=ON` (`8` microsteps = `1,600 pulse/rev`).
     - J1 `SW1-3 = ON, OFF, OFF` (`1.90 A` peak); J2 `OFF, OFF, ON` (`1.00 A`); J3 `OFF, ON, ON` (`0.50 A`).
   - Verify `36 VDC` (`LRS-350-36`), `24 VDC` (`LRS-35-24`), and `7.5 VDC` (`LM2596S`) rails have no shorts to `0V_GND`.
   - Disconnect motor couplings temporarily or verify hand-moved endstop flags cleanly enter each `Omron EE-SX670` slot without rubbing the sensor housing.

---

## 2. Power-Up & Sub-System Bring-Up
1. **Logic & Sensor Check (36V Motor Supply OFF, 24V Control ON):**
   - Flash `design/firmware/scara_pick_place/scara_pick_place.ino` to the Arduino Mega 2560 (`fqbn: arduino:avr:mega`).
   - Open serial terminal at `115200` baud; confirm `READY` prints on boot.
   - Manually interrupt each `EE-SX670` optical slot with an opaque card and verify with a multimeter on pins `22`, `23`, `24` that the signal transitions from `5.0 V` (`HIGH`) to `< 0.4 V` (`LOW` = active).
   - Verify Gripper pin `8` initializes `LOW` (`0 V`, jaws **OPEN**). Briefly pulse pin `8` HIGH in bench test mode with compressed air set to `0.45 MPa` on `GFR200-08` and confirm `HFZ16` jaws close smoothly onto a `50 x 30 x 20 mm` dummy block and open within `< 0.15 s` (well within the `0.28 s` firmware dwell).
2. **Motor Direction & Homing Check (36V ON, Hand on E-Stop):**
   - Starting from Pose A `(-80°, +90°, 0°)` and again from Pose B `(+60°, -90°, 0°)`:
     - Send `RUN` over serial (`115200` baud).
     - Observe J2 homing first (folding negative to `-145°`), followed by J3 (`-25°`), then J1 (`-120°`).
     - If any axis moves *positive* away from its endstop during seek, hit E-Stop immediately and swap `A+`/`A-` on that motor.
     - Verify the arm never approaches within `40 mm` of the `(430, 0)` column during homing from either starting pose.

---

## 3. Functional Pick-and-Place & Cycle Time Test
1. Load six `50 x 30 x 20 mm`, `0.8 kg` test blocks into Input Nests 1–6 (`y = -230`, long axis along `x`, heading `0°`). Leave Output Nests 1–6 (`y = +230`) empty.
2. Start a stopwatch and send `RUN` at `115200` baud.
3. Verify:
   - All 6 parts are transferred 1-to-1 into Output Nests 1–6, each rotated `90°` (`heading = 90°`).
   - No link or gripper contacts or approaches within the `(430, 0)` `R = 40 mm` column.
   - Gripper stays motionless for `>= 0.25 s` before and after every open/close event.
   - Total elapsed time from `RUN` to `DONE` (including homing) is `< 90 s` (expected `~66–71 s`).
4. Repeat the full cycle starting from both initial poses: `(-80°, +90°, 0°)` and `(+60°, -90°, 0°)`.

---

## 4. Grip-Point Repeatability Measurement (`<= ±0.1 mm` Spec)
1. Mount a calibrated **0.001 mm resolution dial test indicator (DTI)** (or two orthogonal DTIs in X and Y, or a 2D optical/laser displacement gauge) rigidly to the machine table at Output Nest 6 `(450, +230)` (worst-case maximum reach lever arm `505.4 mm`) and at Input Nest 1 `(200, -230)`.
2. Clamp a precision ground gauge block (`50 x 30 x 20 mm`) in the gripper (or attach a hardened gauge pin at the exact grip center `L3 = 65.0 mm`).
3. Command the arm through `N = 30` repeated approach cycles: move away through the full folded transit (`θ2 = -120°`, `θ1` swing to `-90°` and back), return to the target nest pose, dwell 0.3 s, and record the X and Y DTI readings `(x_k, y_k)`.
4. Also perform a cold power-cycle repeatability test (`N = 10` cycles including full `home_all()` between measurements) to verify homing switch repeatability.
5. Compute the radial deviation from the mean pose `(x̄, ȳ)`:
   `r_k = sqrt((x_k - x̄)^2 + (y_k - ȳ)^2)`
   - **Pass criterion:** `max(r_k) <= 0.100 mm` (and `3 * sigma_r <= 0.100 mm`), matching the theoretical budget sum of `0.0852 mm`.
   - Record measured results, air pressure (`0.45 MPa`), ambient temperature, and total cycle time in the client sign-off log.
