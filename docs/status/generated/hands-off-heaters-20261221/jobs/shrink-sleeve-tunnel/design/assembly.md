# Assembly, Wiring, and First Power-Up Guide

## 1. Mechanical Assembly & Thermal Layout
1. **Control Enclosure & Heated Hood (`Hammond 1411U` + `McMaster-Carr 89015K18`)**:
   - The benchtop unit (`254 x 160 x 269 mm` overall) stacks two thermally isolated zones separated by a 1.6 mm `6061-T6` aluminum bulkhead (`89015K18`):
     - **Heated Cap-Shrink Hood (`160 x 160 x 180 mm` upper chamber, formed from `McMaster-Carr 89015K18` 1.6 mm `6061-T6` sheet)**: Houses the internal 180 g 6061-Al air diffuser/shroud, stainless cap-neck guide ring, `Tempco HFT-220-600` 600 W finned heater element, `Cantherm R2213505` 135 °C manual-reset thermal cutout (bolted directly to the heater mounting bracket), and `MF52A103F3950` NTC thermistor probe (mounted in the hot-air stream near the beverage cap sleeve zone, NOT touching the heater fins).
     - **Ventilated Electronics Bay (`Hammond 1411U`, `254 x 152 x 89 mm` aluminum base enclosure)**: Houses the `Mean Well RS-75-12` 12 V 6 A PSU, `Omron G3NA-220B-UTU-DC5-24` SSR mounted on `Omron Y92B-N50` aluminum heatsink, `Pololu 2850` 5 V buck regulator, `Arduino A000066` Uno Rev3, `SparkFun DEV-13743` microSD breakout (with `SanDisk SDSDQAF3-008G-I` 8 GB industrial microSD), and front-panel UI (`Newhaven NHD-0216K1Z-NSW-BBW-L` 16x2 LCD, `Bourns 3386P-1-103LF` contrast pot, two `E-Switch RP3502BBLK` pushbuttons, and `Mallory AST1109MLQ` 5 V buzzer/alert).
2. **Blower Fan (`Delta PFC1212DE-F00`, salvaged from `server-rack-fans`)**:
   - Mount on the cool intake plenum feeding air through the finned heater into the cap hood.
   - **Mandatory Safety Guard**: Bolt one `Qualtek 08125` 120 mm wire finger guard on the intake side and the second `Qualtek 08125` finger guard on the plenum discharge side using M4 fasteners so fingers cannot contact the high-RPM blades.
3. **Door & Microswitch (`Omron V-156-1C25`)**:
   - Mount the `Omron V-156-1C25` hinge-lever SPDT microswitch at the hinged hood access door frame so the actuator is fully depressed when the door is latched shut and releases immediately if the door opens >= 3 mm (door ajar).

## 2. Electrical Wiring

### A. 220 V AC Mains & Heater Path (1.5 mm² copper, 600 V rated, ring/spade terminals)
- **PE (Protective Earth)**: Bond IEC `Schurter 6200.2100` ground lug directly to the metal chassis, hood shroud, heater sheath mounting tab, and `Mean Well RS-75-12` FG terminal using 1.5 mm² green/yellow wire with star-washer bolted lugs.
- **Line (L) & Neutral (N)**:
  1. `Schurter 6200.2100` IEC C14 inlet (fitted with `Littelfuse 0215010.MXP` 10 A 250 V slow-blow ceramic fuse; 1 installed, 1 spare stored in fuse drawer) -> `Carling RA911-RB-B-0-N` DPST 16 A mains rocker switch (breaks both L and N).
  2. Switched L & N -> `Mean Well RS-75-12` AC `L` and `N` terminals.
  3. Switched L -> `Cantherm R2213505` (135 °C manual-reset NC thermal cutout) -> `Omron G3NA-220B-UTU-DC5-24` SSR terminal `1 (L1)` -> SSR terminal `2 (T1)` -> `Tempco HFT-220-600` heater terminal A.
  4. `Tempco HFT-220-600` heater terminal B -> Switched Neutral (`N`).

### B. 12 V DC & 5 V DC Power Distribution
- `Mean Well RS-75-12` `+V` (12 V) -> `Littelfuse 01550900ZXU` inline fuse holder fitted with `Littelfuse 0312005.HXP` 5 A fuse (1 installed, 1 spare) -> `Delta PFC1212DE-F00` fan Pin 2 (`+12V`, 18 AWG / 0.75 mm²).
- `Mean Well RS-75-12` `+V` (12 V) -> `Pololu 2850` `VIN` (22 AWG).
- `Pololu 2850` `VOUT` (`5.0 V`) -> `Arduino A000066` `5V` pin, LCD `VDD` (Pin 2) & backlight `A` (Pin 15), `DEV-13743` `VCC`, `Bourns 3386P-1-103LF` top leg, and pull-up resistors.
- Common DC Ground (`RS-75-12 -V`, `Pololu 2850 GND`, `Arduino GND`, fan Pin 1 `GND`, SSR `-` terminal `4`, LCD `VSS/RW/K`, SD `GND`).

### C. Controller Pinout (`Arduino Uno Rev3`, `22 AWG` signal wiring)
| Arduino Pin | Function | Connected Hardware |
|---|---|---|
| `D2` (INT0) | Fan Tachometer | Fan Pin 3 (`TACH`) + `Yageo MFR-25FBF52-10K` 10 kΩ pull-up to 5 V |
| `D3` | Heater SSR Control | `Omron G3NA-220B-UTU-DC5-24` `+` terminal `3` (SSR `-` terminal `4` to `GND`) |
| `D4` | Door Ajar Interlock | `Omron V-156-1C25` `COM` -> `D4`; `NC` -> `GND`; `Yageo MFR-25FBF52-10K` 10 kΩ pull-up `D4` to `5V` (door closed = LOW; door ajar or broken wire = HIGH) |
| `D5` | Blower Fan PWM | Fan Pin 4 (`PWM`) |
| `D6` | Start / Reset Button | `E-Switch RP3502BBLK` #1 to `GND` (`INPUT_PULLUP`, active LOW) |
| `D7` | Cycle / Fault Alert | `Mallory AST1109MLQ` piezo buzzer `+` (`-` to `GND`) |
| `D8` | LCD RS | `NHD-0216K1Z-NSW-BBW-L` Pin 4 (`RS`) |
| `D9` | LCD E | `NHD-0216K1Z-NSW-BBW-L` Pin 6 (`E`) |
| `D10` | microSD CS | `SparkFun DEV-13743` `CS` (with `SanDisk SDSDQAF3-008G-I` inserted) |
| `D11` | microSD MOSI | `SparkFun DEV-13743` `DI` |
| `D12` | microSD MISO | `SparkFun DEV-13743` `DO` |
| `D13` | microSD SCK | `SparkFun DEV-13743` `SCK` |
| `A0` | Temperature Probe | `5V` -> `MF52A103F3950` NTC -> `A0` -> `Yageo MFR-25FBF52-2K2` (2.2 kΩ 1%) -> `GND`; `TDK FG18X7R1H104KNT06` 100 nF cap `A0` to `GND` |
| `A1..A4` | LCD Data D4..D7 | `NHD-0216K1Z-NSW-BBW-L` Pins 11..14 (`DB4..DB7`); `Bourns 3386P-1-103LF` wiper to LCD Pin 3 (`V0`) |
| `A5` | Cycle Time Button | `E-Switch RP3502BBLK` #2 to `GND` (`INPUT_PULLUP`, active LOW) |

### D. Persistent EEPROM Map (`ATmega328P`)
- `0x00..0x01`: Magic `0x5354`
- `0x02..0x05`: `float setpoint_f` (default `185.0` °F = `85.0` °C)
- `0x06..0x07`: `uint16_t cycle_duration_s` (default `10` s, step 5–30 s)
- `0x08`: XOR checksum

## 3. First Power-Up Procedure
1. Verify all 220 V AC connections are tight and insulated, `R2213505` reset button is depressed (closed), and `Littelfuse 0215010.MXP` 10 A fuse is installed.
2. Disconnect the heater L wire temporarily at the SSR (`T1`) and flash `firmware/shrink_tunnel/shrink_tunnel.ino` via Arduino IDE / `arduino-cli` (`arduino:avr:uno`).
3. Power on mains switch: confirm LCD reads `S:185F`, `Pololu 2850` output is `5.00 V +/- 0.15 V`, `RS-75-12` output is `12.0 V +/- 0.3 V`, SD card creates `EVENTS.CSV` with `BOOT_OK`, and salvaged fan spins cleanly behind both finger guards.
4. Test door microswitch: open hood door -> verify `D3` drops to `0 V`, fan stops, LCD shows `PAUSE:DOOR`, and `EVENTS.CSV` appends `DOOR_AJAR`.
5. Power off, reconnect heater wire to SSR `T1`, close hood door, and run full thermal verification per `test_procedure.md`.
