# Epoxy Degassing Heat Tray — First-Unit Bench Test Procedure

Perform all tests on the assembled first unit before shipping any of the three production units. Record measured values against the pass thresholds below.

## 1. Unpowered Safety & Isolation Checks
1. **Protective Earth (PE) Continuity**: Measure resistance from IEC C14 `PE` pin to (a) aluminum tray plate (`AL6061-200X200X6`) and (b) metal enclosure chassis (`1456RL1BKBU`).
   - **Pass threshold**: `< 0.10 ohm` at both points.
2. **Primary-to-Secondary & Primary-to-PE Insulation**: With `MR1-110-C5N-BBAA` switch ON and fuse installed, measure DC resistance at 500 V (or high-range multimeter) from `L`/`N` to `PE` and from `L`/`N` to Arduino `5V`/`GND`.
   - **Pass threshold**: `> 10 MOhm` (OL).
3. **NTC Divider Verification**: Measure resistance across `A0` to `GND` (powered off, probe connected at ~25 C) and pull-up resistor `0603WAF1002T5E` (`5V` to `A0`).
   - **Pass threshold**: `NTC = 10.0 kOhm +/- 2%` at 25 C; `R_pullup = 10.0 kOhm +/- 1%`.

## 2. Low-Voltage Rail & UI Verification
4. **Isolated 5 V Rail (`IRM-05-5`)**: With heater pad disconnected at `J2`, plug into 110 V AC behind a GFCI/20 A breaker and switch ON. Measure `5V` to `GND` on Arduino Uno Rev3.
   - **Pass threshold**: `4.85 V <= V_5V <= 5.15 V` DC, ripple `< 100 mVpp`.
5. **Front Panel Display & Controls**:
   - Verify `104030003` (TM1637) display shows ambient tray temperature in `XX.XC` format matching a calibrated reference thermocouple within `+/- 1.0 C`.
   - Press `ADJ` (`D5`) while timer is paused: verify preset increments `+5 min` (`15:00 -> 20:00`, cycling `5..120`), then power-cycle mains and verify the updated preset persists in EEPROM (`0x05..0x06`).
   - Press `START` (`D4`): verify countdown ticks down `1 s/s` and display alternates between temperature and `MM:SS` every `2.0 s`. At `00:00`, verify buzzer (`MLT-9650`) beeps and display shows `End`.

## 3. Closed-Loop Thermal & Accuracy Test (250 g Epoxy Cup Load)
6. **Heat-Up & Steady-State Hold**: Place a cup containing 250 g of room-temperature epoxy resin (or equivalent thermal mass) on the center of the tray and attach an independent reference thermocouple into the mixture.
   - **Pass thresholds**:
     - Mains draw while heating: `150 W +/- 10%` (`~1.36 A` at `110 V AC`, well below `2200 W` / `20 A` limit).
     - Peak overshoot during warm-up: `<= 58.5 C` (strictly `< 60.0 C` brief limit, within `+1.0 C` of `57.5 C`).
     - Steady-state mixture temperature (after settling, 30 min hold): `56.5 C <= T_mix <= 58.5 C` (`57.5 C +/- 1.0 C`, strictly inside `[55.0, 60.0] C`).
     - Electronics enclosure internal ambient temperature (after 30 min at 35 C room/chamber): `< 85.0 C` (target `<= 55 C`).

## 4. Probe Failure & Over-Temperature Cutoff Tests
7. **Probe Open-Circuit Fault**: While heating, unplug/open one lead of `MF52A103F3950 (A1)`.
   - **Pass threshold**: `A0` rises to `> 4.60 V`; SSR (`D3`) drops `LOW` (`0 V AC` at heater) within `< 0.5 s`, buzzer sounds continuously, and display latches `Er 1`. Reconnecting probe alone does NOT restart heater until `ADJ`/`START` is held for `>= 1.0 s`.
8. **Probe Short-Circuit Fault**: Short `A0` to `GND`.
   - **Pass threshold**: `A0` drops `< 0.15 V`; SSR turns OFF within `< 0.5 s`, buzzer sounds, display latches `Er 1`, and stays latched until fault is cleared and reset button is held `>= 1.0 s`.
9. **Probe Detached from Tray**: While tray is heating from cold (`< 50 C`), detach the NTC lug from the aluminum plate so it reads room air (~25 C).
   - **Pass threshold**: Firmware trips `Er 2` (if `>= 1.8 C` drop while heating) or `Er 3` (if `< 0.35 C` rise over `25 s` at `>= 90%` duty); tray temperature never exceeds `60.0 C`.
10. **Hardwired Thermal Cutoff (`KSD301-75C-MR-NC`)**: Bypass SSR in a controlled bench test (or warm `KSD301` body with hot air) to verify `KSD301-75C-MR-NC` opens cleanly around `75 C +/- 5 C`, removes AC from heater, and **remains open** upon cooling until its manual reset button is pressed.
