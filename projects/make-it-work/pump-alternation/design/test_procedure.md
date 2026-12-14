# On-Site Commissioning & Acceptance Test Procedure

## Prerequisites & Safety

- Confirm upstream 220 V 3-phase 50 A supply breaker is **LOCKED OUT / TAGGED OUT (LOTO)** before opening the panel or landing field cables.
- Required tools: calibrated digital multimeter, clamp ammeter, insulation resistance tester (500 V megger), calibrated air/nitrogen pressure gauge (0–6 bar) and tire/nitrogen inflator, laptop with USB-B cable and serial terminal (`115200` baud, 8N1).

---

## Step 1: Mechanical & Pre-Power Electrical Inspection

1. Verify panel mounting is secure and enclosure door grounding strap is bonded to the `PE` copper busbar.
2. Torque-check all `TB1` power terminals, `Q0`, `Q1..Q3`, `KM1..KM3`, and `TB2` control terminals.
3. With `Q0` and `Q1..Q3` **OFF**, test motor winding insulation resistance (`>= 10 MΩ` phase-to-earth at 500 VDC) on `TB1-5..13`.
4. Verify MPCB dial settings on `Q1`, `Q2`, and `Q3` (`NS2-25 6-10A`) are all set to **`8.5 A`** (motor full-load current).
5. Confirm `1N4007` flyback diodes `D1..D3` polarity across `KM1..KM3` coils (cathode band on `A1/+24V`, anode on `A2/0V`).

---

## Step 2: Pressure Tank Precharge Setup (`2.4 bar`)

1. Close the header isolation valve to the 100 L diaphragm pressure tank and open the tank drain valve so the water side drops to **`0.0 bar`** gauge pressure.
2. Remove the cap on the tank's Schrader air valve and measure bladder precharge pressure with a calibrated gauge.
3. Adjust air/nitrogen charge to **`2.4 bar`** (within `1.0–4.0 bar` design range; `0.25 bar` below the `2.65 bar` cut-in at `3.0 bar` minimum test pressure and `1.25 bar` below `3.65 bar` cut-in at default `4.0 bar`).
4. Check Schrader valve with soapy water for leaks, replace cap, close drain valve, and reopen the header isolation valve.

---

## Step 3: Control Power-Up & Serial Configuration Check (Motors Isolated)

1. Leave `Q1`, `Q2`, and `Q3` **OFF** (so pump motors stay unpowered). Turn **ON** upstream 50 A supply, main breaker `Q0`, and control breaker `Q4`.
2. Verify green `H_PWR` door lamp lights and `U1` (`NDR-120-24`) output measures `24.0 ± 0.5 VDC` between `P24` and `V0`.
3. Connect laptop to Controllino MINI USB port (`115200` baud, 8N1).
4. Send `GET P` → confirm response `P 4.00` (default).
5. Test setpoint change and power-loss persistence:
   - Send `SET P 3.0` → confirm response `P 3.00`.
   - Turn `Q4` OFF for 5 s, then back ON.
   - Send `GET P` → confirm response `P 3.00` (EEPROM retention verified).
   - Send `SET P 4.0` → confirm response `P 4.00`.

---

## Step 4: Sensor, Float Switch & Breaker Interlock Verification

1. **Pressure Sensor Loop**: With header pressure at `0 bar` (or known manifold gauge reading `P_gauge`), send `STATUS` and verify:
   - At 0 bar, voltage across the `240 Ω` shunt (`A0` to `GND`) is `0.96 V` (4.0 mA) and `STATUS` reports `P 0.00` (`SENS 1`).
   - Disconnect `TB2-4` (`PT_4-20mA`) to simulate a broken sensor wire (or inject `> 20.8 mA` / `> 5.00 V` to simulate high-current transmitter failure) → within `2 s`, `H_ALM` lights and `STATUS` reports `SENS 0 ALM 1 RUN 0`. Reconnect `TB2-4` (or restore `4–20 mA`) → `SENS 1 ALM 0` within `2 s`.
2. **Supply Tank Low-Water Float Switch**:
   - Ensure supply tank has water (`TB2-1` to `TB2-2` closed, `24 V` at `IN0`). `STATUS` shows `LVL 1`.
   - Open float switch (lift/disconnect `TB2-2`) → within `2 s`, `H_ALM` lights and `STATUS` reports `LVL 0 ALM 1 RUN 0`.
   - Restore float switch → within `2 s`, `LVL 1 ALM 0`.
3. **MPCB Healthy Feedback**:
   - Close `Q1`, `Q2`, `Q3` briefly (or press MPCB test button while `KM` off) and verify `STATUS` shows `TRIP 0` when all closed, and `TRIP 1` / `2` / `4` with `H_ALM` lit when `Q1` / `Q2` / `Q3` is tripped. Reset all MPCBs (`TRIP 0 ALM 0`).

---

## Step 5: Motor Rotation & Staged Alternation Test

1. Close `Q1`, `Q2`, and `Q3`. Momentarily jog each pump individually (`KM1`, `KM2`, `KM3`) and verify:
   - Correct impeller rotation direction (swap two motor leads at `TB1` if reversed).
   - Steady running current per phase on clamp meter is `~8.5 A` (balanced across L1/L2/L3).
2. Open a light machine bypass/drain (~`1.5–2 m³/h`) and let the panel run automatically at `SET P 4.0`:
   - Confirm cut-in at `~3.65 bar` and cut-out at `~4.50 bar`.
   - Observe at least 6 cycles and confirm the lead pump alternates (`P1 → P2 → P3 → P1`) with equal start counts.
   - Verify no pump restarts within `60 s` of its previous start (`62 s` enforced).

---

## Step 6: High-Demand Staging, Breaker Trip & Fault Recovery Test

1. **High-Demand Staging**: Open machine demand valve to `~12–16 m³/h`:
   - Verify Pump 2 cuts in at `~3.55 bar` and Pump 3 cuts in at `~3.50 bar`, with at least `2.3 s` (`> 2 s`) delay between any two pump starts.
   - Verify header pressure stays within `3.20 – 4.80 bar` and never exceeds `5.0 bar`.
   - Close machine demand valve (`0 m³/h`) → verify pumps stage off smoothly (`4.35 / 4.42 / 4.50 bar`) without exceeding `4.80 bar`.
2. **Single-Pump Trip During Load**: With `~12 m³/h` demand (2 pumps running), trip `Q2` using its trip test slot:
   - Verify `KM2` drops out immediately, `H_ALM` lights, the remaining two healthy pumps carry the load, and Pump 2 does not attempt to restart until `Q2` is manually reset.
   - Reset `Q2` and verify `H_ALM` clears.
3. **Low-Water & Sensor-Break Under Load**:
   - While pumping, open the supply float switch → verify all pumps stop within `2 s` and `H_ALM` lights; close float switch → verify pumps restart automatically once water returns.
   - Disconnect `TB2-4` → verify all pumps stop within `2 s` and `H_ALM` lights; reconnect `TB2-4` → verify normal recovery.
4. **Setpoint Change Under Load**: Send `SET P 3.0` during `~6 m³/h` demand → verify pressure settles cleanly around `3.00 bar` (`2.65 – 3.50 bar`). Restore client's desired setpoint (default `SET P 4.0`).

---

## Commissioning Sign-Off

| Check | Result (Pass/Fail) | Measured Value / Notes |
| :--- | :--- | :--- |
| Tank Precharge Pressure | | Target: `2.4 bar` |
| Supply Voltage (L1-L2 / L2-L3 / L3-L1) | | Nominal: `220 VAC` |
| 24 VDC Control Bus | | Nominal: `24.0 VDC` |
| Pump 1 / 2 / 3 Full-Load Current (A) | | Expected: `~8.5 A` |
| `SET P 3.0` → `P 3.00` & EEPROM Persist | | |
| Low-Water / Wire-Break Stop `< 2 s` & Alarm | | |
| 3-Pump Alternation & `> 2 s` / `>= 60 s` Timing | | |

Commissioned by: ______________________  Client Acceptance: ______________________  Date: ____________
