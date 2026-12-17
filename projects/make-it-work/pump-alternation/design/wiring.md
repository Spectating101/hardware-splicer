# Power & Control Wiring Specification

## 1. Supply & Protection Architecture

- **Mains Feed**: 220 V three-phase 60 Hz (3P3W, Taiwan factory supply), protected upstream at 50 A.
- **Main Breaker (`Q0`)**: 3P 40 A Curve C MCB (`BREAKER_3P_40A`, CHINT `NB1-63 3P C40`). Steady 3-pump load is `3 × 8.5 A = 25.5 A` (`63.8%` of 40 A rating, strictly below 80%).
- **Control Breaker (`Q4`)**: 2P 10 A Curve C MCB (`BREAKER_2P_10A`, CHINT `NB1-63 2P C10`), tapped from `L1_BUS` and `L2_BUS` (220 V line-to-line).
- **24 VDC Power Supply (`U1`)**: Mean Well `NDR-120-24` (`PSU_24V_5A`), input `220 VAC` across `L1/L2`, output `+24V` (`P24`) and `0V` (`V0`). Total steady 24 VDC load is `< 0.8 A` (16% of 5 A rating).
- **Motor Branches (`N = 1, 2, 3`)**:
  - `MPCB` (`Q1..Q3`): 3P 6–10 A motor-protective circuit breaker (`MPCB_3P_10A`, CHINT `NS2-25 6-10A`, dial set to `8.5 A`) with side auxiliary NO+NC contact block (`NS2-AU11`, NO terminals mapped to `x1-x2`).
  - `Contactor` (`KM1..KM3`): 3P AC-3 12 A 24 VDC coil (`CONTACTOR_24VDC_12A`, CHINT `NC1-1210Z 24V`).
  - `Flyback Diode` (`D1..D3`): `1N4007` wired directly across each contactor coil (`A1`/`qN` = cathode, `A2`/`V0` = anode).

---

## 2. Internal Power Wiring (Main Bus & Motor Feeders)

| Circuit | From | To | Wire Gauge / Color |
| :--- | :--- | :--- | :--- |
| Mains Input | `TB1-L1, L2, L3` | `Q0` line (`1, 3, 5`) | 8.0 mm² (8 AWG) R/S/T (Red/White/Black) |
| Protective Earth | `TB1-PE` | `PE` Copper Bar & Enclosure Door/Plate | 5.5 mm² (10 AWG) Green/Yellow |
| Main Bus | `Q0` load (`2, 4, 6`) | `Q1, Q2, Q3` line (`1, 3, 5`) | 8.0 mm² (8 AWG) busbar / wire |
| Control Primary | `L1_BUS, L2_BUS` | `Q4` (`1, 3`) -> `U1` (`L, N`) | 1.5 mm² (16 AWG) Black / White |
| Pump 1 Power | `Q1` (`2, 4, 6`) -> `KM1` (`1, 3, 5` -> `2, 4, 6`) | `TB1-M1U, M1V, M1W` | 2.0 mm² (14 AWG) R/S/T |
| Pump 2 Power | `Q2` (`2, 4, 6`) -> `KM2` (`1, 3, 5` -> `2, 4, 6`) | `TB1-M2U, M2V, M2W` | 2.0 mm² (14 AWG) R/S/T |
| Pump 3 Power | `Q3` (`2, 4, 6`) -> `KM3` (`1, 3, 5` -> `2, 4, 6`) | `TB1-M3U, M3V, M3W` | 2.0 mm² (14 AWG) R/S/T |

---

## 3. Control & PLC I/O Wiring (`Controllino MINI`, 24 VDC)

All control wiring uses 0.75 mm² (18 AWG) stranded copper with insulated bootlace ferrules (`P24` = Red/Brown, `V0` = Blue).

| Signal | Net / Function | PLC Screw Terminal (Arduino Pin) | Field / Panel Connection |
| :--- | :--- | :--- | :--- |
| PLC Supply | `P24` / `V0` | `+24V` / `GND` | From `U1` (`+V`, `-V`) |
| Pump 1 Output | `q1` (24 V high-side) | `D0` (`4`) | To `KM1` coil `A1` (`A2` to `V0`; `D1` cathode to `A1`, anode to `A2`) |
| Pump 2 Output | `q2` (24 V high-side) | `D1` (`5`) | To `KM2` coil `A1` (`A2` to `V0`; `D2` cathode to `A1`, anode to `A2`) |
| Pump 3 Output | `q3` (24 V high-side) | `D2` (`6`) | To `KM3` coil `A1` (`A2` to `V0`; `D3` cathode to `A1`, anode to `A2`) |
| Alarm Output | `alarm` (24 V high-side) | `D3` (`7`) | To Door Alarm Lamp/Buzzer `H_ALM` (`+`), `H_ALM` (`-`) to `V0` |
| Power Indicator | `P24` continuous | — | `P24` -> Door Power Lamp `H_PWR` (`+`), `H_PWR` (`-`) to `V0` |
| Pump 1 Healthy | `h1` (24 V = closed) | `IN1` (`3`) | `P24` -> `Q1` aux `13` (`x1`) -> `14` (`x2`) -> `IN1` (+ 100 kΩ pull-down to `V0`) |
| Pump 2 Healthy | `h2` (24 V = closed) | `A1` (`15`) | `P24` -> `Q2` aux `13` (`x1`) -> `14` (`x2`) -> `A1` (+ 100 kΩ pull-down to `V0`) |
| Pump 3 Healthy | `h3` (24 V = closed) | `A2` (`16`) | `P24` -> `Q3` aux `13` (`x1`) -> `14` (`x2`) -> `A2` (+ 100 kΩ pull-down to `V0`) |
| Tank Level | `level` (24 V = OK) | `IN0` (`2`) | `P24` -> `TB2-1` -> Supply float switch -> `TB2-2` -> `IN0` |
| Header Pressure | `pressure` (`0.96–4.80 V` at `A0`) | `A0` (`A0`) | `P24` -> `TB2-3` -> Sensor (`+`); Sensor (`-`) -> `TB2-4` -> `240 Ω` 0.1% 0.6 W shunt (`CMF55240R00BHEB`) -> `V0` (`GND`); top of shunt wired directly to `A0` (`0.96 V` at 0 bar, `0.64 V/bar`, `0 V` on broken wire; read against Controllino MINI 24 V `26.4 V` full scale) |

---

## 4. Terminal Block Lists (`TB1` Power, `TB2` Field Control)

### `TB1` — Power Terminal Block (600 V, 50 A rated)

| Terminal | Designation | Site Connection |
| :--- | :--- | :--- |
| `TB1-1` | `L1` | Upstream 50 A 220 V 3Φ Phase R |
| `TB1-2` | `L2` | Upstream 50 A 220 V 3Φ Phase S |
| `TB1-3` | `L3` | Upstream 50 A 220 V 3Φ Phase T |
| `TB1-4` | `PE` | Plant Protective Earth |
| `TB1-5..7` | `M1U, M1V, M1W` | Pump 1 Motor (2.2 kW 220 V 3Φ) + PE to PE bar |
| `TB1-8..10` | `M2U, M2V, M2W` | Pump 2 Motor (2.2 kW 220 V 3Φ) + PE to PE bar |
| `TB1-11..13` | `M3U, M3V, M3W` | Pump 3 Motor (2.2 kW 220 V 3Φ) + PE to PE bar |

### `TB2` — Field Control & Sensor Terminal Block (300 V, 15 A rated)

| Terminal | Designation | Site Connection |
| :--- | :--- | :--- |
| `TB2-1` | `LVL_COM (+24V)` | Supply tank float switch common |
| `TB2-2` | `LVL_IN` | Supply tank float switch NO return (closed = water present) |
| `TB2-3` | `PT_+24V` | Pressure transmitter loop `+` (Red/Brown) |
| `TB2-4` | `PT_4-20mA` | Pressure transmitter loop `-` (Black/Blue) |
| `TB2-5` | `SHIELD` | Pressure transmitter cable shield (single-point earth at panel PE bar) |

---

## 5. On-Site Connections Summary

1. **Mains & Motors**: Land incoming 220 V 3-phase feed on `TB1-1..4` and the three pump motor cables (plus ground conductors) on `TB1-5..13` and `PE` bar. Verify phase rotation on each pump during commissioning.
2. **Supply Tank Float Switch**: Connect the dry-contact float switch (closed when water is above low-level cutoff, open on low water) across `TB2-1` and `TB2-2` using 2-core 0.75 mm² cable.
3. **Pressure Transmitter**: Mount the `0–6 bar` `4–20 mA` transmitter on the common discharge header (downstream of check valves, near the 100 L pressure tank) with a G1/4" isolation valve. Wire using 2-core shielded twisted-pair cable to `TB2-3` (`+`), `TB2-4` (`-`), and `TB2-5` (`shield`).
