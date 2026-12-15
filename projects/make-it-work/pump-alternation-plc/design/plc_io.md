# PLC I/O & Register Map (`Delta AS218RX-A`)

Controller: **Delta AS218RX-A** (`delta_as218rx_a`)  
Programming Software: **Delta ISPSoft** (IEC 61131-3 Structured Text, `plc/main.st`)

## 1. Digital Inputs (`24 VDC`, Sink Mode: `S/S` wired to `0 V`)

| IEC Address | PLC Terminal | Variable in `main.st` | Signal & Device | Active State |
| :--- | :--- | :--- | :--- | :--- |
| `%IX0.0` | `X0.0` | `healthy_1_in` | Pump 1 MPCB (`MPCB1`, `MR-32S` + `MR-AE-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.1` | `X0.1` | `healthy_2_in` | Pump 2 MPCB (`MPCB2`, `MR-32S` + `MR-AE-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.2` | `X0.2` | `healthy_3_in` | Pump 3 MPCB (`MPCB3`, `MR-32S` + `MR-AE-11`) NO aux contact (`13-14`) | `TRUE` (24 V) = healthy/closed; `FALSE` (0 V) = tripped |
| `%IX0.3` | `X0.3` | `level_in` | Supply tank float switch (`LS1`) NO contact | `TRUE` (24 V) = water OK; `FALSE` (0 V) = low water |
| — | `X0.4–X0.7` | *(spare)* | Unassigned | — |

## 2. Digital Outputs (`Relay`, `C0` / `C1` commons wired to `+24 VDC`)

| IEC Address | PLC Terminal | Variable in `main.st` | Device Driven | Active State |
| :--- | :--- | :--- | :--- | :--- |
| `%QX0.0` | `Y0.0` | `pump_1_out` | Pump 1 contactor coil `KM1` (`SD-P11 DC24V`) | `TRUE` = contactor closed (Pump 1 ON) |
| `%QX0.1` | `Y0.1` | `pump_2_out` | Pump 2 contactor coil `KM2` (`SD-P11 DC24V`) | `TRUE` = contactor closed (Pump 2 ON) |
| `%QX0.2` | `Y0.2` | `pump_3_out` | Pump 3 contactor coil `KM3` (`SD-P11 DC24V`) | `TRUE` = contactor closed (Pump 3 ON) |
| `%QX0.3` | `Y0.3` | `alarm_out` | Panel door fault lamp `H1` (`TN2-22DR-24V`, 24 VDC) | `TRUE` = fault present (trip, low water, or sensor fault) |
| — | `Y0.4–Y0.5` | *(spare)* | Unassigned | — |

## 3. Analog Inputs (`-10 V to +10 V` = `-2000 to +2000` counts)

| IEC Address | PLC Channel / Register | Variable in `main.st` | Connected Device | Scaling |
| :--- | :--- | :--- | :--- | :--- |
| `%IW0` | Built-in AD CH1 (`V1+` / `VI1-`), register `SR168` | `pressure_raw` | Header pressure transmitter `PT1` (4–20 mA, 0–10 bar) with 250 Ω 0.1% burden resistor across `V1+` and `VI1-` | `1.00 V` (0 bar) = `200` counts; `5.00 V` (10 bar) = `1000` counts (`80` counts/bar). `< 180` counts (`< 3.6 mA`) = broken wire / low fail; `> 1040` counts (`> 20.8 mA`) = high fail (22 mA = `5.50 V` = `1100` counts). |
| — | Built-in AD CH2 (`SR169`), DA CH1–CH2 (`SR172–SR173`) | *(spare)* | Unassigned | — |

## 4. Memory Words (Latched / Retentive Across Power Cuts)

| IEC Address | Delta ISPSoft Latched Register | Variable in `main.st` | Purpose | Units / Range |
| :--- | :--- | :--- | :--- | :--- |
| `%MW20000` | `D20000` (default latched block `D20000–D23999`) | `hmi_set_p` | Set pressure written by HMI (`DOP-103BQ`) | Centibar (`200–450` = `2.0–4.5 bar`; `0` on first boot = use default `400`) |
| `%MW20001` | `D20001` (default latched block `D20000–D23999`) | `hmi_use_p` | Active clamped set pressure read back by HMI | Centibar (`200–450`; default `400` = `4.0 bar`) |

## 5. Required ISPSoft & HWCONFIG Settings

1. **Program and 20 ms scan**:
   - Load the program from `plc/delta/` (ISPSoft's form of `plc/main.st`: import `globals.csv` into Global Symbols > Main Table, create an ST program, import `locals.csv` into its Local Symbols, paste `body.st`; `plc/delta/notes.md` lists the timer devices and library blocks).
   - The program counts time in 20 ms scans: in `HWCONFIG` -> CPU parameters, enable **Constant Scan Cycle Time** and set **20 ms**. The program's own scan is far shorter, so the CPU waits out each 20 ms.
2. **Analog Input Mode & Averaging (ISPSoft `HWCONFIG` -> Built-in AD/DA)**:
   - Set built-in AD Channel 1 (`SR168`) to **Voltage Mode `-10 V to +10 V`** (range `-2000 to +2000` counts).
   - Keep default 2-sample averaging (`40 ms` smoothing, negligible lag).
3. **Latched (Retentive) Memory Range (ISPSoft `HWCONFIG` -> Latched Memory)**:
   - Keep the AS200 default retentive data register range **`D20000–D23999`**. `plc/main.st` and `machine.json` address `%MW20000` (`D20000`) and `%MW20001` (`D20001`) inside this latched block so the client's set pressure persists across power cuts.
4. **HMI Communication (`COM1` RS-485)**:
   - Port: PLC `COM1` (`D+`, `D-`, `SG`) <-> `DOP-103BQ` `COM2` DB9 RS-485 (`Pin 4: Data+`, `Pin 9: Data-`, `Pin 5: GND`), Modbus RTU Slave (or Delta AS ASCII/RTU), `9600/8/E/1` (or `115200/8/N/1`), Station 1.
   - HMI numeric input tag mapped to `D20000` (`%MW20000`); HMI read-only display tag mapped to `D20001` (`%MW20001`).
5. **PLC Power Supply**:
   - `AS218RX-A` CPU power terminals `+24V` and `24G` connect to the `24 VDC` PELV bus (`P24` and `V0` from `PSU_24V` `NDR-120-24`, `4.3–5.3 W`), with functional earth terminal connected to the panel `PE` bar.
