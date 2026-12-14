# Job: three-pump alternating pressure control panel

A real request posted on Tasker (出任務), Taiwan, 17 June 2026, budget NT$30,000, 74 proposals. The client's words,
then a translation. Design the panel so that it works and can be built, installed and commissioned from what you
deliver.

## The client's request (original)

三台馬達交替運轉控盤
用於哪個行業： 細節說明：傳產業控制機台壓力設定

## Translation

"Control panel for three motors running alternately. Industry: (blank). Details: traditional manufacturing, to
control the machine's pressure setting."

## The job (HS's reading; the client gave no more than the lines above)

The client has three identical pumps in parallel feeding one header that supplies a machine at a set pressure, and a
100 L diaphragm pressure tank on that header. They want the panel that runs the pumps: hold the pressure the machine
needs, share the work between the three pumps, and let them set the pressure. Assumed from the plant (state these
assumptions in the quote so the client can correct them):

- Supply: 220 V three-phase 60 Hz (Taiwan factory supply), feed protected upstream at 50 A.
- Pumps: three 2.2 kW (3 HP) 220 V three-phase multistage centrifugal pumps, each giving 60 m of head at no flow and
  12 m³/h at no head (head falls with the square of flow), running at fixed speed (no inverter in this budget).
  Full-load current about 8.5 A, starting current about 6 times that for under a second.
- Pressure tank: 100 L, already installed; its precharge is set at commissioning (your choice, 1.0 to 4.0 bar).
- The machine draws up to 16 m³/h at 4.0 bar and nothing at all at night; it needs at least 0.8 bar below the set
  pressure, and nothing on it may see more than 0.8 bar above the set pressure or more than 5.0 bar ever (one pump
  alone can push 5.9 bar against a closed valve).
- The pumps take water from a supply tank with a float switch that opens when the water is low.

What the panel must do:

- Hold the pressure: start pumps when it falls, stop them when it is reached, bringing in a second and third pump as
  the machine draws more.
- Alternate: the pump that starts first changes each time, so all three wear evenly.
- Never start two pumps within 2 s of each other (starting current), and never restart the same pump within 60 s of
  its last start (motor life: at most 60 starts an hour).
- A pump whose motor breaker trips is left out until it is reset, the others carry on, and an alarm lamp lights.
- Low water in the supply tank: all pumps stop within 2 s (no dry running), the alarm lights, and the pumps restart
  on their own once the water is back.
- A broken pressure-sensor wire, or a transmitter that fails high (above its 20 mA top, as 4-20 mA transmitters do
  when they fail): all pumps stop within 2 s (they cannot know the pressure) and the alarm lights.
- The float switch bounces on the waves for a few seconds each time the level crosses it: do not start and stop pumps
  on every bounce.
- The set pressure can be changed over the controller's serial port (USB, 115200 baud, one command per line):
  `SET P <bar>` (2.0 to 4.5) is answered `P <bar>` with two decimals (`SET P 3.0` → `P 3.00`); the default is
  4.0 bar. Keep it across a power cut. Document every command and parameter in `params.md`.

## The controller

An industrial controller built on an ATmega328P or ATmega2560 (for example Controllino MINI or MAXI, or an Industrial
Shields Ardbox or M-Duino), programmed as an Arduino Uno (`arduino:avr:uno`) or Mega (`arduino:avr:mega`): HS runs
that program in a simulated chip. Choose the controller from HS's catalogue, `src/hardware_splicer/data/controllers.json`, and give its id as
`controller.catalog_id` (and its `fqbn`). Its input stage scales each analog terminal before the chip reads it: a
terminal at the controller's `analog_full_scale_v` reads 1023. The simulation applies that scaling, so write the
program for the controller you chose, not for a bare chip. Outputs are high (24 V) to close a pump contactor or light the alarm. Each pump's
healthy input reads high while that pump's motor breaker is closed (its auxiliary contact) and low when it has
tripped. The level input reads high while there is water in the supply tank. The pressure sensor gives a voltage on
an analog input; you choose the sensor and its scaling (for example 4-20 mA for 0-10 bar read across a 250 ohm
resistor: 1 V at 0 bar, 0.4 V per bar). Give pins as Arduino pin numbers (`A0` for analog).

## How "it works" is decided

`acceptance.py` in this folder runs all of it.

**The program** runs in a simulated chip in closed loop with a simulated pump set, every 20 ms: each pump comes up to
speed in about half a second when its output is on and delivers the flow its curve gives at the header pressure; the
tank (100 L at your precharge) fills and empties; the machine draws its demand; the sensor gives the voltage your
scaling says (0 V when its wire is broken; 22 mA's worth, 5.5 times its 4 mA voltage, when it fails high); the float
switch bounces, changing every 0.3 s for 3 s, each time the level crosses it. Scenarios:

- a working day: the demand steps from 1 to 6, 12 and 16 m³/h, back to 4 and then to nothing (starting with the
  header empty);
- a long light demand of 1.5 m³/h: the pumps take turns;
- a running pump's motor breaker trips at 60 s while the machine draws 12 m³/h;
- the supply tank runs low from 80 s to 140 s, then the sensor wire breaks at 220 s (6 m³/h demand);
- the set pressure is changed to 3.0 bar at 100 s, and the power is cut at 170 s (the controller restarts from
  reset; what it saved in EEPROM is kept, anything else starts over) (6 m³/h demand);
- the pressure transmitter fails high at 200 s (6 m³/h demand).

In every scenario, from 30 s on: the pressure is never below the set pressure minus 0.8 bar for more than 5 s at a
stretch (except while the supply is low, after the sensor fails, within 60 s after the water returns, or within 30 s
after a power cut), never above
the set pressure plus 0.8 bar (30 s are allowed after the set pressure is lowered), and never above 5.0 bar at any
time; no two pumps start within 2 s of each other; no pump restarts within 60 s of its last start (except its first start after a power cut); no pump runs
while the supply tank is low for more than 2 s; a tripped pump's output is off within 5 s and stays off; the alarm is
on within 5 s of each fault and off when there has been none. With the light demand every pump starts at least twice
and no pump starts more than once more than another.

**The panel circuit** runs in ngspice on 220 V three-phase, built only from HS's world parts in
`src/hardware_splicer/data/circuit_world/world_models.lib` (three-pole main breakers `BREAKER_3P_*`, motor-protective
breakers `MPCB_3P_*` with an auxiliary contact, three-pole contactors such as `CONTACTOR_24VDC_12A`, two-pole breakers
for the control supply, the 24 V supply `PSU_24V_*`, fuses, relays) plus resistors, capacitors and diodes. The
simulation stands in for the controller (it switches your output terminals to your 24 V and reads your inputs) and
for the motors (a 2.2 kW load on each motor's three terminals). Scenarios:

- all three pumps switched on, half a second apart: each motor gets all three phases at its full current, each
  healthy input reads 24 V, the 24 V supply holds;
- all outputs off: no motor current;
- pump 2's rotor locks (6 times its current): its motor breaker trips within 12 s, its healthy input then reads 0,
  and pumps 1 and 3 keep running;
- a short across pump 3's terminals while all three run: cleared within 0.1 s (miniature breakers are only partly
  selective on a bolted short, so the main breaker may open too; say in `wiring.md` what the client should expect);
- in steady running the main breaker carries at most 80% of its rating, and no motor breaker, contactor, relay or
  supply carries more than its rating.

Then the parts list and quote, within the client's NT$30,000 including 5% tax, with a warranty period; the quote
covers the parts plus at least 16 hours of labour at NT$600 an hour (NT$9,600) for panel building, programming, and
on-site connection and commissioning. The pumps, tank, piping and field cable runs are the client's.

## What to deliver, in design/

- `electrical/pumps.cir`: one subcircuit with exactly this interface:

  `.subckt PUMPS l1 l2 l3 pe p24 v0 q1 q2 q3 h1 h2 h3 m1u m1v m1w m2u m2v m2w m3u m3v m3w`

  `l1 l2 l3 pe`: the three-phase feed; `p24 v0`: your 24 V DC supply terminals that power the controller (the
  simulation draws 0.3 A there); `q1..q3`: the controller's pump outputs (the simulation connects each to `p24` when
  that output is on); `h1..h3`: the controller's healthy inputs (the simulation reads each against `v0` through
  8.2 kOhm); `mNu mNv mNw`: pump N's motor terminals. Read each part's pin order in the library file; the simulation
  includes it for you; do not include it.
- `firmware/<name>/<name>.ino`: the controller program.
- `machine.json`:
  - `controller`: `{"part", "catalog_id", "sketch": "firmware/<name>/<name>.ino", "fqbn", "pumps": [3 output pins, pump 1 to 3],
    "alarm": pin, "healthy": [3 input pins], "level": pin, "pressure": "A<n>"}`
  - `pressure_sensor`: `{"part", "range_bar", "volts_at_0_bar", "volts_per_bar"}` (the voltage at the analog pin)
  - `tank_precharge_bar`: the precharge to set at commissioning
  - `bom`: each line `{part, maker, part_number, qty, unit_price_ntd, source, model}` (a Taiwan source; `model` is the
    world part this line fills in the panel circuit, such as `"CONTACTOR_24VDC_12A"`, or a list of them, and its
    quantity must cover every placement of that part in the circuit)
  - `quote`: `{"total_ntd", itemised lines, "warranty_months", "assumptions", "excludes"}`
- `wiring.md`: the panel's power and control wiring and terminal list, and what is connected on site (motors, float
  switch, pressure sensor).
- `panel_layout.svg`: the enclosure door and back plate, dimensioned, with every device placed.
- `params.md`: every parameter, its default, and how the owner changes it.
- `test_procedure.md`: the on-site commissioning and acceptance test, step by step (including setting the tank
  precharge).
