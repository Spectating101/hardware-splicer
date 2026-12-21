# Assembly, Wiring, and First Power-Up Guide: `seedling-heat-mat-box`

## 1. System Architecture
- **Client & Environment**: Compact seedling propagation box for a nursery in Taoyuan, Taiwan (110 V AC 60 Hz mains, 15 A breaker, 1650 W max; rated up to 35 C ambient).
- **Thermal Chamber**: Insulated polypropylene box (`KW-PP-45L`, 520 x 360 x 280 mm) containing the salvaged 110 V AC hair-dryer heating duct (`DRYER-HTR-110V`, selected 800-1200 W coil tap) in series with the salvaged thermal cutoff (`DRYER-TCO-110V`), circulated by the salvaged 12 V 4-pin PWM server fan (`SRV-FAN-12V`) protected by a 120 mm steel wire finger guard (`FG-120MM`), blowing across the `AL5052-350x250x2` aluminum heat-spreader plate that supports the seedling tray.
- **Control & Safety Panel**: Separate IP65 ABS enclosure (`G212C`, 200 x 120 x 75 mm) mounted outside the damp propagation chamber. Houses the Arduino Uno R3 (`A000066`), DS3231 RTC (`DS3231-ZS042`), Mean Well 12 V 6.0 A / 72 W PSU (`LRS-75-12`), 5 V buck converter (`LM2596S-5V`), NTC pull-up resistor (`MFR-25FBF52-10K`), barrier terminal block (`WIRING-KIT-SB`), panel 12 A fuse (`FH-5X20-12A`), fault reset/override button (`PBS-16MM-NO`), and red fault LED (`EL-5MM-RED-470`). The `SSR-25DA` is bolted to the external `HS-SSR-40` aluminum heatsink outside the sealed enclosure with thermal paste so heat dissipates to ambient air.

## 2. Mechanical Assembly
1. **Heated Chamber (`KW-PP-45L`)**:
   - Line the interior base with non-flammable standoffs (ceramic/M4 stainless spacers from `WIRING-KIT-SB`) and mount `AL5052-350x250x2` 15 mm above the bottom floor to form a warm-air plenum.
   - Mount `SRV-FAN-12V` at the intake baffle blowing across the `DRYER-HTR-110V` mica-insulated heater assembly and under/across the aluminum spreader plate. Bolt `FG-120MM` finger guard over the fan intake using M4 screws (mandatory: high-RPM server fans bite fingers).
   - Mount `DRYER-HTR-110V` on ceramic standoffs inside the steel/mica duct baffle, ensuring zero contact with plastic walls (`>= 25 mm` air clearance) and clamping `DRYER-TCO-110V` directly on the heater outlet frame in series with the Hot (Line) wire.
   - Clamp the stainless probe `NTC-10K-3950-SS` tightly onto the underside center of `AL5052-350x250x2` with an aluminum clip and thermal grease so it cannot vibrate loose.
2. **Control Enclosure (`G212C`)**:
   - Cut panel openings for `FH-5X20-12A` (mains fuse), `PBS-16MM-NO` (Reset/Override), `EL-5MM-RED-470` (Fault LED), and drill cable gland ports (`WIRING-KIT-SB`) for `IS-034-14AWG` mains cord, heater AC leads, fan 12 V cable, and NTC probe cable.
   - Bolt `HS-SSR-40` to the outside wall of `G212C` and mount `SSR-25DA` onto it with thermal grease; pass control wires (`D6`, `GND`) and switched AC wires through sealed grommets.
   - Mount `LRS-75-12` (99 x 97 x 30 mm) on the left bay inside `G212C` (~192 x 112 x 68 mm internal); mount `A000066` (68.6 x 53.4 mm), `LM2596S-5V`, `DS3231-ZS042`, and `WIRING-KIT-SB` compact barrier/lever terminals in the right bay on M3 standoffs with `>= 10 mm` AC-to-DC clearance.

## 3. Complete Wiring Schedule (Every BOM Part Connected)

### 3.1 110 V AC Mains & Heater Power (14 AWG Stranded Copper, `IS-034-14AWG` + `WIRING-KIT-SB`)
- **Mains Line (Hot, Black)** -> `FH-5X20-12A` (12 A slow-blow fuse) -> split at `WIRING-KIT-SB` barrier block:
  1. Branch A -> `LRS-75-12` terminal `L`
  2. Branch B -> `SSR-25DA` terminal `1` (AC Load In) -> `SSR-25DA` terminal `2` (AC Load Out) -> `DRYER-TCO-110V` (thermal cutoff in series) -> `DRYER-HTR-110V` (800-1200 W tap) -> **Mains Neutral (White)**
- **Mains Neutral (White)** -> `WIRING-KIT-SB` -> `LRS-75-12` terminal `N` and `DRYER-HTR-110V` return.
- **Mains Protective Earth (Green)** -> `WIRING-KIT-SB` -> `LRS-75-12` terminal `PE` + `AL5052-350x250x2` chassis ground lug + `HS-SSR-40` heatsink ground lug.

### 3.2 Low-Voltage DC Distribution (12 V & 5 V; 18 AWG 12 V power, 22 AWG 5 V bus)
- `LRS-75-12` `+V` (12 V DC) -> `SRV-FAN-12V` Pin 2 (+12 V; verify by 4-pin connector key/position during `[FT-SRVFAN-SPIN]`) AND `LM2596S-5V` `IN+`.
- `LRS-75-12` `-V` (GND) -> `SRV-FAN-12V` Pin 1 (GND), `LM2596S-5V` `IN-`, and common DC ground bus on `WIRING-KIT-SB`.
- `LM2596S-5V` `OUT+` (trimmed to **5.00 V DC** before connecting!) -> `A000066` `5V` pin and `+5V` sensor/RTC bus.
- `LM2596S-5V` `OUT-` -> `A000066` `GND` pin.

### 3.3 Controller I/O (`A000066`, Arduino Uno R3; 22 AWG Signal Wiring)
- **Heater SSR (`SSR-25DA`)**: `A000066` Pin `D6` -> `SSR-25DA` terminal `3 (+DC)`; `A000066` `GND` -> `SSR-25DA` terminal `4 (-DC)`.
- **Temp Probe (`NTC-10K-3950-SS` + `MFR-25FBF52-10K`)**: `+5V` -> `MFR-25FBF52-10K` (10 kOhm 1%) -> node `A0` (`A000066` Pin `A0`) -> `NTC-10K-3950-SS` -> `GND`.
- **Circulation Fan (`SRV-FAN-12V`)**: `A000066` Pin `D9` -> `SRV-FAN-12V` Pin 4 (PWM blue wire); Pin 3 (Tach) left isolated/unconnected or monitored during bench check.
- **RTC (`DS3231-ZS042`)**: `VCC` -> `+5V`, `GND` -> `GND`, `SDA` -> `A000066` `A4`, `SCL` -> `A000066` `A5` (CR2032 cell installed).
- **Fault Reset / Manual Override (`PBS-16MM-NO`)**: One contact -> `A000066` Pin `D2` (internal `INPUT_PULLUP`), other contact -> `GND`.
- **Fault Indicator (`EL-5MM-RED-470`)**: `A000066` Pin `D13` -> 470 Ohm resistor -> LED anode -> LED cathode -> `GND`.

## 4. First Power-Up Procedure
1. **Before mains connection**: Verify `LM2596S-5V` output is trimmed to `5.00 V +/- 0.05 V` on bench supply with Uno disconnected.
2. Flash `firmware/seedling_box/seedling_box.ino` to `A000066` and set `DS3231-ZS042` to local Taoyuan time (`UTC+8`, 24-hour mode, clearing status register `0x0F` OSF bit 7) via I2C calibration sketch, then re-flash `seedling_box.ino`.
3. Verify ground continuity (`< 0.5 Ohm`) from `IS-034-14AWG` ground prong to `AL5052-350x250x2` and `HS-SSR-40`.
4. With `DRYER-HTR-110V` disconnected from SSR terminal 2, plug in 110 V mains: verify fan spins smoothly, Uno boots, and Fault LED stays OFF.
5. Connect `DRYER-HTR-110V` and verify box heats to `28.0 C +/- 0.5 C` and holds steady.
