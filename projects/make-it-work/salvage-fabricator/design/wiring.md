# Station 2: Salvaged Multi-Tool Fabricator Wiring Guide

## Dock Connection to Seed Home Lab (Station 1)
1. **24 V Power Trunk:** Connect Station 1 Bay 3 (`b3p`, `b3n`) via 14 AWG polarized XT60/Anderson umbilical to Station 2 `p24_in` / `v0`. Continuous steady load stays under `2.5 A` (`1.0 A` motion + `1.2 A` active toolhead + `0.3 A` cooling fan) inside Bay 3's `3 A` fuse.
2. **Hardwired Interlock Loop:** Run Station 1 `safe_ok` (12 VDC) and `p12c`/`v0` control return to `XHOST_RLY` coil on Station 2. Station 2 cannot energize `XMAIN_CONT` unless Station 1's safety relay is closed.
3. **USB Serial Control:** Plug Station 2 ATmega2560 into Station 1 Bay 1's salvaged OptiPlex USB host (`/dev/ttyACM1`, `115200 8N1`).

## Local Safety Chain (`XHOST_RLY -> XDOOR_RLY -> XESTOP -> XTSW -> XPB_RST / XSAFE_RLY`)
- Wire enclosure door interlock (`XDOOR_RLY`), front panel NC E-stop (`XESTOP`), and 85 °C carriage thermal switch (`XTSW`) strictly in series before the latching reset button (`XPB_RST`) and self-holding relay (`XSAFE_RLY`).
- Pressing either Station 1's E-stop, opening Station 2's acrylic door, pressing Station 2's E-stop, or tripping 85 °C drops `safe_ok` immediately and opens `XMAIN_CONT` across all three 24 V buses.

## Controller I/O Map (ATmega2560)
- `D22`: Motion relay enable (`q_mot`) -> `XMOT_RLY` -> `PTC_HOLD_3A` -> steppers.
- `D23`: Hotend MOSFET / toolhead gate (`heater_on`, PRINT mode only).
- `D24`: ER11 CNC spindle enable (`spindle_on`, CNC mode only).
- `D25`: Fume & part cooling fan (`q_fan`) -> `XFAN_RLY`.
- `D26`: Fault alarm beacon (`alarm`).
- `D27`: Hardware safety sense input (`safe_ok`, active HIGH).
- `D28`: Optical copier endstop home bus (`endstop`, active HIGH at home).
- `A0`: Hotend thermistor linear conditioner (`0.5 V` = 0 °C, `3.5 V` = 200 °C, `< 0.25 V` = open sensor).
- `A1`: ACS712 spindle current transducer (`1.0 V/A`, `0..5 A`).
