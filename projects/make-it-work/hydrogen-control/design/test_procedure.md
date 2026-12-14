# Skid Commissioning & Acceptance Test Procedure (`test_procedure.md`)

## 1. Prerequisites & Safety Checks (Power OFF)

1. Lock out / tag out upstream 50 A 3-phase feeder (`L1, L2, L3`). Verify zero voltage on `X1-1..3`.
2. Visually inspect all panel terminations (`X1, X2, X3`), cable glands, `PE` copper busbar bonding, and `TSW1` mounting on the stack electrolyte outlet manifold.
3. Verify `Q1` (40 A), `Q2` (32 A), `Q3` (4 A MPCB, dial set to pump nameplate FLA ~1.6 A), and `Q4` (10 A) are **OFF**.
4. Verify electrolyte separator is charged with ~30 wt% KOH to 50% level, all mechanical 10 bar relief valves are certified, vent stacks are clear, and H2 outlet check valve orientation is correct.
5. Perform continuity & insulation checks (500 VDC Megger with PLC & transmitters disconnected): phase-to-phase and phase-to-PE `> 10 MΩ`; `PE` to enclosure door/skid frame `< 0.1 Ω`.

---

## 2. Control Power & Hardwired Safety Chain Test (Rectifier & Pump Breakers OFF)

1. Keep `Q2` (Rectifier) and `Q3` (Pump) **OFF**. Close upstream 50 A feeder, `Q1`, and `Q4`.
2. **24 VDC Bus:** Verify `PS1` outputs `24.0 ± 0.5 VDC` across `P24 / V0`; amber `POWER` lamp lights; enclosure louver fan runs.
3. **Serial & EEPROM Persistence:** Connect serial terminal (`9600 baud, 8N1`). Send `GET` and `STATUS`; verify `state=0` (`IDLE`), `alarm=OFF`, and all 6 analog inputs read within expected ambient baseline (`~25 °C, 0 bar, ~50%, ~30 wt%, 0% LEL, LSLL=HIGH`). Send `SET LOAD 75` (confirm `LOAD 75`), cycle `Q4` OFF/ON, send `GET` and verify `LOAD=75.0` persisted. Restore `SET LOAD 100`.
4. **4–20 mA & 0–10 V Calibration:** Verify `1.00–5.00 V` across each 250 Ω shunt (`A0–A5`). Temporarily command test output or verify `SG-3016` outputs `0.00 V` when `D5 = 0%`.
5. **Hardwired Safety Interlocks (Dry Test):**
   - Temporarily jumper `D22` (`en_rect`) to `24 V` with `Q2` still OFF -> verify `K1` pulls in.
   - **Test A (Door E-Stop):** Press door E-stop -> verify `K_ESTOP_R`, `K_ESTOP_P`, and `K1` drop out immediately (`< 0.1 s`). Twist-release E-stop -> `K1` re-energizes.
   - **Test B (H2 Detector Interlock):** Open/simulate `h2ok_a–h2ok_b` fault (`> 25% LEL` relay open) -> verify `K1` drops out in `< 0.1 s`. Restore -> `K1` pulls in.
   - **Test C (Over-Temp Switch):** Heat/open `TSW1` (`> 85 °C`) -> verify `K1` drops out in `< 0.1 s`. Cool below `74 °C` -> `K1` recloses. Remove temporary `D22` jumper.

---

## 3. Wet Commissioning & Closed-Loop Functional Tests

Close `Q3` (Pump) and `Q2` (Rectifier). Ensure enclosure H2 detector is calibrated and cooling/DI water valves are supplied.

1. **Test 1 — Cold Start, Warm-Up, Pressurisation & Normal `STOP`:**
   - Send `SET LOAD 100`, then `START` (verify response `STARTING`, green `RUN` lamp ON, `K2` pump running, `K1` rectifier enabled).
   - Observe current ramps at `<= 2%/s` (`<= 4 A/s`) and caps at `<= 50%` (`<= 100 A`) while stack `< 50 °C`.
   - Confirm `h2_outlet` stays closed until `P_H2 ≈ 8.0 bar`, `o2_vent` holds `|P_H2 - P_O2| <= 0.3 bar`, and once `T > 50.5 °C`, current ramps smoothly to `100%` (`200 A`).
   - Confirm cooling valve regulates stack between `55–80 °C` (target `~68 °C`) and make-up pump cycles between `49.5–53.5%` (`< 60 s` per run) keeping KOH within `28–33 wt%`.
   - Send `STOP` (verify `STOPPING`): confirm current ramps smoothly to `0 A` at `<= 2%/s`, `K1` opens, then H2 and O2 depressurise together at `<= 0.5 bar/s` (`~0.30 bar/s`) with `|P_H2 - P_O2| <= 0.3 bar` down to `< 0.5 bar`.
2. **Test 2 — Load Step Tracking (`100% -> 30% -> 80%`):**
   - Start and stabilize at `100%` (`8 bar`). Send `SET LOAD 30` (verify `LOAD 30`), wait for stabilization; verify current ramp `<= 2%/s`, `P_H2` within `8 ± 0.5 bar`, `|P_H2 - P_O2| <= 0.3 bar`, and stack temperature remains `>= 55 °C`.
   - Send `SET LOAD 80` (verify `LOAD 80`), verify smooth ramp up and steady H2 delivery.
3. **Test 3 — Make-Up Water Failure Simulation:**
   - During steady run, close manual DI water supply isolation valve before the next pump cycle (or while pumping).
   - Verify controller detects stalled/falling level (`< 60 s` pump run), lights `ALARM` within `2 s` of fault detection, and executes ordered shutdown (`ramp to 0 A -> depressurise <= 0.5 bar/s`) well before level reaches the `25%` low-low float switch. Reopen water supply and send `RESET`.
4. **Test 4 — Hydrogen Leak Emergency Trip (`> 25% LEL`):**
   - Apply calibration gas (`> 25% LEL`) to the enclosure H2 detector while running.
   - Verify **both** hardwired relay (`h2ok_a–h2ok_b`) and PLC software cut `K1` rectifier power within `0.1–1.0 s`, close `h2_outlet`, light `ALARM`, and depressurise both sides together at `<= 0.5 bar/s` to `< 0.5 bar`. Purge enclosure, clear gas, send `RESET`.
5. **Test 5 — Cooling Failure Over-Temperature Trip:**
   - During full-load running, close manual cooling water isolation valve and monitor stack temperature.
   - Verify PLC triggers emergency shutdown at `79.0 °C` (before `85 °C`, and backed up by hardwired `TSW1` at `85 °C`), cutting rectifier within `1 s`, lighting `ALARM`, and depressurising safely to `< 0.5 bar`. Reopen cooling, allow cool-down, send `RESET`.

---

## 4. Handover Sign-Off

Record serial logs, thermal equilibrium temperatures, pressure differential margins, and breaker currents (`Q1 <= 32 A` / `80%` rating) in the client commissioning logbook prior to handover.
