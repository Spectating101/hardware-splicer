# Assembly, Wiring, and First Power-Up Guide

## 1. Mechanical Assembly
1. **Enclosure Preparation (`1411XU`, 254 x 203 x 152 mm):**
   - Cut top circular opening for the non-magnetic 6061 aluminum inner mantle cup (`8974K43`, 115 mm ID x 75 mm deep, 2.0 mm wall). Note: aluminum is non-magnetic so the rotating magnetic field couples cleanly to the PTFE stir bar inside the glass flask.
   - Cut front panel openings for the `85C1-DC5V` 0-150 C analog dial meter, `PTV09A-4020F-B103` stirrer speed potentiometer, `RP3502ARED` fault reset pushbutton, `HLMP-EG08-YZ000` red fault LED, and `CPE-353` buzzer port.
   - Cut rear panel opening for the `DD11.0111.1111` IEC C14 mains inlet module and ventilation louvers for the electronics bay.
   - Install a 2.0 mm aluminum thermal baffle with a 15 mm air gap between the `SWP-6-25MM` ceramic-fiber-insulated heating cup and the lower/front electronics bay.
2. **Heating Cup & Thermal Cutoff:**
   - Wrap the `KN-150X300-220V-400W` 220 V AC 400 W silicone heating pad tightly around the outer lower wall of the `8974K43` aluminum inner cup.
   - Clamp the `BF142` (142 C, 250 V AC, 10 A) thermal cutoff fuse directly against the aluminum cup wall with thermal paste and silicone fiberglass sleeving.
   - Clamp the `103AT-2-PROBE` 10k NTC stainless-steel temperature probe directly against the flask-contact surface of the cup using a spring clip and high-temp thermal compound.
   - Pack 25 mm `SWP-6-25MM` ceramic-fiber blanket insulation around the heater/cup outside the sensing zone.
3. **Magnetic Stirrer Assembly:**
   - Mount the `RF-500TB-12560` 12 V DC motor vertically beneath the center of the aluminum cup (5 mm below the cup floor, isolated from heat by a phenolic/aluminum spacer bracket).
   - Mount the rotor hub holding the two `BX032-N52` N52 magnets (opposite poles facing upward, 16 mm center-to-center spacing) onto the motor shaft.
   - Place the `F37110-0025` PTFE stir bar inside the 500 mL round-bottom still flask.
4. **Electronics & SSR Mounting:**
   - Bolt the `G3NA-220B-UTU-DC5-24` SSR onto the interior aluminum chassis wall with thermal compound so the enclosure acts as its heatsink.
   - Mount the `RS-25-12` 12 V DC power supply and `A000066` Arduino Uno R3 on insulated M3 nylon standoffs in the ventilated electronics bay.

## 2. Electrical Wiring (Single-Value Gauges, No Placeholders)
### 2.1 220 V AC Mains Wiring (1.0 mm² H05V-K, 300/500 V)
- **Earth (PE, green/yellow 1.0 mm²):** IEC C14 PE pin -> M4 star-washer chassis ground stud -> aluminum cup ground lug -> `RS-25-12` FG terminal.
- **Line (L, brown 1.0 mm²):** IEC C14 L pin -> internal `0218005.MXP` 5 A 250 V AC fuse (within the 10 A wall circuit) -> integrated rocker switch -> splits to:
  1. `RS-25-12` AC(L) terminal.
  2. `G3NA-220B-UTU-DC5-24` AC terminal 1 -> AC terminal 2 -> `BF142` 142 C TCO -> `KN-150X300-220V-400W` heater lead 1.
- **Neutral (N, blue 1.0 mm²):** IEC C14 N pin -> splits to:
  1. `RS-25-12` AC(N) terminal.
  2. `KN-150X300-220V-400W` heater lead 2.

### 2.2 Low-Voltage DC Power & Control Wiring (0.25 mm² / 24 AWG; 0.5 mm² / 20 AWG for 12 V motor)
- **12 V Rail:** `RS-25-12` `+V` -> `RF-500TB-12560` motor `+` (with `1N5819G` Schottky flyback diode cathode to `+12V`, anode to motor `-` / MOSFET Drain) AND `OKI-78SR-5/1.5-W36-C` `Vin`.
- **5 V Rail:** `OKI-78SR-5/1.5-W36-C` `Vout` (+5.0 V) -> Arduino `5V` pin, `MFR-25FBF52-2K2` pull-up resistor, `PTV09A-4020F-B103` CW pin, and `CPE-353` buzzer `+`.
- **Ground:** `RS-25-12` `-V` -> `OKI-78SR-5/1.5-W36-C` `GND` -> Arduino `GND` -> `IRLZ44NPBF` Source -> `2N3904BU` Emitter.
- **Pin Mapping (matches `machine.json` `controller.pins`):**
  - `A0` (`temp_probe`): Junction of `MFR-25FBF52-2K2` (2.2 kΩ to +5V) and `103AT-2-PROBE` NTC (other leg to `GND`), bypassed with `RDER71H104K0K1H03B` (100 nF to `GND`).
  - `A1` (`stir_pot`): Wiper of `PTV09A-4020F-B103` 10 kΩ potentiometer (outer pins to +5V and `GND`).
  - `D2` (`reset_btn`): `RP3502ARED` momentary pushbutton to `GND` (internal pull-up enabled).
  - `D4` (`fault_led`): `MFR-25FBF52-330R` (330 Ω) resistor -> `HLMP-EG08-YZ000` red fault LED anode (cathode to `GND`).
  - `D5` (`heater`): `G3NA-220B-UTU-DC5-24` DC input `+` (terminal 3); DC input `-` (terminal 4) to `GND`.
  - `D6` (`stirrer`): `MFR-25FBF52-220R` (220 Ω) gate resistor -> `IRLZ44NPBF` Gate (with `MFR-25FBF52-10K` 10 kΩ gate-to-source pull-down); Drain -> `RF-500TB-12560` motor `-`.
  - `D8` (`alarm`): `MFR-25FBF52-1K0` (1 kΩ) base resistor -> `2N3904BU` Base; Collector -> `CPE-353` buzzer `-` (`+` to +5V).
  - `D9` (`dial`): `MFR-25FBF52-4K7` (4.7 kΩ) series resistor -> `85C1-DC5V` dial meter `+` (with `ECA-1HM100` 10 µF capacitor + 100 nF `RDER71H104K0K1H03B` across meter terminals to `GND`).

## 3. First Power-Up Procedure
1. Verify continuity from IEC PE pin to enclosure chassis (< 0.1 Ω) and verify L-to-PE and N-to-PE resistance > 10 MΩ with switch ON.
2. Flash `design/firmware/mantle.ino` to the `A000066` Arduino Uno via USB before connecting 220 V mains.
3. Disconnect heater load temporarily and power from 220 V AC: verify 12.0 V DC on `RS-25-12`, 5.0 V DC on `OKI-78SR-5/1.5-W36-C`, dial needle shows ambient ~27 C (~0.9 V), and stirrer motor spins smoothly with pot adjustment.
4. Connect heater, place 500 mL water + PTFE stir bar in the flask, power ON, and verify smooth ramp to 98.0 C.
