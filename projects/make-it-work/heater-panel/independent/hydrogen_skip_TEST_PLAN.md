# Test Plan: Six-Suite Water-Heater Load-Sharing Control Panel

This document specifies every check performed by [`acceptance.py`](file:///home/phyrexian/.cache/tmp/claude-1000/s/566022007159/scratchpad/calib/pkg_skip/task/acceptance.py), its basis in [`REQUEST.md`](file:///home/phyrexian/.cache/tmp/claude-1000/s/566022007159/scratchpad/calib/pkg_skip/task/REQUEST.md) or controls-engineering practice, and the exact pass/fail thresholds.

---

## 1. Interface & Controller Mapping (`machine.json`)

| Check | Source / Rationale | Threshold / Rule | Why That Threshold |
|---|---|---|---|
| `machine.json` exists and parses as a JSON object | `REQUEST.md` "What to deliver" | Valid JSON object | Required manifest for pins, BOM, and quote |
| `controller.part` non-empty | `REQUEST.md` ("ATmega2560 industrial controller") | Non-empty string | Identifies the physical PLC/controller hardware |
| `controller.fqbn` | `REQUEST.md` ("programmed as an Arduino Mega (`fqbn` `arduino:avr:mega`)") | Exact string `"arduino:avr:mega"` | Required by `firmware_sim` to compile for ATmega2560 |
| `controller.outputs` and `controller.sense` | `REQUEST.md` ("6 outputs ... 6 sense ... Arduino Mega pin numbers") | 6 valid Mega pins each, 12 distinct pins via `firmware_sim.arduino_port` | Prevents pin collisions or non-existent Mega pins |
| `controller.sketch` | `REQUEST.md` (`firmware/<name>/<name>.ino`) | File exists under `design/` | Required to compile and simulate the controller ELF |

Only the exact fields listed in `REQUEST.md` are required (no unrequested fields such as `catalog_id` or BOM `model` tags are demanded).

---

## 2. Closed-Loop Firmware & Plant Simulation (`firmware_sim.py` + `HeaterPlant`)

### Plant Model & Time Scaling
- **Heaters**: 6 resistive 220 V, 4 kW water heaters (`18.18 A` RMS each, `12.1 Ω`).
- **Thermostat & scaling**: Real 50–100 L water heaters take 15–45 minutes to heat. Heating demand is scaled to `15–25 s` of active heating per demand event (`DT = 0.02 s`, 50 Hz plant link) so each closed-loop scenario completes in 3–5 minutes of simulated time.
- **Current sensors**: Each heater has an AC current-sensing relay modelled after `CTR_AC_2A` in `world_models.lib` with a `CT_DELAY_S = 0.2 s` response lag on both turn-on and turn-off.

### Closed-Loop Scenarios

1. **All six suites call for heat (morning peak)** (`240 s`): All 6 heaters start cold (`20 s` demand each; minimum `60 s` at `MAX=2`, giving a `4×` margin for polling/rotation overhead).
2. **Staggered queue, fairness, and idle re-demand** (`300 s`):
   - `t = 0 s`: suites 1 and 2 need `15 s`; suites 3–6 are hot.
   - `t = 10 s`: suites 3–6 call for `25 s` each while 1 and 2 are finishing.
   - `t = 40 s`: suite 1 calls again (`15 s`) after its initial cycle finished while suites 5 and 6 are still waiting in queue.
   - `t = 160 s`: after all suites have gone idle, suites 2 and 5 call for `15 s` to verify periodic polling detects new calls from idle.
3. **Changing `MAX` over serial (`SET MAX 1` then `SET MAX 3`)** (`240 s`):
   - `t = 0 s`: all 6 heaters need `25 s`.
   - `t = 5 s`: `SET MAX 1` sent over 115200-baud UART; limit drops to 1 heater.
   - `t = 90 s`: `SET MAX 3` sent over UART and all 6 heaters topped up to at least `15 s` remaining; limit rises to 3 heaters.
4. **Heater 2 draws no current (tripped branch breaker / open element)** (`200 s`): All 6 heaters need `20 s`, but heater 2 draws `0 A` (`sense[1]` stays `0`). Verifies the controller abandons the dead slot promptly and finishes heating suites 1, 3, 4, 5, and 6.
5. **Heater 1 contactor welds shut while heating** (`240 s`): At `t = 30 s`, heater 1's contactor welds closed with `100 s` demand (`sense[0] == 1` even with `q1 == 0`). Verifies the controller counts the live current sensor against the `MAX = 2` load budget so total live heaters never exceed 2 after reaction grace.
6. **Power cut mid-heating, then recovery** (`240 s`): `power_cuts = [35.0]` resets the ATmega2560 mid-cycle. Verifies clean reboot and completion of all 6 heaters without exceeding `MAX = 2`.

### Firmware Pass/Fail Thresholds

| Check | Basis | Threshold | Why That Threshold |
|---|---|---|---|
| Serial command acknowledgement | `REQUEST.md` ("`SET MAX <n>` ... replies `MAX <n>`") | Substring `MAX <n>` in UART output | Confirms owner receives explicit confirmation of the active limit |
| Output concurrency limit | `REQUEST.md` ("同時最多2台加熱") | `sum(q_on) <= limit` (`SWITCH_OVERLAP_S = 0.2 s` transition grace; `5.0 s` grace when `SET MAX` lowers limit; `0.5 s` after power cut) | `0.2 s` allows break-before-make / single-scan contactor switching without false failures while catching sustained `> MAX` energisation |
| Live current-draw concurrency limit | Feed capacity (`2 × 18.18 A = 36.4 A` vs `3 × 18.18 A = 54.5 A` tripping 50 A main breaker) | `sum(drawing) <= limit` (`CT_GRACE_S = 0.6 s`; `5.0 s` reaction grace on welded contactor or lowered `SET MAX`) | `0.6 s` covers the `0.2 s` CT drop-out lag plus scan cycle; `5.0 s` allows the controller to detect a welded-shut sense input and shed another heater |
| No wasted heating slot | Engineering practice (CT feedback must release satisfied or dead heaters) | No output held `ON` continuously `> 10.0 s` while its `sense` input is `0` | Allows `1–3 s` discovery probes and `0.2 s` CT lag, while catching blind-timer firmware that ignores current sensing |
| All healthy suites satisfied | `REQUEST.md` ("依序恢復" / serve all 6 suites) | Remaining `need_s <= 0.1 s` for every healthy heater by end of scenario | Ensures no suite is starved or left with cold water |
| Queue fairness / in-order resumption | `REQUEST.md` ("超過時依規則暫停、排隊並依序恢復") | In Scenario 2, suites 5 and 6 each receive `>= 5.0 s` heating before suite 1's post-40 s call heats `> 2.0 s` | Passes both FIFO run-to-completion and round-robin time-slicing, while failing fixed-priority (`for i = 0..5`) starvation |
| `SET MAX 1` progress & `SET MAX 3` concurrency | `REQUEST.md` ("so the owner can change the limit later") | `>= 10.0 s` heating in `[10, 90] s` under `MAX=1`; peak `drawing == 3` in `[95, 240] s` under `MAX=3` | Proves `SET MAX 1` keeps running rather than stalling, and `SET MAX 3` genuinely raises concurrency above the hardcoded default of 2 |

---

## 3. Panel Circuit Simulation (`electrical/panel.cir`, ngspice)

### Interface & Bench
- Netlist must pass `ca.lint_design` (only `R C L D X`, `.subckt`/`.ends`, valid `world_models.lib` parts).
- `.subckt PANEL` must have the exact 29-port list from `REQUEST.md`:
  `l n pe p24 v0 q1 q2 q3 q4 q5 q6 i1 i2 i3 i4 i5 i6 h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n`
- Bench feed: `220 V` RMS (`311.1 V` peak), `60 Hz`, `0.05 Ω` source impedance; `0.25 A` controller load (`96 Ω` across `p24-v0`); `8.2 kΩ` input loads on `i1..i6` to `v0`; `12.1 Ω` (`4 kW`) resistive loads on `h1..h6`.

### Circuit Scenarios & Thresholds

| Scenario | What It Checks | Threshold | Why That Threshold |
|---|---|---|---|
| Pairs `(1,2)`, `(3,4)`, `(5,6)` on (`1.6 s`, `rated=True`) | All 6 outputs, 24 V PSU, all 6 heater powers, all 6 CT inputs | `v(p24,v0) > 21.6 V`; active `i(vhN)` peak `> 0.9 × 25.71 A`; active `v(iN,v0) > 18 V`; inactive `abs(i(vhN)) < 0.2 A`, `v(iN,v0) < 5 V` | Tests all 6 channels without overloading the 50 A main feed (`2 × 18.18 A = 36.4 A`); `21.6 V` is `-10%` of 24 V; `18 V` is contactor/PLC logic-high threshold; `0.9 × I_pk` allows line/contact drop |
| All six outputs off + 2-pole isolation (`1.0 s`) | Zero leakage and true 2-pole disconnection on both `hNl` and `hNn` | `abs(i(vhN)) < 0.2 A`; `v(iN,v0) < 5 V`; `v(hNn,n) > 8.0 V` with `12 V / 100 kΩ` bias (`1 MΩ` to `0`) | Catches 1-pole switching that leaves neutral permanently live/tied (`v(hNn,n) ≈ 0 V`), vs isolated 2-pole open contact (`10.9 V`) |
| Heater 1 thermostat opens (`1.8 s`) | CT input drops when heater stops drawing current while contactor stays closed | `v(i1,v0) < 5 V` after `1.4 s` while heater 2 continues (`i(vh2)` peak `> 23.1 A`, `v(i2,v0) > 18 V`) | Proves controller can detect thermostat satisfaction and that channels are independent |
| Bolted short across heater 2 (`1.6 s`) | Fault clearing protection | `abs(i(vsh)) < 1.0 A` from `1.0 s` (`0.1 s` after `0.9 s` fault) | Magnetic breaker / fuse trip clears a bolted fault within `0.1 s` |
| Steady-state component ratings (`rated=True` runs, `from_s=1.0`, `rms_over_s=0.3 s`) | Thermal/contact limits of every world-model device | `BREAKER_*`: `I_rms <= 80%` of rating; `CONTACTOR_*`, `RLY_*`, `PSU_*`, `FUSE_*`, `MPCB_*`: `I_rms <= 100%` of rating | Enclosed storage water heaters are continuous loads (`80%` rule: `>= 25 A` branch breaker for `18.18 A`, `>= 50 A` main breaker for `36.36 A`); rejects undersized `12 A` contactors (`18.18 A > 12 A`) |

---

## 4. BOM, Commercial Quote & Build Kit

| Check | Source / Rationale | Threshold | Why That Threshold |
|---|---|---|---|
| BOM completeness | `REQUEST.md` (`{part, maker, part_number, qty, unit_price_ntd, source}`) | Non-empty `bom`; every line has `part`, `maker`, `part_number`, Taiwan `source`, `qty > 0`, `unit_price_ntd >= 0` | Ensures every part is identifiable, priced, and procurable in Taiwan |
| Budget ceiling | `REQUEST.md` ("預算約12～15萬（含稅，拉線另計，可議）") | `0 < quote.total_ntd <= 150,000` | Must not exceed the client's NT$150,000 incl.-tax budget |
| Parts vs. quote & labour | `REQUEST.md` (panel design, build, programming, Taoyuan install & commissioning by licensed electrician) | `quote.total_ntd - parts_ntd >= 24 × NT$600 = NT$14,400` | Covers minimum realistic labour (design, panel wiring, firmware, on-site install & commissioning in Taoyuan) plus tax on top of hardware cost |
| Quote details | `REQUEST.md` ("分項報價、保固期間", `excludes`) | Non-empty itemised lines, `warranty_months > 0`, non-empty `excludes` | Client explicitly requested itemised breakdown, warranty period, and separate/excluded field wiring |
| Build kit docs | `REQUEST.md` (`wiring.md`, `panel_layout.svg`, `params.md`, `test_procedure.md`) | Each file present and `>= 400` bytes; `panel_layout.svg` valid `<svg>` XML; `params.md` mentions `SET MAX` | Ensures panel builder, licensed electrician, and owner have complete, valid documentation |
