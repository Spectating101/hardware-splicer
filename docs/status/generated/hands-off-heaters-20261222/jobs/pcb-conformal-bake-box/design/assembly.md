# Assembly & Wiring Guide: PCB Conformal Coat Bake Box

## 1. Mechanical Construction
- **Inner Chamber (`AL5052-BOX-360`)**: 300 x 250 x 180 mm inner chamber fabricated from 1.5 mm 5052 aluminum sheet with a removable perforated aluminum PCB shelf mounted 40 mm above the chamber floor.
- **Insulation (`INSUL-RW-25MM`)**: 25 mm rockwool / ceramic fiber blanket wrapped tightly around all 5 fixed chamber walls and inside the front door cavity.
- **Door Seal & Hardware (`DOOR-SEAL-KIT`)**: High-temp silicone U-channel gasket seated around the chamber lip, stainless hinges on left edge, adjustable draw latch on right edge.
- **Outer Shell & Electronics Bay (`AL5052-BOX-360`)**: 360 x 310 x 240 mm outer enclosure with a thermally isolated side electronics bay (separated from the hot chamber by 25 mm insulation + air gap) housing the Arduino Uno (`A000066`), Mean Well `LRS-75-12` PSU, `SSR-25DA` (bolted to the outer metal wall with thermal paste for heatsinking), and `MY2N-J-110VAC` safety-sense relay. Front panel mounts the `OLED-096-I2C-SSD1306`, two `PBS-110-B` pushbuttons (Start/Pause and Fault Reset), `HMB1206-05` buzzer, and rear/side panel mounts the `IEC-C14-10A-SW` mains inlet.
- **Circulation Fan (`SRV-FAN-120PWM`, salvaged `server-rack-fans`)**: Mounted in an internal recirculation baffle at the rear of the chamber using M4 screws, with `FAN-GUARD-120` chrome wire finger guards fitted on both intake and exhaust faces. Positioned upstream of the heater so the motor hub sees 65 C return air rather than direct heater exhaust.
- **Heater (`PTC-200W-110V-FIN`)**: Mounted inside the recirculation plenum immediately downstream of the fan so forced air sweeps uniformly across the fins before circulating over the PCB shelf. Allow freshly touched-up conformal coat PCBs to air-flash for 10 minutes under lab exhaust before baking to avoid solvent vapor accumulation.
- **Temperature Probe (`MF52A103F3950`)**: Suspended in the main chamber airflow 25 mm above the center of the PCB tray, mechanically secured with a metal P-clip and strain-relieved lead wire so it cannot detach from the airflow zone.
- **Hardware Over-Temp Cutouts**:
  - `KSD301-85C-MR` (85 C NC manual-reset bimetallic switch) bolted directly to the inner chamber ceiling/plenum wall.
  - `SF96E` (96 C 10 A one-shot thermal fuse) crimped with non-soldered high-temperature insulated ferrules directly against the `PTC-200W-110V-FIN` heater housing.

## 2. Wiring (`WIRE-PASSIVES-KIT`)
- **Wire Gauges**: Use 18 AWG (0.82 mm2) silicone-insulated wire for all 110 V AC mains and 12 V fan power runs; use 22 AWG (0.33 mm2) hookup wire for all 5 V logic, sensor, I2C, and pushbutton lines.
- **Protective Earth**: Bond IEC C14 Earth pin directly to the outer shell, inner 5052 aluminum liner, `LRS-75-12` FG terminal, and `PTC-200W-110V-FIN` mounting bracket using ring lugs and star washers.
- **110 V AC Mains Path**:
  - `IEC-C14-10A-SW` Line (10 A fuse + main rocker switch) -> `SF96E` (96 C thermal fuse) -> `KSD301-85C-MR` (85 C manual-reset NC cutout) -> Node `AC_SAFE_HOT`.
  - From `AC_SAFE_HOT`:
    1. `SSR-25DA` AC Pin 1 -> Pin 2 -> `PTC-200W-110V-FIN` -> AC Neutral.
    2. `MY2N-J-110VAC` relay coil (pin 13) -> pin 14 -> AC Neutral (coil energized whenever the hardware safety chain is intact).
  - Parallel tap after `IEC-C14-10A-SW` main switch feeds `LRS-75-12` AC L and N terminals.
- **12 V & 5 V Power Distribution**:
  - `LRS-75-12` `+V` (12 V) -> 5 A inline blade fuse -> `SRV-FAN-120PWM` Pin 2 (+12 V) and Arduino `A000066` `VIN` pin.
  - `LRS-75-12` `-V` (GND) -> `SRV-FAN-120PWM` Pin 1 (GND) and Arduino `GND` (star ground).
- **Arduino Uno (`A000066`) Pin Mapping**:
  - `D3` -> `SSR-25DA` DC input `(+)` (Pin 3); `SSR-25DA` `(-)` (Pin 4) -> `GND`.
  - `A0` -> NTC divider midpoint: `5V -> 10 kOhm 1% resistor -> A0 -> MF52A103F3950 -> GND`, with `100 nF 50V` ceramic filter capacitor from `A0` to `GND`.
  - `D5` -> `SRV-FAN-120PWM` Pin 4 (PWM speed control).
  - `D2` -> `SRV-FAN-120PWM` Pin 3 (Tachometer) with `10 kOhm 1%` pullup resistor to `5V`.
  - `D4` -> `MY2N-J-110VAC` normally-closed (NC) contact (Pin 1/9) -> `GND` (relay energized = contact open = `D4` HIGH via `INPUT_PULLUP`; thermal cutout open = relay drops = `D4` pulled LOW -> firmware latches `STATE_FAULT`).
  - `D6` -> Front-panel `PBS-110-B` Start/Pause pushbutton -> `GND` (`INPUT_PULLUP`, 50 ms debounced).
  - `D7` -> Front-panel `PBS-110-B` Fault Reset pushbutton -> `GND` (`INPUT_PULLUP`, 50 ms debounced).
  - `D8` -> `1 kOhm` base resistor -> `2N2222A/S8050` NPN transistor base (emitter to `GND`); `5V` -> `HMB1206-05` 5 V active buzzer `(+)` -> `(-)` to NPN collector, with `1N4148` flyback diode across buzzer (cathode to `5V`) to keep `D8` current ~4 mA (well within 20 mA GPIO limit).
  - `A4` (SDA) & `A5` (SCL) -> `OLED-096-I2C-SSD1306` SDA & SCL; OLED `VCC` -> Arduino `5V`, `GND` -> `GND`.
- **Non-Volatile Config**: Process setpoint (`65.0 C`) and hold timer (`2,400,000 ms` = 40 min) with magic `0xB4C3` and 8-bit CRC are stored in ATmega328P EEPROM starting at byte address `0x0000`.

## 3. First Power-Up Notes
1. Before closing the mains cover, verify continuity from IEC Earth pin to all exposed metal panels (< 0.1 Ohm) and verify > 10 MOhm insulation between Mains L/N and Earth/5V GND.
2. Flash `design/firmware/bake_box/bake_box.ino` (`arduino:avr:uno`), confirm OLED displays `PREHEAT`, `T: ~26.0C SP:65C`, `TIME 40:00`, and `FAN` RPM > 0.
3. Confirm fan spins smoothly inside `FAN-GUARD-120` guards with no vibration or rubbing before starting the first thermal soak.
