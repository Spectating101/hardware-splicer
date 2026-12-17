# On-Site Commissioning & Acceptance Test Procedure

## 1. Pre-Power Mechanical & Wiring Inspection

1. Confirm `CB_MAIN` (`40 A`), `CB_CTRL` (`10 A`), and `MPCB1–MPCB3` (`MR-32S-10A`) are all in the **OFF** position.
2. Verify all three `MPCB1–MPCB3` overload dials are set to **`8.5 A`** (matching the 2.2 kW 220 V 3-phase pump nameplate).
3. Tug-test all terminals on `TB-PWR`, `TB-CTRL`, `CB_MAIN`, `MPCB1–3`, `KM1–3`, `PSU_24V`, and PLC `AS218RX-A`.
4. Confirm the `250 Ω 0.1%` burden resistor is securely connected across PLC `V1+` and `VI1-`, with `VI1-` jumpered to `V0` (`0 VDC`).
5. Confirm `V0` is bonded to `PE` at the earth bus bar, and pump motor frames and cable shields (panel end only) are earthed.
6. With all breakers OFF, measure phase-to-phase and phase-to-PE insulation resistance (`>= 1 MΩ` at 500 VDC).

## 2. Pressure Tank Precharge Setup (1.5 bar)

1. Close the pump isolation valves and open a header drain valve so header water pressure reads **0.0 bar** on the mechanical gauge.
2. Remove the Schrader air valve cap on the top/end of the **100 L diaphragm pressure tank**.
3. Measure the tank air precharge pressure with a calibrated tire/air gauge.
4. Charge (with oil-free air or nitrogen) or bleed until the precharge stabilizes at **`1.5 bar` (`150 kPa` / `22 psi`)**.
5. Replace the valve cap tightly and close the header drain valve.

## 3. Initial Power-Up & Cold-Check (Motors Isolated)

1. Ensure `MPCB1–MPCB3` remain **OFF** (so pumps will not spin yet).
2. Turn ON upstream `50 A` feeder, then close `CB_MAIN` and `CB_CTRL`.
3. Verify incoming voltage across `L1-L2`, `L2-L3`, `L3-L1` is `220 VAC ± 10%`, and `PSU_24V` output (`P24–V0`) measures `24.0 VDC ± 0.5 V`.
4. Confirm the `AS218RX-A` RUN LED is green and `DOP-103BQ` HMI boots and communicates over `COM1`.
5. On initial power-up (`%MW20000 = 0`), verify the HMI displays **Set Pressure in Use (`%MW20001` / `D20001`) = `400` centibar (`4.00 bar`)**.
6. Verify analog input CH1 (`SR168`): with header at `0 bar`, voltage across `V1+`–`VI1-` should read **`1.00 VDC`** (`200` counts, `0.0 bar`).
7. Verify supply tank float switch `LS1`: when tank has water, PLC `X0.3` LED is **ON**; manually lifting/tilting the float to simulate low water turns `X0.3` **OFF**, lights `H1` red alarm lamp within `0.5 s`, and clearing it turns `H1` **OFF** after `1.2 s`.
8. Close `MPCB1`, `MPCB2`, `MPCB3` briefly one at a time while checking PLC `X0.0`, `X0.1`, `X0.2` LEDs light (`24 VDC` healthy) and `H1` alarm turns **OFF** when all three are closed. (Keep `MPCB1–3` OFF for the next step if jogging one at a time).

## 4. Pump Rotation & Prime Verification

1. Verify supply tank is full and suction/discharge isolation valves are open.
2. Close `MPCB1` only (leaving `MPCB2`, `MPCB3` OFF temporarily — note `H1` alarm will light for tripped/open MPCBs). Jog `KM1` briefly (< 1 s) or allow Pump 1 to start and confirm correct rotation direction (matches arrow on pump housing) and pressure build-up; swap any two motor phases at `TB-PWR` if reversed.
3. Repeat rotation check for Pump 2 (`MPCB2`) and Pump 3 (`MPCB3`).
4. Close all three `MPCB1–MPCB3`. Confirm `H1` alarm lamp turns **OFF**.

## 5. Closed-Loop Functional Acceptance Tests

1. **Header Pressurization & Hold (4.0 bar default)**:
   - Open machine supply valve to light flow (`~1–2 m³/h`). Confirm lead pump starts, fills header & tank up to `4.64 bar` (`4.0 + 0.64 bar`) and stops, holding pressure within `3.2–4.8 bar` (never exceeding `5.0 bar`).
2. **Multi-Pump Staging & Rotation**:
   - Step machine demand up (`6 -> 12 -> 16 m³/h`). Verify 2nd and 3rd pumps cut in at `3.43 bar` and `3.33 bar` with **`>= 2.2 s` stagger** between starts.
   - Maintain `~1.5 m³/h` light demand through at least 6 cycles: verify pumps alternate in sequence `1 -> 2 -> 3 -> 1 -> 2 -> 3` and no pump restarts within **`60 s`** of its previous start.
   - Close machine valve (`0 m³/h`): verify all pumps stop cleanly by `4.64 bar` without exceeding `4.80 bar`.
3. **Motor Breaker Trip Fault**:
   - While running at medium/high demand, trip `MPCB2` manually (test button). Verify:
     - `KM2` drops out immediately,
     - `H1` alarm lamp lights within `5 s`,
     - Pumps 1 and 3 continue maintaining header pressure,
     - Resetting `MPCB2` extinguishes `H1` and restores Pump 2 to rotation.
4. **Low-Water Protection & Wave-Bounce Immunity**:
   - Toggle `LS1` rapidly (`~0.3 s` open/close for `3 s`) to simulate waves crossing the float, then hold open (low water). Verify all pumps stop within `2 s`, `H1` lights, and pumps do NOT chatter during the bounces.
   - Toggle `LS1` for `3 s` back to full and hold closed: verify pumps wait `1.2 s` of steady water-OK before restarting once, and `H1` turns off within `5 s` of water return.
5. **Pressure Sensor Fault Protection**:
   - Disconnect `PT-` at `TB-CTRL:2` (simulating broken wire, `0 V`): verify all pumps stop within `2 s` and `H1` lights. Reconnect and confirm automatic recovery after `1 s`.
6. **HMI Setpoint Change & Power-Cut Retention**:
   - On `DOP-103BQ`, change set pressure to **`300` centibar (`3.00 bar`)**. Verify `%MW20001` reads `300` and header cycles between `2.57–3.64 bar` without exceeding `3.80 bar`.
   - Switch `CB_MAIN` OFF for `10 s` (power cut), then switch `CB_MAIN` ON. Verify `%MW20000` and `%MW20001` still read **`300` (`3.00 bar`)** after cold reboot and pumps resume automatic operation.
   - Restore HMI setpoint to **`400` (`4.00 bar`)** for hand-over.
