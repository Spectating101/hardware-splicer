# Commissioning & Test Procedure

Follow this step-by-step procedure before putting the machine into production.

---

## 1. Pre-Power Mechanical & Electrical Inspection

1. **Mechanical Check:**
   - Verify all `2040`/`2020` corner brackets and `MGN12H` rail bolts are torqued tight.
   - Manually slide the X carriage and Y gantry across full travel (`0..390 mm`, `0..250 mm`) to verify smooth motion without binding; verify `GT2` belts pluck cleanly with moderate tension.
   - Rotate the `Tr8x4` Z lead screw coupler by hand to verify smooth vertical travel across `0..95 mm` and confirm the Z endstop clicks cleanly at the top limit (`Z = 0`).
   - Confirm the `TE 2308107-6` socket support bolster sits flush underneath the tester PCB so `106.8 N` downward mating force cannot deflect the board.
2. **Pneumatic Check:**
   - Connect shop clean dry air (`0.5 – 0.6 MPa`) to the `AFR-2000` filter-regulator and set output pressure to **`0.40 MPa` (4 bar)**.
   - Check for air leaks at `4V210-08`, `4V110-06`, `MHZ2-16D`, and `CJ2B6-10` fittings.
3. **Electrical Check (Power OFF):**
   - Confirm `DM542` DIP switches match [`wiring.md`](wiring.md) Section 3.2.
   - Confirm `LM2596S` buck converter output was pre-adjusted to `7.5 VDC` before wiring to Arduino `VIN`.
   - Confirm E-Stop mushroom switch is pressed (open) and tester DB9 cable is disconnected for initial bring-up.

---

## 2. Firmware Flash & Power-Up Homing Check

1. Connect the **Arduino Mega 2560** to the commissioning PC via USB and flash [`firmware/dimm_handler/dimm_handler.ino`](firmware/dimm_handler/dimm_handler.ino):
   ```bash
   arduino-cli compile --fqbn arduino:avr:mega design/firmware/dimm_handler
   arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:mega design/firmware/dimm_handler
   ```
2. Open a serial terminal at **115200 baud** (`8N1`, newline `\n`).
3. Release the E-Stop and switch main AC power **ON**.
4. **Verify Homing Sequence:**
   - Immediately on power-up:
     1. **Z axis moves UP (`-Z`) first** until the Z endstop clicks (`Z = 0`). X and Y must remain stationary while Z homes.
     2. **X axis moves LEFT (`-X`)** until the X endstop clicks (`X = 0`).
     3. **Y axis moves FRONT (`-Y`)** until the Y endstop clicks (`Y = 0`).
   - The serial monitor prints `READY`.
   - *(If any axis moves away from its endstop, hit E-Stop immediately, power off, and swap `A+`/`A-` on that motor's `DM542` driver.)*

---

## 3. Station Position Verification & Teaching Check

1. **Manual Alignment Verification (Power OFF or Stepper Idle):**
   - With Z at `0`, manually check (or use single-axis test jig) that the gripper POM finger groove aligns cleanly over:
     - **Input Tray Slots 1–6:** `X = 100.0 mm`, `Y = 40.0, 55.0, 70.0, 85.0, 100.0, 115.0 mm`. At `Z = 55.0 mm`, confirm the finger groove centers on a dummy DDR4 UDIMM top edge standing in each slot without pushing the module downward.
     - **DDR4 Socket (`TE 2308107-6`):** `X = 100.0 mm`, `Y = 185.0 mm`. At `Z = 62.0 mm`, confirm the POM finger hard-stop shelf seats a dummy DDR4 module completely home until both socket latches snap closed.
     - **Ejector Alignment:** Energize Pin 23 (`EJECTOR`) and confirm both `CJ2B6-10` cylinders press the two DDR4 socket latch ears evenly until the latches open fully and pop the module free.
     - **Output Tray Slots 1–6:** `X = 285.0 mm`, `Y = 40.0 .. 115.0 mm`, `Z = 55.0 mm`.
     - **Reject Bin:** `X = 285.0 mm`, `Y = 195.0 mm` (center of `160 x 60 mm` bin), `Z = 50.0 mm`.
2. **Position Adjustment (if mechanical tolerances require fine trim):**
   - If the installed fixture shifts by `< 1 mm`, update the corresponding `INPUT_X/Y/Z`, `SOCKET_X/Y/Z`, `OUTPUT_X/Y/Z`, or `REJECT_X/Y` constants in `dimm_handler.ino` (and update `machine.json` to match), then re-flash.

---

## 4. Dry Run & Handshake Verification

1. **Dry Run (No Modules, Tester Disconnected or Loopback Jig):**
   - Place **1 dummy/scrap DDR4 module** in Input Slot 1.
   - Connect a manual loopback toggle switch (or tester simulator) to the DB9 Tester port (`DONE` = Pin 2, `PASS` = Pin 3).
   - Send `RUN 1` over serial at 115200 baud.
   - Observe and verify:
     1. Head crosses to `(100, 40)` at `Z = 0.0 mm` (or `Z = 15.0 mm`, both `<= 21.75 mm` safe height).
     2. Z lowers to `55.0 mm`, gripper closes (`150 ms`), Z lifts to `15.0 mm`.
     3. Head crosses to `(100, 185)`, lowers rapidly to `Z = 50.0 mm`, then inserts slowly (`~9.8 mm/s`) to `Z = 62.0 mm`.
     4. Gripper **opens (`LOW`)** before Z retracts to `Z = 15.0 mm`.
     5. `TESTER_START` goes `HIGH`. Toggle `DONE = HIGH` with `PASS = HIGH` -> confirm firmware reads `PASS`, drops `TESTER_START = LOW`, raises `EJECTOR = HIGH`, lowers Z to `62.0 mm`, closes gripper, lifts to `15.0 mm`, lowers `EJECTOR = LOW`, and places the module into **Output Slot 1** `(285, 40, 55)`.
2. **Fail Sort Verification:**
   - Repeat `RUN 1` with `PASS = LOW` while `DONE = HIGH` -> verify module is dropped cleanly at `(285, 195, 50)` inside the **Reject Bin**.
3. **Production Multi-Module Acceptance Run:**
   - Connect the client's live DDR4 tester via DB9.
   - Load 4 known modules (e.g., 3 good + 1 known fail in Slot 2) into Input Slots 1–4.
   - Send `RUN 4` and verify:
     - Slots 1, 3, 4 land sequentially in Output Slots 1, 2, 3.
     - Slot 2 lands in the Reject Bin.
     - Serial log prints each result and ends with `DONE`.
4. **Mid-Stroke Power-Loss Recovery Check:**
   - Power cycle the machine while the head is parked away from home (`X > 0, Y > 0, Z > 0`); confirm Z homes first on boot before X and Y home.
