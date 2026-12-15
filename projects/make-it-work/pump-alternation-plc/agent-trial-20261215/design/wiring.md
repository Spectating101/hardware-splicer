# Panel Power, Control Wiring, and Terminal Schedule

## 1. Supply & Grounding Overview

- **Incoming Mains**: `220 VAC`, 3-phase, 60 Hz (`L1, L2, L3, PE`), fed from the client's upstream `50 A` feeder breaker.
- **Main Panel Disconnect**: `CB_MAIN` (`Shihlin BHA33 3P C40`, `BREAKER_3P_40A`). Steady 3-pump load is `~25.5 A` (`64%` of the `40 A` rating).
- **Control Supply**: Tapped from the load side of `CB_MAIN` (`L1_B, L2_B`) through `CB_CTRL` (`Shihlin BHA32 2P C10`, `BREAKER_2P_10A`) so switching off `CB_MAIN` isolates the entire panel:
  - Feeds `PSU_24V` (`MEAN WELL NDR-120-24`, `PSU_24V_5A`, `220 VAC -> 24 VDC / 5 A`).
  - Feeds the PLC's own `100–240 VAC` power input (`L`, `N`, `PE` on `DVP20EX200R`).
- **24 VDC PELV Distribution**:
  - `+24 VDC` (`P24`) and `0 VDC` (`V0`) bus terminals.
  - `V0` is bonded to `PE` at the earth bus (`R_PELV` / copper earth link) per IEC 60204-1 PELV practice.

## 2. Three-Phase Motor Power Wiring (`electrical/pumps.cir`)

All three motor branches are wired in parallel from the load side of `CB_MAIN` (`L1_B, L2_B, L3_B`), using `2.0 mm²` heat-resistant copper wire (`600 V` PVC/XLPE) for each `10 A` motor branch circuit and `8.0 mm²` copper wire for the main `40 A` feeder:

| Pump | MPCB (`MPCB_3P_10A`, `MR-32S 10A`, dial set `8.5 A`) | Contactor (`CONTACTOR_24VDC_12A`, `S-P11`) | Field Motor Terminals |
| :--- | :--- | :--- | :--- |
| Pump 1 | `L1_B, L2_B, L3_B` -> `MPCB1` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM1` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M1U, M1V, M1W, PE1` |
| Pump 2 | `L1_B, L2_B, L3_B` -> `MPCB2` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM2` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M2U, M2V, M2W, PE2` |
| Pump 3 | `L1_B, L2_B, L3_B` -> `MPCB3` (`1/L1, 3/L2, 5/L3` -> `2/T1, 4/T2, 6/T3`) | `KM3` (`1/L1..5/L3` -> `2/T1..6/T3`) | `TB-PWR`: `M3U, M3V, M3W, PE3` |

### Fault & Short-Circuit Selectivity Note (Important for Client Maintenance)

- **Locked Rotor / Overload (~51 A)**: `MPCB1–MPCB3` (`MR-32S 10 A` set to `8.5 A`) trip within `~7 s`, opening their main poles and auxiliary contact (`h1–h3 -> 0 V`) while `CB_MAIN` (`40 A`) stays closed and the other two pumps keep running.
- **Bolted Short Circuit at Motor Terminals**: Miniature breakers and MPCBs have **only partial magnetic selectivity** under a high-current bolted short circuit. When a phase-to-phase short occurs at a pump's terminals, fault current clears in `< 0.1 s`, and **`CB_MAIN` (40 A) may trip simultaneously with the faulted pump's `MPCB`**. Before resetting `CB_MAIN`, check which `MPCB` tripped, inspect the motor/cable for shorts, and isolate the faulted branch.

## 3. 24 VDC Control, I/O & Sensor Wiring

Use `0.75 mm²` stranded copper wire inside the panel for all 24 VDC control and I/O wiring.

- **PLC Input Common**: `DVP20EX200R` terminal `S/S` -> `V0` (`0 VDC`, Source Mode: inputs active at `+24 VDC`).
- **MPCB Healthy Inputs (`%IX0.0–%IX0.2`)**:
  - `P24` -> `MPCB1` `MR-AN-11` NO aux (`13`) -> (`14`) -> PLC `X0` (`h1`).
  - `P24` -> `MPCB2` `MR-AN-11` NO aux (`13`) -> (`14`) -> PLC `X1` (`h2`).
  - `P24` -> `MPCB3` `MR-AN-11` NO aux (`13`) -> (`14`) -> PLC `X2` (`h3`).
- **Supply Tank Float Switch (`%IX0.3`)**:
  - `P24` -> `TB-CTRL:4` (`LS+`) -> field float switch `LS1` (`Radar ST-75`, NO contact closed on adequate water) -> `TB-CTRL:5` (`LS-`) -> PLC `X3`.
- **PLC Output Common & Coils (`%QX0.0–%QX0.3`)**:
  - `P24` -> PLC `C0` (common for `Y0–Y3`).
  - PLC `Y0` (`q1`) -> `KM1` coil `A1`; `KM1` coil `A2` -> `V0`. Install `D1` (`1N4007`) across `KM1` coil (cathode to `A1`/`q1`, anode to `A2`/`V0`).
  - PLC `Y1` (`q2`) -> `KM2` coil `A1`; `KM2` coil `A2` -> `V0`. Install `D2` (`1N4007`) across `KM2` coil.
  - PLC `Y2` (`q3`) -> `KM3` coil `A1`; `KM3` coil `A2` -> `V0`. Install `D3` (`1N4007`) across `KM3` coil.
  - PLC `Y3` -> door fault lamp `H1` (`Tend TN2P7RL`, `+` terminal); `H1` (`-` terminal) -> `V0`.
- **4–20 mA Pressure Transmitter (`%IW0`)**:
  - Install `250 Ω 0.1%` precision burden resistor (`Yageo MFR-50FTE52-250R`) directly across `DVP20EX200R` terminals `V0+` and `VI0-` (`I0+` left unconnected).
  - Jumper `VI0-` to `V0` (`0 VDC`).
  - Wire `P24` -> `TB-CTRL:1` (`PT+`) and `TB-CTRL:2` (`PT-`) -> PLC `V0+` (shielded 2-core instrumentation cable; drain wire to `TB-CTRL:3` `SHD` -> `PE` bar and PLC `FE` terminal, earthed at panel end only).
- **HMI Operator Panel (`DOP-103BQ`)**:
  - Power: `P24` -> `DC+`, `V0` -> `DC-`, `PE` -> `FG` on rear power terminal block, routed through door hinge slack loop.
  - Comms: `DOP-103BQ` `COM2` DB9 (`Pin 4 D+`, `Pin 9 D-`, `Pin 5 GND`) -> `DVP20EX200R` `COM2` (`D+`, `D-`, `SG`) via shielded twisted pair.

## 4. Field Connection Terminal Block List

### Power Terminal Block (`TB-PWR`, DIN-rail 45 A / 600 V)

| Terminal | Panel Side | Site Connection | Cable Recommendation |
| :--- | :--- | :--- | :--- |
| `TB-PWR:L1, L2, L3` | `CB_MAIN` line terminals | Incoming `220 VAC 3Φ` from `50 A` feeder | `8.0 mm²` Cu |
| `TB-PWR:PE` | Main Earth Bus Bar | Incoming protective earth & pump frames | `8.0 mm²` Cu green/yellow |
| `TB-PWR:M1U, M1V, M1W, PE1` | `KM1` load side + Earth | Pump 1 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` 4-core Cu |
| `TB-PWR:M2U, M2V, M2W, PE2` | `KM2` load side + Earth | Pump 2 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` 4-core Cu |
| `TB-PWR:M3U, M3V, M3W, PE3` | `KM3` load side + Earth | Pump 3 motor (`2.2 kW, 220 V 3Φ`) | `2.0 mm²` 4-core Cu |

### Control & Sensor Terminal Block (`TB-CTRL`, DIN-rail 15 A / 300 V)

| Terminal | Panel Side | Site Connection | Cable Recommendation |
| :--- | :--- | :--- | :--- |
| `TB-CTRL:1` (`PT+`) | `P24` (`+24 VDC`) | Pressure transmitter `PT1` (`FOTEK PRA-10`) supply (`+`) | `0.75 mm²` shielded twisted pair |
| `TB-CTRL:2` (`PT-`) | PLC `V0+` (with `250 Ω` to `VI0-`/`V0`) | Pressure transmitter `PT1` return (`-`) | `0.75 mm²` shielded twisted pair |
| `TB-CTRL:3` (`SHD`) | Panel `PE` Earth Bar & PLC `FE` | `PT1` cable shield (earthed at panel end only) | Drain wire |
| `TB-CTRL:4` (`LS+`) | `P24` (`+24 VDC`) | Supply tank float switch `LS1` (`Radar ST-75`) common | `0.75 mm²` 2-core cable |
| `TB-CTRL:5` (`LS-`) | PLC `X3` (`%IX0.3`) | Supply tank float switch `LS1` NO contact (closed when full) | `0.75 mm²` 2-core cable |
