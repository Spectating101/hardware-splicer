# Control Panel Wiring & System Integration (`wiring.md`)

## 1. Power Distribution (220 VAC 3-Phase 60 Hz, 3W+PE)

Incoming mains feed from the client's upstream **50 A 3-pole breaker** enters terminal block **X1 (L1, L2, L3, PE)** via bottom cable gland (`M32`):

| Circuit | Breaker / Protection | Contactor | Load | Steady Current | Cable Size |
|---|---|---|---|---|---|
| **Main Incoming** | `Q1`: 3P 40 A Curve C MCB (`BHA33C40`) | — | Main distribution bus (`BUS1, BUS2, BUS3`) | ~15.8 A / ph (<= 80% of 40 A) | 8.0 mm² XLPE |
| **DC Rectifier** | `Q2`: 3P 32 A Curve C MCB (`BHA33C32`) | `K1`: 3P 50 A, 24 VDC coil (`SD-P50NDS DC24V`) | 5 kW DC Rectifier (`R1, R2, R3` on `X1`) | ~14.0 A / ph | 5.5 mm² XLPE |
| **Electrolyte Pump** | `Q3`: 3P 2.5–4 A MPCB (`MR-32S-4` + `MR-AN-11` 1NO+1NC) | `K2`: 3P 12 A, 24 VDC coil (`SD-P11 DC24V`) | 0.4 kW 3-phase KOH pump (`P1, P2, P3` on `X1`) | ~1.6 A / ph | 2.0 mm² XLPE |
| **Control 24 VDC PSU** | `Q4`: 2P 10 A Curve C MCB (`BHA32C10`) across `BUS1–BUS2` | — | `PS1`: Mean Well `NDR-120-24` (24 VDC, 5 A) | ~0.3–0.6 A AC | 2.0 mm² PVC |
| **Enclosure Fan** | Fused / 24 VDC branch from `P24` | — | Sunon `EEC0252B1-000U-A99` 120 mm 24 VDC fan w/ `LFGH120` louver filter | ~0.15 A DC | 0.75 mm² PVC |

- **Grounding (PE & PELV):** All incoming PE, enclosure door/backplate grounding braids, rectifier PE, pump PE, and cable shields terminate at the `DK2.5N-PE` / enclosure `PE` ground terminals. `PS1` 0 V (`V0`) is bonded to `PE` via a reference link (or 100 kΩ bleed in simulation) for noise immunity and personnel safety.

---

## 2. Hardware Safety & Control Interlock Wiring (24 VDC)

Hardwired safety cuts power to the DC rectifier (`K1`) in **< 10 ms** without relying on controller software:

1. **Emergency Stop & Master Latching Reset Circuit (`ESTOP` & `RESET`):**
   - `P24` (`+24 VDC`) -> Panel door mushroom E-stop NC contact (`X2-1 / X2-2`, `estop_a - estop_b`, `TN2BKR-1B`) -> parallel branch of door `RESET` NO pushbutton (`rst_a - rst_b`, via steering diode `D_RST_ESTOP`) and `K_ESTOP` NO seal-in contact -> **`K_ESTOP`** safety relay coil (`Omron G2R-1-SN DC24`) -> `V0` (`0 VDC`).
   - Pressing `RESET` latches `K_ESTOP` onto the `estop_latch` 24 VDC bus. Pressing E-stop drops `K_ESTOP` immediately (`< 10 ms`), cutting both `K1` (rectifier) and `K2` (pump) unconditionally; releasing E-stop keeps `K1` and `K2` OFF until `RESET` is deliberately pressed.
2. **Rectifier Latched Hard-Safety Chain (`h2ok`, `TSW1`, `K_R_SAFE`, `K_EN_R`):**
   - `estop_latch` -> Enclosure H2 detector alarm relay NC contact (`X2-3 / X2-4`, `h2ok_a - h2ok_b`, closed when `< 25% LEL`) -> Stack 85 °C NC Ex db eb IIC T6 Gb safety thermostat (`X2-5 / X2-6`, `JUMO exTHERM-AT 60003367`, 1000 mm capillary bulb on stack outlet) -> rectifier permissive node `r_safe_perm`.
   - `rst_b` drives **`K_RST_R`** (`Omron G2R-1-SN DC24`), which connects `r_safe_perm` to `r_safe_latch` **only** when E-stop, H2 detector, and `TSW1` are all closed. **`K_R_SAFE`** (`Omron G2R-1-SN DC24`) seals `r_safe_latch` to `r_safe_perm`.
   - PLC digital output `D22` (`rectifier_enable`, 24 VDC) drives interposing relay **`K_EN_R`** (`Omron G2R-1-SN DC24`, 15 mA coil), which switches `r_safe_latch` to `K1` contactor coil (`A1–A2`, 200 mA) -> `V0`.
   - Any of **E-stop pressed**, **H2 > 25% LEL**, or **Stack > 85 °C** drops `K_R_SAFE` unconditionally (`< 10 ms`) and latches `K1` OFF—even after the H2 detector contact recloses or `TSW1` cools and recloses—until `RESET` is deliberately pressed.
3. **Electrolyte Pump Chain (`en_pump`):**
   - PLC digital output `D25` (`circulation_pump`, 24 VDC) -> interposing relay **`K_EN_P`** (`Omron G2R-1-SN DC24`, 15 mA coil) -> `V0`.
   - `estop_latch` -> `K_EN_P` NO contact -> `Q3` MPCB auxiliary NO contact (`MR-AN-11`) -> `K2` contactor coil (`A1–A2`, 126 mA) -> `V0`.
   - Pump trips automatically if E-stop is pressed or motor overload (`Q3`) trips, while remaining able to circulate during a stack over-temperature trip.
4. **Suppression & Anti-Float:**
   - Every 24 VDC inductive coil (`K1`, `K2`, `K_ESTOP`, `K_RST_R`, `K_R_SAFE`, `K_EN_R`, `K_EN_P`, and field solenoid valves) is fitted with a reverse-biased `1N4007` flyback diode (`V0` anode to `+` cathode), plus steering diode `D_RST_ESTOP` (`1N4007`) on the `K_ESTOP` reset path.
   - High-impedance 100 kΩ pulldown resistors to `V0` are fitted on control/safety nodes (`en_rect`, `en_pump`, `estop_b`, `rst_b`, `estop_latch`, `h2ok_b`, `r_safe_perm`, `r_safe_latch`, `pump_s1`) so open contacts cleanly pull to 0 V.

---

## 3. Signal Conditioning (4–20 mA Inputs & 0–10 V Output)

- **4–20 mA Analog Transmitters (`A0`–`A6`):**
  - Transmitters are loop-powered from `P24` (`+24 VDC`) through field terminal `X3`.
  - Each signal return passes through a **250 Ω 0.1% precision shunt resistor** (`PTF56250R00BYBF`) to `V0`, producing **1.00 V at 4 mA** and **5.00 V at 20 mA** directly into the ATmega2560 analog pin (`A0..A6`).
- **PWM-to-0–10 VDC Analog Outputs (`D5`–`D8` -> `HIC PWM-V4`):**
  - `D5`–`D8` (`analogWrite`, 490 Hz PWM, 0–100% duty) feed the 4-channel **PWM-to-0–10 V converter (`HIC PWM-V4`, 10 Hz–3 kHz)** inside the panel, producing smooth **0–10 VDC** analog control signals at `X3-15..22`:
    - `CH1`: `D5` (`current_setpoint`) -> `X3-15/16` -> Rectifier `0–10 V IN` (`0–200 A`)
    - `CH2`: `D6` (`h2_outlet`) -> `X3-17/18` -> H2 outlet regulating valve `0–10 V IN`
    - `CH3`: `D7` (`h2_vent`) -> `X3-19/20` -> H2 safe-vent regulating valve `0–10 V IN`
    - `CH4`: `D8` (`o2_vent`) -> `X3-21/22` -> O2 safe-vent regulating valve `0–10 V IN`

---

## 4. PLC I/O List (ATmega2560 / Arduino Mega Pin Map)

### Outputs (24 VDC / PWM -> 0–10 V)
| Mega Pin | Signal Name | Type | Panel / Field Destination | Range / Action |
|---|---|---|---|---|
| `D5` | `current_setpoint` | PWM -> 0–10 V (`HIC PWM-V4` CH1) | `X3-15/16` -> Rectifier `0-10 V IN` | 0–100% duty -> 0–10 V -> 0–200 A |
| `D6` | `h2_outlet` | PWM -> 0–10 V (`HIC PWM-V4` CH2) | `X3-17/18` -> H2 outlet regulating valve | 0–100% duty -> 0–10 V (holds 8 ± 0.5 bar) |
| `D7` | `h2_vent` | PWM -> 0–10 V (`HIC PWM-V4` CH3) | `X3-19/20` -> H2 safe-vent regulating valve | 0–100% duty -> 0–10 V (diff-P trim & depress) |
| `D8` | `o2_vent` | PWM -> 0–10 V (`HIC PWM-V4` CH4) | `X3-21/22` -> O2 safe-vent regulating valve | 0–100% duty -> 0–10 V (tracks H2 ± 0.3 bar) |
| `D9` | `cooling_valve` | Digital 24 V (ON/OFF) | `X3-23/24` -> Cooling water solenoid valve | ON `>= 70 °C`, OFF `<= 66 °C`, `>= 12.5 s` dwell (`<= 5` ops/min) |
| `D22` | `rectifier_enable` | Digital 24 V | Safety chain -> `K1` coil | `HIGH` = enable rectifier |
| `D23` | `makeup_pump` | Digital 24 V | `X3-25/26` -> DI water dosing pump | `HIGH` = pump ON (max 55 s/run) |
| `D24` | `alarm` | Digital 24 V | Panel red beacon/buzzer + `X3-27/28` | `HIGH` = fault alarm active |
| `D25` | `circulation_pump` | Digital 24 V | `K_EN_P` -> `Q3.Aux` -> `K2` coil | `HIGH` = electrolyte pump ON |
| `D27` | `n2_purge` | Digital 24 V | `X3-29/30` -> Nitrogen purge solenoid valve | `HIGH` = N2 purge open (pre-start / post-stop) |

### Inputs (1–5 V Shunt / 24 V Digital)
| Mega Pin | Signal Name | Type | Field Sensor (`X3`) | Engineering Range |
|---|---|---|---|---|
| `A0` | `temperature` | 4–20 mA / 250 Ω | `X3-1/2` -> Stack TT | 0–100 °C (1–5 V) |
| `A1` | `h2_pressure` | 4–20 mA / 250 Ω | `X3-3/4` -> H2 Separator PT | 0–16 bar(g) (1–5 V) |
| `A2` | `o2_pressure` | 4–20 mA / 250 Ω | `X3-5/6` -> O2 Separator PT | 0–16 bar(g) (1–5 V) |
| `A3` | `level` | 4–20 mA / 250 Ω | `X3-7/8` -> H2 Separator LT | 0–100 % (1–5 V) |
| `A4` | `concentration` | 4–20 mA / 250 Ω | `X3-9/10` -> KOH Conductivity CT | 20–40 wt% (1–5 V) |
| `A5` | `h2_detector` | 4–20 mA / 250 Ω | `X3-11/12` -> Enclosure H2 LEL | 0–100 % LEL (1–5 V) |
| `A6` | `hto` | 4–20 mA / 250 Ω | `X3-31/32` -> O2 Gas HTO Analyzer | 0–4.0 vol% H2 in O2 (1–5 V) |
| `D26` | `low_low_level` | Digital 24 V | `X3-13/14` -> Float switch LSLL | `HIGH` = above 25%, `LOW` = <= 25% |
| `D28` | `flow_ok` | Digital 24 V | `X3-33/34` -> KOH Circulation Flow Switch | `HIGH` = flow OK, `LOW` = no flow |
| `D29` | `start_button` | Digital 24 V | Door `START` NO pushbutton (`TN2BFG-1A`) | `HIGH` = pressed (debounced rising edge) |
| `D30` | `stop_button` | Digital 24 V | Door `STOP` NC pushbutton (`TN2BFR-1B`) | `HIGH` = idle closed, `LOW` = pressed/open |

---

## 5. Terminal Strip Summary

- **`X1` (Power Terminals, `DK10N` / `PE`):**
  - `X1-1..4`: Mains `L1, L2, L3, PE` (from client 50 A feeder)
  - `X1-5..8`: Rectifier `R1, R2, R3, PE` (from `K1` load side)
  - `X1-9..12`: Electrolyte Pump `P1, P2, P3, PE` (from `K2` load side)
- **`X2` (24 VDC & Safety Interlock Terminals, `DK2.5N`):**
  - `X2-1..2`: Door E-stop NC loop (`estop_a, estop_b`) and `RESET` NO loop (`rst_a, rst_b`)
  - `X2-3..4`: Skid H2 detector dry NC alarm relay (`h2ok_a, h2ok_b`, opens > 25% LEL)
  - `X2-5..6`: Skid stack 85 °C NC Ex db eb IIC T6 Gb capillary thermostat (`TSW1`, `JUMO 60003367`, probe on stack manifold)
  - `X2-7..10`: Auxiliary `P24` / `V0` sensor power bus
- **`X3` (Analog, Valve & Pump Field I/O Terminals, `DK2.5N`):**
  - `X3-1..12, X3-31..32`: Seven 4–20 mA transmitter pairs (`TT, PT_H2, PT_O2, LT, CT, H2_LEL, HTO`)
  - `X3-13..14, X3-33..34`: Low-low float switch `LSLL` and circulation flow switch `flow_ok`
  - `X3-15..16`: Rectifier `0–10 V` setpoint (`+ / -`)
  - `X3-17..30`: Solenoid valves (`H2_OUT, H2_VENT, O2_VENT, COOL, N2_PURGE`), `MAKEUP_PUMP`, and remote `ALARM`

---

## 6. Installation Area, Skid-Mounted vs. Panel-Mounted Scope

- **Panel Area Classification (`safe`):** The control panel MUST stand in the **non-hazardous safe area**, at least **`4.0 m` outside the electrolyser skid perimeter** and **`5.0 m` from every H2/O2 vent and 10 bar relief outlet** (well outside the `3.0 m` Zone 2 hydrogen hazardous envelope per IEC 60079-10-1 / CNS 3376-10-1). Because the panel uses a **ventilated steel enclosure** (`NSYCRN65250P` with 120 mm fan `EEC0252B1-000U-A99` and `LFGH120` IP54 louver filter) and standard non-Ex switchgear/relays/PLC, it carries a permanent safe-area warning nameplate and must **never** be mounted inside the hydrogen hazardous area.
- **On-Site Assurance & Hazardous-Area Boundary (`>= 4.0 m` skid / `>= 5.0 m` vents):** Before energising `Q1` or `Q4`, the client's site safety/electrical engineer must measure and sign off the `>= 4.0 m` skid separation and `>= 5.0 m` vent/relief separation (or vapour-tight control-room wall separation) in `test_procedure.md` Section 1. All field cables crossing between the safe-area panel (`X1–X3`) and the hazardous skid area must pass through sealed conduits/cable-gland barriers so H2 cannot migrate into the panel. 4–20 mA loops have ~7 V compliance headroom (supporting > 100 m of 0.75–1.5 mm² shielded twisted pair), while 5.5 mm² rectifier and 2.0 mm² pump feeders keep voltage drop < 0.25% at the 4–5 m+ field run.
- **Inside Panel / Door (Safe Area, Supplied by Us):** Enclosure, `Q1–Q4`, `K1–K2`, `PS1`, `K_ESTOP`, `K_RST_R`, `K_R_SAFE`, `K_EN_R/P`, `HIC PWM-V4`, 250 Ω shunts, ATmega2560 PLC, door E-stop/lamps/buttons (Start/Stop/Reset), fan, `X1–X3` terminals, plus loose-supplied Ex-certified `TSW1` (`JUMO 60003367`, `II 2G Ex db eb IIC T6 Gb`, 85 °C NC capillary thermostat) for mounting on the skid stack manifold.
- **On Client's Skid (Hydrogen Hazardous Area, Client-Supplied, Wired to `X1–X3`):** 12-cell alkaline stack, 5 kW rectifier, 0.4 kW pump, 5 solenoid valves (including N2 purge), DI water dosing pump, 7 transmitters (4–20 mA including HTO), low-low float switch, circulation flow switch, skid enclosure H2 detector (4–20 mA + NC relay), and 10 bar mechanical relief valves.
