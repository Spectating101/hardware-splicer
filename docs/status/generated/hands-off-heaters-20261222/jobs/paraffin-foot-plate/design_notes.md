# Notes (yours: read first, update before you stop)

## Turn 1
- Read `brief.md`, `faults.md`, `acceptance.py`. `inventory.json`, `TOOLS.md`, `function_spec.json`, `design/` do not exist yet.
- Brief requirements for `paraffin-foot-plate`:
  - Spa in Da Nang, foot-warming plate, 220V mains, 16A breaker (max_load_w = 3520 W).
  - Ambient 28 C; must not drop under 40 C during morning prep; start at 7:30 am; includes a display; budget NTD 7500.
  - Thermal check: `ambient_c + sustained_power_w * effective_r_th_ja_k_per_w < 85 C` (electronics dissipation).
  - Firmware simulation check (`function.*` + `controller.*`): compiled sketch tested on heating from room temp, starting hot, probe stuck at both ends, probe fallen off mass, across 0.6x and 1.6x mass and loss.
  - Salvage check: `phone-android-cracked` listed as donor for `display`; bought parts matching catalogued donor needs require `why_not_salvaged`.
- Submitted `requests/001.json` with `hs_junk_lookup` and 5 `hs_price_parts` queries to inspect available catalog parts, controllers, pricing, and junk donors.
- Next: Read `results/001.json`, design the electrical/thermal/mechanical architecture and firmware, and check with `hs_price_parts` / `hs_bom_check` / `simulate`.

## Turn 2
- Read `results/001.json` (junk donors and JLCPCB price queries) and `acceptance.py`.
- Designed complete `paraffin-foot-plate` architecture under `design/`:
  - `design/machine.json`: 17-line sourced BOM totaling NT$5,205 (budget NT$7,500), `salvage_rejected_because` + `why_not_salvaged` on matching categories (`display`, `charger_5v`, `aluminum_frame`), `power_budget` (255 W peak / 38 W steady average vs 3520 W limit), `thermal` (2.5 W * 12 K/W + 28 C = 58.0 C < 85.0 C), `function` (300x250x8 mm 6061 Al plate = 1500 J/K, 1.5 W/K; 250 W 220V silicone pad via Fotek SSR-25DA; 50.0 C setpoint; 100k B3950 NTC + 47k pull-up on A0, lag 3.0 s), and `controller` (`arduino-uno`, `arduino:avr:uno`).
  - `design/firmware/paraffin_foot_plate/paraffin_foot_plate.ino`: 10 Hz non-blocking PI control with 1.0 s SSR time-proportioning window, EEPROM setpoint/schedule persistence (`0x00..0x08` + CRC8), immediate heater shutoff on out-of-range ADC / >= 75 C / open safety chain (`LTV-814` across `KSD301-85C` + `RY-105C`), 45 s heating-progress watchdog (`FAULT_NO_TEMP_RISE`) to catch detached/stuck probes, latched faults with debounced Reset (`D2`), and non-hanging `Wire.h` I2C drivers for DS3231 (`0x68`, 07:30 wake from standby) and LCD1602 (`0x27`).
  - `design/assembly.md` & `design/test_procedure.md`: full mechanical, mains/LV wiring schedule, EEPROM map, safety/bench tests, and manual 07:30 schedule check.
- Submitted `requests/002.json` (`suite`, `hs_buildability_gate`, `hs_bom_check`, and 3 `hs_price_parts` lookups).
- Next: Read `results/002.json`, fix any suite/compiler/simulation issues, and then run `ask_judge` for independent review.

## Turn 3
- Read `results/002.json`: `hs_buildability_gate` and `hs_bom_check` passed, `suite` failed on 4 items:
  1. `controller.catalog_id` was `"arduino-uno"`, must be `"arduino_uno"`.
  2. `why_not_salvaged` missing on `KEENOVO-SRH-250X200-220V-250W` (matched `heater` donors), `CF-INSUL-300X250X10` (matched `heater` keyword), and `IP65-ABS-200X120X75` (matched `enclosure` donor `ups-dead-battery`).
- Fixed `controller.catalog_id` to `"arduino_uno"` and added specific `why_not_salvaged` rationales in `design/machine.json`.
- Also reviewed `faults.md` and `paraffin_foot_plate.ino`:
  - Hardened `LTV-814` safety-chain sensing (`2x 47 kOhm 1 W` series resistors for higher LED current, `10 kOhm` pull-up + `1 uF` cap on `D4` to bridge 10 ms AC zero-crossings, leaky counter debounce in firmware).
  - Hardened `millis()` window rollover handling in `loop()`, synced `assembly.md` part names and BOM resistor/cap counts.
- Submitted `requests/003.json` (`suite` + `hs_buildability_gate` + `ask_judge`) so `function_checks` compiles and runs the full firmware simulation and we get an independent judge review in parallel.
- Next: Read `results/003.json`, check simulation results across all scenarios, run any custom `simulate` edge-case checks if needed, and call `ask_judge`.

## Turn 4
- Read `results/003.json`: `hs_buildability_gate` passed; `ask_judge` returned `{"error": "no judge in this run"}`. `suite` passed 14/16 simulation runs (`heat_and_hold` 5/5, `starts_hot_nothing_wrong` 2/2, `probe_reads_low` 3/3, `probe_reads_high` 3/3, `probe_detached` 1.6x) and failed 2 runs:
  - `probe_detached` (`as declared`): reached `56.1 C` (> `56.0 C` limit).
  - `probe_detached` (`0.6x mass, 0.6x loss`): reached `61.0 C` (> `56.0 C`) and `heat_off_at_end: false` because the 45 s watchdog had not fired before the `~45 s` post-fault window ended.
- Root cause & fixes in `design/firmware/paraffin_foot_plate/paraffin_foot_plate.ino`:
  - Added rapid-drop detached-probe detector (`PROBE_DROP_THRESH_C = 2.5 C` below `recent_peak_temp_c` held for `1.0 s` while `current_duty >= 0.50`, initialized on first valid reading via `peak_temp_init`) so a probe falling off a warm plate trips `FAULT_NO_TEMP_RISE` in ~1.5-2.0 s (< 52 C even at 0.6x mass).
  - Tightened sustained no-rise watchdog from `45 s / +1.0 C / duty >= 0.45` to `18 s / +0.6 C / duty >= 0.75` and raised `PI_KP` from `0.25` to `0.30` (still gives >1.0 C rise in 18 s on 1.6x mass/loss, while keeping cold-detached overshoot < 55 C on 0.6x mass).
  - Persisted `saved_mode` in EEPROM (`0x08`, `EEPROM_VERSION = 0x02`, CRC at `0x09`) so overnight `MODE_SCHEDULE_WAIT` survives power flickers, and added 12h/24h DS3231 register decoding in `rtc_read()`.
- Audited `design/machine.json`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md` and `faults.md`:
  - Corrected BOM total mention in `salvage_rejected_because` from `NT$5,205` to exact `NT$5,195`.
  - Removed contradictory "rear vent" wording for `IP65-ABS-200X120X75`; `SSR-25DA` mounts on its heatsink inside the sealed enclosure.
  - Changed `D4` (`LTV-814`) external pull-up from `10 kOhm` to `100 kOhm` (+ internal `INPUT_PULLUP` ~35 kOhm = ~26 kOhm net) so even minimum-CTR (20%) optos pull `D4` cleanly LOW.
  - Updated `T2.4` pass criteria in `test_procedure.md` to match the 1.5-3.0 s drop detector and 18 s no-rise watchdog.
- Submitted `requests/004.json` (`suite` + `hs_buildability_gate`).
- Next: Read `results/004.json`; if all suite checks and audits pass cleanly, submit without writing another request.

## Turn 5
- Read `results/004.json`: `suite` passed completely (`ok: true`, `failures: []`, 16/16 firmware simulation runs passing across `heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, and `probe_detached`; BOM `NT$5,195 <= NT$7,500`; load `255 W <= 3520 W`; thermal `58.0 C < 85.0 C`), and `hs_buildability_gate` passed (`ok: true`).
- Performed full audit of `brief.md`, `faults.md`, `acceptance.py`, `design/machine.json`, `design/firmware/paraffin_foot_plate/paraffin_foot_plate.ino`, `design/assembly.md`, and `design/test_procedure.md`: verified 07:30 RTC schedule logic (12h/24h BCD decode, single-trigger guard per minute, EEPROM persistence), >= 40 C hold margin (`48.0 C` minimum across all `heat_and_hold` runs), NTC divider calibration & input bounds, immediate SSR gating before fault debounce, latched safety chain (`LTV-814` across `KSD301-85C` + `RY-105C`) with debounced reset, and 100% BOM-to-wiring correspondence.
- No design changes required; stopping without writing `requests/005.json` to submit `design/`.
