# Assembly & Wiring Guide — Hot-Melt Potting Cup

## 1. Mechanical Assembly
1. Mount the 1.0 L SS304 potting cup (`SUS304-CUP-100`) on the ceramic standoffs (`HFS5-2020-300-KIT`) adjacent to (and thermally isolated by a 25 mm air gap from) the vented Hammond control enclosure (`1598EBK`).
2. Clamp the 230 V 300 W mica band heater (`MBH-10050-230V-300W`) tightly around the lower half of the cup exterior and wrap with the ceramic fiber insulation jacket.
3. Bolt the 3-wire PT100 M6 probe (`611-7802`) directly to the cup wall boss using thermal compound so it tracks cup/compound temperature closely (`lag_s` = 3.0 s).
4. Mount the 12 V worm gearmotor (`FIT0492`) on the 2020 aluminum overhead gantry (`HFS5-2020-300-KIT`) above the slotted cup lid, coupling the SS304 stirrer paddle (`STIRRER-SS304-6MM`) vertically into the cup with 5 mm radial and bottom clearance.
5. Inside the vented `1598EBK` enclosure, bolt the Omron `G3NA-210B-UTU-DC5-24` SSR to the `Y92B-A100` aluminum heatsink with thermal paste, and mount the Mean Well `RS-25-24` PSU, Novus `8806000410` 4-20 mA transmitter (pre-configured via USB for 3-wire PT100, 0-200 C range, NAMUR NE43 error indication), Pololu `2855` 12 V buck regulator, Pololu `2843` 5 V buck regulator, and Arduino Uno (`A000066`).
6. On the front panel of `1598EBK`, install the Schurter `4304.6024` IEC C14 fused/switched mains inlet, the stirrer toggle switch (`M2012SS1W01`), the momentary Fault Reset pushbutton (`MB2011SS1W01`), and the Mallory `SC628` 85 dB alarm buzzer.

## 2. Wiring Schedule & Wire Sizes
All wire terminations inside screw/push-in terminals use crimped bootlace ferrules (`WIRING-HDW-KIT`).

### 2.1 230 V AC Mains (1.5 mm2 silicone-insulated wire)
- **Supply**: Volex `776-9128` BS 1363 13 A fused mains cord -> Schurter `4304.6024` IEC C14 inlet (fitted with Littelfuse `0218005.HXP` 5 A 250 V time-lag 5x20 mm fuse in fuse drawer, DPST illuminated technician mains cutoff switch).
- **Switched Live (L)**: `4304.6024` switched `L` -> splits to:
  1. Mean Well `RS-25-24` `L` terminal.
  2. Omron `G3NA-210B-UTU-DC5-24` load terminal `1` -> terminal `2` -> Tempco `MBH-10050-230V-300W` band heater -> `4304.6024` switched `N`.
- **Neutral (N)**: `4304.6024` switched `N` -> `RS-25-24` `N` and heater return.
- **Protective Earth (PE)**: `4304.6024` `PE` -> SS304 cup earth lug, `Y92B-A100` SSR heatsink earth lug, and `RS-25-24` `FG` terminal.
- **Overheat policy**: **No automatic thermal cutoff is wired in series with mains**, per the client requirement. On overheat or probe fault, the Arduino disables the SSR (`D3` LOW) and sounds the `SC628` alarm (`D4` HIGH) while leaving mains powered until the technician switches off the `4304.6024` DPST cutoff switch.

### 2.2 24 V DC, 12 V DC & 5 V DC Power (0.5 mm2 wire)
- `RS-25-24` `+V` (+24 V DC, gives 19.4 V headroom for the 10-35 V 4-20 mA transmitter across the 220 ohm sense resistor) -> splits to:
  1. Pololu `2855` (`D24V22F12`) `VIN` -> outputs regulated +12 V DC from `VOUT` to stirrer panel toggle switch (`M2012SS1W01`) COM -> NO -> `FIT0492` stirrer gearmotor `+` (motor `-` to common `GND`).
  2. Pololu `2843` (`D24V10F5`) `VIN` -> outputs regulated +5 V DC from `VOUT` to Arduino Uno `5V` pin.
  3. Novus `8806000410` 4-20 mA transmitter loop `+` (2-wire loop supply from +24 V; PT100 `611-7802` 3 wires connected to transmitter RTD terminals `1, 2, 3`).
  4. Mallory `SC628` alarm buzzer `+` terminal (6-28 V DC rated).
- `RS-25-24` `-V` -> common `GND` bus (Pololu `2855` `GND`, Pololu `2843` `GND`, Arduino `GND`, SSR input `-`, `MFR-25FRF52-220R` low side, `2N3904BU` emitter, `MB2011SS1W01` reset button one side).

### 2.3 Controller I/O & Signals (0.25 mm2 wire)
- **`A0` (Analog In, 0-5 V)**: Novus `8806000410` loop `-` -> `MFR-25FRF52-220R` (220 ohm 1%) high side -> 2.2 k ohm series resistor (`MFR-25FBF52-2K2`) -> Arduino `A0`. Clamp the `A0` node with two low-leakage `1N4148` diodes (one anode `GND` -> cathode `A0`, one anode `A0` -> cathode `+5V`) to protect the ATmega328P ADC pin even against a continuous +24 V loop short without introducing high-temperature leakage across the 220 ohm sense resistor.
- **`D3` (Digital Out, SSR)**: Arduino `D3` -> Omron `G3NA-210B-UTU-DC5-24` input `+` (`3`-`4` DC side; SSR input `-` to `GND`).
- **`D4` (Digital Out, Alarm)**: Arduino `D4` -> `MFR-25FBF52-1K` (1 k ohm) -> `2N3904BU` base; emitter to `GND`; collector to Mallory `SC628` `-` terminal (`SC628` `+` is on +24 V).
- **`D5` (Digital In, Fault Reset)**: Arduino `D5` (`INPUT_PULLUP`) -> `MB2011SS1W01` momentary NO pushbutton -> `GND`.
