# Assembly & Wiring Guide — Herb Infusion Cup (`herb-infusion-cup`)

## 1. Supply Architecture & Resolution of Reader Disagreement
This design resolves the two supply readings in `brief.md` as follows:
- **Mains wall supply (`mains_v`)**: **220 V AC, 50 Hz** (standard Chiang Mai / Thailand clinic wall outlet).
- **Internal DC rail (`supply_v`)**: **24 V DC** supplied by an enclosed, medical/ITE-grade external AC-DC adapter (`Mean Well GST90A24-P1M`, rated 90–264 V AC in, 24 V DC 3.75 A out).
- `power_budget` in `design/machine.json` accounts for the **full wall AC draw** (including adapter conversion losses at 88% efficiency: ~27.3 W nominal, ~46.8 W peak).
- `design/electrical/power_path.cir` models the **24 V DC system rail** downstream of the adapter, verifying +/-5% regulation (`[22.80, 25.20]` V) at 24 W nominal load.

## 2. Wiring & Pinout
| Function | BOM Part | Controller Pin / Rail | Wire Gauge | Notes |
|---|---|---|---|---|
| 24 V DC Input | CUI `PJ-002AH` -> Littelfuse `02183.15MXP` (3.15 A) | `V24_RAIL` / `GND` | 18 AWG (0.82 mm^2) | Reverse-polarity P-FET + `SMBJ26A` TVS + 470 uF 50 V cap |
| 5 V Logic Buck | Pololu `2851` (`D24V22F5`) | `V24_RAIL` -> `5V` (Arduino `5V` pin) | 20 AWG (0.52 mm^2) | Common ground star point at barrel input |
| 40 W Heater Pad | Keenovo `KEENOVO-24V40W-70MM` | `+24V` to pad, pad `-` to `IRLZ44NPBF` Drain | 18 AWG (0.82 mm^2) | Source to `GND`; Gate via 220 ohm to `D9` + 10 kohm pull-down to `GND` |
| Temp Probe | Semitec `103AT-2` (10 kohm NTC, B=3950) | `A0` (10 kohm 1% pull-up to `5V`, NTC to `GND`) | 24 AWG (0.20 mm^2) | Add 100 nF ceramic cap `A0`-`GND`; thermally bonded to cup wall with RTV silicone |
| OLED Display | Adafruit `326` (SSD1306, `0x3C`) | `VCC`->`5V`, `GND`->`GND`, `SDA`->`A4`, `SCL`->`A5` | 24 AWG (0.20 mm^2) | Shared I2C bus |
| Tip-Over IMU | Adafruit `3886` (MPU-6050, `0x68`) | `VCC`->`5V`, `GND`->`GND`, `SDA`->`A4`, `SCL`->`A5` | 24 AWG (0.20 mm^2) | Bolted flat to horizontal base inside `1591XXDSBK` |
| UI Buttons | Omron `B3F-1000` (3x) | `D2` (Start/Reset), `D4` (Timer), `D5` (Log) to `GND` | 24 AWG (0.20 mm^2) | Internal `INPUT_PULLUP` enabled |
| Status LED & Buzzer | `WP7113ID` (330 ohm series) / `PKM22EPPH4001-B0` | `D7` (LED), `D6` (Buzzer) | 24 AWG (0.20 mm^2) | Mounted on front panel |

## 3. Mechanical Assembly
1. Mount the 40 W silicone heater pad (`KEENOVO-24V40W-70MM`) to the underside of the 300 mL 304 stainless steel cup using its PSA backing and silicone retainer ring.
2. Bond the `103AT-2` NTC probe directly onto the lower sidewall of the stainless cup with thermally conductive silicone adhesive and cover with the insulating silicone sleeve.
3. Mount the Pololu `2851` buck converter, Arduino Uno Rev3 (`A000066`), `IRLZ44NPBF` MOSFET, and `3886` MPU-6050 board inside the Hammond `1591XXDSBK` base enclosure on M3 brass standoffs (keep the MPU-6050 PCB strictly level with the enclosure base).
4. Cut panel openings in `1591XXDSBK` for the `PJ-002AH` DC jack, `01500322Z` fuse holder, `326` OLED bezel, 3x `B3F-1000` switches, LED, and buzzer.
5. Seat the insulated stainless cup assembly into the top recess of the base enclosure so heater and NTC leads enter cleanly with strain relief.

## 4. Non-Volatile Memory Map (ATmega328P Internal EEPROM)
- `0x0000..0x0003`: Magic header `0x48455242` (`"HERB"`)
- `0x0004..0x0007`: Target temperature setpoint (`165.0` F = `73.89` C)
- `0x0008..0x0009`: Saved timer duration preset in minutes (`15..240`, default `120`)
- `0x0010..0x0011`: Total tip-over event counter (`uint16_t`)
- `0x0012..0x0013`: Ring buffer write index (`0..31`)
- `0x0020..0x019F`: 32-slot tip-over ring log (each 12 bytes: `uptime_s`, `temp_deci_c`, `timer_rem_s`, `seq`, `checksum`)

## 5. First Power-Up
1. Verify fuse continuity and polarity at `PJ-002AH` before connecting the Arduino Uno Rev3.
2. Connect the `GST90A24-P1M` adapter (unloaded first) and confirm `24.0 V +/- 0.5 V` at the barrel plug.
3. Power the base with the cup empty/water-filled for initial checkout; verify OLED displays live temperature and `5.0 V` rail is `4.95..5.05 V`.
4. Flash `firmware/infuser/infuser.ino` via `arduino-cli` (`fqbn: arduino:avr:uno`).
