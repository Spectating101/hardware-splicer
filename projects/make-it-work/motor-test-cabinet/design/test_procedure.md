# On-Site Commissioning & Pre-Use Test Procedure (`design/test_procedure.md`)

**Site Location:** Taoyuan Facility
**Required Site Supply:** 220 VAC, 60 Hz, Single-Phase (dedicated 20 A circuit with PE ground)
**Required Tools:** True-RMS AC/DC clamp multimeter, optical tachometer (optional), calibrated IR thermometer / thermocouple probe, controlled hot-air source (for thermostat check), insulated 12 V shorting test plug (with momentary switch), 1–5 sample 12 V / 2 A (50×60 mm) DC motors.

---

## 1. Pre-Power Mechanical & Safety Inspection (Power OFF)

1. **Placement & Leveling:** Verify the cabinet (2000H × 1600W × 450D mm) is level on its 4 feet, with >= 300 mm top clearance above the exhaust hood and >= 150 mm front/bottom clearance for the G4 intake louver.
2. **Site Mains & Earth Continuity:**
   - Lock out the building 220 VAC 20 A breaker; measure `L–N` (`220 VAC ± 10%`), `L–PE` (`~220 VAC` or `110 VAC` depending on Taiwan split-phase/single-phase grounding), and verify zero voltage after locking out before connecting `TB-MAIN`.
   - Measure continuity between `PE-BAR`, cabinet frame, both front doors, fan housings, and site `PE` (`< 0.1 Ω`).
3. **Breaker & Switch Initial State:** Confirm `NFB-MAIN` and `NFB-B1..B5`, `NFB-VENT` are OFF, `ES1` (E-Stop) is released, and all five tier selector switches (`SW-T1..T5`) are in the **OFF** position.

---

## 2. Mains Reset Latch & Indicator Lamp Check (All Tiers OFF)

1. Switch ON `NFB-MAIN` and `NFB-B1..B5` (keep `SW-T1..T5` **OFF**).
2. **Pre-Reset Safety Check:** Before pressing `PB-RESET`, confirm all LEDs remain dark and `K-MAINS` (`LC1D25M7`) is open (no downstream power to tiers or fans).
3. Press the green **`PB-RESET`** pushbutton (`YW1B-M1E10G`) momentarily: confirm `RY-LATCH` and `K-MAINS` pull in and stay latched.
4. **Empty-Slot Check:** With all 100 slots empty, confirm all **100 Red LEDs** are illuminated and all **100 Green LEDs** are dark.
5. **Motor Insertion Check:** Seat a 50×60 mm motor into each slot (or walk a sample motor across all 100 slots `T1-S01` through `T5-S20`):
   - Confirm the **Green LED** turns ON and the **Red LED** turns OFF immediately upon full seating.
   - Confirm pulling the motor out turns the slot back to **Red** immediately.
   - Confirm the motor leads have **0 VDC** while `SW-T{1..5}` is OFF.

---

## 3. Door Interlock & Exhaust Ventilation Check

1. Switch ON `NFB-VENT`.
2. **Door Open Test:** Leave the front tempered-glass doors open. Confirm all 4 top exhaust fans (`FAN1..FAN4`) remain **stopped**.
3. **Door Closed Test:** Close and latch both front doors so `DSW-1` (`TZ-8108`) is actuated:
   - Confirm all 4 top exhaust fans start within **1 second** and exhaust air upward smoothly.
   - Confirm opening the door immediately stops all 4 fans.

---

## 4. Independent Tier Power, Voltage & E-Stop Check

1. With all slots empty, switch `SW-T1` ON (`SW-T2..T5` OFF):
   - Measure DC voltage across `T1-S01`, `T1-S10`, and `T1-S20` WAGO terminals: verify **12.0 VDC ± 0.25 V**.
   - Confirm Tiers 2–5 remain at **0 VDC**.
   - Repeat individually for `SW-T2`, `SW-T3`, `SW-T4`, and `SW-T5`.
2. **Emergency Stop & No-Auto-Restart Test:** With `SW-T1` ON, press `ES1`:
   - Confirm `K-MAINS` drops out within **< 0.15 s** (`~25 ms`) and all tiers de-energize immediately.
   - Release (twist-reset) `ES1` **without** pressing `PB-RESET`: confirm all tiers **stay OFF** (no automatic restart).
   - Press **`PB-RESET`** momentarily: confirm power returns cleanly, then return `SW-T1` to OFF.

---

## 5. Fault Protection Verification (Short-Circuit & Over-Temperature)

### 5.1 Short-Circuit Isolation Check (Per Tier)
1. Seat at least 2 motors in Tier 1 (e.g. `T1-S01`, `T1-S02`) and turn `SW-T1` ON (plus `SW-T2` ON with a motor in `T2-S01`).
2. Momentarily short the leads of empty slot `T1-S03` using the insulated test plug while watching `T1-S01`, `T1-S02`, and `T2-S01`:
   - **Pass Criteria:** `PTC-T1-S03` (`MF-R250`) trips in **< 0.5 s** (measured `< 10 ms`), fault current drops to **< 0.3 A** (`~0.06 A`), `T1-S01/S02` keep running uninterrupted, and `Tier 2` is completely unaffected.
3. Remove the test short and turn `SW-T1` OFF for 10 seconds to let the PPTC cool and reset, then turn `SW-T1` back ON and verify `T1-S03` outputs `12.0 VDC` again.
4. Spot-check at least one slot per remaining tier (`T2..T5`).

### 5.2 Over-Temperature Cutoff Check (`KSD301 70°C NC`)
1. With Tier 1 running (`SW-T1` ON, sample motor running), gently heat `TSW-T1` (`KSD301`) with a temperature-controlled hot-air tool while monitoring with a thermocouple.
2. **Pass Criteria:** As `TSW-T1` reaches **70 °C ± 5 °C** (well below 90 °C), contactor `K-T1` drops out and all Tier 1 motors stop within **< 1 s**, while Tier 1 Green/Red LEDs remain active and Tiers 2–5 continue running normally.
3. Allow `TSW-T1` to cool below **55–60 °C** and verify normal restart. Repeat for `TSW-T2..T5`.

---

## 6. Full-Load Burn-In & Thermal / Mains Verification

1. Load all 100 motor slots (or a full 20-motor load on each tier sequentially, then 100 motors together if available), close the cabinet doors (confirming all 4 fans run), and switch `SW-T1..T5` ON.
2. Run continuously for **30–60 minutes** and record:
   - **Per-motor steady current:** `1.8 A – 2.3 A` (nominal `2.0 A`) via DC clamp meter on slot leads.
   - **Per-tier main PSU bus current:** `<= 42 A` (nominal `40 A` vs `50 A` contactor / `62.5 A` PSU rating).
   - **Whole-cabinet AC mains current at `TB-MAIN`:** `<= 16.0 A` at 220 VAC (expected `~14.2 A`).
   - **Internal air temperature rise:** Measure air temperature inside each tier (`T1..T5`) and room ambient air outside the lower intake. Verify `T_tier - T_room <= 15 K` (expected `~8 K`).

---

## 7. Expert Recommendation: Production Motor Pass/Fail Judgement Criteria

During daily production/burn-in testing in Taoyuan, use the following pass/fail criteria for each motor under test:

| Check Item | Pass Criteria | Fail Action |
| :--- | :--- | :--- |
| **Slot Seating & Lamp** | Motor seats firmly; Green LED turns solid ON | Re-seat motor; inspect leads if Red stays ON |
| **Startup & Short Check** | Motor spins smoothly without tripping slot PPTC | Turn tier OFF, remove motor (suspected winding/commutator short) |
| **Steady Current (at 12 V)** | `1.80 A <= I <= 2.30 A` after 5 s warm-up | Reject/quarantine motor (under-current = open coil/bad brush; over-current = bearing drag/partial short) |
| **Mid-Test Removal Check** | Pulling motor turns its slot Red immediately; other 19 slots keep running | Normal pass for quick swap |
| **Acoustic & Thermal** | Smooth brush hum, housing `< 65 °C` at end of test | Quarantine noisy/overheating unit |
