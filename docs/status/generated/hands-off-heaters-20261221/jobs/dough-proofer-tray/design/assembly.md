# Assembly & Wiring Guide: Dough Proofer Tray

## 1. Mechanical & Water-Jacket Assembly
1. **Water Jacket Tank (`GN-12-100-SS304`)**: Clean the 304 SS GN 1/2 pan bottom with isopropyl alcohol. Peel backing from the `SRH-200250-300W-220V` 300 W 220 V silicone heater pad and press firmly onto the tank underside, rolling out air bubbles.
2. **Thermal Cutoff Mounting**: Clamp the `KSD301-55C-NC-10A` 55 C NC thermal switch directly against the SS tank bottom adjacent to the silicone heater pad using thermal paste and a stainless M4 retaining strap.
3. **Insulation & Outer Housing**: Wrap the bottom and four outer walls of the GN 1/2 tank with 15 mm closed-cell elastomeric foam insulation. Seat the tank into the counter tray frame leaving a 15 mm air/foam barrier between the tank and the rear/side aluminum electronics enclosure (`1590DD-VENTED`).
4. **Jar Shelf & Stirrer Paddle**: Fit the perforated 304 SS jar support shelf 25 mm above the tank floor (leaving a full under-shelf circulation channel for the paddle and probe). Mount the `JGY370-12V-60RPM` geared motor on a stainless bracket at the rear corner above the waterline, coupled to a vertical 304 SS shaft extending down into the 20 mm lower water channel with a 40 mm 3-blade SS paddle.
5. **Sensors in Water Jacket**:
   - Mount the `RSF54Y100RC` vertical SS304 float switch through the rear shelf bracket with its float oriented so the contact is OPEN when submerged (>= 10 mm water above tank floor) and CLOSES when water drops below minimum level.
   - Mount the `372` 10 kOhm NTC probe inside the circulating water channel near the jar base, away from the tank wall.

## 2. Electrical Wiring (Every BOM Part Connected)
- **220 V AC Mains (1.5 mm2 double-insulated wire)**:
  - IEC C14 inlet (`DD11.0111.1111`, 10 A slow-blow fuse) -> DPST 16 A mains rocker switch -> Line (`L`) and Neutral (`N`) distribution blocks; Protective Earth (`PE`, green/yellow 1.5 mm2) bonded via M4 star-washer lug to the SS304 tank, aluminum electronics enclosure, and PSU earth reference.
  - **Heater Branch**: `L_switched` -> `KSD301-55C-NC-10A` -> `G3NA-210B-UTU` SSR terminal 1; SSR terminal 2 -> `SRH-200250-300W-220V` heater lead 1; heater lead 2 -> `N_switched`.
  - **Low-Voltage PSU**: `L_switched` & `N_switched` -> `IRM-20-12` AC input (protected by the module's internal T2A fuse and the IEC inlet 10 A fuse).
- **12 V DC & 5 V DC Low-Voltage Bus (0.5 mm2 wire)**:
  - `IRM-20-12` +12 V / GND -> `2850` Pololu 5 V 1 A buck regulator -> regulated 5.00 V to Arduino Uno `5V` pin, `DFR0063` 16x2 I2C LCD VCC, and NTC pull-up divider.
  - **Temperature Probe (`A0`)**: `5.00 V` -> `MFR-25FBF52-10K` (10.0 kOhm 1%) -> `A0` -> `372` 10k NTC probe -> `GND`, with `FG28X7R1H104KNT06` `100 nF` ceramic cap across `A0`–`GND`.
  - **Heater SSR Control (`D5`)**: Arduino `D5` -> SSR terminal 3 (`+`); Arduino `GND` -> SSR terminal 4 (`-`).
  - **Stirrer (`D6`) & Alarm Bell (`D7`)**: Each pin drives an `IRL540NPBF` low-side N-MOSFET via a `MFR-25FBF52-220R` 220 Ohm gate series resistor and `MFR-25FBF52-10K` 10 kOhm gate-to-GND pull-down. `JGY370-12V-60RPM` motor and `CB-4B-12VDC` bell connect between `+12 V` and the respective MOSFET drain, each with a `1N4007-E3` flyback diode (cathode to `+12 V`).
  - **Float Switch (`D2`) & Buttons (`D3`, `D4`)**: `RSF54Y100RC` wired between `+5.00 V` and `D2` with a `MFR-25FBF52-10K` 10 kOhm pull-down resistor from `D2` to `GND` (reads `LOW` when water OK, `HIGH` when water low); `PV5S640NN` START/STOP wired between `D3` and `GND` (`INPUT_PULLUP`); `PV5S640NN` RESET wired between `D4` and `GND` (`INPUT_PULLUP`).
  - **I2C Display**: `DFR0063` (configured for I2C address `0x27`) `SDA` -> `A4`, `SCL` -> `A5`, `VCC` -> `5.00 V`, `GND` -> `GND`.

## 3. First Power-Up Sequence
1. Verify `PE` continuity (< 0.1 Ohm) from IEC earth pin to SS304 tank and aluminum control box before applying mains.
2. Fill the water jacket with 3.5 L clean water so the float switch rises (contact open, `D2` = 0 V).
3. Flash `sketch/dough_proofer.ino` via Arduino Uno USB before sealing enclosure (do NOT connect USB simultaneously with external 5 V buck if back-feeding; disconnect 5 V header jumper when programming via USB).
4. Turn on mains switch: confirm LCD displays `Txx.x/29.0C WARM`, `REM 25:00 H2O:OK`, stirrer turns smoothly at ~60 RPM, and SSR cycles heater cleanly.
