# Assembly & Wiring Guide — Camera Lens Warming Pad

## 1. Design Basis & Specification Readings

This design resolves the specification parameters from the client brief as follows:

- **Mains & Supply Voltage (`mains_v = 240.0 V`, `supply_v = 12.0 V DC`)**: The system plugs into a **240 V AC, 50 Hz** wall outlet in Kuching, Malaysia (via a BS 1363 Type-G fused mains cord `394001-01`) feeding a Class-II double-insulated **12 V DC, 2.08 A (25 W)** external adapter (`GST25B12-P1J`). All internal power switching and the lens warming pad operate at **12 V DC** (and **5 V DC** for controller/display logic).
- **Ambient & Operating Temperature (`ambient_c = 32.0 C`, Lens Min `>= 32.0 C`)**: Electronics thermal headroom is verified at **32.0 C** Kuching ambient (`32.0 + 0.40 W * 38.0 K/W = 47.2 C < 85.0 C`). To guarantee the camera lens **never drops under 32.0 C** across sensor tolerance, thermal lag, and cooler air-conditioned indoor environments (15-25 C), the closed-loop controller regulates the lens barrel to a **40.0 C** working setpoint (`39.5 C .. 40.8 C` hysteresis band), leaving an `8.0 C` margin above `32.0 C` and `>= 15 C` below lens optical adhesive limits.

## 2. Bill of Materials & Salvage Rationale

No salvaged parts from `server-psu-12v`, `phone-android-cracked`, or `ups-dead-battery` are used:
- `server-psu-12v` (50-62 A, 500-750 W enterprise brick) is heavy, noisy, exposes a 50 A short-circuit fire hazard, and contradicts the requested compact 12 V DC wall/desktop adapter.
- `phone-android-cracked` carries cracked glass and swollen Li-ion battery fire hazards, consumes ~1.5-3 W continuously, and requires an Android OS host rather than a compact `0.08 W` SSD1306 OLED readout with deterministic bare-metal watchdog safety.
- `ups-dead-battery` enclosure is a large, heavy (>2 kg) lead-acid battery cabinet with mains transformer cutouts and potential acid residue, unsuitable for a compact 66x66x28 mm portable camera bag controller.

Every part in `machine.json` is wired and mounted in this assembly (no unused components).

## 3. Wiring & Pinout Table

Use **20 AWG** silicone-insulated stranded wire for all 12 V DC / heater power paths (`>= 1.0 A`) and **24 AWG** wire for 5 V logic, I2C, and sensor signals.

| From | Signal / Pin | Wire Gauge | To | Notes |
|---|---|---|---|---|
| Wall Outlet (240V AC, Type G) | L / N (Class-II) | BS 1363 Cord | `GST25B12-P1J` IEC C8 inlet | 3 A fused UK/Malaysia Type-G plug to C7 (`394001-01`) |
| `GST25B12-P1J` 12V Plug | Center (+) | 20 AWG | `PJ-002A` Barrel Jack Tip -> `0217002.HXP` 2 A Fuse | Fused `V12_RAW` input |
| `GST25B12-P1J` 12V Plug | Sleeve (-) | 20 AWG | `PJ-002A` Barrel Jack Sleeve (`GND`) | Star ground bus on protoboard |
| `V12_RAW` (post-fuse) | `V12_RAIL` | 20 AWG | `SMBJ15A` cathode, `470 uF` (+), `100 nF`, `D24V5F5` VIN, Heater (+) | Anode / (-) to `GND`; TVS clamps >16.7 V |
| `D24V5F5` Buck | `VOUT` (+5 V) | 24 AWG | Arduino Uno `5V` pin, `OLED` `VCC`, `TMP36GT9Z` Pin 1 (`+Vs`) | Bypass `TMP36` with `100 nF` at sensor |
| `D24V5F5` Buck | `GND` | 24 AWG | Arduino Uno `GND`, `OLED` `GND`, `TMP36GT9Z` Pin 3 (`GND`) | Common star ground |
| Arduino Uno `D9` | Heater Gate PWM/Ctrl | 24 AWG | `100 ohm` series resistor -> `IRLZ44NPBF` Gate (Pin 1) | `10 kOhm` pull-down from Gate to `GND` |
| `SRFG-105/10-12V` Heater | Pad (+) | 20 AWG | `V12_RAIL` (and `1N5819` cathode) | 12 ohm, 12 W @ 12 V |
| `SRFG-105/10-12V` Heater | Pad (-) | 20 AWG | `IRLZ44NPBF` Drain (Pin 2) (and `1N5819` anode) | `1N5819` across pad clamps lead inductance |
| `IRLZ44NPBF` | Source (Pin 3) | 20 AWG | `GND` star bus | Low-side switch |
| `TMP36GT9Z` | `VOUT` (Pin 2) | 24 AWG | Arduino Uno `A0` | `100 kOhm` pull-down at `A0` to `GND` (open-wire -> 0 V fault) |
| `Waveshare 11157` OLED | `SDA` / `SCL` | 24 AWG | Arduino Uno `A4` (`SDA`) / `A5` (`SCL`) | I2C address `0x3C`, 5 V tolerant |
| `B3F-1000` Reset Button | Contact A / B | 24 AWG | Arduino Uno `D2` / `GND` | Uses internal `INPUT_PULLUP`, 50 ms debounce |

## 4. Mechanical Assembly Steps

1. **Control Box Prep (`Hammond 1593KBK`)**:
   - Drill panel cutouts in `1593KBK` for the `PJ-002A` DC barrel jack, `03453LF1H` inline 2 A fuse holder, `B3F-1000` fault-reset button cap, strain-relieved cable grommet for the lens pad umbilical, and rectangular window/standoffs for the `11157` 0.96" OLED display, plus small ventilation slots on opposite walls to keep `R_th_ja <= 38 K/W`.
2. **Perfboard Power & Switch Assembly**:
   - Solder `SMBJ15A` TVS, `470 uF 25 V` electrolytic (`ECA-1EM471`), `100 nF` ceramic bypass, `D24V5F5` 5 V buck regulator, `IRLZ44NPBF` MOSFET, `100 ohm` gate resistor, `10 kOhm` gate pull-down, `100 kOhm` `A0` pull-down, `1N5819` freewheeling diode, and 2-pin/3-pin screw terminals for the heater pad and TMP36 umbilical onto the perfboard.
   - Verify no solder bridges between `V12_RAIL`, `+5V`, and `GND` with a multimeter before attaching the Arduino Uno.
3. **Controller & Display Integration**:
   - Flash `design/firmware/lens_warmer/lens_warmer.ino` to the Arduino Uno (`arduino:avr:uno`) via USB before connecting 12 V power (setpoint is persisted in ATmega328P EEPROM bytes `0..6` with magic `0x4C57` and XOR checksum).
   - Connect `D24V5F5` 5 V output to Arduino `5V` and `GND` (do not plug USB and external 5 V buck simultaneously unless using a power-only barrel adapter).
   - Mount the OLED screen behind the lid window and connect `VCC`, `GND`, `SDA (A4)`, `SCL (A5)`.
4. **Lens Warming Pad & Sensor Probe Mounting**:
   - Position the `TMP36GT9Z` flat face directly against the inner lens-contact side of the `SRFG-105/10-12V` pad near the center of the heating zone, secured with Kapton/polyimide tape and insulated from ambient air by the neoprene/Velcro outer wrap.
   - Solder the `100 nF` decoupling capacitor directly across `TMP36` `+Vs` and `GND` leads, insulate all three leads with heat-shrink tubing, and route the 5-conductor umbilical (2x 20 AWG heater, 3x 24 AWG sensor) through the enclosure strain relief.

## 5. First Power-Up Sequence

1. Leave the 240 V mains cord unplugged. Visually inspect polarity on `PJ-002A`, `470 uF` cap, `SMBJ15A`, `1N5819`, and `TMP36GT9Z`.
2. Wrap the warming pad snugly around a test aluminum/glass lens barrel (do not power pad coiled tightly in free air without thermal mass).
3. Plug `GST25B12-P1J` into 240 V mains (via `394001-01`), verify `12.0 V +/- 0.3 V` at the adapter barrel plug, then connect to `PJ-002A`.
4. Confirm the OLED initializes within 1 s, shows `LENS WARMER`, current `TEMP: XX.XC`, `SET : 40.0C`, and stays `HEAT: OFF` during the 2-second startup grace period before engaging `HEAT: ON`.
