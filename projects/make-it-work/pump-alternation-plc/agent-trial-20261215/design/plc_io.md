# PLC I/O & Register Map (`Delta DVP20EX200R`)

Controller: **Delta DVP20EX200R** (`delta_dvp20ex200r`)  
Programming Software: **Delta ISPSoft** (IEC 61131-3 SFC — Sequential Function Chart, `plc/main.st`)

## 1. Digital Inputs (`24 VDC`, Source Mode: `S/S` wired to `0 V`, `+24 VDC` switched to inputs)

| IEC Address | PLC Terminal | Variable in `main.st` | Signal & Device | Active State |
| :--- | :--- | :--- | :--- | :--- |
| `%IX0.0` | `X0` | `healthy_1_in` | Pump 1 MPCB (`MPCB1`, `MR-32S` + `MR-AN-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.1` | `X1` | `healthy_2_in` | Pump 2 MPCB (`MPCB2`, `MR-32S` + `MR-AN-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.2` | `X2` | `healthy_3_in` | Pump 3 MPCB (`MPCB3`, `MR-32S` + `MR-AN-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.3` | `X3` | `level_in` | Supply tank float switch (`LS1`, `Radar ST-75`) NO contact | `TRUE` (24 V) = water OK; `FALSE` (0 V) = low water |
| — | `X4–X7` | *(spare)* | Unassigned | — |

## 2. Digital Outputs (`Relay`, `C0` common wired to `+24 VDC`)

| IEC Address | PLC Terminal | Variable in `main.st` | Device Driven | Active State |
| :--- | :--- | :--- | :--- | :--- |
| `%QX0.0` | `Y0` | `pump_1_out` | Pump 1 contactor coil `KM1` (`S-P11`, 24 VDC) | `TRUE` = contactor closed (Pump 1 ON) |
| `%QX0.1` | `Y1` | `pump_2_out` | Pump 2 contactor coil `KM2` (`S-P11`, 24 VDC) | `TRUE` = contactor closed (Pump 2 ON) |
| `%QX0.2` | `Y2` | `pump_3_out` | Pump 3 contactor coil `KM3` (`S-P11`, 24 VDC) | `TRUE` = contactor closed (Pump 3 ON) |
| `%QX0.3` | `Y3` | `alarm_out` | Panel door fault lamp `H1` (`Tend TN2P7RL`, 24 VDC) | `TRUE` = fault present (trip, low water, or sensor fault) |
| — | `Y4–Y5` | *(spare)* | Unassigned | — |

## 3. Analog Inputs (`-10 V to +10 V` = `-2000 to +2000` counts)

| IEC Address | PLC Channel / Register | Variable in `main.st` | Connected Device | Scaling |
| :--- | :--- | :--- | :--- | :--- |
| `%IW0` | `AD0` (`V0+` / `VI0-`, `FE` shield), register `D1110` | `pressure_raw` | Header pressure transmitter `PT1` (`FOTEK PRA-10`, 4–20 mA, 0–10 bar) with 250 Ω 0.1% resistor across `V0+` and `VI0-` (`I0+` left unconnected) | `1.00 V` (0 bar) = `200` counts; `5.00 V` (10 bar) = `1000` counts (`80` counts/bar). `< 180` counts (`< 3.6 mA`) = broken wire / low fail; `> 1025` counts (`> 20.5 mA`) = high fail (22 mA = `5.50 V` = `1100` counts). |
| — | `AD1–AD3` (`D1111–D1113`) | *(spare)* | Unassigned | — |

## 4. Memory Words (Latched / Retentive Across Power Cuts)

| IEC Address | Delta ISPSoft Latched Register | Variable in `main.st` | Purpose | Units / Range |
| :--- | :--- | :--- | :--- | :--- |
| `%MW408` | `D408` (latched block `D408–D599`) | `hmi_set_p` | Set pressure written by HMI (`DOP-103BQ`) | Centibar (`200–450` = `2.0–4.5 bar`; `0` on first boot = use default `400`) |
| `%MW409` | `D409` (latched block `D408–D599`) | `hmi_use_p` | Active clamped set pressure read back by HMI | Centibar (`200–450`; default `400` = `4.0 bar`) |

## 5. Required ISPSoft Configuration Settings

1. **Cyclic Task**:
   - Name: `main_task`, Type: Cyclic, Interval: `T#20ms`, Priority: `0`, assigned to `main` (`PROGRAM inst WITH main_task : main`).
2. **Analog Input Mode & Averaging** (default or set via `M1002` first-scan flag in hardware/init):
   - Set `D1115 = H0000` (all built-in analog channels `AD0–AD3` in **Voltage Mode** `-10 V to +10 V`, range `-2000 to +2000`, matching the external 250 Ω burden resistor on `V0+`/`VI0-`).
   - Keep `D1062 = K2` (default 2-sample averaging on `AD0–AD3`, giving 40 ms smoothing with negligible lag).
3. **Latched (Retentive) Memory Range**:
   - On the `DVP20EX200R`, the latched area is fixed (`D408–D599` and `D2000–D3919` are hardware-latched across power loss, whereas `D0–D407` are general non-latched registers and the latched area cannot be modified). Therefore `plc/main.st` and `machine.json` address `%MW408` (`D408`) and `%MW409` (`D409`) directly so the client's set pressure persists across power cuts.
4. **HMI Communication (`COM2` RS-485)**:
   - Port: PLC `COM2` (`D+`, `D-`, `SG`) <-> `DOP-103BQ` `COM2` (DB9 Pin 4 `D+`, Pin 9 `D-`, Pin 5 `GND`, RS-485 2-wire), Modbus RTU Slave, `9600/8/E/1`, Station `1`.
   - HMI numeric input tag mapped to `D408` (`%MW408`); HMI read-only display tag mapped to `D409` (`%MW409`).
5. **PLC Power Supply**:
   - `DVP20EX200R` AC supply terminals `L` and `N` connect to the `220 VAC` control supply downstream of `CB_CTRL` (`L1_C` / `L2_C`), with `PE` connected to the panel earth bar.
