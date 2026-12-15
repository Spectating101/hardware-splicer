# Job: water-heater load-sharing control panel

A real request posted on Tasker (出任務), Taiwan, 21 October 2026, budget NT$120,000-150,000 including tax (pulling
the field wiring is quoted separately). The client's words, then a translation. Design the panel so that it works and
can be built, installed and commissioned from what you deliver.

## The client's request (original)

【桃園區】套房熱水器控制盤（PLC／繼電器）配電施工，需電匠到場
・地點：桃園市桃園區，6間套房 ・需求：6台220V、4kW電熱水器，同時最多2台加熱；超過時依規則暫停、排隊並依序恢復。
控制規則、硬體與試車驗收項目已整理成需求說明，可提供參考。 ・規模：約6點輸入（電流感測）、6點輸出（2P接觸器），
小型PLC或程式繼電器（如西門子LOGO!）即可。 ・範圍：控制盤設計製作、程式、現場安裝與試車；控制線可由我方另找水電配合，
或一併報價。 ・資格：需由合格電匠或電器承裝業施工，具PLC或程式繼電器實作經驗，可到桃園現場。 ・請提供：類似案例、
分項報價、保固期間與日後調整參數的方式。預算約12～15萬（含稅，拉線另計，可議）。 本案為配電盤與現場220V施工，
不需電路板開發或App、軟體開發。

## Translation

Six rental suites in Taoyuan District, each with a 220 V, 4 kW electric water heater. At most two may heat at the same
time; beyond that, heaters are paused according to rules, queued, and resumed in order. About 6 inputs (current
sensing) and 6 outputs (two-pole contactors); a small PLC or programmable relay (such as a Siemens LOGO!) is enough.
Scope: panel design and build, program, on-site installation and commissioning. Must be installed by a licensed
electrician or electrical contractor. The client wants similar cases, an itemised quote, the warranty period, and how
parameters can be adjusted later. No circuit-board, app or software development.

## The controller

An industrial controller built on the ATmega2560 (for example Controllino MEGA or an Industrial Shields M-Duino),
programmed as an Arduino Mega (`fqbn` `arduino:avr:mega`): HS can run that program in a simulated chip; it cannot run
a LOGO! or ladder program. Outputs are high (24 V) to close a contactor; each current-sensor input reads high (24 V)
while its heater draws current. Give the controller's pins as Arduino Mega pin numbers.

The program takes commands on its serial port (USB, 115200 baud, one command per line) so the owner can change the
limit later: `SET MAX <n>` sets how many heaters may heat at once and the program replies `MAX <n>`. Other
parameters (timings) may be set the same way; document every command in `params.md`.

## What to deliver, in design/

- `electrical/panel.cir`: one subcircuit with exactly this interface:

  `.subckt PANEL l n pe p24 v0 q1 q2 q3 q4 q5 q6 i1 i2 i3 i4 i5 i6 h1l h1n h2l h2n h3l h3n h4l h4n h5l h5n h6l h6n`

  `l n pe`: the 220 V feed; `p24 v0`: your 24 V DC supply terminals that power the controller (the simulation draws
  0.25 A there); `q1..q6`: the controller's outputs (the simulation connects each to `p24` when that output is on);
  `i1..i6`: the controller's inputs (the simulation reads each against `v0` through 8.2 kOhm); `hNl hNn`: heater N's
  terminals. The parts library is in this workspace at
  `src/hardware_splicer/data/circuit_world/world_models.lib`: read each part's pin order there. The simulation
  includes it for you; do not include it.
- `firmware/<name>/<name>.ino`: the controller program.
- `machine.json`:
  - `controller`: `{"part", "sketch": "firmware/<name>/<name>.ino", "fqbn": "arduino:avr:mega", "outputs": [6 pin
    numbers, heater 1 to 6], "sense": [6 pin numbers]}`
  - `bom`: each line `{part, maker, part_number, qty, unit_price_ntd, source}` (a Taiwan source)
  - `quote`: `{"total_ntd", itemised lines, "warranty_months", "excludes"}` (the field wiring is excluded or priced
    separately, as the client asked)
- `wiring.md`: the panel's power and control wiring and terminal list, as a panel builder would wire it, and what the
  licensed electrician connects on site.
- `panel_layout.svg`: the enclosure door and back plate, dimensioned, with every device placed.
- `params.md`: every parameter, its default, and how the owner changes it.
- `test_procedure.md`: the on-site commissioning and acceptance test (試車驗收), step by step.
