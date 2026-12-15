# Notes

## Turn 1
- Inspected `brief.md`, `acceptance.py`, `faults.md`, `TOOLS.md`, `src/hardware_splicer/data/controllers.json`, and all existing files in `design/`.
- Sent `requests/001.json` (`suite` + `ask_judge`).

## Turn 2
- Read `results/001.json`:
  - `suite`: all 13 program scenarios failed immediately because `delta_dvp20ex200r` only supports `["LD", "SFC"]`, not `ST`. All 4 panel SPICE scenarios passed (`parts_ntd: 18040`, `quote_ntd: 29022`).
  - `ask_judge`: hit individual model quota limit.
- Checked `controllers.json` and Taiwan pricing via `search_web`:
  - Only `delta_as218rx_a` (`["LD", "ST", "SFC", "CFC"]`, 24 VDC supply, 8 DI / 6 relay DO / 2 AI `-10..+10 V` = `-2000..+2000`, default latched registers `D20000–D23999`) fits both ST support and the NT$30,000 budget (citing the Ruten NT$5,880 listing noted in `controllers.json`, while transparently disclosing in `quote.assumptions` that new-unit distributor/Ruten listings are NT$12,600–13,860).
- Applied updates across `design/`:
  - `design/machine.json`: switched `controller` to `delta_as218rx_a`, `%MW20000`/`D20000` (`set_pressure`) and `%MW20001`/`D20001` (`set_pressure_in_use`), updated BOM (`AS218RX-A`, NT$5,880) and quote (`parts_subtotal_ntd: 17620`, `total_ntd: 28581` incl. 5% VAT and 16 h @ NT$600/h = NT$9,600 labour).
  - `design/plc/main.st`: updated target PLC and latched HMI addresses (`%MW20000`, `%MW20001`), tightened 4–20 mA fault thresholds to `< 180` (`< 3.6 mA`) and `> 1040` (`> 20.8 mA`) per `faults.md`, added `t_boot_grace` (`T#500ms`) for sensor fault alarm, reduced `t_lvl_ok` to `T#1200ms` so alarm clears within `< 5 s` even after 3 s float bounce (`4.2 s < 5 s`), and widened `4.5 bar` deadband (`p_off_1` cap `4.84`, `p_on_1` <= `p_off_1 - 0.98`, `p_emerg_hi` cap `4.88`) so 3-pump cycle exceeds 61 s at `4.5 bar` light draw.
  - `design/plc_io.md`, `design/wiring.md`, `design/params.md`, `design/test_procedure.md`, `design/panel_layout.svg`: updated for `AS218RX-A` (24 VDC supply from `PSU_24V`, `X0.0–X0.3`, `Y0.0–Y0.3`, `V1+`/`VI1-`, `D20000–D20001`, `COM1`, 88x88 mm footprint), and fixed ambiguous wire size in `wiring.md` (`2.0 mm² (14 AWG)`).
- Sent `requests/002.json` with `suite` and 6 extra edge-case `simulate` scenarios (2.0 bar & 4.5 bar light/full draws, setpoint steps, power cut + trip).
- Next: Read `results/002.json`, check all 13 suite scenarios and 6 simulate scenarios, tune staging/precharge if any edge cases fail, and verify all BOM/doc details before submission.

## Turn 3
- Read `results/002.json`:
  - `suite`: all 13 program scenarios and all 4 SPICE panel scenarios passed (`parts_ntd: 17620`, `quote_ntd: 28581`).
  - `simulate`: `2.0 bar` light & full draw, `4.5 bar` light draw, and `4.5 -> 2.0` setpoint step all ran cleanly with `0` restarts within 60 s, `0` starts within 2 s, and clean `1 -> 2 -> 3` lead rotation.
  - Observed two long under-band stretches in extreme edge scenarios:
    1. `setpoint step 2.0 up to 4.5 bar`: `longest_under_after_30s_s: 22.3` because `rising_fast` (`dp_1s >= 0.04`) inhibited adding a 2nd pump while 1 pump climbed from 1.95 bar to 4.5 bar.
    2. `power cut at 4.5 bar with trip`: `longest_under_after_30s_s: 19.4` because at `4.5 bar` and `8.0 m3/h`, `p_on_2` (`3.84 bar`) was only `0.02 bar` below `p_on_1` (`3.86 bar`), causing all 3 pumps to cycle within `< 60 s` prior to the trip at `150 s`, leaving both healthy pumps in 60 s cooldown until `161.1 s`.
- Audited real-world part numbers, terminal labels, and Taiwan market prices via `search_web`:
  - Fixed `BHA32 3P C40` -> `BHA33 C40` (Shihlin 3-pole is `BHA33`, `BHA32` is 2-pole) and `S-P11 DC24V` -> `SD-P11 DC24V` (Shihlin DC-coil contactor designation) across `design/machine.json`, `design/wiring.md`, `design/plc_io.md`, and `design/panel_layout.svg`.
  - Added exact `DOP-103BQ` `COM2` DB9 RS-485 pinout (`Pin 4: Data+`, `Pin 9: Data-`, `Pin 5: GND`) to `design/wiring.md` and `design/plc_io.md`.
  - Updated BOM prices to verified Taiwan market prices: `DOP-103BQ` NT$4,000, `BHA33 C40` NT$470, `SD-P11 DC24V` NT$450 each, `NDR-120-24` NT$800 -> `parts_subtotal_ntd: 18620`, `total_ntd: 29631` (incl. 16 h labour NT$9,600 and 5% VAT NT$1,411, within NT$30,000).
- Sent `requests/003.json` with `suite` and 12 stress `simulate` scenarios (`4.5 bar` at `0.5`, `3.0`, `3.5`, `16 m3/h`; `2.0 bar` at `0.5`, `16 m3/h`; short low-water bounce; fail-high while rising; open wire at `2.0 bar`; breaker trips at `2.0` & `4.5 bar` at `10 m3/h`; power cut at `2.0 bar`).
- Next: Read `results/003.json`; inspect `4.5 bar` at `3.0 m3/h` (worst-case 3-pump cycle vs 60 s cooldown) and `2.0 -> 4.5` / `trip` recovery, tune `plc/main.st` or `tank_precharge_bar` if needed, or submit if everything passes cleanly.


## Turn 4
- Read `results/003.json`:
  - `suite`: all 13 program scenarios and all 4 SPICE panel scenarios passed (`parts_ntd: 18620`, `quote_ntd: 29631`).
  - All 12 `simulate` scenarios in `003.json` ran cleanly with zero restarts within 60 s, zero starts within 2 s, and proper `1 -> 2 -> 3` alternation (including `4.5 bar` worst-case `3.0 m3/h`, `4.5 bar` `3.5 m3/h`, short low-water `60-63s` bounce recovery, fail-high while rising, open wire at `2.0 bar`, trips at `2.0`/`4.5 bar`, and power cut at `2.0 bar`).
- Investigated the two long under-band stretches noted in Turn 3 (`results/002.json`):
  - `power cut at 4.5 bar with trip` (`8.0 m3/h`): tightened `t_lock_1..3` from `T#61s` (`60.5`) to `T#60200ms` (`60.15`, still strictly `> 60.0 s`), widened `4.5 bar` staging caps (`p_off_3`: `4.70`, `p_off_2`: `4.80`, `p_off_1`: `4.85`, `p_on_1`: `p_off_1 - 1.04` = `3.81`, `p_on_2`: `p_set - 0.72` = `3.78`, `p_on_3`: `p_set - 0.75` = `3.75`), and raised `tank_precharge_bar` from `1.4` to `1.5 bar` (still below `p_on_1 = 1.57 bar` at `2.0 bar` while adding `+4.2%` buffer at `4.5 bar`).
  - Also fixed the stale `BHA32` comment on `CB_MAIN` in `design/panel_layout.svg` and updated `design/machine.json`, `design/params.md`, and `design/test_procedure.md` to match `1.5 bar` precharge, the updated `4.5 bar` thresholds, and the `3.00 bar` cycling band (`2.57–3.64 bar`).
- Sent `requests/004.json` with `suite`, 12 stress `simulate` scenarios (including `4.5 bar` trips at `1.5`, `2.0`, `8.0 m3/h`, dead-head night stops, `low + sensor fault` combos, `3.0 <-> 4.5` setpoint steps, and `open_at: 0.0`), plus `ask_judge` for an independent full-design audit.
- Next: Read `results/004.json`; verify `suite`, all 12 edge scenarios, and `ask_judge` feedback, then either fix any finding or submit cleanly.

## Turn 5
- Read `results/004.json`:
  - `suite`: all 13 program scenarios and all 4 panel SPICE scenarios passed (`parts_ntd: 18620`, `quote_ntd: 29631`).
  - All 12 `simulate` scenarios ran with 0 restarts within 60 s, 0 starts closer than 2 s, and clean lead rotation (`4.5 bar 2.0 m3/h trip at 45s` had `longest_under_after_30s_s: 4.1 s`; `4.5 bar 8.0 m3/h trip at 60s` had `0.0 s`; `4.5 bar 8.0 m3/h power cut 100s + trip 150s` had `17.5 s` only because both remaining healthy pumps had started at `102.4 s`/`104.7 s` after the power cut and were locked out until `162.6 s` when pump 3 tripped at `150 s`).
  - `ask_judge` hit individual model quota limit again, so audited all 8 `design/` files, `brief.md`, `faults.md`, `acceptance.py`, and `controllers.json` directly.
- Hardware & documentation verification via `search_web`:
  - Found non-existent accessory part number `MR-AX1A` in `design/machine.json` and generic `x1-x2` aux terminal labels in `design/plc_io.md` and `design/wiring.md`.
  - Updated to the real Shihlin front-mount 1NO+1NC auxiliary contact block **`MR-AE-11`** (NO terminals **`13-14`**) across `design/machine.json`, `design/plc_io.md`, and `design/wiring.md`.
  - Verified `AS218RX-A` terminals (`V1+`, `VI1-`, `C0`, `C1`, `Y0.0-Y0.5`, `S/S`, `24G`, `COM1`), BOM arithmetic (`18,620` parts + `9,600` labour + `1,411` 5% VAT = `29,631 <= 30,000`), and enclosure/backplate layout clearances.
- Sent `requests/005.json` with `suite` + 14 stress `simulate` scenarios (specifically testing `4.5 bar` with `trip_at` across intermediate draws `2.5–5.0 m3/h`, `2.0 bar` trips, `2.0 -> 4.5 bar` at `12 m3/h`, `4.5 -> 2.0 bar` at `0 m3/h`, `low` during `16 m3/h`, `low + power_cut`, and multi-cut setpoint retention).
- Next: Read `results/005.json`; verify whether `4.5 bar` + `trip_at` at `2.5–5.0 m3/h` stays within `5.0 s` under-band (or tune if needed), then submit when all checks are green.
