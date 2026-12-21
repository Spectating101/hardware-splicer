# Assembly & Wiring Guide — Kombucha SCOBY Under-Jar Warmer

## 1. Mechanical Assembly
1. **Base & Insulation Stack**:
   - Mount the `AL6061-160X160X3` aluminum spreader plate on top of the `ENC-ABS-200X180X75` enclosure lid using four M3 stainless screws (from `PANEL-UI-HW-PACK`) with the `CORK-PAD-160X160X5` 5 mm cork thermal-insulating pad underneath to direct heat upward into the kombucha jar.
   - Clean the underside of the aluminum plate with isopropyl alcohol and adhere the `KEENOVO-150MM-12V-48W` 150 mm circular silicone heater pad centrally.
   - Clamp the `KSD9700-60C-NC` 60 C bimetal thermal cutoff switch against the underside of the aluminum plate with an aluminum retention clip and M3 screw.
2. **Cooling/Circulation Fan**:
   - Bolt the salvaged `FFB0812EHE-SALVAGED` 12V 4-pin PWM server fan (`donor:server-rack-fans`) onto the side ventilation cutout of the enclosure.
   - Fit the `FG-80MM-WIRE` 80 mm steel wire finger guard on the exterior face before powering on.
3. **Power & Control Bay**:
   - Mount the `IEC-C14-SW-2A` inlet (with 2 A slow-blow fuse) in the rear wall; plug in `CORD-NEMA515-C13` after wiring.
   - Mount the `LRS-100-12`, `LM2596S-ADJ-MOD`, `MOSFET-IRLZ44N-MOD`, `DS3231-RTC-MOD`, and `A000066` Arduino Uno Rev3 on M3 nylon standoffs inside the dry side of the enclosure.
   - Mount the 12 mm momentary push-button and three 5 mm indicator LEDs (`HEAT` amber, `OK` green, `FAULT` red) from `PANEL-UI-HW-PACK` on the front panel.
4. **Probe Attachment**:
   - Strap the `NTC-10K-3950-PROBE` firmly to the lower side wall of the glass kombucha jar (about 20 mm above the bottom) using its silicone strap so it tracks jar contents accurately without direct heater bleed.

## 2. Wiring Schedule
- **110 V AC Mains** (18 AWG / 0.82 mm^2 PVC insulated):
  - `IEC-C14-SW-2A` L (switched/fused) -> `LRS-100-12` `L`
  - `IEC-C14-SW-2A` N -> `LRS-100-12` `N`
  - `IEC-C14-SW-2A` PE -> `LRS-100-12` `FG` + `AL6061-160X160X3` ring terminal
- **12 V DC Bus** (16 AWG / 1.31 mm^2 for heater & fan, 24 AWG / 0.20 mm^2 for logic):
  - `LRS-100-12` `+V` -> `FH-ATO-10A-5A` #1 (`10 A` main fuse) -> (`LM2596` `IN+`, `FH-ATO-10A-5A` #2 `5 A` branch fuse -> `FFB0812EHE-SALVAGED` Pin 2 `+12V`, and `KSD9700-60C-NC` -> `KEENOVO-150MM-12V-48W` `+`)
  - `KEENOVO-150MM-12V-48W` `-` -> `MOSFET-IRLZ44N-MOD` `LOAD-` (`DRAIN`), `SOURCE` -> `LRS-100-12` `-V`
  - `LRS-100-12` `-V` -> `LM2596` `IN-`, `MOSFET-IRLZ44N-MOD` `GND`, `FFB0812EHE-SALVAGED` Pin 1 `GND`
- **5 V Logic & Signals** (24 AWG / 0.20 mm^2):
  - `LM2596` `OUT+` (trimmed and verified to `5.00 V` BEFORE connecting Arduino Uno!) -> Arduino Uno `5V`, `DS3231` `VCC`, NTC `10k` pull-up (`MFR-25FBF52-10K` #1), TACH `10k` pull-up (`MFR-25FBF52-10K` #2)
  - `LM2596` `OUT-` -> Arduino Uno `GND`, `DS3231` `GND`, `NTC` bottom lead, `PIN_BUTTON` common, gate `10k` pulldown (`MFR-25FBF52-10K` #3), LED cathodes
  - `NTC-10K-3950-PROBE` junction (10k pull-up to 5V, NTC to GND) -> Arduino Uno `A0`
  - Arduino Uno `D5` -> `MOSFET-IRLZ44N-MOD` `SIG` (with 10k pulldown to GND)
  - Arduino Uno `D9` -> `FFB0812EHE-SALVAGED` Pin 4 (`PWM`)
  - Arduino Uno `D2` (with 10k external pull-up to 5V) -> `FFB0812EHE-SALVAGED` Pin 3 (`TACH`)
  - Arduino Uno `D3` -> Panel momentary push-button (to GND)
  - Arduino Uno `A4` (`SDA`) / `A5` (`SCL`) -> `DS3231-RTC-MOD` `SDA` / `SCL`
  - Arduino Uno `D4`, `D6`, `D7` -> 3x `330 Ohm` resistors (`MFR-25FBF52-330R`) -> `HEAT` (amber), `OK` (green), `FAULT` (red) LEDs

## 3. First Power-Up
1. Disconnect Arduino Uno `5V` pin and heater load; power `LRS-100-12` on 110 V AC and trim `LM2596S-ADJ-MOD` to `5.00 V +/- 0.05 V`.
2. Verify `LRS-100-12` output is `12.0 V +/- 0.1 V`.
3. Power down, reconnect Uno, flash `kombucha_warmer.ino` (which stores setpoint `26.5 C` and `06:00` check schedule in ATmega328P EEPROM bytes `0x0000-0x0006` with magic `0xA7` and XOR checksum), set current Taipei local time into `DS3231-RTC-MOD`, and run `test_procedure.md`.
