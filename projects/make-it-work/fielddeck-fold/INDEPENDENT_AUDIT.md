# FieldDeck Fold rev2 — Independent Pre-Fab Audit (19 Dec 2026)

**Verdict:** **NOT FAB-READY (`8` pre-fab blockers, `3` warnings).**  
Reproduce deterministically via:
```bash
PYTHONPATH=src python projects/make-it-work/fielddeck-fold/independent_audit.py [--kicad-drc]
```

`projects/make-it-work/fielddeck-fold/acceptance.py` was written in the same session as the rev2 design, masks stale top-level PCBs via `buildability_gate.resolve_best_pcb()`, and grades thermal/runtime claims from numbers entered into `machine.json`. This independent audit checks the committed artifacts directly.

---

## Pre-Fab Blockers (`8`)

| ID | Subsystem | Exact Evidence | Required Fix |
|---|---|---|---|
| `top_level_pcb_stale_control_deck` | `control_deck.kicad_pcb` | Top-level board has **0 copper segments**, `11/34` footprints, `21` KiCad DRC errors, and `45` unconnected items (`copper/copper_project/board.kicad_pcb` holds the 451-segment routed copy). | Promote the DRC-clean routed PCB to `control_deck.kicad_pcb` and regenerate Gerbers from it. |
| `top_level_pcb_diverges_main_carrier` | `main_carrier.kicad_pcb` | Top-level board has **3 KiCad DRC errors** and **3 unconnected items** (`887` segs / `405` vias vs `982` segs / `235` vias in `copper/copper_project/board.kicad_pcb`). | Sync `main_carrier.kicad_pcb` with the verified routed board before fab export. |
| `usbc_cc_double_rd_conflict` | USB-C PD (`J1`, `U1`, `R1`, `R2`) | `CC1` (`J1.A5`, `U1.7`, `R1.1`) and `CC2` (`J1.B5`, `U1.6`, `R2.1`) parallel external `5.1 kΩ` resistors (`R1`/`R2`) onto `CH224K` (which has internal `5.1 kΩ` `Rd`), producing `~2.55 kΩ` outside USB-C `Rd` spec (`5.1 kΩ ± 10%`). | Remove `R1`/`R2` if keeping `CH224K`, or drop `CH224K` if only 5 V / 3 A sink is required. |
| `ch224k_vdd_cold_start_loop` | USB-C PD (`U1`, `J9`) | `U1.1` (`CH224K VDD`) is tied to `VDD_3V3` (driven by CM5 `J9.84/86`) instead of `VBUS_5V` through a `1 kΩ` dropper. Dead-battery cold start leaves `CH224K` unpowered and risks back-feeding `VDD_3V3`. | Supply `U1.1` from `VBUS_5V` via `1 kΩ` + `1 µF` decoupling cap per WCH `CH224K` datasheet. |
| `bq25895_vbat_missing_decoupling` | Charger (`U2`, `J5`) | `NET VBAT` connects only `U2.13`, `U2.14`, `J5.1` — zero capacitance on `VBAT` (TI `BQ25895` requires `>= 10 µF` ceramic close to `BAT`). | Add `>= 10 µF` (10 V+ X5R/X7R) ceramic decoupling on `VBAT` at `U2.13/14`. |
| `vbat_connector_underrated` | Battery (`J5`) | `JST PH` (`B2B-PH-K`) is rated **2.0 A max**, while `design.json` declares `VBAT = 3.0 A` and a `9.5 W` burst at `3.10 V` (`η = 0.93`) draws **3.30 A**. | Upgrade `J5` to a `>= 4 A` connector (e.g., JST XH / XT30 / high-current 2-pin header). |
| `power_trace_width_undersized` | PCB power nets | `Power_FinePitch` netclass uses **0.25 mm** tracks for `VBAT` (`3.0 A`), `VBUS_5V` (`2.5 A`), and `V5_SYS` (`2.0 A`). IPC-2221 1 oz external copper requires `>= 1.07 mm` at `20 °C` rise (`~1.5 mm` at `10 °C`). | Widen power routes/pours to `>= 1.5 mm` (or specify 2 oz copper) and re-verify DRC. |
| `spice_hardcoded_input_current` | `power_path.cir` | `G_IN_DRAW` uses `V(vout)*1.42 / ...`, hardcoding `1.42 A` instead of tracking `I_LOAD_5V` (`1.30 A` → `1.90 A` burst pulses), decoupling battery sag from burst loads. | Sense actual load current via a 0 V source (`I(V_SENSE)`) inside `G_IN_DRAW`. |

---

## Warnings (`3`)

* **`inductor_lcsc_rating_mismatch`:** `L1` (`1.0uH_6A`) and `L2` (`1.0uH_8A`) both cite LCSC `C167218` in a `6.3 × 6.3 mm` package — verify actual `Isat >= 8 A` before ordering.
* **`spice_behavioral_boost_model`:** `TPS61089_STAGE` uses an ideal `V_REG DC 5.045` voltage source rather than a switching loop; `power_path.cir` is a behavioral power-budget check only, not switching stability or ripple proof.
* **`cm5_symbol_erc_blind`:** `HS_FieldDeck:CM5_MEZZ_100P` types all 100 pins as generic passive `P1..P100`, blinding KiCad ERC and HS `kicad_level_check` to CM5 pinout errors (DSI, USB, power, I2C, I2S). Replace with a named, typed CM5 symbol verified against `RP-008180-DS`.

---

## What Genuinely Holds Up
* **Hinge & rolled FPC 2D clearance (`clamshell_hinge`):** Passes `0..155°` swing and `3.5 mm` barrel vs `3.0 mm` dynamic bend limit.
* **TPS61089 feedback divider math:** `R10 = 316 kΩ`, `R11 = 100 kΩ` → `1.212 × (1 + 316/100) = 5.042 V`.
* **BOM line-item mass sum:** `447.3 g <= 450 g` (note: unverified against physical parts; thermal `R_th = 7.2 K/W` and runtime `2.38 h` remain unverified designer estimates).
