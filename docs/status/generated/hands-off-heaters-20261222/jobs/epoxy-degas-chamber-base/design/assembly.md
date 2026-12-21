# Assembly & Wiring Guide — Yilan Epoxy Cup Heated Base Plate

## 1. Overview & Safety Precautions
- **Mains input**: 110 V AC, 60 Hz via grounded NEMA 5-15P cord (`Volex 17250-10-B1`) and switched/fused IEC C14 inlet (`Schurter 6200.2100`, fitted with `Littelfuse 0218005.MXP` 5 A 250 V slow-blow fuse; 1 spare included). Upstream wall circuit protected by 15 A fuse (1650 W max); machine peak draw is 122 W (< 1.2 A).
- **SELV Heated Plate**: All heater and sensor wiring on the 150x150x8 mm 6061-T6 aluminum base plate operates at isolated 24 V DC / 5 V DC SELV, keeping epoxy work surfaces free of exposed mains voltage.
- **Yilan Humidity Protection**: Uses the IP66 gasketed die-cast aluminum enclosure (`Hammond 1590Z166`, 222x146x100 mm) with two sealed `Lapp 53111010` PG7 cable glands for the heater and thermistor leads exiting to the top plate.

## 2. Mechanical Assembly
1. **Heated Base Plate Stack (`AL6061-150-150-8`)**:
   - Clean the underside of the 150x150x8 mm 6061-T6 aluminum plate with isopropyl alcohol.
   - Peel the 3M PSA backing on the `Keenovo SH-150X150-24V-100W` 24 V 100 W silicone heater pad and roll firmly onto the center of the underside to eliminate air pockets.
   - Drill/tap two M4 holes on the underside perimeter of the aluminum plate (avoiding the heater pad) for:
     - `Semitec 103AT-2-M4` 10 kOhm NTC ring-lug thermistor (torque M4 screw from `HW-M4-SS-KIT` firmly).
     - `Cantherm KSD301-M-60C-NC` 60 C manual-reset bimetallic thermal cutoff switch (mounted flush to plate).
   - Clamp the `NEC SF70E` 73 C 10 A one-shot thermal fuse flush against the heater underside under an M4 retaining clip.
   - Place the 10 mm `Morgan SUPERTWOOL-150-10` ceramic fiber insulation sheet directly beneath the heater pad.
   - Mount the heated plate assembly onto the top lid of the `Hammond 1590Z166` enclosure using the four `MISUMI PEEK-SO-M4-12` M4x12 mm PEEK thermal standoff spacers and `HW-M4-SS-KIT` M4 stainless hardware. Route the heater/cutoff leads through one `Lapp 53111010` PG7 gland and the NTC sensor leads through the second `Lapp 53111010` PG7 gland.
   - Bond a dedicated protective-earth (PE) green/yellow 18 AWG ground wire with M4 ring lug and star washer (`HW-M4-SS-KIT`) from the aluminum top plate to the enclosure PE stud.
2. **Internal Enclosure Layout (`Hammond 1590Z166`, 222x146x100 mm)**:
   - **CRITICAL**: Before mounting the `Mean Well LRS-150-24` (159x97x30 mm), verify the side AC voltage selector switch is firmly set to **115 V** (Taiwan 110 V mains).
   - Mount `Mean Well LRS-150-24` flat on the enclosure base along the 222 mm axis, leaving ~55 mm lengthwise clearance for the terminal wiring and `Schurter 6200.2100` IEC C14 switched/fused inlet on the rear wall. Ground the PSU `PE` terminal directly to the IEC C14 `PE` pin with 18 AWG green/yellow wire.
   - Mount `Arduino Uno R3 (A000066)` and the `Adafruit 1609` 70x90 mm perfboard above/beside the PSU (100 mm internal box height provides ample vertical clearance over the 30 mm tall PSU on insulated standoffs).
   - Assemble the MOSFET power stage, `R-78E5.0-1.0` 5 V regulator, and NTC divider on the `Adafruit 1609` perfboard:
     - `IRLZ44NPBF` MOSFET bolted to `Aavid 577102B00000G` heatsink with Sil-Pad insulator, `Yageo MFR-25FBF52-220R` 220 Ohm gate series resistor, and `Yageo MFR-25FBF52-10K` 10 kOhm gate-to-GND pull-down resistor.
     - `Vishay 1N5822-E3/54` freewheeling Schottky diode across heater `+24V` and drain (`D`).
     - `RECOM R-78E5.0-1.0` 24 V -> 5 V regulator with two `Nichicon UVR1H100MDD` 10 uF 50 V decoupling capacitors (one on `Vin-GND`, one on `Vout-GND`).
     - `Vishay MBB02070C1002FC100` 10 kOhm 0.1% pull-up resistor (+5V to `A0`) and `TDK FG28X7R1H104KNT06` 100 nF ceramic capacitor (`A0` to `GND`).
   - Panel-mount on the front face of `Hammond 1590Z166`:
     - `Waveshare OLED-0.96-I2C-SSD1306` behind a sealed display window.
     - Three `Omron B3F-4055` tactile pushbuttons (`Start/Pause`, `Timer +15m`, `Fault Reset`).
     - `Murata PKM22EPPH4001-B0` 5 V active piezo buzzer.

## 3. Exact Point-to-Point Wiring Table

| Signal / Rail | Wire Gauge | From | To | Notes |
|---|---|---|---|---|
| Mains Line (L) | 18 AWG (0.82 mm2) | IEC C14 `6200.2100` Fuse/Switch Out | `LRS-150-24` `L` terminal | Via 5 A fuse `0218005.MXP` |
| Mains Neutral (N) | 18 AWG (0.82 mm2) | IEC C14 `6200.2100` `N` | `LRS-150-24` `N` terminal | Insulated crimp spade |
| Mains Earth (PE) | 18 AWG (0.82 mm2) | IEC C14 `PE` | Enclosure PE stud, `LRS-150-24` `PE`, Top Al Plate | Star washer + M4 ring lug |
| +24V Heater Supply | 18 AWG (0.82 mm2) | `LRS-150-24` `+V` | `KSD301-M-60C-NC` Pin 1 | Hardware cutoff in series |
| +24V Protected | 18 AWG (0.82 mm2) | `KSD301-M-60C-NC` Pin 2 | `NEC SF70E` 73 C Thermal Fuse -> Heater `+` | Also `1N5822` cathode |
| Heater Return (Switched) | 18 AWG (0.82 mm2) | Heater `SH-150X150-24V-100W` `-` | `IRLZ44NPBF` Drain (`D`) | Also `1N5822` anode |
| +24V Logic Feed | 22 AWG (0.33 mm2) | `LRS-150-24` `+V` | `R-78E5.0-1.0` Pin 1 (`Vin`) + `UVR1H100MDD` #1 `+` | Common GND at Pin 2 |
| +5V Regulated Rail | 22 AWG (0.33 mm2) | `R-78E5.0-1.0` Pin 3 (`Vout`) + `UVR1H100MDD` #2 `+` | Arduino `5V` pin, OLED `VCC`, `MBB02070C1002FC100` 10k pull-up | 4.75-5.25 V |
| System Ground (GND) | 18 AWG / 22 AWG | `LRS-150-24` `-V` | `IRLZ44NPBF` Source (`S`), `R-78E5.0` GND, `UVR1H100MDD` `-`, Arduino `GND`, `103AT-2-M4` leg 2, `100nF` cap, `10k` pulldown, Buttons, Buzzer `-` | Star ground at PSU `-V` |
| Heater PWM Gate | 22 AWG (0.33 mm2) | Arduino `D9` | `MFR-25FBF52-220R` 220R -> `IRLZ44NPBF` Gate (`G`) | `MFR-25FBF52-10K` 10k `G` to `GND` |
| Temp Probe (`A0`) | 22 AWG (0.33 mm2) | `103AT-2-M4` NTC leg 1 + `MBB02070C1002FC100` 10k pull-up | Arduino `A0` + `FG28X7R1H104KNT06` 100nF to `GND` | 1.243 V @ 52 C |
| I2C OLED Display | 22 AWG (0.33 mm2) | OLED `SDA` / `SCL` | Arduino `A4` (`SDA`) / `A5` (`SCL`) | Built-in module pull-ups |
| Start/Pause Button | 22 AWG (0.33 mm2) | `B3F-4055` #1 | Arduino `D2` & `GND` | Internal `INPUT_PULLUP` |
| Timer +15m Button | 22 AWG (0.33 mm2) | `B3F-4055` #2 | Arduino `D3` & `GND` | Internal `INPUT_PULLUP` |
| Fault Reset Button | 22 AWG (0.33 mm2) | `B3F-4055` #3 | Arduino `D4` & `GND` | Internal `INPUT_PULLUP` |
| Alarm Buzzer | 22 AWG (0.33 mm2) | `PKM22EPPH4001-B0` `+` | Arduino `D8` | Active 5 V piezo |

## 4. First Power-Up Procedure
1. Verify `LRS-150-24` 115 V / 230 V switch is set to **115 V**.
2. Inspect continuity from NEMA 5-15P ground prong to both the `Hammond 1590Z166` enclosure and the `AL6061-150-150-8` top plate (< 0.1 Ohm).
3. With `SH-150X150-24V-100W` disconnected, plug into 110 V AC GFCI outlet, turn on switch, and verify `+24.0 V +/- 0.3 V` at `LRS-150-24` and `+5.00 V +/- 0.15 V` at `R-78E5.0-1.0`.
4. Flash `firmware/epoxy_warmer/epoxy_warmer.ino` (`arduino:avr:uno`), reconnect heater, and proceed to `test_procedure.md`.
