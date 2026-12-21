# Notes

## Turn 1
- Read `brief.md`, `acceptance.py`, `faults.md` (`TOOLS.md`, `inventory.json`, `function_spec.json` not present).
- Built complete initial design under `design/` (`machine.json`, `electrical/power_path.cir`, `firmware/lens_warmer/lens_warmer.ino`, `assembly.md`, `test_procedure.md`).
- Queued `requests/001.json` (`hs_junk_lookup`, `hs_price_parts`, `hs_buildability_gate`, `suite`, `ask_judge`).

## Turn 2
- Fixed the 3 `suite` failures from `results/001.json`: `why_not_salvaged` on `1593KBK`, `D_TVS` polarity in `power_path.cir`, and `controller.catalog_id` (`arduino_uno`).
- Queued `requests/002.json` (`suite`, `hs_buildability_gate`).

## Turn 3
- Read `results/002.json`, `brief.md`, `acceptance.py`, `faults.md`, and all files in `design/`.
- In `results/002.json`, BOM/salvage, ngspice (`12.006..12.145 V`), thermal (`47.2 C < 85.0 C`), `hs_buildability_gate`, and 14/16 firmware runs (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached` 1.6x) passed.
- Diagnosed the 2 `probe_detached` failures (`as declared` peaked at `46.9 C > 46.0 C`; `0.6x mass, 0.6x loss` peaked at `51.9 C` with heater still ON at end):
  1. `NO_RISE_WINDOW_MS = 90000UL` (90 s) allowed the 12 W heater to push the detached mass above `46.0 C` before tripping, and exceeded the `0.6x` post-fault simulation window.
  2. When a probe falls off a warm lens (~40 C) into 25 C air, `temp_c` drops rapidly while the heater is ON.
- Updated `design/firmware/lens_warmer/lens_warmer.ino`:
  - Added fast detached-probe drop detection (`DETACH_DROP_C = 1.5 C` drop from `g_rise_peak_temp_c` while heater ON, debounced `500 ms`) to trip in `< 1.5 s` when detached hot.
  - Tightened `NO_RISE_WINDOW_MS` from `90 s` to `30 s` with `MIN_RISE_C = 0.45 C` (~1 ADC count = `0.489 C` at 5 V Vref; `1.6x` worst-case rise in 30 s is `~1.20 C`).
  - Tightened `HYST_HIGH_C` from `1.0 C` to `0.8 C` (`39.5..40.8 C` band) for extra headroom under `42.0 C`.
  - Added missing `'M'` and `'V'` glyphs to `FONT_TABLE` so `"LENS WARMER"` and `"FLT OVERTEMP"` render cleanly on the OLED.
- Updated `design/test_procedure.md` (`[TP-FLT-03]`) and `design/assembly.md` to match the `30 s` watchdog / `1.5 C` drop detector and `39.5..40.8 C` band.
- Queued `requests/003.json` (`suite`, `hs_buildability_gate`). Plan next: verify `results/003.json` passes all checks, check if any additional edge cases remain, and if clean, stop without a new request to submit.

## Turn 4
- Verified `results/003.json`: `suite` passed (`ok: true`, 0 failures, all 16 firmware runs passed, ngspice `[12.00561, 12.1453] V`, thermal `47.2 C < 85.0 C`, BOM `NT$2,650 <= NT$4,200`), and `hs_buildability_gate` passed.
- Audited every deliverable against `brief.md` and `faults.md`:
  - Fixed two real-hardware issues in `design/firmware/lens_warmer/lens_warmer.ino`:
    1. Changed SSD1306 addressing mode in `oled_init()` from Horizontal (`0x20, 0x00`) to Page Addressing Mode (`0x20, 0x02`) so `0xB0 + page` / `0x00` / `0x10` works on physical SSD1306 displays, and cleared all 8 GDDRAM pages before enabling the display (`0xAF`).
    2. Added `g_grace_done` boolean so the `2000 ms` startup grace check cannot re-trigger on a 49.7-day `millis()` rollover.
  - Corrected `design/assembly.md` wiring table line for `394001-01` from `L / N / E` / `IEC C7 inlet` to `L / N (Class-II)` / `IEC C8 inlet` (`GST25B12-P1J` has a Class-II 2-pin C8 inlet).
- Queued `requests/004.json` (`suite`, `hs_buildability_gate`, `hs_bom_check`) to verify all checks pass after final edits. Plan next: confirm `results/004.json` passes everything, then submit by stopping without writing a new request.

## Turn 5
- Read `requests/004.json`, `results/004.json`, `notes.md`, `brief.md`, `faults.md`, `acceptance.py`, and all files under `design/`.
- Confirmed `results/004.json` passes all three checks with zero failures/problems:
  - `suite`: `ok: true`, BOM 13 lines / `NT$2,650` (`US$82.83`) <= `NT$4,200`, ngspice `[12.00561, 12.1453] V` within `[11.4, 12.6] V` (`component_level`), thermal `47.2 C < 85.0 C` at `32.0 C` ambient, and all 16 firmware runs (`heat_and_hold`, `starts_hot_nothing_wrong`, `probe_reads_low`, `probe_reads_high`, `probe_detached`) passed.
  - `hs_buildability_gate`: `ok: true`, 0 problems.
  - `hs_bom_check`: `ok: true`, `US$82.83` vs `US$131.25`.
- Audited `design/machine.json`, `design/electrical/power_path.cir`, `design/firmware/lens_warmer/lens_warmer.ino`, `design/assembly.md`, and `design/test_procedure.md` against `brief.md` and `faults.md`; no remaining defects or mismatches found.
- Submitting the design by stopping without writing a new request file.
