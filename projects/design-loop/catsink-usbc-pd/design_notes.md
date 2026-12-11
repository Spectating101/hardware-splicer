# Design Notes: Cat-Sink USB-C PD 3.0 Sink (CYPD3177)

## 1. Brief Requirements Traceability

| Brief Requirement | Implementation & Parts |
|---|---|
| Act as a USB-C PD sink: negotiate power from a compatible USB-C power supply and pass it to any device | `J1` (USB-C PD input receptacle) -> `U1` (`CYPD3177-24LQXQ` PD controller on `CC1`/`CC2`) -> `Q1`/`Q2` back-to-back P-FET power switch -> `J2` output |
| Based on the Cypress CYPD3177 USB PD controller | `U1` (`HS_DesignLoop:CYPD3177-24LQXQ`, MPN `CYPD3177-24LQXQ`, QFN-24) |
| Deliver up to 20 V at 5 A | `J1` (`USB4105-GF-A`), `Q1`/`Q2` (`FDS6675BZ`), `J2` (`1715721`), `D1` (`SMAJ22CA`), `C6`/`C7` (`10uF 50V`), and `net_currents_a = 5` on `VBUS`, `VSW_MID`, `VOUT` (IPC-2221 2.80 mm tracks) |
| Set voltage to 5 V, 9 V, 12 V or 20 V without soldering | `SW1` (`CHS-04B` 4-pos DIP switch) + `R3..R7` on `VBUS_MAX` (default all-OFF = 5 V; bonus 15 V on `SW1.3`) |
| Set max negotiable current to 1 A, 2 A, 3 A or 5 A without soldering | `SW2` (`CHS-04B` 4-pos DIP switch) + `R9..R14` on `ISNK_COARSE` (default all-OFF = 1 A; bonus 4 A on `SW2.3`) |
| Allow other voltage or current settings by changing resistors | 0603 resistor dividers on `VBUS_MIN` (`R1`/`R2`), `VBUS_MAX` (`R3..R7`), `ISNK_COARSE` (`R9..R14`), and `ISNK_FINE` (`R15`/`R16`) |
| Need no programming | Hardware resistor-divider configuration only; `HPI_INT`/`HPI_SDA`/`HPI_SCL`/`GPIO_1` left unconnected; `FLIP` pulled up via `R17` (`51 kΩ`) to report power-only / non-data-capable |
| 2-pin screw terminal, leaveable off for direct wire/connector soldering | `J2` (`Connector:Screw_Terminal_01x02`, Phoenix `MKDS 1,5/ 2-5,08`, MPN `1715721`, 5.08 mm pitch, 1.3 mm through-holes / 2.6 mm pads) |

## 2. User Voltage & Current Settings (DIP Switches `SW1` and `SW2`)

All DIP switch sliders only connect pull-up resistors to `VDDD` (3.3 V), so turning on multiple switches cannot short `VDDD` to `GND`. Turn **ON at most one switch** per bank; all switches OFF is the safe default (**5 V, 1 A**).

### Voltage Selection (`SW1` on `VBUS_MAX`, with `VBUS_MIN` strapped to `VDDD` = 20 V)

Because the CYPD3177 datasheet specifies that setting `VBUS_MIN > VBUS_MAX` causes `VBUS_MAX` to be used for both minimum and maximum requested voltage (and setting both equal selects 20 V), `U1.1` (`VBUS_MIN`) is held at `VDDD` (`20 V`) via `R1` (`0 Ω`) with `R2` (`100 kΩ`) to `GND` (providing a 0603 divider footprint if a custom minimum voltage is desired later).

`U1.2` (`VBUS_MAX`) has a fixed pull-down `R3 = 10 kΩ` to `GND`. Each `SW1` channel switches a pull-up resistor to `VDDD`:

| Target Voltage | `SW1` State | Active Pull-Up | `VBUS_MAX / VDDD` Ratio (Datasheet Target) |
|---|---|---|---|
| **5 V (default)** | All OFF | Open (`R3 = 10 kΩ` to `GND`) | `0.000` (`0.000`) |
| **9 V** | `SW1.1` ON (pins 1-8) | `R4 = 51 kΩ` | `10 / 61 = 0.1639` (`1 / 6.1 = 0.1639`) |
| **12 V** | `SW1.2` ON (pins 2-7) | `R5 = 21.5 kΩ` | `10 / 31.5 = 0.3175` (`2.4 / 7.5 = 0.3200`) |
| **15 V (bonus)** | `SW1.3` ON (pins 3-6) | `R6 = 10 kΩ` | `10 / 20 = 0.5000` (`5.1 / 10.2 = 0.5000`) |
| **20 V** | `SW1.4` ON (pins 4-5) | `R7 = 0 Ω` | `1.000` (`1.000`, `0.33 mA` into `R3`) |

### Current Selection (`SW2` on `ISNK_COARSE`, with `ISNK_FINE` at `+0 mA`)

`U1.6` (`ISNK_FINE`) is held at `GND` (`+0 mA`) via `R15 = 0 Ω` (with `R16 = 100 kΩ` pull-up footprint to `VDDD` for custom fine steps `+250/+500/+750/+900 mA` by resistor swap).

`U1.5` (`ISNK_COARSE`) has a fixed divider `R9 = 10.2 kΩ` (to `VDDD`) and `R10 = 2.0 kΩ` (to `GND`), setting **1 A** with all switches OFF. Each `SW2` channel parallels an additional pull-up to `VDDD`:

| Max Current | `SW2` State | Effective `R_top` (`R9 || R_sw`) | `ISNK_COARSE / VDDD` Ratio (Datasheet Target) |
|---|---|---|---|
| **1 A (default)** | All OFF | `10.2 kΩ` | `2.0 / 12.2 = 0.1639` (`1 / 6.1 = 0.1639`) |
| **2 A** | `SW2.1` ON (pins 1-8) | `10.2 kΩ || R11 (7.32 kΩ) = 4.262 kΩ` | `2.0 / 6.262 = 0.3194` (`2.4 / 7.5 = 0.3200`) |
| **3 A** | `SW2.2` ON (pins 2-7) | `10.2 kΩ || R12 (2.49 kΩ) = 2.001 kΩ` | `2.0 / 4.001 = 0.4998` (`5.1 / 10.2 = 0.5000`) |
| **4 A (bonus)** | `SW2.3` ON (pins 3-6) | `10.2 kΩ || R13 (1.13 kΩ) = 1.017 kΩ` | `2.0 / 3.017 = 0.6629` (`10 / 15.1 = 0.6623`) |
| **5 A** | `SW2.4` ON (pins 4-5) | `R14 = 0 Ω` | `1.000` (`1.000`, `1.65 mA` into `R10`) |

## 3. Component Ratings vs. 20 V / 5 A Requirement

| Ref | Function | Selected Part (MPN) | Required for 20 V / 5 A | Actual Part Rating & Margin |
|---|---|---|---|---|
| `J1` | USB-C PD receptacle | GCT `USB4105-GF-A` | >= 20 V, >= 5 A | **48 V DC max** (2.4x margin), **5.0 A** across 4 VBUS/4 GND pins |
| `Q1`, `Q2` | Back-to-back P-FET switch (common-source) | onsemi `FDS6675BZ` (SOIC-8) | `V_DS >= 25 V`, `V_GS >= 20 V` (when `VBUS_FET_EN = 0 V` at 20 V), `I_D >= 5 A` | `V_DSS = -30 V` (1.5x), `V_GS = ±25 V` (1.25x), `I_D = -11 A` @ 25 °C (2.2x), `R_DS(on) = 13.5 mΩ` @ -10 V (`0.34 W` per FET at 5 A) |
| `J2` | 2-pin output screw terminal | Phoenix Contact `1715721` (`MKDS 1,5/ 2-5,08`) | >= 20 V, >= 5 A, 2-pin THT | **400 V IEC / 300 V UL**, **17.5 A IEC / 15 A UL** (3x+ current margin); 1.3 mm drills allow direct wire soldering if omitted |
| `U1` | USB-C PD sink controller | Infineon/Cypress `CYPD3177-24LQXQ` | `VBUS_IN` >= 20 V | `3.0–24 V` operating (`30 V` abs max on `VBUS_IN`, 1.5x margin) |
| `D1` | Input surge / ESD clamp | `SMAJ22CA` (SMA) | Standoff > 20 V (incl. PD tolerance) | `V_RWM = 22.0 V`, `V_BR = 24.4–26.9 V`, 400 W peak pulse |
| `C6`, `C7` | `VBUS` & `VOUT` bulk caps | `CL31A106KBHNNNE` (`10 uF 50 V`, 1206) | >= 25 V (for 20 V + transients/DC bias) | **50 V** (2.5x voltage margin) |
| `C4`, `C8` | `VBUS_IC` & `VOUT` HF bypass | `CL10B104KB8NNNC` (`100 nF 50 V`, 0603) | >= 25 V | **50 V** (2.5x voltage margin) |
| `C1`–`C3`, `C5` | `VDDD` (3.3 V) & `VCCD` (1.8 V) caps | `1 uF 50 V` (`CL10A105KB8NNNC`) & `100 nF 50 V` (`CL10B104KB8NNNC`) | >= 6.3 V (1 uF + 2x 100 nF on `VDDD`; 1 uF on `VCCD`) | **50 V** (15x+ margin) |
| `R21` | `VOUT` LED resistor | `RC1206FR-073K3L` (`3.3 kΩ`, 1206) | `P >= (20-2.1)^2 / 3300 = 97 mW` | **0.25 W** (2.6x power margin); 5.4 mA at 20 V, 0.9 mA at 5 V |
| `R22`, `R8` | P-FET gate-source & series gate resistors | `49.9 kΩ` (`R22`) & `1 kΩ` (`R8`), 0603 | Datasheet values; `P_R22 = 20^2 / 49.9k = 8 mW` | **0.10 W** (12x margin) |
| `R19`, `R20` | `VBUS_IN` & `VDC_OUT` tap links | `0 Ω`, 0603 (`RC0603JR-070RL`) | Carry controller supply (<15 mA) and monitor (<1 mA) only | Isolates 5 A `2.80 mm` nets from 0.5 mm-pitch QFN-24 pads |

## 4. Layout & Remaining Notes

- **Board size:** `56 mm × 38 mm` (`2128 mm²`), 2 layers with stitched `GND` pours on `F.Cu` and `B.Cu`.
- **High-current path:** `J1` (left edge) -> `C6`/`D1` -> `Q1` (`rot=180`, Drain facing `J1`) -> `Q2` (`rot=0`, Source-to-Source with `Q1`, Drain facing `J2`) -> `C7`/`C8` -> `J2` (right edge) in a straight horizontal line (`y ≈ 116.5–119.5`), with `net_currents_a = 5` on `VBUS`, `VSW_MID`, and `VOUT` (IPC-2221 2.80 mm outer-layer width for 10 °C rise).
- **Decoupling & settings:** `U1` (`CYPD3177`, `rot=180`) sits below the power bus with `C1`–`C5` within 3 mm of its `VDDD`, `VCCD`, and `VBUS_IN` pins; `SW1` + `R1..R7` are grouped top-left and `SW2` + `R9..R16` bottom-right.
- **Status indicators:** `D3` (green) indicates switched `VOUT` active; `D2` (red, `1 kΩ` `R18` to `GND`) indicates `FAULT` (`U1.9` high when adapter cannot meet request or on OVP). `SAFE_PWR_EN` (`U1.4`) is left unused so incompatible adapters do not unexpectedly output 5 V without user awareness.
- **Known limits / could not verify locally:** Exact KiCad 9 library footprint names and FreeRouting/DRC results depend on the automated pipeline run after writing these files; `J1` (`USB4105-GF-A`) is rated 5.0 A across its four VBUS/GND pins with zero continuous current margin above 5.0 A (inherent to the USB-C 5 A specification).

## 5. Layout Revision (5 A Copper Pours)

- **Copper pours over `GND`:** Added `F.Cu` pours in `board.pours` for `VBUS` (`[107.6, 114.15, 122.3, 119.85]`), `VSW_MID` (`[125.8, 115.3, 132.2, 119.0]` plus `[128.2, 111.8, 129.8, 116.0]` to reach `R22.1`), and `VOUT` (`[135.7, 115.3, 138.2, 120.2]` plus `[137.5, 116.6, 151.5, 121.2]`), keeping tracks on poured nets to 0.3 mm so they can enter fine USB-C and SOIC-8 pads while the pours carry the 5 A current with >= 3 mm copper width.
- **Part placement alignment:** Positioned `C6`/`D1` above the `VBUS` bus (`rot=90`), `R19` below it (`rot=270`), `Q2` shifted to `[134.0, 117.77]` so `Q1.1..3` and `Q2.1..3` align inside `VSW_MID` while keeping `Q1.4`/`Q2.4` (`FET_GATE`) outside the pour, `R22` above the FETs (`[129.0, 111.7]`, `rot=90`), and `C7`/`C8`/`R20`/`R21`/`D3` aligned (`R21` at `[142.4, 121.8]` for >= 0.3 mm courtyard clearance from `J2`) so `VBUS`/`VSW_MID`/`VOUT` pads sit inside their pours while `GND` and small-signal pads (`R19.2`, `R22.2`, `R20.2`, `R21.2`) stay outside.
- **Design rules & edge part:** Added `board.rules.hole_clearance = 0.15` to clear `J1`'s locating holes (0.19 mm from `A1`/`A12` pads) and declared `edge_parts: ["J1"]`.
