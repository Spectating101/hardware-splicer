# Assembly Guide — Small Tallow Rendering Pot (110 V AC, 15 A)

## 1. Mechanical & Vessel Assembly
1. Mount the 1" BSP 1000 W stainless immersion heater (`KJH-110V-1000W-SS`) into the lower side port of the water jacket (`YM-WJ-10L-304`) with a food-safe silicone/PTFE gasket. Verify the element sits completely submerged below the minimum water line.
2. Install the stainless steel float switch (`FS-SS304-M10-50`) at the water-jacket minimum safe level (~25 mm above the top of the heating element), oriented so the reed contact is **Normally Open when submerged** and **closes to GND when the water level drops**.
3. Clamp the manual-reset 125 °C dry-boil thermal cutoff (`KSD301-M-125C-15A`) directly against the lower water-jacket shell near the heater port using thermal paste and a stainless strap.
4. Thread the M8 stainless NTC temperature probe (`NTC10K-3950-SS-1M`) into a thermowell protruding into the inner tallow pot (near the lower-middle wall, clear of the stirrer blades) with thermal compound inside the well.
5. Wrap the outer water-jacket cylinder with 25 mm ceramic-fiber insulation (`INSUL-WIRE-KIT-14AWG`) and secure the outer stainless shroud.
6. Mount the 12 V 30 RPM worm-gear stirrer motor (`GW4632-370-12V-30RPM`) onto the lid crossbar bracket and couple the 8 mm SS304 stirrer shaft and two-blade paddle (`SS304-STIR-8MM`) with 5 mm radial clearance from the pot wall and bottom.
7. Cut a rectangular rear mounting opening in the IP54 control box (`ENC-250X200X120-KIT`) with a silicone flange gasket so the `SSR-25DA-HS` extruded aluminum heatsink protrudes externally into 27 °C ambient air (`R_th_ja = 2.8 K/W`) while keeping the enclosure sealed against farm grease and steam.

## 2. Electrical Wiring & Control Panel (`ENC-250X200X120-KIT`)
- **Mains 110 V AC (14 AWG, 2.0 mm^2 high-temp silicone wire)**:
  - Line (Hot, black) -> 15 A panel breaker -> `KSD301-M-125C-15A` (in series as hardwired manual-reset dry-boil safety) -> `SSR-25DA-HS` AC terminal 1 -> `KJH-110V-1000W-SS` terminal A.
  - Neutral (white) -> `KJH-110V-1000W-SS` terminal B.
  - Earth Ground (green/yellow) -> bonded to inner/outer stainless pot, motor frame, Mean Well `LRS-60-12` FG terminal, and steel enclosure chassis.
  - Tap 110 V L/N after the 15 A breaker through the 2 A 250 V AC panel glass fuse (`FUSE-2A-5A-KIT`) to `LRS-60-12` AC input (verify the 115 V / 230 V selector switch on `LRS-60-12` is set to **115 V**).
- **12 V DC Bus (18 AWG, 0.8 mm^2 silicone wire)**:
  - `LRS-60-12` +12 V -> 5 A inline blade fuse (`FUSE-2A-5A-KIT`) -> `GW4632-370-12V-30RPM` (+), `AD16-22SM-12V-R` (+), and `D24V10F5` VIN.
  - Build the low-voltage MOSFET/divider stage on the 5x7 cm perfboard with screw terminals (`RES-PROTO-220R-KIT`):
    - `GW4632-370-12V-30RPM` (-) -> `IRLZ44NPBF` #1 Drain (with `1N5819` #1 cathode to +12 V, anode to Drain); Source to common GND.
    - `AD16-22SM-12V-R` (-) -> `IRLZ44NPBF` #2 Drain (with `1N5819` #2 cathode to +12 V, anode to Drain); Source to common GND.
- **5 V Logic & Arduino Uno (`A000066`)**:
  - `D24V10F5` 5 V output -> Arduino `5V` pin and GND -> common GND.
  - **Pin 9 (`heater`)** -> `SSR-25DA-HS` `+` input (terminal 3); SSR `-` (terminal 4) -> GND.
  - **Pin A0 (`temp_probe`)** -> 1.5 kOhm 1% resistor (`0805W8F1501T5E`, 1 installed + 1 spare in BOM) pull-up to `5V`; `NTC10K-3950-SS-1M` between `A0` and GND.
  - **Pin 2 (`water_low`)** -> 10 kOhm resistor (`0805W8F1002T5E`, 4 installed across D2/D3/D5/D6 + 2 spares in BOM) pull-up to `5V` + `FS-SS304-M10-50` to GND.
  - **Pin 3 (`reset_btn`)** -> 10 kOhm resistor (`0805W8F1002T5E`) pull-up to `5V` + momentary NO fault-reset pushbutton to GND.
  - **Pin 5 (`stirrer`)** -> 220 Ohm gate resistor (`RES-PROTO-220R-KIT`) to `IRLZ44NPBF` #1 Gate (with 10 kOhm `0805W8F1002T5E` pull-down to GND).
  - **Pin 6 (`warning_lamp`)** -> 220 Ohm gate resistor (`RES-PROTO-220R-KIT`) to `IRLZ44NPBF` #2 Gate (with 10 kOhm `0805W8F1002T5E` pull-down to GND).

## 3. First Power-Up
1. Fill the water jacket to the operating mark above `FS-SS304-M10-50` (do NOT power dry).
2. Flash `firmware/tallow_controller/tallow_controller.ino` to the Arduino Uno (`arduino:avr:uno`).
3. Verify the 115 V / 230 V switch on `LRS-60-12` is on 115 V, plug into a 110 V GFCI/15 A outlet, and confirm the stirrer rotates smoothly, the heater SSR pulses cleanly, and the warning lamp stays OFF.
4. Note on fault behavior: a low water jacket (`water_low` LOW for 0.5 s) turns ON the warning lamp and inhibits the heater until refilled; any temperature probe open/short, > 2.0 °C/15 s sudden drop, or stuck-probe rise failure latches the heater and stirrer OFF and turns ON the warning lamp until the probe is restored and `reset_btn` is pressed.
