# Beeswax Dip Warmer — Assembly & First Power-Up Guide

## 1. Mechanical Assembly
1. **Heated Vessel & Thermal Sensor Mounting**: Degrease the outer lower wall of the `ZEBRA-12CM-SS304-POT` (Ø120 mm × 150 mm) and adhere the `KN-SH100350-110V200W` 110 V AC 200 W silicone band heater tightly around the lower 100 mm of the pot. Pot the `MF52A103F3950` 10 kΩ (B3950) NTC thermistor bead with `DC-340` silicone thermal compound inside the 304SS sleeve (`DC-340-SS304-SLEEVE`) and clamp both the probe sleeve and the `KSD9700-90C-NC-250V5A` 90 °C bimetal cutoff switch to the pot wall 20 mm above the bottom edge.
2. **Thermal Insulation & Outer Housing**: Wrap the inner pot sides and base with `SUPERWOOL-PLUS-13MM` ceramic fiber blanket (13–15 mm thick) and seat inside the `ZEBRA-18CM-SS304-POT` outer housing (Ø180 mm × 165 mm) with a top rim seal so spilled wax cannot enter the insulation cavity or electronics bay.
3. **Stirrer Assembly**: Mount the `JGA25-370-5V-60RPM` geared motor on a removable stainless top bridge bracket over the rear quadrant of the vat (leaving the front 70% clear for candle dipping) with a 304 stainless steel shaft and 35 mm two-blade impeller clearing the bottom by 12 mm.
4. **Control Box**: Mount the `RS-15-5` 5 V PSU, `A000066` Arduino Uno (`arduino_uno`), `PR7090-FR4` perfboard, `G3NA-210B-UTU-DC5-24` SSR (bolted to `Y92B-A100` heatsink on the ventilated enclosure wall), `G2R-1-E-DC5` safety relay, `Seeed 104020208` 0.96" I2C OLED, `RS601A-1010011BB` mains rocker switch, and `XKB5858-W` `RESET` pushbutton in the `Hammond 1590DD` die-cast aluminum control box separated from the outer vat housing by a 10 mm air gap.

## 2. Electrical Wiring
### Mains (110 V AC, 60 Hz, 15 A breaker — `18 AWG` PTFE wire, `WJ500V-5.08-2P` terminal blocks `TB1`–`TB2`)
- **Line (Hot)**: `Volex 17239-10-B1` NEMA 5-15P plug -> `TB1` (`Mains IN`, mains corner of `PR7090-FR4` with `>= 4 mm` creepage clearance from 5 V traces) -> `2010T3.15A250V` 3.15 A slow-blow mains fuse -> `RS601A-1010011BB` SPST mains rocker switch -> `G2R-1-E-DC5` safety relay NO contact (`COM` -> `NO`) -> `G3NA-210B-UTU-DC5-24` SSR AC load terminal 1 -> `TB2` (`Heater OUT`) -> `KN-SH100350-110V200W` heater lead A.
- **Neutral**: Heater lead B -> `TB2` (`Heater OUT` return) -> `TB1` (`Mains IN` Neutral) -> NEMA 5-15 Neutral.
- **Protective Earth (PE)**: Bonded directly (`18 AWG` green/yellow with ring lugs) to the inner `ZEBRA-12CM-SS304-POT` pot, `ZEBRA-18CM-SS304-POT` outer housing, `Hammond 1590DD` control chassis, and Mean Well `RS-15-5` `FG` terminal.
- **Control PSU Input**: Line (after 3.15 A fuse and rocker switch) and Neutral feed `RS-15-5` AC `L`/`N`.

### Low-Voltage 5 V Rail & Signals (`22 AWG` wire on `PR7090-FR4` perfboard, `WJ500V-5.08-2P` `TB3`–`TB5`)
- **5 V Power Bus**: `RS-15-5` `+5 V` -> `H30-160` 1.6 A PTC polyfuse -> LC pi-filter (`CY54-4.7UH` 4.7 µH, `ERS1EM471F16OT` 470 µF + `ERS1EM221F12OT` 220 µF + `CT4G-0805-2X1-63V-0.1uF-K` 100 nF) -> `5V` bus (Arduino `5V`, OLED `VCC`, stirrer motor `+`, safety cutoff chain `+`).
- **Temperature Probe (`A0`, `TB4`)**: `+5 V` -> `TB4` -> `MF52A103F3950` NTC thermistor -> `TB4` return -> node `A0` -> `RT0805BRD071K5L` `1.50 kΩ` 0.1% resistor to `GND` (with `CT4G-0805-2X1-63V-0.1uF-K` `100 nF` filter capacitor across `A0`–`GND`).
- **Heater SSR (`D5`)**: `D5` -> SSR `+` input (with `MF1/4W-10K+-1%-ST52` `10 kΩ` pull-down resistor from `D5` to `GND` so SSR stays off during MCU reset; `G3NA-210B-UTU-DC5-24` has an internal 5–24 V constant-current input stage requiring `>= 4.0 V`, so no series resistor is used); SSR `-` -> `GND`.
- **Safety Cutoff Relay & Hardwired Feedback (`D6`, `D7`, `TB5`)**:
  - `+5 V` -> `TB5` -> `KSD9700-90C-NC-250V5A` -> `TB5` return -> sense node `S` -> `G2R-1-E-DC5` coil (`1N4007` flyback diode across coil) -> `2N2222A` collector; emitter to `GND`.
  - `D6` -> `MF1/4W-1K+-1%T52` `1.0 kΩ` -> `2N2222A` base.
  - Sense node `S` -> `D7` (`PIN_SAFETY_SENSE`, `INPUT_PULLUP`) with `MF1/4W-1K+-1%T52` `1.0 kΩ` pull-down resistor directly from `D7` to `GND`. If `KSD9700` opens at `90 °C` or the sense wire breaks, `D7` drops to `<= 0.24 V` (`LOW` against the `>= 20 kΩ` internal pull-up) and firmware latches `FAULT_SAFETY_CHAIN` so the heater cannot self-restart if the bimetal later cools and recloses.
- **Stirrer (`D9`, `TB3`)**: `D9` -> `MF1/4W-220+-1%T52` `220 Ω` -> `IRLZ44NPBF` gate (with `MF1/4W-10K+-1%-ST52` `10 kΩ` gate pull-down to `GND`); source -> `GND`; drain -> `TB3` (`Stirrer OUT`) -> `JGA25-370` `-` (`1N5819` Schottky flyback diode across motor terminals) -> `+5 V` via `TB3`. Firmware enables stirrer with hysteresis (`>= 63.0 °C` ON, `<= 60.5 °C` OFF) and a 1 s soft-start ramp to full 5 V.
- **OLED Display (`I2C`, `Seeed 104020208`)**: Supplied Grove 4-pin cable `A4` -> `SDA`, `A5` -> `SCL`, `5 V` -> `VCC`, `GND` -> `GND`.
- **Fault Reset Button (`D4`)**: `XKB5858-W` momentary NO pushbutton between `D4` and `GND` (internal pull-up).

## 3. First Power-Up Notes
1. Verify PE continuity (`< 0.1 Ω`) from plug ground prong to the inner stainless pot, outer housing, and aluminum control enclosure before plugging into 110 V AC.
2. Flash `design/firmware/warmer.ino` over USB first and verify OLED readout matches workshop thermometer (~24 °C) with mains unplugged.
3. Plug into a 110 V GFCI/RCD protected outlet, fill vat with 1.0 kg beeswax pellets, and monitor first heat-up to 78 °C.
