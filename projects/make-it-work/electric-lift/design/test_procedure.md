# Commissioning & Acceptance Test Procedure

## 1. Prerequisites & Pre-Power Mechanical Checks

1. **Concrete Slab & Anchors:** Verify slab thickness (`>= 200 mm`, `C25/30`), confirm `Hilti HIT-RE 500 V3` epoxy cure (`>= 24 h`), and verify all `8 × M20` anchor nuts are torqued to `150 N·m` with witness marks.
2. **Alignment & Plumbing:** Measure mast verticality in X and Y planes with a precision digital level / laser plumb (`<= 0.3 mm/m`, i.e., `<= 1.0 mm` over `3,400 mm`).
3. **Safety Nut Gap Check:** Using a feeler gauge at the carriage catch housing (`C-05`), confirm `1.5 ± 0.2 mm` unloaded axial clearance above the `CuSn12` bronze safety nut, and verify free radial play on the anti-rotation key.
4. **Lubrication:** Pack `HIWIN R63-10` ball nut and `HGH45CA` blocks with EP-2 lithium complex grease via M8/M6 grease nipples; verify `SEW R57` gearbox oil level (M4 vertical mounting position).
5. **Fastener Torque Audit:** Spot-check `HGR45` rail M12 bolts (`115 N·m`), `HGH45CA` M10 bolts (`68 N·m`), ball nut M10 bolts (`68 N·m`), and `KTR Rotex 48` coupling set screws.

---

## 2. Electrical & Control Functional Commissioning (No-Load)

1. **Insulation & Continuity:** With mains isolated (`L1, L2, L3` OFF), verify PE continuity (`< 0.1 Ω`) from mains PE terminal to mast, carriage, motor housing, and `0V` bus. Megger motor phases to PE (`> 10 MΩ` at `500 VDC`).
2. **Power-On & Reset Lockout:**
   - Close `XCB_CTL` and motor-protective breaker `XCB_M` (`MR-32S-6.3`). Verify `24.0 ± 0.5 VDC` on `PSU` output.
   - Hold `UP` or `DOWN` **before** pressing `RESET`: verify motor stays OFF and brake stays ON (`0 V` across `br_a–br_b`).
   - Release buttons, press `RESET`: verify `XK_SAFE` and `XKM_MAIN` pull in; motor remains OFF and brake ON.
3. **Hold-to-Run & Phase Direction Check:**
   - Briefly jog `UP` (`up_a–up_b`): verify carriage moves **UP**, motor draws balanced 3-phase current, and `br_a–br_b >= 23 V`. Release `UP`: verify immediate stop and `0 V` on brake.
   - Briefly jog `DOWN` (`dn_a–dn_b`): verify carriage moves **DOWN** (`U` and `W` swapped: `mu=L3, mv=L2, mw=L1`). Release `DOWN`: verify immediate stop.
4. **Simultaneous Button Interlock:**
   - Press `UP` and `DOWN` together: verify neither `XKM_UP` nor `XKM_DN` pulls in, motor stays OFF, brake stays ON, and mains current is zero.
   - While holding `UP`, press `DOWN`: verify immediate halt and brake engagement.
5. **Limit Switch & Over-Travel Verification:**
   - Jog carriage to `TOP` limit (`2,000 mm`): verify `UP` stops automatically; verify `DOWN` still operates normally.
   - Jog carriage to `BOT` limit (`0 mm`): verify `DOWN` stops automatically; verify `UP` still operates normally.
   - Manually actuate `OTR` over-travel switch while jogging: verify `XK_SAFE` and `XKM_MAIN` drop out at once, brake engages, and restoring `OTR` does NOT restart motion until `RESET` is pressed.
6. **Emergency Stop & Power-Loss Latch Tests:**
   - While moving `DOWN`, strike `ESTOP`: verify instantaneous motor cut-off and brake clamp. Pull/twist `ESTOP` to release: verify nothing moves (even with `UP`/`DOWN` held) until `RESET` is pressed.
   - While moving `UP`, switch OFF mains supply (`L1, L2, L3`), keep `UP` held, then restore mains: verify brake clamps immediately on power loss and nothing moves when power returns until `RESET` is pressed.
   - **Motor Overload Trip Verification:** Confirm `XCB_M` dial is set to motor full-load current (`5.7–6.3 A`) and verify pressing the `XCB_M` test-trip button opens all 3 motor poles AND opens auxiliary contact `x1–x2`, dropping `XK_SAFE`, `XKM_MAIN`, and `XK_BRK` (`0 V` across `br_a–br_b`).

---

## 3. Static & Dynamic Load Tests (2,000 kg Nominal & 2,500 kg Proof Load)

Use calibrated steel test weights centered at `1,000 ± 10 mm` horizontal offset from the mast centerline on the carriage platen (`C-04`).

### 3.1 Static Load & Deflection Test (`100%` = 2,000 kg, `125%` = 2,500 kg)
1. Load `2,000 kg` at `z = 200 mm` (near bottom), zero a dial indicator/laser tracker at the DUT center height and mast top.
2. Raise carriage to full stroke (`2,000 mm` stroke, `load_height = 3,030 mm`). Measure vertical droop at the `1,000 mm` offset: **Pass criterion:** total downward tip deflection `<= 10.0 mm` (expected `~1.8–2.5 mm`).
3. Hold `2,000 kg` at full height with motor de-energized (brake holding only) for **15 minutes**: **Pass criterion:** `0.0 mm` creep/slippage; brake holds securely; inspect all base anchors, weld toes, and safety nut clearance (`1.5 mm` maintained).
4. **125% Static Proof Test (`2,500 kg`):** At `z = 200 mm` and at `z = 1,000 mm`, load `2,500 kg` (`1.25×` rated payload) and hold on the brake for **10 minutes**: **Pass criterion:** zero structural yielding, zero anchor pull-out, zero brake slip. Unload and inspect welds/bolts.

### 3.2 Dynamic Full-Stroke & Emergency Brake Test (`2,000 kg`)
1. With `2,000 kg` DUT mounted at `1,000 mm` offset, run **3 full cycles** (`0 -> 2,000 -> 0 mm`):
   - Measure lifting speed: **Pass criterion:** `18.0–20.5 mm/s` (`<= 20.5 mm/s`, nominal `20 mm/s`).
   - Measure motor 3-phase steady current: **Pass criterion:** `<= 5.7 A` (expected `~3.2–4.0 A`), balanced within `5%`.
   - Measure `24 VDC` brake coil voltage while running: **Pass criterion:** `23.0–24.5 VDC` (`> 18 V`).
   - Check gear motor & ball nut temperature after 3 cycles (`<= 60 °C`).
2. **Dynamic E-Stop & Power-Cut Brake Arrest Test (Full Downward Speed):**
   - Lower `2,000 kg` at full `20 mm/s` speed near mid-stroke (`z ≈ 1,200 mm`).
   - Press `ESTOP` mid-travel: measure stopping distance (**Pass criterion:** `<= 5 mm`, expected `~0.5–1.5 mm`) and verify zero rebound/drop.
   - Repeat with a **simulated mains power cut** while lowering `2,000 kg` at `20 mm/s`: verify instant spring-brake arrest (`<= 5 mm`) and reset-lockout upon power restoration.
3. **Final Sign-Off:** Re-check safety nut `1.5 mm` gap, torque witness marks, and issue signed Client Acceptance Certificate.
