# Coconut Oil Clarifier — Assembly, Wiring & First Power-Up

## 1. Mechanical Assembly
1. **Vessel & Heater Pad (`SS304-POT-5L-200`, `KSH-180-230V-200W`, `KSD301-M-90C`)**:
   - Clean the underside of the 5 L 304SS pot with isopropyl alcohol.
   - Peel and adhere the 230 V 200 W silicone pad heater (`KSH-180-230V-200W`) centrally onto the vessel base.
   - Bolt the `KSD301-M-90C` 90 °C manual-reset normally-closed bimetallic cutoff switch directly against the heater base plate using M3 screws and thermal paste.
   - Wrap the vessel sides and base in the 15 mm ceramic fiber insulation sleeve and seat inside the lower aluminum outer housing (`260 × 260 × 220 mm`).
2. **Temperature Probe (`NTC-10K-3950-SS6X50`)**:
   - Install the 6×50 mm 304SS NTC probe into the lower side thermowell / compression gland immersed in the coconut oil zone, secured with a locking nut and strain relief so it cannot slip out under vibration.
3. **Clamshell Lid, Hinge, Stirrer & Panel (`JGY370-12V-60RPM`, `V-156-1C25`, `LCD1602A-I2C-PCF8574`, `AD16-22DS-12V-RED`)**:
   - Mount the hinged upper lid (`260 × 260 × 43 mm`) onto the rear hinge pin at `[264, 221]` mm (`0°` closed to `155°` open).
   - Route the 8-conductor rolling-loop FPC/ribbon cable (1: +12V shared, 2: stirrer drain, 3: red LED drain, 4: +5V, 5: GND, 6: SDA, 7: SCL, 8: spare) through the `2.0 mm` rear hinge slot with a `5.0 mm` barrel radius (`>= 3.0 mm` min dynamic bend radius) into an `8.0 mm × 24.0 mm` slack-loop pocket.
   - Mount the `JGY370-12V-60RPM` worm gearmotor centrally on the lid top plate with its 304SS paddle shaft extending into the vessel.
   - Mount the `V-156-1C25` microswitch on the lower housing front rim so its lever is depressed (NC closed) when the lid is shut and opens when the lid lifts.
   - Mount the `LCD1602A-I2C-PCF8574` display and `AD16-22DS-12V-RED` red warning indicator on the upper lid front bezel, and mount the fault reset pushbutton on the side control box front panel.
4. **Side Control Box (`ENC-CLARIFIER-KIT`)**:
   - Mount the vented `200 × 150 × 100 mm` aluminum control enclosure on standoffs on the side of the outer housing (air gap isolates electronics from vessel heat).
   - Install the DIN rail, `HDR-15-12` 12 V PSU, `G3NA-210B-UTU-DC5-24` SSR (bolted to enclosure wall with thermal compound), salvaged 5 V USB adapter (`SALV-PHONE-CHG5V`), and Arduino Uno Rev3 (`A000066`) + protoboard.

## 2. Electrical Wiring (Single-Value Conductors, No Placeholders)
- **Mains 230 VAC (Penang 10 A breaker protected)**:
  - IEC C14 inlet (`L`, `N`, `PE`) -> `2 A` slow-blow cartridge fuse on `L` -> 230 VAC distribution terminal block.
  - `PE` (1.5 mm² green/yellow) bonded to vessel outer metal housing, control box chassis, and stainless steel pot body.
  - Heater AC circuit (1.5 mm² silicone-insulated wire): Fused `L` -> `G3NA-210B` load terminal `1` -> terminal `2` -> `KSD301-M-90C` (series backup cutoff) -> `KSH-180-230V-200W` -> `N`.
  - `HDR-15-12` AC input (0.75 mm²): Fused `L` and `N` -> `HDR-15-12` `L`/`N`.
  - Salvaged `SALV-PHONE-CHG5V` 5 V adapter input (0.75 mm²): Fused `L` and `N` -> adapter AC prongs inside insulated enclosure bay.
- **Low-Voltage DC & Control (`Arduino Uno Rev3 A000066`, 0.25 mm² / 24 AWG)**:
  - **5 V Rail**: `SALV-PHONE-CHG5V` `+5 V` / `GND` -> Uno `5V` & `GND`, `LCD1602A` `VCC`/`GND`, and NTC pull-up rail. (Common ground shared with `HDR-15-12` `-V` at single star ground point).
  - **Temperature Probe (`A0`)**: `+5 V` -> `10 kOhm 1%` pull-up resistor -> `A0` node -> `NTC-10K-3950-SS6X50` -> `GND`.
  - **Heater SSR (`D3`)**: `D3` -> `G3NA-210B` `+IN (3)`, `GND` -> `G3NA-210B` `-IN (4)`.
  - **Lid Switch (`D4`)**: `D4` (internal `INPUT_PULLUP` + external 10 kOhm pull-up to 5 V + 100 nF debounce cap to GND) -> `V-156-1C25` `COM`, `NC` -> `GND` (reads `LOW` when closed, `HIGH` when lid open or wire broken).
  - **Stirrer (`D5`)**: `D5` -> `220 Ohm` gate resistor -> `IRLZ44N #1` gate (`10 kOhm` pulldown to GND); `HDR-15-12` `+12 V` -> `JGY370` `+` (with reverse `1N4007 #1` flyback diode across motor terminals) -> `JGY370` `-` -> MOSFET drain; source -> `GND`.
  - **Red Warning Light (`D6`)**: `D6` -> `220 Ohm` gate resistor -> `IRLZ44N #2` gate (`10 kOhm` pulldown to GND); `+12 V` -> `AD16-22DS-12V-RED` `+` (with reverse `1N4007 #2` freewheeling/clamp diode across lamp harness) -> `-` -> MOSFET drain; source -> `GND`.
  - **Fault Reset Button (`D7`)**: `D7` (internal `INPUT_PULLUP`) -> momentary NO pushbutton (mounted on side control box front panel, wired to protoboard `D7`/`GND`) -> `GND`.
  - **Status Display (`A4`, `A5`)**: `A4` -> `LCD1602A SDA`, `A5` -> `LCD1602A SCL` (4.7 kOhm pull-ups on backpack).

## 3. First Power-Up Notes
1. Verify `PE` earth continuity (< 0.1 Ohm) from IEC C14 earth pin to SS304 pot and enclosure chassis before plugging in.
2. Disconnect heater AC lead from SSR output first; power on 230 V mains and confirm `5.0 V` (±5%) and `12.0 V` (±5%) rails, LCD readout showing ambient oil temp, stirrer spinning when lid closed, and red LED flashing when lid opens.
3. Reconnect heater AC lead with 4 L coconut oil in the vessel and verify SSR modulates around `57.5 °C` without exceeding `60.0 °C`.
