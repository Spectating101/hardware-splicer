# Job: salvage-first seed home lab power, thermal, and agent-dock spine

Design Machine #1 for Hardware Splicer's physical bootstrap loop: a salvage-first home lab compute, power, safety, and telemetry spine built from second-hand Taiwanese surplus donors (a retired office mini-PC Linux host, a salvaged 12 V server PSU, a 24 V PSU and aluminum extrusion frame from a broken 3D printer, pulled server PWM fans, and a scrapped phone camera) wired through a hardwired emergency-stop and thermal cutoff chain to an ATmega2560 agent bench controller and a standardized Bay 3 expansion dock for Machine #2 (a future robot arm or fabricator).

## Why this machine exists

Hardware Splicer already passes simulated PCB, firmware, PLC, and structural suites in software, but remains simulation-only until an autonomous host can safely energize, monitor, current-limit, cool, and emergency-cut real hardware on a desk without burning up parts or unattended power supplies. Deliver a buildable design kit in `design/` that passes every electrical, firmware, thermal, watchdog, and salvage check.

## Power bays and safety architecture

- **Mains feed:** 220 V single-phase AC (`l`, `n`, `pe`) behind a two-pole main breaker (`BREAKER_2P_16A`).
- **Always-on control supply (`p12c` / `v0`):** 12 V 5 A supply (`PSU_12V_5A`) powering the ATmega2560 bench controller, latching safety coil, and telemetry even if a downstream test bay shorts or trips.
- **High-current salvaged power buses:**
  - 12 V server PSU (`PSU_12V_50A`) feeding **Bay 1** (compute host + cooling/accessories, switched by controller output `q1`, protected by `PTC_HOLD_3A` or `RLY_12VDC_10A`) and **Bay 2** (Device-Under-Test workbench bay, switched by controller output `q2`, protected by `FUSE_3A` so a dead short on a prototype board clears cleanly without sagging the control rail).
  - 24 V 3D-printer PSU (`PSU_24V_10A`) feeding **Bay 3** (standardized Machine #2 robotics / fabricator expansion dock, switched by controller output `q3`, protected by `FUSE_3A`).
- **Hardwired latching safety chain (`safe_ok`):**
  - Series string: always-on 12 V control -> NC emergency stop (`ESTOP_NC_10A`) -> NC enclosure over-temperature switch (`TSW_NC_70C` at 70 °C) -> parallel manual Reset pushbutton (`PB_NO_10A`) + sealing contact of a 12 V safety relay (`RLY_12VDC_10A`).
  - Once pressed/overheated, the safety relay and main 50 A 3-pole power contactor (`CONTACTOR_12VDC_50A`, cutting all three bay power paths) drop open and **stay latched off** after E-stop release or cooldown until the physical Reset button is pressed.
  - `safe_ok` (~12 V when latched, 0 V when tripped) is fed back to the controller.

## Serial agent protocol & firmware rules

Choose `arduino_mega_2560` (`arduino:avr:mega`, `5.0 V` analog scale) in `machine.json`:

- **USB Serial (`115200` baud, newline-terminated):**
  - `PING` -> replies `PONG` and resets the 15 s host heartbeat watchdog timer.
  - `BAY <1|2|3> <ON|OFF>` -> energizes/de-energizes Bay 1/2/3 only when no fault is latched (`OK BAY <n> <ON|OFF>`, else `ERR FAULT`).
  - `LIMIT <1|2|3> <amps>` (`0.5` to `3.0` A, bounded by 3 A branch PTC/fuses) -> sets the bay's software overcurrent trip threshold, saves it to **EEPROM**, and replies `OK LIMIT <n> <amps>`. Default limits on fresh EEPROM: Bay 1 `2.8 A`, Bay 2 `3.0 A`, Bay 3 `3.0 A`.
  - `RESET` -> clears a latched software fault only if `safe_ok` is HIGH, temperature is valid and below `55 °C`, and overcurrent is cleared (`OK RESET`, else `ERR CANNOT_RESET`).
  - `STATUS` -> replies telemetry line containing `T=<temp_c>` and `I=<i1>,<i2>,<i3>` plus fault/bay state.
- **Sensors & scaling (0-5 V ADC):**
  - Temperature: linear `0.5 V + 0.04 V/degC` (0 to 100 °C). Any reading below `0.25 V` is a **broken sensor wire**: within `2.0 s` shed Bay 2 and Bay 3, force `fan_high` ON (fail-safe cooling), and light the alarm.
  - Current sensors (Bay 1, Bay 2, Bay 3): linear `0.5 V/A` (0 to 10 A). Exceeding the active bay's current limit cuts that bay within `1.0 s`, latches fault on that bay, and lights the alarm without dropping Bay 1 when Bay 2/3 trips.
- **Thermal staging & host watchdog:**
  - `fan_low` ON at `>= 36 °C` (hysteresis off `< 33 °C`); `fan_high` ON at `>= 46 °C` (hysteresis off `< 42 °C`).
  - Software thermal shed at `>= 62 °C`: shed Bay 2 & Bay 3 within `1.5 s`, hold fans high, latch thermal fault, and light alarm.
  - If `PING` heartbeat stops for `> 15 s` while Bay 2 or Bay 3 is ON, shed Bay 2 & Bay 3 within `18 s`, keep Bay 1 alive so the host can still be inspected, and light the alarm.
  - **Hardwired E-stop & power loss safety:** when `safe_ok` goes low, drop ALL bays within `0.5 s`, latch fault, and never auto-energize any bay when `safe_ok` returns or after a power cut.

## Salvage-first requirements (`machine.json`)

- Salvage first, line by line: salvaged lines carry `"origin": "salvaged"` and a valid donor ID from `src/hardware_splicer/data/junk_devices.json` (`"donor": "<id>"`). A bought line of a kind some catalogued donor provides (supply, fan, stepper, pump, camera, battery, extrusion...) must say in `"why_not_salvaged"` why no donor was used. Salvage only parts the brief needs: an independent review blocks salvaged parts added to count donors, and bought-part reasons that do not hold.
- Every SPICE `world_models.lib` part placed in `electrical/homelab.cir` must be claimed in `bom[].model`.
- Deliver in `design/`: `electrical/homelab.cir`, `firmware/homelab/homelab.ino`, `machine.json`, `wiring.md`, `panel_layout.svg`, `params.md`, and `test_procedure.md`.


### Salvaged mechanical fit
Mechanical salvaged BOM lines must declare `salvage_interfaces` keyed by BOM part_number in `design/machine.json`, with donor ID, catalogue part key and explicit native-mm axial gauge. See `docs/SALVAGE_FIT.md` for fields. Missing geometry/interface or kernel disagreement is HOLD and blocks acceptance; digital clearance does not certify the physical donor.
