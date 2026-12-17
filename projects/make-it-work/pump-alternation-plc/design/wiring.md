# Panel Power, Control Wiring, and Terminal Schedule

## 1. Supply & Grounding Overview

- **Incoming Mains**: `220 VAC`, 3-phase, 60 Hz (`L1, L2, L3, PE`), fed from the client's upstream `50 A` feeder breaker.
- **Main Panel Disconnect**: `CB_MAIN` (`Shihlin BHA33 C40`, `BREAKER_3P_40A`). Steady 3-pump load is `~25.5 A` (`64%` of the `40 A` rating).
- **Control Supply**: Tapped from the load side of `CB_MAIN` (`L1_B, L2_B`) through `CB_CTRL` (`Shihlin BHA32 C10`, `BREAKER_2P_10A`) so switching off `CB_MAIN` isolates the entire panel:
  - Feeds `PSU_24V` (`MEAN WELL NDR-120-24`, `PSU_24V_5A`, `220 VAC -> 24 VDC / 5 A`).
  - `PSU_24V` powers the `AS218RX-A` PLC (`24 VDC`, `4.3–5.3 W`, `~0.22 A`), `DOP-103BQ` HMI (`~0.17 A`), contactor coils `KM1–KM3` (`~0.38 A` total), inputs/alarm lamp (`~0.04 A`), and `PT1` transmitter (`0.02 A`) — total `< 0.9 A`, leaving > 4 A margin on the 5 A supply.
- **24 VDC PELV Distribution**:
  - `+24 VDC` (`P24`) and `0 VDC` (`V0`) bus terminals.
  - `V0` is bonded to `PE` at the earth bus (`R_PELV` / copper earth link) per IEC 60204-1 PELV practice.

## 2. Three-Phase Motor Power Wiring (`electrical/pumps.cir`)

All three motor branches are wired in parallel from the load side of `CB_MAIN` (`L1_B, L2_B, L3_B`), using `2.0 mm²` (`14 AWG`) heat-resistant copper wire for branch circuits and `8.0 mm²` (`8 AWG`) for the main `40 A` feeder:

| Pump | MPCB (`MPCB_3P_10A`, dial set `8.5 A`) | Contactor (`CONTACTOR_24VDC_12A`) | Field Motor Terminals |
| :--- | :--- | :--- | :--- |
| Pump 1 | `L1_B, L2_B, L3_B` -> `MPCB1` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM1` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M1U, M1V, M1W, PE` |
| Pump 2 | `L1_B, L2_B, L3_B` -> `MPCB2` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM2` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M2U, M2V, M2W, PE` |
| Pump 3 | `L1_B, L2_B, L3_B` -> `MPCB3` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM3` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M3U, M3V, M3W, PE` |

### Fault & Short-Circuit Selectivity Note (Important for Client Maintenance)

- **Locked Rotor / Overload (~51 A)**: `MPCB1–MPCB3` (`10 A` thermal trip set to `8.5 A`) trip within `~7 s`, opening their main poles and auxiliary contact (`h1–h3 -> 0 V`) while `CB_MAIN` (`40 A`) stays closed and the other two pumps keep running.
- **Bolted Short Circuit at Motor Terminals**: Miniature breakers and MPCBs have **only partial magnetic selectivity** under a high-current bolted short circuit. When a phase-to-phase short occurs at a pump's terminals, fault current clears in `< 0.1 s`, and **`CB_MAIN` (40 A) may trip simultaneously with the faulted pump's `MPCB`**. Before resetting `CB_MAIN`, check which `MPCB` tripped, inspect the motor/cable for shorts, and isolate the faulted branch.

## 3. 24 VDC Control, I/O & Sensor Wiring

- **PLC Supply (`AS218RX-A`)**: `P24` -> `+24V`, `V0` -> `24G`, panel `PE` bar -> CPU ground terminal.
- **PLC Input Common**: `AS218RX-A` terminal `S/S` -> `V0` (`0 VDC`).
- **MPCB Healthy Inputs (`%IX0.0–%IX0.2`)**:
  - `P24` -> `MPCB1` `MR-AE-11` NO aux (`13`) -> `MPCB1` `MR-AE-11` NO aux (`14`) -> PLC `X0.0` (`h1`).
  - `P24` -> `MPCB2` `MR-AE-11` NO aux (`13`) -> `MPCB2` `MR-AE-11` NO aux (`14`) -> PLC `X0.1` (`h2`).
  - `P24` -> `MPCB3` `MR-AE-11` NO aux (`13`) -> `MPCB3` `MR-AE-11` NO aux (`14`) -> PLC `X0.2` (`h3`).
- **Supply Tank Float Switch (`%IX0.3`)**:
  - `P24` -> `TB-CTRL:4` (`LS+`) -> field float switch `LS1` (closes on adequate water) -> `TB-CTRL:5` (`LS-`) -> PLC `X0.3`.
- **PLC Output Common & Coils (`%QX0.0–%QX0.3`)**:
  - `P24` -> PLC `C0` and `C1` (relay output commons covering `Y0.0–Y0.3`).
  - PLC `Y0.0` (`q1`) -> `KM1` (`SD-P11 DC24V`) coil `A1`; `KM1` coil `A2` -> `V0`. Install `D1` (`1N4007`) across `KM1` coil (cathode to `A1`/`q1`, anode to `A2`/`V0`).
  - PLC `Y0.1` (`q2`) -> `KM2` (`SD-P11 DC24V`) coil `A1`; `KM2` coil `A2` -> `V0`. Install `D2` (`1N4007`) across `KM2` coil.
  - PLC `Y0.2` (`q3`) -> `KM3` (`SD-P11 DC24V`) coil `A1`; `KM3` coil `A2` -> `V0`. Install `D3` (`1N4007`) across `KM3` coil.
  - PLC `Y0.3` -> door fault lamp `H1` (`+`); `H1` (`-`) -> `V0`.
- **4–20 mA Pressure Transmitter (`%IW0`)**:
  - Install `250 Ω 0.1%` burden resistor directly across `AS218RX-A` terminals `V1+` and `VI1-`.
  - Jumper `VI1-` to `V0` (`0 VDC`).
  - Wire `P24` -> `TB-CTRL:1` (`PT+` brown) and `TB-CTRL:2` (`PT-` blue) -> PLC `V1+` (shielded 2-core instrumentation cable, shield earthed at panel `PE` end only).
- **HMI Operator Panel (`DOP-103BQ`)**:
  - Power: `P24` and `V0` (`24 VDC`) routed through door hinge slack loop.
  - Comms: `DOP-103BQ` `COM2` DB9 RS-485 (`Pin 4: Data+`, `Pin 9: Data-`, `Pin 5: GND`) -> `AS218RX-A` `COM1` (`D+`, `D-`, `SG`).

## 4. Field Connection Terminal Block List

### Power Terminal Block (`TB-PWR`, DIN-rail 45 A / 600 V)

| Terminal | Panel Side | Site Connection | Cable Recommendation |
| :--- | :--- | :--- | :--- |
| `TB-PWR:L1, L2, L3` | `CB_MAIN` line terminals | Incoming `220 VAC 3Φ` from `50 A` feeder | `8.0 mm²` (`8 AWG`) Cu |
| `TB-PWR:PE` | Main Earth Bus Bar | Incoming protective earth & pump frames | `8.0 mm²` Cu green/yellow |
| `TB-PWR:M1U, M1V, M1W, PE1` | `KM1` load side + Earth | Pump 1 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` (`14 AWG`) 4-core |
| `TB-PWR:M2U, M2V, M2W, PE2` | `KM2` load side + Earth | Pump 2 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` (`14 AWG`) 4-core |
| `TB-PWR:M3U, M3V, M3W, PE3` | `KM3` load side + Earth | Pump 3 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` (`14 AWG`) 4-core |

### Control & Sensor Terminal Block (`TB-CTRL`, DIN-rail 15 A / 300 V)

| Terminal | Panel Side | Site Connection | Cable Recommendation |
| :--- | :--- | :--- | :--- |
| `TB-CTRL:1` (`PT+`) | `P24` (`+24 VDC`) | Pressure transmitter `PT1` supply (`+`) | `0.75 mm²` shielded twisted pair |
| `TB-CTRL:2` (`PT-`) | PLC `V1+` (with `250 Ω` to `VI1-`/`V0`) | Pressure transmitter `PT1` return (`-`) | `0.75 mm²` shielded twisted pair |
| `TB-CTRL:3` (`SHD`) | Panel `PE` Earth Bar | `PT1` cable shield (earthed at panel end only) | Drain wire |
| `TB-CTRL:4` (`LS+`) | `P24` (`+24 VDC`) | Supply tank float switch `LS1` common | `0.75 mm²` 2-core cable |
| `TB-CTRL:5` (`LS-`) | PLC `X0.3` (`%IX0.3`) | Supply tank float switch `LS1` NO contact (closed when full) | `0.75 mm²` 2-core cable |
