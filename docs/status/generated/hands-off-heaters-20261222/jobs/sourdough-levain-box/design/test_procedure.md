# First-Unit Bench Test Procedure — Manila Bakery Sourdough Levain Proofer Box

## 1. Salvaged Donor First Tests & Pickup Selection
- `[FT-SRVFAN-SPIN]` Spin `PFC1212DE-SALVAGED` on a bench 12 V current-limited supply (4.5 A limit) with `FAN-GUARD-120MM` wire finger guards fitted on both faces; verify smooth bearing operation (reject crunching bearings or melted hub), PWM speed modulation from 20% to 100% duty cycle on `D10`, and valid tach pulse output on `D5`.
- `[PICKUP-PFC1212DE-SALVAGED-I_DRAW_A]` Measure steady full-speed (100% PWM) current draw at `12.0 V DC` on the bench supply; accept only a unit drawing between `1.0 A` and `1.5 A` (`12–18 W` max).

## 2. Electrical & Safety Pre-Checks
- **Mains Insulation & Earth Continuity:** Confirm `PE` to `AL-SPREADER-2MM` resistance `< 0.5 Ohm` and no continuity (`> 10 MOhm`) between `220 VAC L/N` and `12V_BUS` / `GND_STAR` / `PE`.
- **Power-Up & Rail Accuracy:** Under no-load and full-heater load (`50 W`), confirm `12V_BUS` stays `11.7–12.3 V DC` and `LM2596-BUCK-5V` / Uno `5V` rail stays `4.85–5.15 V DC`. Confirm total mains AC draw `<= 79 W` peak (`<= 0.4 A` on the `10 A` breaker).
- **Thermal Margin (Electronics Bay):** Run continuous `20 W` heater load at `29.0 C` room ambient for 60 min and verify `IRM-90-12`, `LM2596-BUCK-5V`, `IRLZ44NPBF`, and `A000066` surface temperatures remain `<= 60 C` (design limit `< 85.0 C`).

## 3. Probe Fault, Latch, and Reset Verification
- **Open-Probe Fault (`> 4.75 V`):** Unplug the `MF52A103F3950` NTC probe after the 1 s power-up grace period. Verify heater PWM drops to `0%` immediately, `FAULT_PROBE_RANGE` latches to EEPROM (`0x06`) within `0.5 s`, OLED shows `FLT:PROBE`, and the SD log records `FAULT_PROBE_RANGE`.
- **Shorted-Probe Fault (`< 0.25 V`):** Short `A0` to `GND` via a 10 Ohm test resistor. Verify heater drops to `0%`, `FAULT_PROBE_RANGE` latches, and power-cycling maintains the latched OFF state until the short is removed and `PIN_FAULT_RESET` (`B3F-4055`, `D3`) is pressed.
- **Detached-Probe Watchdog:** Remove the NTC probe from the heated spreader so it reads `29.0 C` room air while heater drives. Verify `FAULT_PROBE_DETACHED` latches once `>= 1300 J` is injected over `>= 45 s` without `>= 0.08 C` rise, keeping chamber temperature `< 30.0 C`.
- **Hot-Start Non-Latching:** Warm the probe to `32.0 C` (`< 45.0 C` overtemp trip) and boot; verify heater stays `0%`, fan turns `0%` (`>= 29.70 C`), no fault latches, and control resumes once cooled to `29.4 C`.

## 4. Functional Checks Not Covered by Automated Simulation
- **Door-Ajar SD Logging (`if the door is left ajar, log it to the SD card`):** With the box closed and regulating at `29.4 C`, open the door (`~2 cm` ajar so `MDSR-7-10-20` separates from `MAG-N35-10X5X2`) for `10 s`. Verify:
  1. `OLED-096-I2C-SSD1306` displays `DOOR:AJAR`.
  2. `LEVAIN.CSV` on `SD-CARD-8GB-FAT32` records a `DOOR_AJAR` row (`timestamp_s,DOOR_AJAR,temp_c,0`) after `5 s`.
  3. Closing the door logs `DOOR_CLOSED` and normal temperature control continues safely (`<= 29.65 C`).
- **Sub-29 C Cold-Room Heating Test (`keep between 27 and 30 C`):** Ask the bakery whether nighttime/air-conditioned room ambient ever drops below `29.0 C` (e.g., `20–25 C`). Place the unit in a `22–24 C` air-conditioned room (or chilled chamber) with a `1.1 kg` water/levain jar test load; verify the `50 W` heater brings the jar from ambient into `27.0–30.0 C` and holds `29.4 C +/- 0.3 C` without exceeding `30.0 C`.
- **Digital Display & Fan Verification:** Confirm OLED updates every `1 s` with readable `T`, `SP`, `HTR%`, `FAN%`, door/fault status, and `SD:OK`, and confirm `PFC1212DE-SALVAGED` spins smoothly at `20%` PWM when `< 29.70 C` and stops at `>= 29.70 C` or on latched fault.
