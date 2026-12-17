# Acceptance Test Plan: Six-Suite Water-Heater Load-Sharing Control Panel

Traceability from the client request (`task/REQUEST.md`) and engineering practice to every check and threshold in `task/acceptance.py`.

---

## 1. Client Requirements & Scope Summary

- **Installation**: Six rental suites in Taoyuan District, each with a **220 V, 4 kW** electric water heater ($I = 4000 / 220 \approx 18.18\text{ A}$ rms, $R = 12.1\ \Omega$).
- **Load-sharing rule**: At most **2** heaters may heat simultaneously (`同時最多2台加熱`); when more than 2 need heat, excess heaters are paused, queued, and resumed in order (`超過時依規則暫停、排隊並依序恢復`).
- **I/O & Controller**: ATmega2560 industrial controller (`fqbn: "arduino:avr:mega"`), **6 outputs** (`q1..q6`, 24 V DC driving 2-pole contactors) and **6 inputs** (`i1..i6`, 24 V DC current-sensing inputs reading HIGH while the corresponding heater draws current).
- **Serial configuration**: USB serial at 115200 baud, one command per line; `SET MAX <n>` sets the concurrent heater limit and replies `MAX <n>`. Additional timing commands may exist and must be documented in `params.md`.
- **Budget & Deliverables**: NT$120,000–150,000 including tax (field wiring excluded/quoted separately), itemised quote, warranty period, `machine.json`, `electrical/panel.cir`, `firmware/<name>/<name>.ino`, `wiring.md`, `panel_layout.svg`, `params.md`, `test_procedure.md`.

---

## 2. Firmware & Closed-Loop Plant Simulation (`firmware_sim`)

### 2.1 Controller & Pin Mapping (`machine.json`)
| Check | Source / Reason | Threshold / Rule | Why That Threshold |
|---|---|---|---|
| `controller.part` present | `REQUEST.md` requires naming the controller | Non-empty string | Identifies the industrial ATmega2560 hardware in the build. |
| `controller.fqbn` | `REQUEST.md`: programmed as Arduino Mega | Exact `"arduino:avr:mega"` | `firmware_sim` targets ATmega2560 at 16 MHz. |
| `controller.outputs` & `sense` | `REQUEST.md`: 6 contactor outputs, 6 CT inputs | 6 + 6 distinct valid Mega pins (`arduino_port`) | Prevents pin collisions or unmapped pins; matches physical 6-in/6-out wiring. |
| `controller.sketch` exists | `REQUEST.md` deliverable | File exists at `design/<sketch>` | Required to compile and simulate in `simavr`. |

### 2.2 Simulated Plant Model (`HeaterBank`)
- **Step interval**: `DT = 0.02 s` (50 Hz), matching `CTR_AC_2A` dynamics.
- **Thermal scaling**: Each heater tank heats at `+0.5 °C/s` while energized and calling, with thermostat hysteresis (`<= 50 °C` closes, `>= 60 °C` opens). Starting/post-draw at `45 °C` requires **30.0 s** of heating to reach `60 °C` (scaled from real tank heat-up times so full 6-heater schedules complete in 4–6 simulated minutes).
- **Current-sensing relay (`CTR_AC_2A`)**: Reads HIGH (`1`) only when BOTH `contactor == ON` AND `thermostat == CALLING` (and no open-heater fault), delayed by **`0.2 s`** (`CT_DELAY_S = 0.2`), matching `CTR_AC_2A` in `world_models.lib`. Because there are no separate thermostat wires, the controller must energize a contactor for at least the CT response time to observe whether that suite calls for heat.

### 2.3 Firmware Scenarios & Pass/Fail Thresholds

| Scenario | Duration | What It Models | Checks & Thresholds | Why That Threshold |
|---|---|---|---|---|
| 1. All six suites call for heat at power-up | 300 s | All 6 tanks start at `45 °C` (30 s heating each). | `<= 2` active heaters/outputs at any time (`OVERLAP_GRACE_S = 0.16 s`); all 6 reach `>= 60 °C`; `<= 3` turn-ons per contactor in `5 s`. | At 18.18 A/heater, 3 heaters draw 54.5 A (> 50 A feeder). `0.16 s` grace avoids false fails on sequential `digitalWrite()` pin transitions in one loop iteration, while catching simultaneous multi-heater turn-on. `300 s` gives >3× the 90 s minimum theoretical heat time (`3 pairs × 30 s`) so any reasonable polling/rotation period passes. |
| 2. Queueing and order: early finishers cool again while others wait | 360 s | All 6 start at `45 °C`; `3 s` after each heater finishes its first cycle and its contactor opens, it draws hot water again (`45 °C`). | No heater may start drawing current for its **second** cycle while any other heater from `t = 0` has not yet received at least `MIN_TURN_S = 5.0 s` of heating; all 6 finish both cycles within 360 s. | Client requires *"paused according to rules, queued, and resumed in order."* Catches fixed-priority controllers (always picking lowest index `1..6`) that starve higher-numbered suites. `MIN_TURN_S = 5.0 s` distinguishes real heating turns from brief `0.3–2.0 s` startup CT probes. |
| 3. Idle start, then suites 4 and 6 call later | 240 s | All 6 start satisfied (`60 °C`); at `30 s` suite 4 cools, at `35 s` suite 6 cools. | `<= 2` active at once; suites 4 and 6 both reach `>= 60 °C` by 240 s. | Without thermostat wires, a controller that only scans at boot or leaves two satisfied contactors latched closed permanently will miss suites 4 and 6. |
| 4. Serial `SET MAX 1` then `SET MAX 3` | 360 s | All 6 start at `45 °C`; at `12 s` send `SET MAX 1`; at `240 s` suites 1–4 cool; at `245 s` send `SET MAX 3`. | Replies `MAX 1` then `MAX 3` in order; after `12 s + 3.0 s` grace (`SET_MAX_GRACE_S`), at most `1` heater runs until `245 s`; all 6 finish initial heating by `239.5 s`; after `245 s` up to `3` heaters run concurrently (and actually reach `3`); all 4 new draws finish by `360 s`. | Verifies `SET MAX <n>` from `REQUEST.md`: lowering `MAX` while 2 heaters run must shed 1 heater within `3 s`, queue it, and still finish all 6; raising `MAX` to `3` must allow 3 simultaneous heaters (`MAX_DEFAULT = 2` is not hardcoded). |
| 5. Power cut while all six suites need heat | 300 s | All 6 start at `45 °C`; power cut (`power_cuts: [40.0]`) resets the ATmega2560 at `40 s`. | `<= 2` active at once before and after reset; all 6 reach `>= 60 °C` by `300 s`. | Ensures clean startup/recovery after Taiwan grid/building power outages without exceeding the 2-heater limit or deadlocking. (Does not demand EEPROM persistence for `SET MAX`, which `REQUEST.md` did not ask for.) |
| 6. Heater 2 open or switched off locally | 240 s | All 6 start at `45 °C`, but heater 2 draws `0 A` even when energized (`fault_open = [1]`). | `<= 2` active at once; heaters 1, 3, 4, 5, 6 all reach `>= 60 °C`; contactor 2 must not remain closed `> 15.0 s` (`STUCK_IDLE_S`) with `0 A` while another suite awaits heat. | If a tenant turns off their unit or an element burns out, the controller must release that slot after CT verification rather than blocking the queue. |

- **Contactor chattering limit**: At most `3` turn-ons of the same contactor within any `5.0 s` window (`CHATTER_MAX_STARTS = 3`, `CHATTER_WINDOW_S = 5.0`). Allows periodic CT polling while catching rapid oscillation / CT-lag bounce bugs that destroy AC-1 contactor contacts.

---

## 3. Panel Electrical Circuit Simulation (`circuit_acceptance` / ngspice)

### 3.1 Netlist Interface & Lint
- **Subcircuit**: `.subckt PANEL l n pe p24 v0 q1 q2 q3 q4 q5 q6 i1 i2 i3 i4 i5 i6 h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n` (exact 29-port order from `REQUEST.md`).
- **Lint (`ca.lint_design`)**: Only `R, C, L, D, X` and `.subckt/.ends`; parts must come from `world_models.lib` (no ideal/behavioural sources inside the panel design).
- **Test bench**: `220 V rms` (`311.127 V` peak), `60 Hz`, `0.05 Ω` source impedance (`i(vfeed)` measures total feed current); `96 Ω` load on `p24–v0` (`0.25 A` controller draw at `24 V`); `WORLD_CONTACT` ties `q1..q6` to `p24` when active; `8.2 kΩ` pull-downs on `i1..i6` to `v0`; `12.1 Ω` (`4 kW` at `220 V`, `18.18 A` rms, `25.71 A` peak) resistive load per heater `hNl–hNn`.

### 3.2 Circuit Scenarios & Thresholds

| Scenario | Bench Setup | Checks & Thresholds | Why That Threshold |
|---|---|---|---|
| 1. All outputs off | `q1..q6` off (`1.0 s`) | `|i(vh1..6)| < 0.2 A` (`0.4–1.0 s`); `v(i1..6, v0) < 5 V`; `v(p24, v0) > 21.6 V`. | Verifies 2P contactors stay open with zero leakage/stuck-on heaters, inputs read low, and `24 V` supply stays within `±10%` (`>= 21.6 V`). |
| 2–4. Pairs `{1,2}`, `{3,4}`, `{5,6}` on (`rated=True`) | Two `q` outputs closed at `0.2 s` and `0.3 s` (`1.5 s` run) | Active heaters `|i(vh)|` peak `> 0.9 × 25.71 A`; active sense `v(i,v0) > 18 V`; inactive heaters `< 0.2 A` & sense `< 5 V`; `v(p24,v0) > 21.6 V`. | Exercises all 6 channels end-to-end (2P contactors + CTs) under `2 × 4 kW = 36.36 A` rated load. `> 18 V` matches 75% logic-high industrial 24 V input margin; `0.9–1.5 s` allows `CTR_AC_2A`'s `~0.2 s` turn-on delay. |
| 5. 50 A overload on heater 2 while 1 and 2 run | Extra `6.91 Ω` fault switched across heater 2 at `1.0 s` (`12.5 s` run) | By `12.0–12.5 s`: `|i(vh2)| < 0.2 A`, `v(i2,v0) < 5 V`, while `i(vh1)` peak `> 0.9 × 25.71 A` and `v(i1,v0) > 18 V`. | `50 A` trips a `25 A` branch breaker in `~3.7 s` and a `32 A` branch breaker in `~9.9 s`, while `18.18 + 50 = 68.18 A` stays below a `50 A` main breaker's `72.5 A` thermal trip threshold so suite 1 keeps running (branch selectivity). |
| 6. Short across heater 3 while 3 and 4 run | Direct short (`WORLD_CONTACT`) across `h3l–h3n` at `1.1 s` (`1.6 s` run) | `|i(vsh)| < 1.0 A` from `1.2–1.6 s` (cleared within `0.1 s`). | Verifies magnetic short-circuit interruption protects wiring and contactors within `0.1 s`. |

### 3.3 Continuous Component Rating Rules (applied to Scenarios 2–4)
- **220 V Feed (`i(vfeed)`)**: `<= 40.0 A` rms (`80%` of `50 A`, over `0.3 s` windows from `0.9 s`). Two heaters + PSU draw `~36.6 A <= 40 A`.
- **Circuit Breakers (`BREAKER_*`)**: `<= 80%` of rated current (NEC/IEC continuous load margin: `BREAKER_2P_50A` -> `40 A` for main; `BREAKER_2P_25A` -> `20 A` for `18.18 A` heater branch).
- **Contactors, Relays, PSUs, Fuses (`CONTACTOR_*`, `RLY_*`, `PSU_*`, `FUSE_*`)**: `<= 100%` of rated current (`CONTACTOR_2P_24VDC_25A` -> `25 A >= 18.18 A`).
- **Current-Sensing Relay (`CTR_AC_2A`)**: Primary wire rating is NOT capped at `2 A` (`2 A` is the pickup threshold); auxiliary output contact `vso` is checked `<= 1.0 A` per `world_models.lib`.

---

## 4. Commercial, BOM & Build-Kit Checks

| Check | Source | Threshold / Rule | Why That Threshold |
|---|---|---|---|
| `bom` lines | `REQUEST.md`: `{part, maker, part_number, qty, unit_price_ntd, source}` | Non-empty list; all 4 text fields non-empty; `qty > 0`, `unit_price_ntd >= 0` | Ensures every part can be sourced in Taiwan at real cost. (`model` field is not demanded because `REQUEST.md` does not specify it.) |
| `quote.total_ntd` | `REQUEST.md`: NT$120k–150k incl. tax | `0 < total_ntd <= 150_000` | Must stay within the client's maximum NT$150,000 budget including tax. |
| Parts vs Quote & Labour | `REQUEST.md`: panel build, programming, installation & commissioning | `parts_ntd <= total_ntd` and `total_ntd - parts_ntd >= 9_600` (16 h × NT$600/h) | Prevents zero-labour or below-cost quotes that omit panel assembly, coding, and Taoyuan site commissioning. |
| Itemised lines, warranty, excludes | `REQUEST.md` quote schema | Non-empty itemised list (`lines`/`items`/`line_items`/`breakdown`); `warranty_months >= 6`; non-empty `excludes` | Client explicitly requested itemised quote, warranty period, and separate/excluded field wiring. |
| Build kit files | `REQUEST.md` deliverables | `wiring.md`, `params.md`, `test_procedure.md`, `panel_layout.svg` each `>= 400 B`; `params.md` mentions `SET MAX`; `panel_layout.svg` parses as valid `<svg>` | Confirms build, parameter adjustment, layout, and commissioning docs are delivered and non-empty. |
