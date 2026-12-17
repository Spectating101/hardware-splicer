# Job: five-tier DC motor test cabinet

A real request posted on Tasker (出任務), Taiwan, 6 October 2026, budget NT$395,000. The client's words, then a
translation. Design the cabinet so that it works and can be built and installed from what you deliver.

## The client's request (original)

1. 案件摘要 製作五層式直流馬達測試機櫃，每層可同時測試 20 顆 12V／2A 直流馬達，合計 100 顆，安裝地點位於桃園。
2. 工作範圍 - 製作測試機櫃、供電控制、工作指示燈及排風散熱系統。 - 各層設置獨立供電與獨立啟動／關閉控制。 -
   配置短路或超溫時自動斷電的保護機制。 - 製作關門後自動啟動排風散熱的控制機制。 - 製作馬達插入顯示綠燈、拔出顯示紅燈的狀態指示。
3. 規格與交付 機櫃尺寸：高 2000mm、寬 1600mm、深 450mm 層數：5 層 每層測試量：20 顆 12V／2A 直流馬達
   馬達尺寸：約直徑 5cm、長度 6cm 控制方式：各層獨立供電、獨立啟動／關閉 工作指示：每顆馬達插入時顯示綠燈，拔出時顯示紅燈
   安全保護：短路或超溫時斷電 散熱：關門後啟動排風散熱 安裝地點：桃園 現場電源：110V、220V皆可提供
4. 報價說明 馬達固定與接線介面、安全斷電範圍及測試判定方式可依專家經驗提出建議。

## Translation

A five-tier test cabinet for DC motors. Each tier tests 20 motors (12 V, 2 A) at once, 100 in all, installed in
Taoyuan. Scope: the cabinet, power control, indicator lamps and exhaust ventilation. Each tier has its own supply and
its own start/stop control. Power is cut automatically on a short circuit or over-temperature. The exhaust fans start
when the door is closed. Each motor slot shows green when a motor is inserted and red when it is removed. Cabinet
2000 mm high, 1600 mm wide, 450 mm deep; motors about 50 mm diameter, 60 mm long. Site power: 110 V or 220 V. The
motor fixing and wiring interface, the extent of the safety cut-off and the test judgement are left to the expert.

## How "it works" is decided

HS runs your circuit in ngspice against the client's scenarios (`acceptance.py` in this folder runs them all):

- all 20 motors in a tier run (1.8-2.3 A each) once the tier is switched on, and stop when it is switched off;
- each slot's lamp is green with a motor in it and red without one, whether or not the tier is switched on;
- a motor pulled out mid-test turns its slot red and the rest keep running;
- a short across one slot is cleared within 0.5 s (under 0.3 A), the supply and every contact stay within rating,
  and the other tiers are unaffected (the other slots of the same tier keeping on running is better, and reported);
- the tier's motors stop within 1 s once its air passes your over-temperature limit (90 degC in the test);
- the fans run only while the door is closed;
- the cabinet's mains distribution powers the tiers only after a reset button is pressed; an emergency stop removes
  power from every tier within 0.15 s, and releasing it does not bring power back until reset is pressed again;
- in steady running no relay contact, contactor, breaker, switch or supply carries more than its rating;
- the whole cabinet's mains current, and the air temperature rise inside it at your fans' airflow, are within the
  limits below.

### What your circuit must look like

`electrical/cabinet.cir`, an ngspice netlist built only from HS's world models
(`src/hardware_splicer/data/circuit_world/world_models.lib`: relays, contactors, supplies, PTC fuses, fuses,
thermostats, breakers, emergency stop, pushbuttons, diodes) plus resistors, capacitors and inductors. No sources,
behavioural elements or bare switches: each part must be a part you can buy. Every part that carries power, mains
side included, must be in the netlist. Three subcircuits, with exactly these ports in this order:

    .subckt TIER l n pe on_a on_b temp  s1a s1b m1a m1k g1a g1k r1a r1k  ...  s20a s20b m20a m20k g20a g20k r20a r20k
    .subckt VENT l n pe door_a door_b  f1a f1k  ...  fNa fNk
    .subckt MAINS l_in n_in pe estop reset  t1l t1n  t2l t2n  t3l t3n  t4l t4n  t5l t5n  vl vn

- `l n pe`: the mains (the test uses 220 V 60 Hz; say in `machine.json` if you wire for 110 V).
- `on_a on_b`: the tier's start/stop switch, a contact HS closes and opens (wire it as you choose).
- `temp`: the tier's air temperature, 1 V = 100 degC, for your thermostat (`TSW_*`) parts.
- per slot k: `sKa sKb`, the slot's presence microswitch, closed while a motor is seated (use it or not);
  `mKa mKk`, the motor's terminals (+ to `mKa`); `gKa gKk` and `rKa rKk`, the slot's green and red 12 V LED lamps
  (HS attaches `LAMP_LED12` lamps there, anode `a`).
- `door_a door_b`: the door switch, closed while the door is closed. `fJa fJk`: fan J (HS attaches the fan model you
  name in `machine.json`).
- `MAINS`: the cabinet's mains entry and distribution. `l_in n_in pe` is the incoming 220 V supply; `tKl tKn` feeds
  tier K's `l n` and `vl vn` feeds `VENT`'s (HS loads each with that tier's measured current, and the fans').
  `estop` and `reset` drive the press input of your `ESTOP_*` and `PB_*` parts (1 V = pressed).

### Limits

- Mains: at most 16 A at 220 V for the whole cabinet (one 20 A circuit), or say which circuits you need.
- Air inside the cabinet at most 15 K above room air with every motor running, using 70% of the fans' rated free-air
  flow (grilles and filters).
- Parts for the whole cabinet, in NT$ with a Taiwan source for each line, must leave room in the NT$395,000 price for
  building, wiring, testing and installing it: say what you would quote.

## What to deliver (the build kit)

In `design/`:

- `machine.json`: requirements and how each is met, the electrical summary (supplies, fans: `{"model", "count",
  "airflow_m3_h_each", "airflow_source"}`, protection, mains), the bill of materials (part, maker and part number,
  quantity for the whole cabinet, unit price NT$, Taiwan source), the parts each world model stands for, the quote.
- `electrical/cabinet.cir` as above.
- `wiring.md`: every connection, as a panel builder would wire it (wire sizes, terminal numbers, colours).
- `layout.svg`: front view of the cabinet with the five tiers, the 100 slots, lamps, switches, fans and the control
  panel, dimensioned.
- `slot_fixture.md`: how a motor is held and connected in a slot (it must take a 50 mm x 60 mm motor and close the
  presence switch).
- `test_procedure.md`: how the client checks the cabinet on site before use.
