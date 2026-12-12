# Design Notes: Retro WiFi RS-232 Modem (`retrowifimodem`)

## 1. Brief Requirements Traceability

| Requirement | Part(s) | Implementation |
|---|---|---|
| Bridge RS-232 serial port to WiFi using Wemos D1 mini (ESP8266) | `U1` (`RF_Module:WEMOS_D1_mini`) | Plugged into board sockets (`RF_Module:WEMOS_D1_mini_light`), powered at 5 V on `5V` pin (`U1.9`); `3V3` pin (`U1.8`) left unconnected. |
| Shift between 3.3 V logic and RS-232 levels with MAX3237 | `U4` (`HS_DesignLoop:MAX3237`), `C9`–`C13` | SSOP-28 DCE transceiver powered from dedicated `+3V3` rail with four 100 nF charge-pump capacitors (`C9`–`C12`) and 100 nF bypass (`C13`). |
| All 8 RS-232 signals on a DE-9 female connector | `J2` (`Connector:DE9_Socket_MountingHoles`) | Board-mounted horizontal female DE-9 (`1734354-1`) wired as DCE: drives DCD (1), RxD (2), DSR (6), CTS (8), RI (9); receives TxD (3), DTR (4), RTS (7); GND on 5 & shield. |
| Gate ESP8266 TX through 74HC32 OR gate with boot-high mask GPIO | `U2` (`74xx:74LS32`, value `74HC32`), `R1` | `ESP_TX` (`U1.16`) and `TX_MASK` (`U1.14`, GPIO5/D1 with 10 kΩ pull-up `R1` to `+3V3`) feed `U2` gate 1 (`1A`, `1B` -> `1Y` `RS232_RXD_3V3`). |
| Show 8 RS-232 signals on front-panel LEDs driven by 74HCT245 | `U5` (`74xx:74HC245`, value `74HCT245`), `RN1`, `D1`–`D8` | Powered from `+5V` with `/OE` (`U5.19`) low and `DIR` (`U5.1`) high; `A0..A7` monitor all 8 logic-level RS-232 signals; `B0..B7` sink active-low LEDs `D1`–`D8` via `RN1` (1 kΩ SIP-9). |
| Carry a DFPlayer Mini module with speaker connection | `J3`, `J4` (`Conn_01x08`), `R2`, `C15`, `J5` | Two `PinSocket_1x08_P2.54mm_Vertical` headers spaced 17.78 mm apart; 5 V supply, 1 kΩ series resistor `R2` on `DF_RX`, `DF_TX` to `D6`, `SPK_1`/`SPK_2` to 2-pin header `J5`. |
| 5 V centre-positive barrel jack (2.1 mm / 5.5 mm) | `J1` (`Connector:Barrel_Jack`) | Horizontal 2.1×5.5 mm barrel jack (`PJ-102AH`) on rear edge: pin 1 (centre) -> `+5V`, pin 2 (sleeve) -> `GND`; `C1` (100 µF) + `C2` (100 nF) bulk/HF decoupling. |
| Separate 3.3 V regulator powering MAX3237 and 74HC32 | `U3` (`Regulator_Linear:MCP1700x-330xxTO`), `C3`–`C6` | Dedicated `+3V3` rail (`U3.1=GND, U3.2=+5V, U3.3=+3V3`) for `U4` and `U2` only (never tied to `U1`'s `3V3` pin). |
| Fits Hammond 1593N case with mounting holes for standoffs | `BOARD` (`100 × 60 mm`), `H1`–`H4` | 100 × 60 mm 2-layer PCB with four 3.2 mm M3 mounting holes in the corners. |
| Through-hole parts where practical; MAX3237, 74HC32, 74HCT245 SMD | `U1`–`U5`, `J1`–`J5`, `D1`–`D8`, `RN1`, `R1`–`R2`, `C1`–`C15` | Modules, connectors, LEDs, SIP resistor array, discrete resistors (`R1`–`R2`), bulk/power/module ceramic capacitors (`C1`–`C7`, `C15`), and TO-92 regulator are through-hole; only the 3 specified ICs (`U2`, `U4`, `U5`) and their local SMD bypass/charge-pump caps (`C8`–`C14`) within 3 mm of IC pins are SMD. |

## 2. Key Design Choices & Rationale

### 2.1 Separate 3.3 V Regulator (`U3`)
- **Part:** Microchip `MCP1700-3302E/TO` (TO-92 through-hole LDO, 3.3 V fixed, 250 mA max, 178 mV typical dropout at 250 mA).
- **Load budget:** `MAX3237` (typ. 0.3 mA quiescent, up to ~25–35 mA under active RS-232 line drive) + `74HC32` (< 1 mA) + pull-up `R1` (< 0.4 mA) = < 40 mA total, leaving > 6× current margin and negligible thermal rise (< 10 °C).
- **Isolation:** Powers only `U4` (`MAX3237`), `U2` (`74HC32`), and `R1`; `U1`'s onboard 3.3 V regulator powers the ESP8266 independently from `+5V`.

### 2.2 ESP8266 Boot-Safety & GPIO Assignment
All ESP8266 boot-strap constraints (`GPIO0`/`D3` HIGH, `GPIO2`/`D4` HIGH, `GPIO15`/`D8` LOW) are respected regardless of attached RS-232 equipment:
- **`D1` (`GPIO5`, `U1.14`) -> `TX_MASK`:** Free of boot-strap roles; `R1` (10 kΩ to `+3V3`) holds `TX_MASK` HIGH at boot and during USB programming, which simultaneously holds `U2` (`74HC32` `1B`) HIGH so `ESP_TX OR 1 = 1` (RS-232 idle mark) and holds `U4.~{EN}` (pin 13) HIGH so `MAX3237` receiver outputs (`R1OUT`, `R2OUT`, `R3OUT`) are high-impedance until firmware drives `GPIO5` LOW.
- **MAX3237 Receiver Outputs (`R1OUT`, `R2OUT`, `R3OUT`) on non-boot pins:** `TxD` -> `RX` (`GPIO3`), `RTS` -> `D2` (`GPIO4`), `DTR` -> `D5` (`GPIO14`). Because `U4.~{EN}` is tied to `TX_MASK`, all three receiver outputs are Hi-Z during reset, boot, and USB-serial programming (avoiding contention with the D1 mini's USB-UART TXD on `RX`) and become active once firmware drives `TX_MASK` LOW.
- **MAX3237 Driver Inputs (`T2IN`–`T5IN`) on `D3`, `D4`, `D0`, `D8`:** `CTS` (`D3`/GPIO0), `DSR` (`D4`/GPIO2), `DCD` (`D0`/GPIO16), `RI` (`D8`/GPIO15). Both MAX3237 CMOS inputs (weak ~400 kΩ internal pull-up) and 74HCT245 CMOS inputs (< 1 µA leakage) do not fight the D1 mini's internal 10 kΩ pull-ups on `D3`/`D4` or 10 kΩ pull-down on `D8`.
- **DFPlayer Mini (`D6` / `D7`):** `D7` (`GPIO13`) drives `DF_RX` through `R2` (1 kΩ series resistor for 3.3 V-to-5 V interface protection); `D6` (`GPIO12`) reads `DF_TX`.

| D1 mini Pin | GPIO | Net | Direction | Function |
|---|---|---|---|---|
| `TX` (`U1.16`) | GPIO1 | `ESP_TX` | Out | UART0 TX into 74HC32 `1A` |
| `RX` (`U1.15`) | GPIO3 | `RS232_TXD_3V3` | In | UART0 RX from MAX3237 `R1OUT` (DE-9 pin 3) |
| `D1` (`U1.14`) | GPIO5 | `TX_MASK` | Out | Boot-high mask into 74HC32 `1B` and `MAX3237` `~{EN}` (10 kΩ pull-up `R1`) |
| `D2` (`U1.13`) | GPIO4 | `RS232_RTS_3V3` | In | RTS from MAX3237 `R2OUT` (DE-9 pin 7) |
| `D3` (`U1.12`) | GPIO0 | `RS232_CTS_3V3` | Out | CTS to MAX3237 `T2IN` (DE-9 pin 8) |
| `D4` (`U1.11`) | GPIO2 | `RS232_DSR_3V3` | Out | DSR to MAX3237 `T3IN` (DE-9 pin 6) |
| `D5` (`U1.4`) | GPIO14 | `RS232_DTR_3V3` | In | DTR from MAX3237 `R3OUT` (DE-9 pin 4) |
| `D6` (`U1.5`) | GPIO12 | `DF_TX` | In | Serial RX from DFPlayer Mini `TX` |
| `D7` (`U1.6`) | GPIO13 | `DF_RX_DRV` | Out | Serial TX via 1 kΩ `R2` to DFPlayer Mini `RX` |
| `D0` (`U1.3`) | GPIO16 | `RS232_DCD_3V3` | Out | DCD to MAX3237 `T4IN` (DE-9 pin 1) |
| `D8` (`U1.7`) | GPIO15 | `RS232_RI_3V3` | Out | RI to MAX3237 `T5IN` (DE-9 pin 9) |

### 2.3 Front-Panel LEDs & 74HCT245 (`U5`)
- RS-232 TTL logic is idle-HIGH (mark) and active-LOW (space / control asserted). Wiring `D1`–`D8` active-LOW (`+5V -> RN1 (1 kΩ) -> LED Anode -> LED Cathode -> U5 B0..B7`) ensures all eight LEDs remain dark when the serial port is idle or unplugged and illuminate on data transitions or asserted control lines.
- With $V_F \approx 2.0\text{ V}$ on 3 mm LEDs, current per LED is $(5.0 - 2.0) / 1000 = 3.0\text{ mA}$ (24 mA max all-on, well within the 74HCT245's 70 mA package limit).
- All unused 74HC32 inputs (`U2.4`, `U2.5`, `U2.9`, `U2.10`, `U2.12`, `U2.13`) are tied to `GND`.

### 2.4 Mechanical & Layout
- **Board outline:** `100 × 60 mm` (`[100, 100, 200, 160]`), fitting inside the Hammond 1593N enclosure.
- **Placement:** `J2` (DE-9) and `J1` (barrel jack) along the rear edge (`y = 100`); `D1`–`D8` in a 5.5 mm-pitch row along the front edge (`y = 155.5`); `U4` (`MAX3237`), `U2` (`74HC32`), and `U5` (`74HCT245`) in the left/center zone with their SMD decoupling and charge-pump caps (`C8`–`C14`) placed within 3 mm of their target IC pins; `U1` (`Wemos D1 mini`) in center-right; `J3` & `J4` parallel and 17.78 mm apart on the right with speaker header `J5` below.
- **Unverified in this environment:** Because shell commands are denied here, `design_lint`, `component_board_pipeline` (PCB routing/DRC/fab), and `brief_check` could not be executed directly via shell tools; `design_lint` is checked automatically by the harness after saving.

## 3. Revision after review

1. **Prevented MAX3237 `R1OUT` contention on `U1.15` (`RX`) during USB programming and boot:**
   - Moved `U4.13` (`~{EN}`) from `GND` to `TX_MASK` (`U1.14` / `GPIO5`, pulled HIGH to `+3V3` by `R1` 10 kΩ).
   - At power-up, reset, and during USB flashing (when `GPIO5` is a high-Z input), `R1` holds `TX_MASK` and `U4.~{EN}` HIGH, placing `U4` receiver outputs (`R1OUT`, `R2OUT`, `R3OUT`) into high-impedance so the D1 mini's USB-UART TXD drives `RX` without contention and external RS-232 line states cannot drive `RX` at boot. Once firmware is running, driving `TX_MASK` LOW simultaneously unmasks `ESP_TX` through `U2` and enables the MAX3237 receivers. This reuses the existing `TX_MASK` signal and pull-up `R1` with no extra components.

2. **Converted practical resistors and ceramic capacitors from 0603 SMD to through-hole while keeping board courtyard fill ≤ 45%:**
   - **Converted to compact through-hole packages:** `R1` (10 kΩ) and `R2` (1 kΩ) changed to `Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P5.08mm_Horizontal`; `C2` (100 nF at barrel jack `J1`), `C3`–`C6` (1 µF and 100 nF input/output caps on through-hole LDO `U3`), `C7` (100 nF on D1 mini `5V`), and `C15` (100 nF on DFPlayer socket `J3`) changed to `Capacitor_THT:C_Disc_D3.0mm_W1.6mm_P2.50mm`.
   - **Shrank `U5` (`74HCT245`) SMD package to fit courtyard budget:** Changed `U5` from `Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm` (11.9 × 13.3 mm) to `Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm` (same pinout, bringing total courtyard fill below the 45% threshold without changing any THT part back to SMD), and shifted its bypass capacitor `C14` from `[132.5, 143.0]` to `[129.0, 142.0]` so it stays within 3 mm of `U5.20` (`VCC`).
   - **Kept 0603 SMD (`C8`–`C14`):** `C8` (`U2` `74HC32` VCC bypass), `C9`–`C12` (`U4` `MAX3237` charge-pump capacitors), `C13` (`U4` VCC bypass), and `C14` (`U5` `74HCT245` VCC bypass) remain `Capacitor_SMD:C_0603_1608Metric` because they must sit within 3 mm of the three SMD ICs' pins for low-inductance charge-pump operation and high-frequency decoupling.
