# Design Decisions — Epoxy Cup Heated Base Plate

## 1. Salvage vs. New Parts Analysis (No Client `inventory.json` Provided)
All catalogued salvage donors were evaluated against total cost (parts + teardown/testing labour), electrical/thermal safety ratings, and environmental sealing for a 110 V AC workshop heater in humid Yilan:

| Needed Function | Candidate Salvage Donor(s) | Donor Cost + Labour | New Off-the-Shelf Alternative | New Cost | Decision & Rationale |
|---|---|---|---|---|---|
| 5 V logic rail (`charger_5v`) | `phone-android-cracked` | NT$100-340 + 2.5 h | `RECOM R-78E5.0-1.0` | NT$145 | **Buy new**: cracked phone only yields an unenclosed 0.5 A worst-case USB charger and carries a Li-ion battery hazard next to a 52-68 C heater. |
| 24 V heater bus (`psu_24v`) | `printer-3d-broken` | NT$1,200-2,800 + 2.5 h | `Mean Well LRS-150-24` | NT$520 | **Buy new**: broken Ender-3 donor costs 2.5-5x more than a new enclosed Mean Well LRS-150-24 with guaranteed 115 V terminal block and UL/CE isolation. |
| Heated plate (`aluminum_frame`) | `printer-3d-broken` | NT$1,200-2,800 + 2.5 h | `MISUMI AL6061-150-150-8` | NT$380 | **Buy new**: 3D printer gives slotted 2020/2040 extrusions, not a flat 8 mm precision thermal spreader plate. |
| Heater element (`heater`) | `toaster-oven-used`, `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used` | NT$200-600 + 2.5 h | `Keenovo SH-150X150-24V-100W` | NT$420 | **Buy new**: all donors use 110 V AC 350-1500 W open coils or curved kettle/pot elements that cannot bond flat to a 150x150 mm plate, pose shock hazards on resin spills, and overshoot 68 C. |
| Backup thermal fuse (`thermal_cutoff`) | `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used` | Donor + 2.5 h | `NEC Schott SF70E` (73 C) | NT$25 | **Buy new**: donor cutoffs are rated 130-216 C (far above our 68 C limit) and used one-shot fuses cannot be non-destructively verified. |
| Status display (`display`) | `phone-android-cracked` | NT$100-340 + 2.5 h | `Waveshare 0.96" I2C OLED` | NT$140 | **Buy new**: cracked phone display is oversized (4.5-6.5"), fragile, and requires Android/USB bridge instead of deterministic I2C readout. |
| Alarm buzzer (`audio`) | `phone-android-cracked` | NT$100-340 + 2.5 h | `Murata PKM22EPPH4001-B0` | NT$35 | **Buy new**: phone yields an unamplified dynamic micro-speaker (not a self-oscillating 5 V piezo buzzer) and carries Li-ion battery risk. |
| Sealed enclosure (`enclosure`) | `ups-dead-battery` | Donor + 2.5 h | `Hammond 1590Z166` (IP66) | NT$850 | **Buy new**: UPS housing has ventilated louvers and battery compartment cutouts, failing Yilan IP54/IP66 humidity & epoxy-spill sealing. |
| Enclosure cooling (`cooling_blower`) | `server-rack-fans` | NT$80-250 + 2.5 h | Passive die-cast box | NT$0 extra | **Omit fan**: natural convection keeps electronics at 66.2 C (< 85 C) at 35 C ambient without blowing dust onto open epoxy cups. |

## 2. Electrical Architecture: Isolated 24 V DC SELV Heater vs. 110 V AC Direct Heater
- **Chosen**: `Mean Well LRS-150-24` (110 V AC -> 24 V DC SELV, 159x97x30 mm inside `Hammond 1590Z166` 222x146x100 mm) + `IRLZ44NPBF` N-MOSFET + 100 W 24 V silicone heater.
- **Why**: Epoxy cup warming involves liquid resin handling and potential spills on the base plate. Running 24 V DC SELV on the heated plate (rather than 110 V AC directly under the cup) eliminates shock risk at the work surface while grounding the aluminum plate to Mains PE. Continuous PWM via MOSFET avoids mechanical relay contact wear.

## 3. Sensor-Loss & Over-Temperature Defense-in-Depth
- **Hold 52.0 C, Ceiling < 68.0 C**: PID control (`Kp=0.16, Ki=0.0040, Kd=1.20`) with a hard software clamp (`0%` duty above `53.8 C`) and latching fault at `>= 67.0 C`.
- **Sensor Dropout Protection**:
  1. **Open / Short**: Immediate cutoff (< 100 ms scan) if `A0` reads `< 0.32 V` (short/over-range) or `> 3.80 V` (open wire/pull-up to 5 V).
  2. **Detached Probe**: (a) Sudden drop `>= 2.8 C` within `2 s` triggers immediate latch; (b) if commanding `>= 65%` duty below `49 C` and temperature rises `< 0.55 C` over `18 s`, latches fault before an unmeasured `0.6x` mass plate can reach `68 C`.
  3. **Independent Hardware Cutoff**: `KSD301-M-60C-NC` (manual-reset 60 C switch, opens at 57-63 C, strictly < 68 C and 8 C above 52 C) in series with +24 V heater supply, backed by a `73 C` `SF70E` thermal fuse. When `KSD301` trips open, it remains latched open until manually reset, and if the plate cools below 49 C the MCU watchdog also latches `FAULT_SENSOR_DETACHED`.
- **Timer & Persistence**: Countdown timer (default 60 min, adjustable 15-180 min in 15-min steps) stored in ATmega328P EEPROM (`0x0000` magic `0xA5`, `0x0001..0x0002` minutes).
