# Control Panel Wiring & System Integration (`wiring.md`)

## 1. Power Distribution (220 VAC 3-Phase 60 Hz, 3W+PE)

Incoming mains feed from the client's upstream **50 A 3-pole breaker** enters terminal block **X1 (L1, L2, L3, PE)** via bottom cable gland (`M32`):

| Circuit | Breaker / Protection | Contactor | Load | Steady Current | Cable Size |
|---|---|---|---|---|---|
| **Main Incoming** | `Q1`: 3P 40 A Curve C MCB (`BH-D6 3P 40A`) | — | Main distribution bus (`BUS1, BUS2, BUS3`) | ~15.8 A / ph (<= 80% of 40 A) | 8.0 mm² XLPE |
| **DC Rectifier** | `Q2`: 3P 32 A Curve C MCB (`BH-D6 3P 32A`) | `K1`: 3P 50 A, 24 VDC coil (`S-P50T DC24V`) | 5 kW DC Rectifier (`R1, R2, R3` on `X1`) | ~14.0 A / ph | 5.5 mm² XLPE |
| **Electrolyte Pump** | `Q3`: 3P 2.5–4 A MPCB (`MS-P11 4A` + `MS-AX11` 1NO) | `K2`: 3P 12 A, 24 VDC coil (`S-P12T DC24V`) | 0.4 kW 3-phase KOH pump (`P1, P2, P3` on `X1`) | ~1.6 A / ph | 2.0 mm² XLPE |
| **Control 24 VDC PSU** | `Q4`: 2P 10 A Curve C MCB (`BH-D6 2P 10A`) across `BUS1–BUS2` | — | `PS1`: Mean Well `NDR-120-24` (24 VDC, 5 A) | ~0.3–0.6 A AC | 2.0 mm² PVC |
| **Enclosure Fan** | Fused / 24 VDC branch from `P24` | — | Sunon 120 mm 24 VDC louver fan | ~0.15 A DC | 0.75 mm² PVC |

- **Grounding (PE & PELV):** All incoming PE, enclosure door/backplate grounding braids, rectifier PE, pump PE, and cable shields terminate at the `PE` copper ground bar. `PS1` 0 V (`V0`) is bonded to `PE` via a reference link (or 100 kΩ bleed in simulation) for noise immunity and personnel safety.

---

## 2. Hardware Safety & Control Interlock Wiring (24 VDC)

Hardwired safety cuts power to the DC rectifier (`K1`) in **< 10 ms** without relying on controller software:

1. **Emergency Stop Circuit (`ESTOP`):**
   - `P24` (`+24 VDC`) -> Panel door mushroom E-stop NC contact (`X2-1 / X2-2`, `TBND-M22-ER`) -> parallel coils of safety relays **`K_ESTOP_R`** and **`K_ESTOP_P`** (`Omron MY2N-GS DC24`) -> `V0` (`0 VDC`).
   - Pressing E-stop de-energizes both safety relays immediately, opening `K_ESTOP_R` (cuts `K1` rectifier contactor) and `K_ESTOP_P` (cuts `K2` pump contactor).
2. **Rectifier Hard-Safety Chain (`en_rect`):**
   - PLC digital output `D22` (`rectifier_enable`, 24 VDC) -> Enclosure H2 detector alarm relay NC contact (`X2-3 / X2-4`, closed when `< 25% LEL`) -> Stack 85 °C bimetal NC thermostat (`X2-5 / X2-6`, `Sensata / Airpax 1NT01L-7940`, mounted on stack outlet) -> interposing relay **`K_EN_R`** (`Omron MY2N-GS DC24`, 15 mA coil) -> `V0`.
   - `P24` (`+24 VDC`) -> `K_ESTOP_R` NO contact -> `K_EN_R` NO contact -> `K1` contactor coil (`A1–A2`, 200 mA) -> `V0`.
   - Any of **E-stop pressed**, **H2 > 25% LEL**, or **Stack > 85 °C** opens the circuit and drops `K1` unconditionally.
3. **Electrolyte Pump Chain (`en_pump`):**
   - PLC digital output `D25` (`pump_enable`, 24 VDC) -> interposing relay **`K_EN_P`** (`Omron MY2N-GS DC24`, 15 mA coil) -> `V0`.
   - `P24` (`+24 VDC`) -> `K_ESTOP_P` NO contact -> `K_EN_P` NO contact -> `Q3` MPCB auxiliary NO contact (`MS-AX11`) -> `K2` contactor coil (`A1–A2`, 126 mA) -> `V0`.
   - Pump trips automatically if E-stop is pressed or motor overload (`Q3`) trips.
4. **Suppression & Anti-Float:**
   - Every 24 VDC inductive coil (`K1`, `K2`, `K_ESTOP_R`, `K_ESTOP_P`, `K_EN_R`, `K_EN_P`, and field solenoid valves) is fitted with a reverse-biased `1N4007` flyback diode (`V0` anode to `+` cathode).
   - High-impedance 100 kΩ pulldown resistors to `V0` are fitted on control/safety nodes (`en_rect`, `en_pump`, `h2ok_b`, `en_r_cp`, `estop_r_no`, `estop_p_no`, `pump_s1`) so open contacts cleanly pull to 0 V.

---

## 3. Signal Conditioning (4–20 mA Inputs & 0–10 V Output)

- **4–20 mA Analog Transmitters (`A0`–`A5`):**
  - Transmitters are loop-powered from `P24` (`+24 VDC`) through field terminal `X3`.
  - Each signal return passes through a **250 Ω 0.1% precision shunt resistor** (`PTF56250R00BYBF`) to `V0`, producing **1.00 V at 4 mA** and **5.00 V at 20 mA** directly into the ATmega2560 analog pin (`A0..A5`).
- **Rectifier Current Setpoint (`D5` -> 0–10 VDC):**
  - `D5` (`analogWrite`, 490 Hz PWM, 0–100% duty) feeds the DIN-rail **PWM-to-0-10 V isolated conditioner (`SG-3016-PWM10V`)**, producing a smooth, filtered **0–10 VDC** analog control signal at `X3-15 / X3-16` for 0–200 A on the DC rectifier.

---

## 4. PLC I/O List (ATmega2560 / Arduino Mega Pin Map)

### Outputs (24 VDC / PWM)
| Mega Pin | Signal Name | Type | Panel / Field Destination | Range / Action |
|---|---|---|---|---|
| `D5` | `current_setpoint` | PWM (490 Hz) | `SG-3016` -> `X3-15/16` -> Rectifier `0-10 V IN` | 0–100% duty -> 0–10 V -> 0–200 A |
| `D6` | `h2_outlet` | PWM (490 Hz) | `X3-17/18` -> H2 outlet solenoid valve | 0–100% duty (holds 8 ± 0.5 bar) |
| `D7` | `h2_vent` | PWM (490 Hz) | `X3-19/20` -> H2 safe-vent solenoid valve | 0–100% duty (diff-P trim & depress) |
| `D8` | `o2_vent` | PWM (490 Hz) | `X3-21/22` -> O2 safe-vent solenoid valve | 0–100% duty (tracks H2 ± 0.3 bar) |
| `D9` | `cooling_valve` | PWM (490 Hz) | `X3-23/24` -> Cooling water solenoid valve | 0–100% duty (holds stack 55–80 °C) |
| `D22` | `rectifier_enable` | Digital 24 V | Safety chain -> `K1` coil | `HIGH` = enable rectifier |
| `D23` | `makeup_pump` | Digital 24 V | `X3-25/26` -> DI water dosing pump | `HIGH` = pump ON (max 55 s/run) |
| `D24` | `alarm` | Digital 24 V | Panel red beacon/buzzer + `X3-27/28` | `HIGH` = fault alarm active |
| `D25` | `pump_enable` | Digital 24 V | `K_ESTOP_P` -> `Q3.Aux` -> `K2` coil | `HIGH` = electrolyte pump ON |

### Inputs (1–5 V Shunt / 24 V Digital)
| Mega Pin | Signal Name | Type | Field Sensor (`X3`) | Engineering Range |
|---|---|---|---|---|
| `A0` | `temperature` | 4–20 mA / 250 Ω | `X3-1/2` -> Stack TT | 0–100 °C (1–5 V) |
| `A1` | `h2_pressure` | 4–20 mA / 250 Ω | `X3-3/4` -> H2 Separator PT | 0–16 bar(g) (1–5 V) |
| `A2` | `o2_pressure` | 4–20 mA / 250 Ω | `X3-5/6` -> O2 Separator PT | 0–16 bar(g) (1–5 V) |
| `A3` | `level` | 4–20 mA / 250 Ω | `X3-7/8` -> H2 Separator LT | 0–100 % (1–5 V) |
| `A4` | `concentration` | 4–20 mA / 250 Ω | `X3-9/10` -> KOH Conductivity CT | 20–40 wt% (1–5 V) |
| `A5` | `h2_detector` | 4–20 mA / 250 Ω | `X3-11/12` -> Enclosure H2 LEL | 0–100 % LEL (1–5 V) |
| `D26` | `low_low_level` | Digital 24 V | `X3-13/14` -> Float switch LSLL | `HIGH` = above 25%, `LOW` = <= 25% |

---

## 5. Terminal Strip Summary

- **`X1` (Power Terminals, `DK10N` / `PE`):**
  - `X1-1..4`: Mains `L1, L2, L3, PE` (from client 50 A feeder)
  - `X1-5..8`: Rectifier `R1, R2, R3, PE` (from `K1` load side)
  - `X1-9..12`: Electrolyte Pump `P1, P2, P3, PE` (from `K2` load side)
- **`X2` (24 VDC & Safety Interlock Terminals, `DK2.5N`):**
  - `X2-1..2`: Door E-stop NC loop (`estop_a, estop_b`)
  - `X2-3..4`: Skid H2 detector dry NC alarm relay (`h2ok_a, h2ok_b`, opens > 25% LEL)
  - `X2-5..6`: Skid stack 85 °C NC bimetal thermostat (`TSW1`, mounted on stack manifold)
  - `X2-7..10`: Auxiliary `P24` / `V0` sensor power bus
- **`X3` (Analog, Valve & Pump Field I/O Terminals, `DK2.5N`):**
  - `X3-1..12`: Six 4–20 mA transmitter pairs (`TT, PT_H2, PT_O2, LT, CT, H2_LEL`)
  - `X3-13..14`: Low-low float switch `LSLL`
  - `X3-15..16`: Rectifier `0–10 V` setpoint (`+ / -`)
  - `X3-17..28`: Solenoid valves (`H2_OUT, H2_VENT, O2_VENT, COOL`), `MAKEUP_PUMP`, and remote `ALARM`

---

## 6. Skid-Mounted vs. Panel-Mounted Scope

- **Inside Panel (Supplied by Us):** Enclosure, `Q1–Q4`, `K1–K2`, `PS1`, `K_ESTOP_R/P`, `K_EN_R/P`, `SG-3016`, 250 Ω shunts, ATmega2560 PLC, door E-stop/lamps/buttons, fan, `X1–X3` terminals, plus loose-supplied `TSW1` (85 °C thermostat) for mounting on the stack.
- **On Client's Skid (Client-Supplied, Wired to `X1–X3`):** 12-cell alkaline stack, 5 kW rectifier, 0.4 kW pump, 4 solenoid valves, DI water dosing pump, 6 transmitters (4–20 mA), low-low float switch, H2 detector (4–20 mA + NC relay), and 10 bar mechanical relief valves.
