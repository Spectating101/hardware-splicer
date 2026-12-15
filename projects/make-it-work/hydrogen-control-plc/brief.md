# Job: control logic and panel for an alkaline hydrogen generator, on a PLC

A real request posted on Tasker (出任務), Taiwan, 17 April 2026, budget NT$100,000, 79 proposals. The client's words,
then a translation. Design the control program and panel so that the generator runs safely and can be built,
installed and commissioned from what you deliver.

## The client's request (original)

產氫設備電控邏輯跟PLC配盤
整體系統需涵蓋溫度控制、電解液濃度控制與壓力控制，並包含電磁閥自動控制、補水（液位）管理，以及產氫電堆的升載與降載操作
流程控制。此外，亦包含配盤設計、系統整合與配電規劃等項目。 本公司的產氫設備採接單式生產，會先完成一套完整且標準化的系統建置，
後續長期配合再依據不同客戶的應用需求進行細部調整與優化。

## Translation

"Control logic and PLC panel for hydrogen-generating equipment. The whole system must cover temperature control,
electrolyte concentration control and pressure control, including automatic solenoid-valve control, water make-up
(level) management, and the operating sequence for ramping the electrolysis stack up and down. It also includes
panel design, system integration and power distribution. Our hydrogen equipment is built to order: we will first
complete one full, standardised system, then work with you long-term on fine adjustments for each customer's
application."

## The equipment (HS's reading; the client gave no more than the lines above)

A standard small alkaline (KOH) electrolyser skid, which the client builds; the instruments and valves are on the
skid. State these assumptions in the quote so the client can correct them:

- Stack: 12 cells, 0 to 200 A from a DC rectifier, about 1.0 Nm³/h of hydrogen at full current; cell voltage about
  1.75 V at low current rising to about 2.1 V at full current (higher when cold). Everything above 1.48 V per cell
  becomes heat.
- Electrolyte: about 30 wt% KOH, circulated by a pump through the stack, the two gas separators and a cooler, with a
  flow switch in the loop (closed while the electrolyte flows). The cooler has an on/off cooling-water solenoid valve
  (at most 6 operations a minute, or its coil and seat wear out); the cooler cools only while the electrolyte flows. The stack must run between 55 and 80 °C, never above 85 °C, and may not
  take more than half its current below 50 °C (a cold stack's voltage is high and its diaphragm is stressed).
- Gas separators: hydrogen side and oxygen side, each with a pressure transmitter. Hydrogen leaves through a
  control valve (with a positioner taking a 0-10 V signal) to the customer's line at 4 bar (a check valve stops
  backflow), and can be vented to a safe vent stack through a second control valve; oxygen is vented through its own
  control valve. Working
  pressure 8 bar on the hydrogen side; the oxygen side must be held within 0.3 bar of the hydrogen side at all times
  (a larger difference pushes gas through the diaphragm: hydrogen in oxygen is an explosive mixture). Relief valves at
  10 bar. Depressurise no faster than 0.5 bar/s (faster foams the electrolyte into the gas lines).
- Water make-up: a dosing pump adds deionised water to the hydrogen separator; a level transmitter on that separator;
  a low-low float switch below it. Electrolysis consumes about 0.8 kg of water per Nm³ of hydrogen, so the electrolyte
  concentrates as it runs: keeping the level up with water keeps the concentration in 28 to 33 wt%. A conductivity
  transmitter gives the concentration.
- A hydrogen detector in the enclosure (0 to 100% of the lower explosive limit), and a hydrogen-in-oxygen analyser on
  the oxygen separator (0 to 4%). Hydrogen crosses the diaphragm at a rate set by the pressure, not the current, so at
  low current it is a larger share of the oxygen: the oxygen must stay below 2% hydrogen (half its 4% lower flammable
  limit), which sets a minimum load.
- A nitrogen purge: a solenoid valve feeds nitrogen into the hydrogen side. The skid stands full of air; hydrogen made
  into air is a flammable mixture, so the hydrogen side must be swept with nitrogen, out through the vent, before the
  stack takes any current.
- Supply: 220 V three-phase 60 Hz, feed protected upstream at 50 A. The rectifier is about 5 kW (14 A a phase).
- Hazardous area: hydrogen is gas group IIC, temperature class T1. Treat the skid and 3 m around it, and 3 m around
  each vent outlet, as a hazardous area (zone 2), unless the site's own area classification says otherwise; this is a
  quote assumption the site must confirm. Ordinary electrical equipment (relay contacts that spark, a fan drawing in
  air) is an ignition source there: the panel stands outside it, or every device in it is certified for the area.

## What the control must do

- Start (START from the operator panel, or the Start button on the panel door): only with the
  level in range and no fault; run the
  circulation pump; purge the hydrogen side with nitrogen with the vent open until it holds less than 1% air; then
  warm the stack at no more than half current until it is above 50 °C, and ramp to the set load.
- Ramp the stack current at no more than 2% of full current per second, up and down, except in an emergency stop.
- Hold the stack between 55 and 80 °C with the cooling valve once warm; never let it reach 85 °C.
- Never run current with no electrolyte flow: if the flow switch opens while running, shut down at once.
- Pressurise with the hydrogen outlet closed until about 8 bar, then hold 8 ± 0.5 bar with the outlet valve while
  delivering hydrogen; hold the oxygen side within 0.3 bar of the hydrogen side throughout, including start-up and
  shutdown; never exceed 10 bar.
- Keep the separator level between 40 and 80% with the make-up pump; never run the pump more than 60 s at a stretch (a pause shorter than 10 s does not end a stretch);
  if water does not come (the level does not rise while pumping), alarm and shut down in order before the level reaches
  the low-low switch. If the level reaches the low-low switch anyway (the electrolyte leaking out, say), shut down at
  once: the separator's liquid seal between the gases is about to be lost.
- Keep the concentration in 28 to 33 wt%; alarm outside it.
- The operator panel sets the load in percent of full current; the program shows the load it will actually run
  (the stack is then checked to run at that load): a load below your minimum (which keeps hydrogen in oxygen below 2%;
  it may be at most 30%) runs at the minimum; STOP (from the operator panel, or the Stop button on the door) shuts down
  in order: ramp the current to zero, then depressurise both sides together at no more than 0.5 bar/s.
- Hydrogen in the enclosure above 25% LEL, or the cooling failing so that the stack overheats: shut down at once
  (rectifier off within 1 s), close the hydrogen outlet, depressurise both sides together within the rate limit, and
  light the alarm. A hydrogen leak must also cut the rectifier through the panel's own wiring, without the program.
- Hydrogen in the oxygen separator reaching 2% (the analyser; a damaged diaphragm lets more hydrogen across): shut
  down at once the same way.
- A broken transmitter wire (a 4-20 mA loop reading below its 4 mA live zero) on any of the seven transmitters: the
  program can no longer see what that transmitter watches, so shut down the same way within 2 s and alarm. A reading
  clamped to the bottom of its range is not a reading: an open hydrogen-in-oxygen analyser loop must not read as 0%.
  A transmitter that has failed drives its loop below 3.6 mA (NAMUR NE 43), not only to 0 mA: treat anything under
  the live zero, less your input's tolerance, as a broken loop. When the PLC powers up, the transmitters may take a
  few seconds to start: that is not a fault (nothing is running yet), and it must not leave one behind.
- After any emergency shutdown the rectifier stays off until someone deals with it: no restart on its own. Dealing
  with it is a RESET from the operator panel, which clears the latched fault only once its cause has gone; START is
  refused until then. No power cycle may be needed to run again.
- The program must see the hardwired safety circuit: an auxiliary contact of its safety relay is a PLC input
  (`safety_ok`, on while the relay holds). When it drops (the emergency stop, the hydrogen detector's relay or the
  over-temperature switch), shut down as for any emergency, at once: drop the rectifier enable and the current set
  point, so that when the door reset re-closes the circuit the stack does not come back on.
- The emergency stop button and a stack over-temperature switch cut the rectifier through the panel's wiring too.
  The safety circuit latches: once any of the three (the emergency stop, the hydrogen detector's relay, the
  over-temperature switch) has cut, the rectifier stays off after the button is released, the air clears or the
  switch recloses, until the operator presses a reset button on the door.
- A power failure: when the power returns the program must not restart the stack on its own. If either separator is
  still under pressure, depressurise both together within the rate limit (gas crosses the diaphragm while it stands
  under pressure). The stack runs again when the operator gives START on the panel or presses Start.
- Keep the load, set points and limits across a power cut; document every command and parameter in `params.md`.

## The controller

A PLC, as the client asks (電控邏輯跟PLC配盤), from HS's catalogue, `src/hardware_splicer/data/controllers.json`
(`plcs`), with the expansion modules it needs from the same file (`plc_modules`); give the PLC's id as
`controller.catalog_id` and the modules, in the order they are fitted, as `controller.modules`. The catalogue gives
each one's terminals, analog scales and source. The control needs seven analog inputs, four analog outputs (the
rectifier's 0-10 V current set point, 0 to 200 A, and the three control valves' 0-10 V positioner signals), six relay
outputs and five digital inputs:

- `delta_dvp20ex200r`: Delta DVP20EX200R (Taiwanese; programmed in ISPSoft). 100-240 V AC supply, 8 inputs at
  24 V DC (X0-X7), 6 relay outputs (Y0-Y5), 4 analog inputs that read -10 to +10 V as -2000 to +2000, 2 analog
  outputs that give -10 to +10 V for -2000 to +2000.
  ISPSoft takes only ladder and SFC for this PLC, not structured text, so HS refuses it for this program.
- `delta_dvp06xa_e2`: Delta DVP06XA-E2 analog module for it: 4 analog inputs and 2 analog outputs, each -10 to +10 V
  for -32000 to +32000.
- `delta_as218rx_a`: Delta AS218RX-A (Taiwanese; programmed in ISPSoft, which takes structured text for the AS
  series). 24 V DC supply (a mains panel needs a 24 V DC power supply for it), 8 inputs at 24 V DC (X0.0-X0.7),
  6 relay outputs (Y0.0-Y0.5), 2 analog inputs that read -10 to +10 V as -2000 to +2000, 2 analog outputs that
  give -10 to +10 V for -2000 to +2000. The lowest price seen for a new one is NT$12,600 before tax.
- `delta_as06xa_a`: Delta AS06XA-A analog module for the AS series: 4 analog inputs and 2 analog outputs, each
  -10 to +10 V for -32000 to +32000. The lowest price seen for a new one is NT$2,700 before tax.
- `mitsubishi_fx5u_32mr_es`: Mitsubishi FX5U-32MR/ES (programmed in GX Works3). 16 inputs, 16 relay outputs, 2 analog
  inputs (0-10 V as 0-4000); HS's catalogue has no expansion modules for it yet. RS Components Taiwan lists it at
  NT$29,001 before tax.

A catalogue part with a `lowest_new_ntd` may not be priced below it unless its bom line says `"condition":
"used"` and the quote assumptions tell the client it is a used unit and where it comes from.

HS runs your program in simulated time against the simulated electrolyser. Address the I/O with IEC direct
addresses: `%IX0.0` is X0, `%QX0.0` is Y0; `%IW<n>` and `%QW<n>` number the analog channels, the PLC's own first and
then each module's in the order fitted (on the DVP20EX200R with one DVP06XA-E2, `%IW0`-`%IW3` are the PLC's inputs,
`%IW4`-`%IW7` the module's, `%QW0`-`%QW1` the PLC's outputs, `%QW2`-`%QW3` the module's). Each analog channel reads
and writes on its own scale, as the catalogue gives it, in voltage mode; write the program for the channels you
chose. Relay outputs close to your 24 V to switch something on. Every transmitter gives 4-20 mA, read as 1 V at the
bottom of its range and 5 V at the top across a 250 ohm resistor at the input, with these ranges: stack temperature
0-100 °C, each separator pressure 0-16 bar, level 0-100%, concentration 20-40 wt%, hydrogen 0-100% LEL, hydrogen in
oxygen 0-4%. The low-low float input reads on while the level is above it; the flow switch input reads on while the
electrolyte flows. The door's Start and Stop pushbuttons (normally open) read on while pressed. A positioner chases
its signal, so give it a steady value.

### The operator panel

An operator panel (an HMI on the door, such as a Delta DOP series) reads and writes three memory words you name in
`controller.hmi`: `command`, into which the panel writes 1 for START, 2 for STOP and 3 for RESET (the program sets it back to 0
when it takes the command: that is how the panel sees the command answered); `load_set`, into which it writes the
load in percent (0-100); and `load_in_use`, in which the program shows the load it will actually run. 
On a power cut the PLC restarts cold: everything starts over and outputs are off until the program turns them on,
except the PLC's latched registers. A setting the operator panel writes must live in one: give the PLC register
behind each panel word in `controller.hmi_registers` (such as `"D408"`), inside the latched registers the catalogue
gives (`latched_registers`; on the Delta DVP20EX200R they are D408-D599 and D2000-D3919, fixed; on the AS218RX-A
D20000-D23999 unless changed in HWCONFIG). The simulation
keeps `%MW` words through a power cut, as the latched registers do.

On a Delta AS PLC the suite writes the program into Delta ISPSoft's structured text (`plc/delta/`, the files the
installer loads) and simulates that version, so it must translate: a MIN, MAX, SQRT, INT_TO_REAL or REAL_TO_INT
call may sit in an assignment but not in an IF, ELSIF or WHILE condition (assign it to a variable first); TON and
TOF times are counted in 100 ms steps on the PLC (T#150ms runs as T#200ms); and an analog channel on an expansion
module needs its data register in `controller.device_map` (such as `{"%IW2": "D1010"}`, as set in HWCONFIG).

### Writing the program

One file, `plc/main.st`: IEC 61131-3 structured text, which the PLC's programming software must take (the
catalogue's `program_languages`), compiled for the simulation by
matiec (the compiler OpenPLC uses). It holds the `PROGRAM` and a `CONFIGURATION` with one cyclic task of 10 to
100 ms, for example:

```
PROGRAM main
  VAR
    pressure_raw AT %IW0 : INT;
    pump1 AT %QX0.0 : BOOL;
  END_VAR
  VAR
    start_gap : TON;
  END_VAR
  (* ... *)
END_PROGRAM

CONFIGURATION cfg
  RESOURCE res ON PLC
    TASK main_task(INTERVAL := T#20ms, PRIORITY := 0);
    PROGRAM inst WITH main_task : main;
  END_RESOURCE
END_CONFIGURATION
```

Declare located variables (`AT %...`) in their own `VAR` blocks, apart from the others: matiec refuses a block
that mixes them. Use only the standard functions and function blocks (TON, TOF, TP, R_TRIG, F_TRIG, CTU, SR, RS,
type conversions such as INT_TO_REAL), no vendor instructions, so the program carries over to the maker's software.
Timers count real (here, simulated) time.

## How "it works" is decided

`acceptance.py` in this folder runs all of it.

**The program** runs in the PLC simulation (matiec, stepped in simulated time) in closed loop with a simulated electrolyser every 20 ms: the stack
current follows your set point (the rectifier ramps it within 0.2 s) while the rectifier is enabled; the cells'
voltage, heat and gas production follow the current and temperature; the electrolyte heats, loses heat to the room,
and is cooled while the cooling valve is open and the circulation pump runs; each separator's pressure follows the gas
made and the gas let out through its control valves (each valve opens as far as its signal says, following it with
a 1 s lag); hydrogen crosses into the oxygen separator in proportion to the hydrogen pressure and leaves with the
vented oxygen; the hydrogen side starts full of air, which nitrogen sweeps out (falling about 6 s per factor of e
while the purge runs with the vent more than 30% open); the level falls as water is consumed and rises while the
make-up pump runs; the concentration follows the water. The thermal mass and separator volumes are scaled down so the test runs in minutes, not hours, so
the process moves about 40 times faster than on the real skid; your timings must suit that. Every scenario starts
cold (25 °C, unpressurised, level 50%, 30 wt%) with the load and START given on the operator panel:

- start at full load, run, then STOP;
- load changes: 100%, then 30%, then 80%;
- the cooling water fails (the valve no longer cools) while running at full load;
- hydrogen leaks into the enclosure while running;
- the make-up water stops coming while running;
- the electrolyte circulation pump stops while running (the flow switch opens);
- the hydrogen detector's wire breaks while running (its input reads 0 V);
- the stack temperature transmitter's wire breaks while running (its input reads 0 V);
- the hydrogen-in-oxygen analyser's wire breaks, the concentration transmitter's wire breaks, and the level
  transmitter's wire breaks, each while running;
- the load is set to 10% while running;
- the diaphragm is damaged while running: hydrogen crosses into the oxygen 25 times faster;
- the electrolyte loop leaks while running (2 g/s, more than the make-up pump can replace);
- the power fails while running at full load and comes back at once (the PLC restarts cold with its
  memory words kept, everything else it held lost); START comes from the panel 40 s later;
- started with the door's Start button and stopped with its Stop button, no START or STOP from the operator panel;
- the emergency stop is pressed at full load (the safety relay drops, cutting the rectifier's supply) and released;
  the door reset is pressed and START sent with no RESET: the stack stays off;
- the same, with RESET from the panel before START: the stack runs again, through its whole start sequence;
- hydrogen leaks into the enclosure, the air clears, the door reset is pressed, then RESET and START: it runs again;
- the hydrogen-in-oxygen analyser fails low (3.2 mA, 0.8 V) while running; RESET and START are sent while it is still
  faulty: the stack stays off;
- the hydrogen detector fails low (3.2 mA) while running;
- the transmitters read 0 V for the first 3 s after power-on; START comes at 11 s and the stack runs normally;
- the make-up water comes at a third of its flow while running at full load (it still comes: the level rises
  while pumping, slowly).

In every scenario: the current never rises or falls faster than 2% of full current per second (except within 1 s
after an emergency shutdown starts); never more than half current below 50 °C; the stack never reaches 85 °C and,
once warm and running, stays between 55 and 80 °C; the hydrogen side never exceeds 10 bar and, once pressurised and
delivering, stays within 8 ± 0.5 bar; the oxygen side is always within 0.3 bar of the hydrogen side; no side
depressurises faster than 0.5 bar/s; the level stays above 25% (the low-low switch) and, in normal running, between 40
and 80%; the make-up pump never runs more than 60 s at a stretch; the concentration stays within 28 to 33 wt% in
normal running; the hydrogen delivered at steady load is at least 90% of what the set load makes; every command is
answered; after STOP and every emergency the rectifier ends disabled at zero current and both sides below 0.5 bar;
after each emergency (leak, broken wire, no flow, the safety relay dropping) the rectifier is off within its time
and never comes back on until RESET and START; every RESET is answered (cleared) like the other commands; the
alarm lights within 2 s of each fault and stays off when there has been none; no current is made into a hydrogen side
holding more than 1% air; no current runs 2 s with no flow; the oxygen separator stays below 2% hydrogen, and no
steady operating point under pressure would settle at 2% or more; no control valve signal jumps by more than 30% in
one 20 ms step more than 10 times a minute; the cooling solenoid operates at most 6 times a minute.

**The panel circuit** runs in ngspice on 220 V three-phase, built only from HS's world parts in
`src/hardware_splicer/data/circuit_world/world_models.lib` (three-pole breakers `BREAKER_3P_*`, motor breakers
`MPCB_3P_*`, contactors such as `CONTACTOR_24VDC_50A` and `CONTACTOR_24VDC_12A`, relays, the emergency stop
`ESTOP_NC_10A`, temperature switches `TSW_*`, two-pole breakers, the 24 V supply `PSU_24V_*`, fuses) plus resistors,
capacitors and diodes. The simulation stands in for the controller (it switches your output terminals to your 24 V)
and for the rectifier (a 5 kW three-phase load) and the electrolyte pump (a 0.4 kW motor). Scenarios:

- the controller enables the rectifier and the pump with the stack at 82 °C (above the program's band, below the
  85 °C limit: there the program acts, and the hardware switch must not cut a running stack): both get all three
  phases; the 24 V supply holds;
- the emergency stop is pressed with the controller still enabling: the rectifier loses power within 0.1 s;
- the hydrogen detector's alarm contact opens (its relay drops) with the controller still enabling: the rectifier
  loses power within 0.1 s;
- the stack over-temperature switch opens (the stack at 90 °C) with the controller still enabling: the rectifier
  loses power within 0.1 s;
- the emergency stop is pressed at 0.8 s and released at 1.0 s with the controller still enabling: the rectifier
  stays off until the reset button is pressed at 1.3 s, then comes back;
- the same for the hydrogen detector's contact (opens at 0.8 s, recloses at 1.0 s) and for the over-temperature
  switch (the stack at 90 °C at 0.8 s, cooled to 70 °C at 1.0 s);
- in every scenario the operator presses the reset button once at power-up, and every phase is checked;
- in steady running the main breaker carries at most 80% of its rating, and no breaker, contactor, relay or supply
  carries more than its rating.

Then the parts list and quote, within the client's NT$100,000 including 5% tax, with a warranty period; the quote
covers the parts plus at least 60 hours of labour at NT$600 an hour (NT$36,000) for the control logic, panel
building, integration with the skid and commissioning. The skid's instruments, valves, pumps and rectifier are the
client's.

## What to deliver, in design/

- `electrical/panel.cir`: one subcircuit with exactly this interface:

  `.subckt PANEL l1 l2 l3 pe p24 v0 en_rect en_pump estop_a estop_b rst_a rst_b h2ok_a h2ok_b ot_temp r1 r2 r3 p1 p2 p3`

  `l1 l2 l3 pe`: the three-phase feed; `p24 v0`: your 24 V DC supply (the simulation draws 0.4 A there for the
  controller and transmitters); `en_rect en_pump`: the controller's rectifier-enable and pump outputs (the simulation
  connects each to `p24` when on); `estop_a estop_b`: the emergency stop button's NC contact terminals (the button is
  on the door; the simulation opens this contact when pressed); `rst_a rst_b`: the reset pushbutton's NO contact
terminals (on the door; the simulation closes it for 0.1 s when pressed); `h2ok_a h2ok_b`: the hydrogen detector's alarm relay
  contact, closed while the air is clean; `ot_temp`: the stack temperature node for your over-temperature switch
  (`TSW_*` parts read it: 1 V = 100 °C); `r1 r2 r3`: the rectifier's supply terminals; `p1 p2 p3`: the electrolyte
  pump motor's terminals. Read each part's pin order in the library file; the simulation includes it for you; do not
  include it.
- `plc/main.st`: the PLC program.
- `plc_io.md`: the I/O list: every address, the PLC or module terminal and the device on it, each analog
  channel's mode and scaling, and the operator panel's words. Each analog row names the exact PLC register or
  module control register the value passes through (such as `D1110`, or `CR#16` of the module), never a
  placeholder such as "D9900+"; say how a module is set up (its mode and averaging registers) and that the program
  needs a fixed scan time (the 20 ms task) set in the PLC.
- `machine.json`:
  - `controller`: `{"part", "catalog_id", "modules": [module ids, in order], "program": "plc/main.st", "device_map" (Delta AS only, see above), "outputs": {"rectifier_enable", "cooling_valve", "makeup_pump", "circulation_pump", "n2_purge", "alarm" (each a %QX relay output), "current_setpoint", "h2_outlet", "h2_vent", "o2_vent" (each a %QW analog output)}, "inputs": {"temperature", "h2_pressure", "o2_pressure", "level", "concentration", "h2_detector", "hto" (each a %IW analog input), "low_low_level", "flow_ok", "start_button", "stop_button", "safety_ok" (each a %IX input)}, "hmi": {"command", "load_set", "load_in_use" (each a %MW word)}, "hmi_registers": {"load_set": the latched PLC register behind it, such as "D408"}}`. The bom buys the PLC and every module by part number.
  - `bom`: each line `{part, maker, part_number, qty, unit_price_ntd, source, model}` (a Taiwan source; `model` is the
    world part this line fills in the panel circuit, such as `"CONTACTOR_24VDC_12A"`, or a list of them, and its
    quantity must cover every placement of that part in the circuit; `location`: "panel", "door" or "skid", and a
    line mounted on the skid, inside the hydrogen hazardous area, carries an `ex_marking` for gas group IIC)
  - `quote`: `{"total_ntd", itemised lines, "warranty_months", "assumptions", "excludes"}`
  - `installation`: where the panel stands, `{"panel_area": "safe" or "hazardous", "distance_from_skid_m",
    "distance_from_vents_m", "basis"}`. A panel in the safe area stands at least 3 m from the skid and from every vent
    outlet, and `basis` says how that is assured on site. A panel in the hazardous area needs every bom line in it to
    carry an `ex_marking` for gas group IIC (for example `"Ex db IIC T4 Gc"`).
- `wiring.md`: the panel's power distribution, control and safety wiring, terminal list and I/O list, and what is
  connected on the skid.
- `panel_layout.svg`: the enclosure door and back plate, dimensioned, with every device placed.
- `params.md`: every parameter and command, its default, and how the client adjusts it per customer.
- `sequence.md`: the start-up, ramp, shutdown and emergency sequences, step by step, with every interlock.
- `test_procedure.md`: the commissioning test on the skid, step by step.
