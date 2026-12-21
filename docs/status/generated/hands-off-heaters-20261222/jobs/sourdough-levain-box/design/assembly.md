# Assembly & Wiring Guide — Manila Bakery Sourdough Levain Proofer Box

## 1. Mechanical & Thermal Layout
- **Insulated Proofing Chamber (`PP-PROOF-BOX-25L`):** Food-safe PP/ABS 25 L cabinet lined with 20 mm closed-cell XPS foam (`0.46 m^2` surface area, net heat loss `2.0 W/K`), front door with perimeter magnetic gasket, and clear acrylic inspection window.
- **Heated Mass & Heat Spreader (`AL-SPREADER-2MM`, `HTR-12V-50W`):** Bond the `HTR-12V-50W` silicone heating pad flat against the underside of the `250 x 250 x 2 mm` anodized aluminum spreader plate (`AL-SPREADER-2MM`) mounted on M4 standoffs above the chamber floor. Place the `1.1 kg` sourdough levain in its `0.65 kg` glass jar on the spreader plate.
- **Air Circulation Fan + Finger Guards (`PFC1212DE-SALVAGED`, 2x `FAN-GUARD-120MM`):** Mount the salvaged `PFC1212DE-SALVAGED` 120 mm 4-pin PWM fan (`server-rack-fans` donor, selected `i_draw_a` `1.0–1.5 A`) on the upper rear interior baffle to circulate air downward past the jar without blowing directly onto the thermistor bead. **Mandatory safety:** bolt one `FAN-GUARD-120MM` wire finger guard over each face (intake and exhaust) before applying power.
- **Temperature Probe (`MF52A103F3950`):** Bond the sealed `MF52A103F3950` 10 kOhm NTC thermistor probe firmly against the side/base reference block of the levain jar / spreader using Kapton tape and thermal sleeve so it tracks the heated mass (`lag_s <= 10 s`) rather than bare heater element or ambient draft.
- **Door Ajar Sensor (`MDSR-7-10-20`, `MAG-N35-10X5X2`):** Mount the `MDSR-7-10-20` normally-open magnetic reed switch in the upper door frame (`D2` to `GND`) aligned within `5 mm` of the mating `MAG-N35-10X5X2` neodymium magnet glued on the top door edge (closed = door shut = `LOW`; open = door ajar = `HIGH`).
- **Ventilated Electronics Bay (`PERF-PROTO-WIRE`):** Mount `IRM-90-12`, `LM2596-BUCK-5V`, `A000066` Arduino Uno Rev3, `HW-125-MICROSD` (with `SD-CARD-8GB-FAT32`), and the `70 x 90 mm` FR4 perfboard (carrying `IRLZ44NPBF`, `RC0805FR-07220RL` 220 Ohm gate resistor, `0805W8F1002T5E` 10 kOhm resistors, `CC0805KRX7R9BB104` capacitor, and 4x `DB2ERM-5.08-2P-GN` / `WJ2EDGK-5.08-02P-14-00A` pluggable 2-pin 5.08 mm screw terminals J1-J4) inside the separate vented ABS electronics compartment outside the heated chamber (`R_th,ja = 8.0 K/W` at `29.0 C` Manila ambient). Mount `OLED-096-I2C-SSD1306` and `B3F-4055` fault reset pushbutton on the front bezel of the electronics bay.

## 2. Wiring & Pin Mapping

### Mains AC Input (220 V AC, 60 Hz, 10 A Manila Bakery Circuit)
- Mount `IEC-C14-INLET-SW` (fused IEC C14 inlet with DPST rocker switch and `2 A` slow-blow 250 V glass fuse) on the rear panel of the electronics bay.
- Connect `L` and `N` from the DPST switch output to `IRM-90-12` `AC/L` and `AC/N` terminals via terminal pair `J1` (`DB2ERM-5.08-2P-GN` / `WJ2EDGK-5.08-02P-14-00A`) using `18 AWG` (`0.75 mm^2`) 300 V insulated wire.
- Bond Protective Earth (`PE`) from the IEC C14 earth tab to the `AL-SPREADER-2MM` plate (`18 AWG` green/yellow ring terminal) and mains earth bus. Maintain `>= 8 mm` creepage/clearance between 220 VAC mains wiring and all 12 V / 5 V SELV wiring.

### 12 V DC & 5 V DC Power Distribution
- `IRM-90-12` `+V` (`12.0 V DC`, `6.7 A` max) -> `FUSE-INLINE-6A` (`6 A` DC inline fuse) -> `12V_BUS` (`18 AWG` red wire).
- `IRM-90-12` `-V` -> `GND_STAR` (`18 AWG` black wire).
- Feed `12V_BUS` and `GND_STAR` into `LM2596-BUCK-5V` `IN+` / `IN-` (pre-adjusted to `5.00 V DC`) and to `PFC1212DE-SALVAGED` `+12V` (yellow/red) and `GND` (black) via terminal pair `J2` (`5.08 mm`).
- Connect `LM2596-BUCK-5V` `OUT+` (`5.00 V DC`) and `OUT-` (`GND_STAR`) using `22 AWG` wire directly to `A000066` Uno `5V` and `GND` pins, `OLED-096-I2C-SSD1306` `VCC`/`GND`, and `HW-125-MICROSD` `VCC`/`GND` (bypassing the Uno's linear regulator so SD write bursts do not heat the controller).

### Controller I/O Table (`arduino_uno`, ATmega328P, 5.0 V logic)
| Signal | Uno Pin | Wire Gauge | Connection Details |
|---|---|---|---|
| Heater PWM Gate | `D9` | `22 AWG` | `220 Ohm` (`RC0805FR-07220RL`) series gate resistor to `IRLZ44NPBF` Gate; `10 kOhm` (`0805W8F1002T5E`) pull-down from Gate to `GND_STAR` |
| Heater Load | — | `18 AWG` | `12V_BUS` -> `HTR-12V-50W` (+) via terminal `J3` (`5.08 mm`); `HTR-12V-50W` (-) -> `IRLZ44NPBF` Drain; Source -> `GND_STAR` |
| Temp Probe | `A0` | `22 AWG` | `MF52A103F3950` NTC via terminal `J4` (`5.08 mm`) between `A0` and `GND`; `10 kOhm 1%` (`0805W8F1002T5E`) pull-up from `A0` to `5V`; `100 nF` (`CC0805KRX7R9BB104`) `A0` to `GND` |
| Fan PWM | `D10` | `22 AWG` | Direct to `PFC1212DE-SALVAGED` PWM wire (blue) |
| Fan Tach | `D5` | `22 AWG` | Direct to `PFC1212DE-SALVAGED` Tach wire (green/yellow), `INPUT_PULLUP` enabled |
| Door Switch | `D2` | `22 AWG` | `MDSR-7-10-20` reed switch between `D2` (`INPUT_PULLUP`) and `GND` |
| Fault Reset | `D3` | `22 AWG` | `B3F-4055` momentary tactile switch between `D3` (`INPUT_PULLUP`) and `GND` |
| MicroSD SPI | `D4,D11,D12,D13` | `24 AWG` | `HW-125-MICROSD` CS=`D4`, MOSI=`D11`, MISO=`D12`, SCK=`D13`, `VCC=5V`, `GND` |
| I2C OLED | `A4,A5` | `24 AWG` | `OLED-096-I2C-SSD1306` SDA=`A4`, SCL=`A5`, `VCC=5V`, `GND` (I2C addr `0x3C`) |

### Non-Volatile EEPROM Memory Map (`ATmega328P` internal 1024 B EEPROM)
- `0x00–0x01`: Magic word `0x4C56` (`uint16_t`)
- `0x02–0x05`: Temperature setpoint `29.4 C` (`float`)
- `0x06`: Latched fault code (`uint8_t`: `0=NONE`, `1=PROBE_RANGE`, `2=OVERTEMP`, `3=PROBE_DETACHED`)
- `0x07`: XOR checksum byte (`uint8_t`)

## 3. First Power-Up Checklist
1. Verify continuity and absence of shorts between `220 VAC L/N`, `PE`, `12V_BUS`, `5V`, and `GND_STAR` before applying mains power.
2. Disconnect `HTR-12V-50W` and `PFC1212DE-SALVAGED` at their `5.08 mm` screw terminals and disconnect `A000066` `5V` lead. Power on 220 VAC, adjust `LM2596-BUCK-5V` trimpot to `5.00 V DC` (+/-0.05 V), and confirm `12.0 V DC` (+/-2%) on `12V_BUS`.
3. Power off, reconnect `A000066`, insert `SD-CARD-8GB-FAT32` (FAT32 formatted) into `HW-125-MICROSD`, flash `design/firmware/levain_box/levain_box.ino` (`arduino:avr:uno`), power on, and confirm `OLED-096-I2C-SSD1306` shows `LEVAIN PROOFER 29.4C`, room temperature, and `SD:OK`.
4. Power down, reconnect `HTR-12V-50W` and `PFC1212DE-SALVAGED` (with both `FAN-GUARD-120MM` finger guards bolted in place), and proceed to `design/test_procedure.md`.
