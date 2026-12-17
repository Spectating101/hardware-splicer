# Make it work: HS designs commercially requested machines to a passing simulation

Seven real requests from Taiwan's Tasker (出任務) board (one of them done twice, the second time on a PLC), each posed to HS as a job: the client's words, what the
machine must do, and an acceptance suite that runs the design in simulation. HS's loop (`machine_loop`) gives a
designer (Gemini 4 Hydrogen through the owner's flat-rate agy CLI, file tools only, in a clean workspace) the brief,
runs the suite on what it writes, sends back only what failed, and repeats until the suite passes. No paid API was
used. Nothing was built.

Each suite was first checked against a reference design written separately (never shown to the designer), and
against broken variants of it, each of which the suite catches in the check that should catch it.

| Job (Tasker, budget) | Rounds | Passes | Quote | Broken variants caught |
|---|---|---|---|---|
| Five-tier DC motor test cabinet, 100 x 12 V 2 A (NT$395,000) | 3, then 1 after the mains test was added | 7/7 circuit scenarios, mains 14.4 A, air rise 8.0 K | NT$383,250 (parts NT$163,162) | 6 of 6 |
| Memory-module handler: pick, socket, test, sort (NT$200,000) | 2 | 2/2 firmware runs, every module where it belongs, 18 s a module | NT$145,000 (parts NT$23,915) | 6 of 6 |
| 2-tonne electric lift, 1 m offset, 2 m stroke (NT$1,500,000) | 2, then 1 each after the overload and arm tests were added | 8/8 control scenarios; screw, motor, brake, mast, arms, welds, guides and anchors within limits | NT$1,180,000 (parts NT$318,930) | 6 of 6, plus 2 for overload and 3 for the arms |
| Water-heater load-sharing panel, 6 x 4 kW, at most 2 at once (NT$120,000-150,000) | 4 (brief lacked the library path), then 2 | 4/4 program scenarios, 5/5 panel scenarios (after the 15 Dec fixes) | NT$125,601 incl. tax (parts NT$35,620), 12 months warranty | 6 of 6 |
| Horizontal 3-axis pick-and-place arm (NT$100,000) | 2, then 1 after the labour check was added | both start poses: 6 parts moved in 77 s, 25 mm from the column at worst, torque, bearings, repeatability 0.085 mm | NT$97,670 (parts NT$73,670) | 6 of 6 |
| Three-pump alternating pressure panel, 3 x 2.2 kW (NT$30,000) | 5, then 3 after the controller input stage was modelled, then 1 after the review | 6/6 closed-loop process scenarios, 4/4 panel scenarios | NT$28,140 incl. tax (parts NT$17,200), 12 months warranty | 10 of 10 |
| Alkaline hydrogen generator control and panel (NT$100,000) | 1, then 3 after the 82 °C and input-stage checks were added, then 2, 3 (placement) and 3 after two reviews | 16/16 closed-loop process scenarios, 7/7 panel scenarios | NT$96,912 incl. tax (parts NT$53,897, 64 h), 12 months warranty | 11 of 11, then 7, then 9 |
| Three-pump panel again, on a Delta PLC in structured text (NT$30,000) | 1 (after a crash in my suite), then 1 after the latched-register check was added, then 1 after the independent review's gaps were added | 13/13 closed-loop process scenarios, 4/4 panel scenarios; Gemini's blind suite fails only on its own 25 s fill allowance, which it ruled is not in the brief. Failed on 15 Dec (Delta's software takes no structured text for the DVP); redesigned on a Delta AS218RX-A it passes again, and the program compiles in ISPSoft V3.25 | NT$29,022 incl. tax on the DVP (parts NT$18,040); on the AS218RX-A priced new NT$36,687 (parts NT$25,340), NT$6,687 over the budget | 6 of 6 |
| Hydrogen generator control again, on a Delta PLC with an analog module and an operator panel (NT$100,000) | 3 (the first two met a gap in my harness, then a real defect), then 1 after the latched-register check was added, then 2 after the independent review's gaps were added | 23/23 closed-loop process scenarios, 7/7 panel scenarios; 21/21 on Gemini's blind suite. On 15 Dec the DVP was found unable to take the program; redesigned on a Delta AS218RX-A with two AS06XA-A, it passes again, and 21/21 blind; the program compiles in ISPSoft V3.25 | NT$89,072 incl. tax (parts NT$42,830); on the AS218RX-A NT$99,960 (parts NT$59,200, PLC prices unverified) | 12 of 12, plus the latched register |
| FieldDeck Fold: DIY 3DS-XL dual-screen CM5 clamshell handheld (owner brief, no budget cap) | 2 (rev2 fixed CM5 J1/J2 pinout, exact Hirose DF40C-100DS footprint, split USB buses, stereo MAX98357A bias, component-level SPICE) | 8/8 brief requirements + `buildability_gate`: routed RP2040 control deck (34 parts, 0 DRC/ERC) and CM5 main carrier (53 parts, 982 segs, 235 vias, 0 DRC/ERC, 17-file fab packs), 12-part 0-overlap 0-loose STEP assembly (164 × 94.4 × 24.8 mm, 447.3 g), 0–155° hinge & FPC check, component-level ngspice 1S+PD power sim (4.974–4.997 V, 2.38 h) | NT$13,326 parts (Taiwan Ruten + JLCPCB, salvaged N3DS XL hinge set) | `buildability_gate` + `clamshell_hinge` unit suites |

## Motor test cabinet (`motor-test-cabinet/`)

The circuit of every tier and the ventilation and mains distribution runs in ngspice, built only from HS's world
parts (relays, contactors, supplies, PTC fuses, thermostats, breakers, emergency stop). The scenarios: 20 motors
start and run at 1.8 to 2.3 A; each slot's lamp shows green with a motor and red without; a motor pulled out
mid-run; a short across one slot cleared within 0.5 s while the supply and contacts stay within rating; a tier over
temperature stops within 1 s; fans run only with the door closed; and the mains side powers the tiers only after
reset, cuts them within 0.15 s on emergency stop, and stays off when the stop is released until reset.

The first design passed the first suite in three rounds. Reading it by hand showed the emergency stop wired straight
into the 20 A mains line, carrying 14 A through contacts rated 10 A, with power returning the moment it was released.
The suite had not simulated the mains side; it does now (the `MAINS` subcircuit and its scenario), and the loop
reworked the design in one round: a fused control loop, emergency stop and reset driving a seal-in relay and a
Schneider LC1D25M7 main contactor, one breaker per tier.

## Memory-module handler (`memory-handler/`)

The machine's own Arduino firmware runs in a simulated chip (simavr). Each axis moves with the firmware's step
pulses and trips its endstop; the client's tester answers START with DONE and PASS/FAIL. HS follows each module:
picked from its slot, released fully seated in the socket, tested once, latches opened before it is pulled out, and
put in the next output slot (pass) or the reject bin (fail). It also checks that the head crosses only above a safe
height, goes down only over a station, that Z pushes 1.25 times the DDR4 socket's 106.8 N mating force (TE and
Amphenol specifications) at its driver current, and that every axis keeps 2 times its torque at the speed the
firmware drives it.

The design: an Arduino Mega gantry on MGN12 rails, belt X and Y, a Tr8x4 Z screw on a NEMA 23, a pneumatic gripper
and socket ejector, firmware that homes Z first, ramps its moves and waits 150 ms for each actuator.

## Electric lift (`electric-lift/`)

A 2,000 kg load on a carriage 1 m in front of a single mast, lifted 2 m. HS checks the drive with `screw_drive`
(Euler buckling, whirl speed, ball-nut life and static safety, motor torque and power, a spring brake holding at
least twice the back-driving torque), the mast with `steel_section` (bending plus axial stress at 0.6 of yield, sag
at the load), the guide blocks, the cantilever arms (root stress, root fillet welds, deflection at the load) and the anchor bolts,
and requires a safety nut. The control circuit runs in ngspice
on three-phase 220 V: up and down only while held, never both at once, top limit, over-travel, emergency stop and
power loss with no restart until reset, the brake applied whenever the motor is off.

The design: a HIWIN 63 mm ball screw hung in tension from the top, a bronze safety nut below the ball nut, a 1.5 kW
SEW gear motor with a 20 N m spring brake (10.6 times the back-driving torque), an H300 SM490 mast (22.7 MPa against
195 allowed, 2 mm sag at the load), HIWIN HGH45 guides, M20 chemical anchors, and 24 V relay logic with
interlocked direction contactors.

It passed the first suite in two rounds. Reading it by hand showed no motor overload protection: a jammed motor
would draw six times its current with the brake released. HS's circuit world now has motor-protective breakers with
an auxiliary contact, and the suite a locked-rotor scenario (motor off and brake on within 8 s); the reference
fails it without a breaker and with the auxiliary contact left out of the safety chain. The loop added a 6.3 A
breaker and wired its auxiliary contact into the safety chain in one round. A second reading found the cantilever arms and their root welds
unchecked; with that check added (and caught on arms too small, welds too thin, a reach understated) the design's
H200 SM490 arms come out at 57 MPa against 195 allowed, root welds 44 MPa against 147, 0.5 mm deflection.

## Water-heater panel (`heater-panel/`)

Picked from the atlas's function-market data as the most frequent paying machine-control request (about five
control-panel posts a month on Tasker plus about 17 on PRO360). Six rental suites, at most two heaters heating at once, the
rest paused, queued and resumed in order. The client's rules document was not public, so the brief states HS's
reading of it. The controller is an ATmega2560 industrial controller (Controllino MEGA class), because HS can run
that program in a simulated chip and cannot run LOGO! or ladder logic.

The program runs against six simulated heaters: each heats only while its thermostat calls and its contactor is
closed, its current-sensor input follows 0.3 s later, and it stops calling once it has had the heat it needs
(`firmware_sim` gates, added for this job). Scenarios: calls one after another, power returning with all six calling,
a paused heater whose thermostat stops calling, and the limit set to one and back to two over USB. HS checks that the
limit is exceeded only during a hand-over of at most 1.5 s, that no calling heater waits while a slot is free, that
paused heaters resume first-paused-first, that no contactor switches more than 12 times a minute, and that every
heater gets all its heat. The panel runs in ngspice on a 220 V feed: two heaters on, a contactor closed on an open
thermostat, a short at one heater (cleared within 0.1 s), and the controller failing with all six on (the 50 A main
breaker opens within 5 s), with every breaker at most 80% loaded in steady running.

The designer's program passed every program scenario in its first round: a FIFO queue, a resumed heater that draws
no current within 0.8 s gives up its turn, the limit and timings settable over USB and kept in EEPROM. The panel
failed four rounds because the brief named the parts library without its path, so the designer guessed pin orders
(a contactor coil across the mains, its second contact shorting the 24 V output). With the path in the brief, and
HS's loop now listing its reference files in every prompt, it passed in two more rounds: 50 A main, 10 A control
breaker and 24 V supply, and per heater a 25 A breaker, a 24 V DC two-pole contactor with a flyback diode, and a
current relay feeding the controller. The quote itemises panel building, programming, documents and the licensed
electrician's installation and commissioning (NT$84,000 of labour) and excludes the field wiring, as asked.

## Pick-and-place arm (`planar-arm/`)

The client's files were private; the brief assumes a SCARA-type arm moving six 0.8 kg blocks from one row of nests
to another, each turned a quarter turn, around a 40 mm column of the client's machine, within 90 s, 0.1 mm
repeatable, starting from wherever it was left. The program runs in a simulated chip; HS rebuilds the arm's pose every
10 ms from the joint traces and the link lengths, follows each part by the gripper's changes, checks every link and
the tool against the column at every moment, and checks each joint's measured speed and acceleration against the
design's claims. From the design's numbers it checks each joint's torque at speed (the stepper model `linear_axis`
uses, now public as `available_torque`) against the inertia beyond it, the bearings' moment, and repeatability. The
simulator now records where each joint rests and restarts (it used to keep a point only every 0.1 degree, up to 1 mm
at the grip point).

The design: 280 and 230 mm links, Leaderdrive strain-wave reducers (50:1) on NEMA 17, 14 and 11 steppers, THK
crossed-roller bearings at the shoulder and elbow, an AirTAC pneumatic gripper, an Arduino Mega with Leadshine
drivers; the program homes the elbow first (folding the arm clear of the column), seeks, backs off and creeps onto
each switch, and plans every move around the column. It passed in two rounds. Reading it by hand showed the quote
equal to the parts, with no labour; the suite now requires 40 hours at NT$600 an hour above the parts. The designer
added exactly that: NT$97,670. That is the economic finding: at 0.1 mm repeatability the reducers alone cost about
NT$37,000, and the client's NT$100,000 covers parts and labour at cost with nothing left for margin or warranty.
Relaxing the repeatability to what planetary gearboxes give (about 0.9 mm here) is the lever on price.

## Three-pump alternating pressure panel (`pump-alternation/`)

Tasker 728742 (三台馬達交替運轉控盤, NT$30,000, 74 proposals): three 2.2 kW pumps feeding one header with a
pressure tank, alternated so they wear evenly. Pump and pressure work is the most often requested machine category
in the jobs HS collected. This is the first job where the program runs in closed loop with a physical process:
`firmware_sim` now steps a Python plant model in lockstep with the simulated chip every 20 ms. It reads hardware
PWM duty from the timer registers, because simavr does not drive the waveform onto the pin. The plant has three
pumps on their curves with speed ramps, a 100 L diaphragm tank at the design's precharge, a machine drawing a
scripted demand (an orifice), a float switch, motor-breaker aux contacts and the pressure sensor. Five scenarios:
a working day up to 16 m³/h, a long light demand (turns must balance), a motor-breaker trip, low supply water then
a broken sensor wire, and a setpoint change over serial. The panel runs in ngspice with new world parts: a 12 A
24 V DC contactor and three-pole main breakers with a 40 s thermal time constant, so the motor breaker trips before
the main on a locked rotor.

Writing the reference design turned up the physics the suite tests. A fixed-speed set staged too eagerly at start-up
overshoots, stops every pump, then cannot restart any of them under the 60-starts-an-hour rule, and the pressure
falls to zero. Adding a pump must wait until the pressure stops rising. The tank's precharge must sit below the
lowest setpoint the client may choose (about 0.9 × the cut-in), or a 3.0 bar setpoint leaves the tank empty.

HS's first design used a CONTROLLINO MINI with a 4-20 mA transmitter on a 250 Ω shunt, a 40 A main breaker, and per
pump a Schneider GV2ME14 motor breaker (its aux contact as the healthy input) and an LC1D12BD 24 V DC contactor. The
control was staged:

- each stage has its own cut-in and cut-out band;
- a pump is added only while the pressure is not rising;
- the pump started longest ago is stopped first;
- the restart lock is 62 s.

It failed four rounds on the same start-up dip, then passed in round 5. After round 4 the suite was changed to report
the pressure, the pumps running and the demand over the 10 s before a low-pressure failure. Round 5's prompt was sent
before that change.

Two findings came after that pass:

- **Prices.** The designer's Schneider prices looked low: NT$950 for the motor breaker and NT$980 for the contactor,
  against about NT$1,300–1,600 and NT$1,450 at Chinese and Indian list prices.
- **Input stage.** The firmware read the transmitter as on a bare chip. With the controller catalogue applied (see
  the hydrogen job), it pumped the header to 5.9 bar.

The loop was resumed. The designer re-priced the Schneider parts to NT$1,550 and NT$1,850 on its own, which put the
quote at NT$41,895, over the client's budget. It then moved to CHINT switchgear sold in Taiwan (NS2-25 motor breakers
at NT$900, NC1 contactors at NT$600, NB1 breakers) and a Jetec transmitter, and scaled the firmware to the
CONTROLLINO's 26.4 V input. On the last round it restored the 16 h of labour it had cut to fit the budget.

The first final design passed 5/5 program scenarios (3.53–4.52 bar on the working day, starts 4/4/3 on the light day) and
4/4 panel scenarios. Quote NT$28,140 including tax: parts NT$17,200 and 16 h of labour, 12 months warranty.

Economic finding: the client's NT$30,000 holds only with lower-cost switchgear. On Schneider the same panel costs about
NT$42,000. The nine designer rounds (one stalled on the file-listing gap) took about 40 minutes of designer time on the owner's flat-rate agy.

One weakness is left in place. The transmitter's 0.96–4.8 V sits on a 0–26.4 V input. The designer picked that range
when the suite still wrongly demanded 0–5 V, and it uses about 150 of 1023 counts (about 0.04 bar a count). That is
adequate for a ±0.8 bar band, but a larger shunt would read better.

## Alkaline hydrogen generator control (`hydrogen-control/`)

Tasker 4126 (產氫設備電控邏輯跟PLC配盤, NT$100,000, 79 proposals): temperature, KOH concentration and pressure
control, solenoid valves, water make-up, and the stack's ramp up and down, plus the panel. The client gave nothing
more, so the brief states a standard 12-cell, 200 A skid (about 1 Nm³/h) as quote assumptions. The simulated
electrolyser has rectifier current following a PWM set point, cell voltage and heat from current and temperature,
gas from Faraday's law, the electrolyte's heat balance with a cooling valve, both separators' pressures through
outlet and vent valves, level and concentration from the water consumed and added, and an enclosure hydrogen
detector. The process runs about 40 times faster than the real skid. Five scenarios: start, run and stop; load
changes; cooling failure; hydrogen leak; make-up water failure. The checks:

- current: ramp at most 2%/s, at most half current below 50 °C;
- temperature: 55–80 °C once warm, never 85 °C;
- pressure: hydrogen held at 8 ± 0.5 bar, oxygen within 0.3 bar of hydrogen, depressurisation at most 0.5 bar/s,
  relief at 10 bar;
- water: level 40–80%, never down to the low-low switch, make-up pump at most 60 s at a stretch;
- concentration: 28–33 wt%;
- delivery: at least 90% of the hydrogen the set load makes;
- shutdown: after a stop or an emergency, rectifier off and both sides below 0.5 bar;
- alarms: lit on every fault, never false.

The panel must cut the rectifier in hardware on the emergency stop, the hydrogen detector's relay and a stack
over-temperature switch. The reference design passed and 11 broken variants are caught. The first suite missed one:
an outlet left wide open settles at about 5 bar and never reached 8 bar, which is what started the hold check. The
hold now also applies from 200 s whether or not 8 bar was reached.

HS's design passed in round 1. A hand review then found two faults that real hardware would have exposed. Each one
became a permanent check, and the design was re-run against both:

- **Over-temperature switch at the edge of normal running.** The panel cut the rectifier with an 80 °C thermostat,
  the hottest one in HS's library and the top of the stack's running band, so a healthy stack would trip. The library
  gained an 85 °C switch, and the panel must now keep a stack at 82 °C fed. The designer first misread the new
  failure as a coil-current problem, because the failure line did not say the stack stood at 82 °C. The scenario
  names now state their conditions.
- **Firmware written for the bare chip, not the controller.** The firmware read its 1–5 V transmitters as on a bare
  ATmega (0–5 V). The controller it chose, an Industrial Shields M-Duino, scales its analog inputs as 0–10 V to
  0–1023 (Industrial Shields' datasheet), so every reading would be half its value. On the real panel the generator
  would raise a concentration alarm at power-up and refuse to start. HS now keeps a controller catalogue
  (`data/controllers.json`) with each controller's documented input range, the design names its controller from it,
  and the simulated chip sees each terminal voltage through that controller's input stage. With that applied the
  design failed: false alarm at 1 s, START refused, no hydrogen. The designer then diagnosed it correctly (it computed
  that the 30.5 wt% transmitter read as 22.8 wt%), rescaled to 10 V, and the design passed in round 3.

That first design passed the first suite's 5/5 process scenarios and 4/4 panel scenarios (the later rounds below
replace it):

- temperature at most 79.1 °C when the cooling water fails;
- hydrogen 8.19 bar at most, oxygen within 0.06 bar of it;
- 99 to 100% of the set hydrogen delivered at each load.

The hardware: an M-Duino 21+, Shihlin breakers and contactors, Omron safety relays, a TEND emergency stop and an ICP
DAS PWM-to-0-10 V converter for the rectifier set point. Quote NT$78,158 including tax (parts NT$36,036, 64 h of
labour), 12 months warranty.

The same input-stage fault was in the pump design. Its CONTROLLINO MINI on 24 V reads 0–26.4 V as 0–1023, so a 4 mA
reading would have looked like 0.19 V to the firmware, below its own broken-wire threshold.

## Second suite round: pump and hydrogen (14 Dec)

Neon's review of both suites listed what they did not test. Each gap became a check, every new check was proven on a
broken copy of a reference design, and HS's loop then redesigned against the stricter suites.

- **Pump panel.** New: a power cut after a setpoint change (the setpoint must survive in EEPROM), the pressure
  transmitter failing high, a float switch that chatters, and every BOM line tagged with the simulated part it fills.
  Broken copies caught: BOM short of contactors, no EEPROM, no over-range check. Not caught: no float debounce, because
  the 3 s restart delay already hides the bounce. HS's committed design failed the high-failure scenario (pumps
  stopped, no alarm); the loop fixed it in one round with a 20.83 mA fault limit, inside NAMUR NE43's 20.5 to 21 mA gap.
- **Hydrogen control.** New: nitrogen purge to below 1% air before any current, hydrogen crossing into the oxygen
  separator (which sets a minimum load), control valves behind positioners, an on/off cooling solenoid limited to
  6 operations a minute, a circulation pump and flow switch, broken transmitter wires, a load set to 10%, and an
  emergency stop that stays off until reset. Seven broken copies, each caught by the check that should catch it. HS's
  committed design failed 27 checks; the loop passed in two rounds (48 s purge, 30% minimum load, 12.5 s minimum
  dwell on the cooling valve, latching safety relay).
- **Found by reading the passing design.** Nothing said where the panel stands. It is an ordinary IP54 cabinet with
  sparking relay contacts and a fan, an ignition source inside the hydrogen hazardous area. The brief now assumes the
  skid and 3 m around it and its vents are zone 2 (gas group IIC, T1) unless the site's classification says otherwise,
  and the design must place the panel against that or use IIC-certified devices. The loop answered in three rounds:
  4 m from the skid, 5 m from the vents, and a site sign-off before power-up. Its text cites IEC 60079-10-1 for the
  3 m figure; that figure is the brief's assumption, not the standard's.

A wetted-materials check (KOH against metals, seals and plastics) was considered and not added: nothing in this job's
parts list touches the electrolyte; the stack, separators, valves and instruments are the client's skid.

**Claude API as a second designer (pilot).** On a copy of the same hydrogen job and the same starting design, Claude
Sonnet 5.5 (file tools only, no shell) failed the same 27 checks after round 1 and passed in round 2, for US$0.78 in
all (142 s and 103 s of designer time). The owner's flat-rate agy designer also passed in two rounds. Both first
missed the same two stated requirements (purge before current, the cooling valve's operations limit). One harness
fix came out of it: Claude Code's Read tool treats `.lib` files as binary, so the wrapper gives it a `.txt` copy.
On this evidence a paid designer buys nothing over the flat-rate one for these jobs; it is a fallback when agy's
quota runs out.

**In the workbench.** The Jobs view (`/`, first tab) shows each job's request, design rounds, the simulated process
as stacked lanes against the suite's bands and limits, every verdict, and the kit. Clicking a failure line moves the
lanes' cursor to its moment. Verdicts and traces carry a fingerprint of the suite that produced them; the view marks
any that predate the current suite.

## Third suite round: hydrogen, after a review of the passing design (14 Dec)

Gemini 4 Hydrogen (Neon's web lane timed out) read the passing design, its firmware, the suite and screenshots of the
workbench. Each claim was checked against the files before acting on it. Confirmed and now tested:

- the hydrogen-in-oxygen analyser's broken wire read as 0%, a safe value; the firmware checked six of seven inputs;
- after `SET LOAD 10` the controller replied `LOAD 10` and ran 30%;
- the low-low level started a 50 s ramp-down instead of a trip;
- after a power failure, `START` threw both vents wide open at 8 bar;
- the door Start and Stop buttons were in the parts list and wired to nothing;
- four 0-10 V signals (rectifier set point and three valves) and a one-channel converter;
- the over-temperature thermostat sat on the skid, inside the hazardous area, without Ex certification;
- the panel's detector and over-temperature cut-outs released by themselves when the contact reclosed.

The suite gained seven process scenarios (each transmitter's wire breaking, a diaphragm letting hydrogen through 25
times faster, an electrolyte leak, a power failure and restart, the door buttons) and two panel scenarios (the
latches), and now cross-checks the converter channels and the Ex marking of skid parts against the parts list. The
reference design passes all 23; nine broken copies of it are each caught by the check written for them. Two rules
were narrowed after the reference exposed them: the load reply is judged only on a warm, steady stack, and the
oxygen transmitter's broken wire was dropped (with no valve sizes in the brief, no controller can hold the two sides
within 0.3 bar while venting blind; it is listed below as untested).

HS's loop passed in three rounds. Round 1 failed 14 checks; round 2 failed only the budget (NT$100,855, over by
NT$855, after adding the converter and a certified JUMO exTHERM-AT thermostat at NT$22,500); round 3 met it at
NT$96,912, partly by repricing parts (the M-Duino from NT$11,500 to NT$9,975), which it says it checked against
RS Components Taiwan. The designer has no web access, so those prices are its claims. A later fix to the plant (the
leak stopped draining at an empty gauge, not at -191%) changed the suite, and the loop's re-check passed the same
design under it.

In the workbench, rounds judged by an earlier suite are now marked, a re-check is shown apart from the design
rounds, measured values read as words, on/off lanes come first, and each lane's limit is labelled.

## The hydrogen PLC design, checked independently (15 Dec)

A different model (Gemini 4 on the web) wrote its own 21-scenario test from the brief and the plant alone, ruled
blind on its own first-round failures, and reviewed HS's program; everything is in
`hydrogen-control-plc/independent/` with each finding checked. HS's design passed the blind test 21/21 (a
hand-written reference 19/21). The review found four real gaps that no test exercised: a transmitter failing low
(2 to 3.8 mA) read as 0% instead of tripping, the program blind to the hardwired safety relay (after an emergency
stop the door reset would put the rectifier straight back on its held set point), no fault reset short of cycling
the PLC's power (and transmitters still starting at power-up latching a fault), and module registers left as
"D9900+" in the I/O list. Each became a scenario or check (23 in all, plus a slow water supply), a hand-fixed copy
showed they can be met, and the design loop fixed them in 2 rounds: the safety relay is an input and a trip, RESET
from the panel clears a fault only once its cause has gone, loops under 3.6 mA trip after a 5 s power-up grace,
residual pressure is judged only once the transmitters read, and the I/O list names D9900-D9905 with the module's
CR numbers. The blind suite still passes 21/21. Not checked: that the DVP06XA-E2 maps to D9900-D9905 exactly (the
CR numbers are in Delta's manual, the D layout is inferred), and the fixed scan time the brief asks the I/O list to
state is not mentioned.

## The pump PLC design, checked independently (15 Dec)

The same procedure as the hydrogen job: Gemini 4 wrote an 18-scenario test from the brief and the plant physics
alone, ruled blind on its own first-round failures, and reviewed HS's program; everything is in
`pump-alternation-plc/independent/` with each finding checked. HS's design passed the ruled blind test 14/18 (a
hand-written reference 8/18), and every failure was real: the program had an override that restarted a pump 41-56 s
after its last start whenever the pressure sagged, against the brief's "never restart the same pump within 60 s".
The override was hiding a wrong precharge: at a 2.0 bar set pressure the 2.2 bar precharge sat above the cut-in, the
tank held no water, and without the override the pressure fell to 0 bar for 20 s at a time. The review and the
traces also found a pump started on a broken sensor wire's reading and the same pump starting first twice after a
three-pump spell. The review's 5.0 bar overshoot claim did not reproduce (peak 4.86 bar). These became seven
scenarios and two checks (13 in all); a hand-fixed copy passed them, and the design loop passed them in one round
(override gone, a second lockout guard, 1.4 bar precharge, lead pump moved only on a start from idle, no start on an
invalid reading). Across set pressures 2.0 to 4.5 bar and draws 1 to 10 m3/h it now holds the band with no 60 s
violation. The cost is a slower fill from empty, 15-28 s to reach 3.2 bar instead of 11-24 s; Gemini's revised
blind suite fails the design only at its own 25 s fill windows, and asked blind, it ruled those windows its own
allowance, not the brief's, and a 28 s fill acceptable. Not checked: the advisory items (emergency stop, relief
valve, field fusing, terminal markings) and contactor drop-out time against the 5.0 bar ceiling.

## A designer with tools, on the pump PLC job (15 Dec)

The earlier loop was a fixed cycle: write a design, run the suite, read the failures, repeat. It fixed the pump
PLC design only after I had written the seven scenarios that exposed its defects. `machine_agent_loop` instead gives
the designer tools it calls when it chooses: the suite (all or named scenarios), `simulate` (any scenario it writes,
with pressure, start and lockout measures), snapshots of variants to compare and restore, and a judge that reads only
the brief and the design. The suite is the gate only when the designer submits; it is told the suite is a minimum,
and it gets HS's catalogue of defects earlier passing designs had (`data/fault_catalogue.md`).

The trial started from the design and the six-scenario suite as they were before the independent check, which pass
each other. Designer: Gemini 4 Hydrogen on agy account b. Record: `pump-alternation-plc/agent-trial-20261215/`.

| | HS suite now (13 scenarios, the designer saw 6) | Gemini's blind suite |
|---|---|---|
| design before the check | fails | 14/18 (real defects) |
| old loop, after I wrote the 7 scenarios | 13/13 | 9/18, 8 of them at Gemini's own 25 s fill allowance |
| designer with tools, unaided | 13/13 | 14/18, 2 at the 25 s allowance |

In 8 turns (7 of tool requests, then one submission that passed) the designer ran its own sweeps over set pressure
2.0-4.5 bar, draw 0-16 m3/h, trips, power cuts, setpoint jumps and sensor faults, and found the defects the
independent check had found: it lowered the tank precharge from 2.2 to 1.5 bar "so the tank remains active even at the
lowest 2.0 bar setpoint", removed the restart that broke the 60 s lockout, and found on its own that a setpoint jump
started all three pumps and locked them all out. The two blind-suite failures outside the fill allowance are 0.02 bar
under the band, at 59 s after a breaker trip and at 120 s in a spike-then-broken-wire scenario; not adjudicated.

Two faults on my side. Every `ask_judge` call failed: account b's CLI no longer offers the Claude model the judge was
set to (fixed: model names now resolve through agy, default judge on account a). And the check below went live
during the trial, was withdrawn for its last turns to keep the trial measuring the control logic, then restored.

## A program the PLC cannot take (15 Dec)

Both PLC jobs named the Delta DVP20EX200R and delivered structured text. Delta's ISPSoft manual (section 1.3.1,
"ISPSoft - List of Programming Languages") gives ladder (LD) and SFC for DVP CPUs, structured text only for DVP-ES3,
and ST for the AS and AH series. HS's catalogue said "ISPSoft (IEC 61131-3)", which the designers read as ST. So
both build kits, while passing every simulated test, could not have been loaded into the PLC they name.

The catalogue now records `program_languages` per PLC, and `plc_sim` fails an ST program on a PLC that does not
take ST (the program still runs, so its logic is reported too). Both jobs fail until redesigned. The trial designer
met the check during its run, kept the DVP because the Mitsubishi FX5U alternative (NT$29,001 before tax) would
exceed the NT$30,000 budget, and rewrote the program as IEC SFC steps in text. That does not help: ISPSoft's SFC is
drawn in its editor with ladder inside, not read from text, and the check's message now says so.

## Moving the PLC jobs to a Delta PLC that takes ST (15 Dec)

HS's catalogue gained the Delta AS218RX-A (8 inputs, 6 relay outputs, 2 analog inputs and 2 outputs built in,
24 V DC supply) and the AS06XA-A analog module (4 in, 2 out), each fact checked in Delta's AS operation and
programming manuals; ISPSoft takes ST for the AS series. Neither price is verified: the catalogue records the lowest
new price seen (NT$12,600 and NT$2,700 before tax, Ruten listings) and says to confirm with a distributor.

**Pump (NT$30,000).** The tool-using designer moved the panel to the AS218RX-A, added the 24 V supply, and rewrote
the I/O list, wiring, layout and test procedure for it. It passed HS's 13 process and 4 panel scenarios; on Gemini's
blind suite it fails only Gemini's own 25 s start-up allowance (6 of 18 scenarios, the allowance Gemini ruled is not
in the brief), and the two mid-run dips of the earlier design are gone. But it priced the PLC at NT$5,880, the one
cheap listing found, and wrote in its assumptions that a new one would add about NT$7,056. Priced new, the quote is
about NT$36,700, over the client's NT$30,000. HS now fails a catalogue part priced below the lowest new price unless
the bom line says it is used and the quote tells the client where it comes from, so this design fails on price. The
arithmetic: the rest of the panel and the labour leave about NT$6,200 for the PLC. The Delta parts that could fit
(DVP-ES3, whose software takes ST but which has no analog input, plus an analog module) have no published Taiwan
price; that needs a distributor quote, or the client's word on a used PLC or a higher budget.

**Hydrogen (NT$100,000).** Before its quota ran out (one turn, 125 s), the designer moved the controller to the
AS218RX-A with two AS06XA-A modules priced new, quote NT$92,610, and the program and parts list passed every
simulated test. It had not touched the I/O list, wiring or panel layout, which still named the DVP, and HS's suite
did not notice. HS now fails a PLC design whose build documents name another catalogue controller or do not name its
own. Back with the designer for seven turns, it carried the I/O list, wiring, layout and test procedure across and
asked the independent judge (Gemini 4 Neon, a different model from the designer, reading only the brief and the
design) five times. The judge found real defects, each fixed in the next round: stopping during start-up ramped the
stack down with the hydrogen outlet shut and no relief; with both pressure transmitters failed, the fixed-opening
blowdown ended after 30 s at about 1.6 bar instead of below 0.5; and two 24 V buses fed relay outputs on one shared
common. At the sixth question it found nothing left. The submission passed HS's suite first time and 21/21 of
Gemini's blind suite; quote NT$92,925 incl. tax with the PLC and modules at the lowest new prices seen, which a
distributor must still confirm.

That design still had a build defect nobody caught. The judge said the AS218RX-A's six relay outputs share one
common, and the designer wired all of them through C0. Delta's AS218RX-A instruction sheet shows two commons: C0
for Y0.0-Y0.2 and C1 for Y0.3-Y0.5. Built as drawn, the circulation pump, nitrogen purge and alarm outputs would
never have switched. The catalogue now records each PLC's output commons where Delta's documents give them, and the
suite fails wiring that leaves a common in use unconnected (the pump design wires both; the hydrogen design failed).
Sent back, the designer wired C1, then spent eight turns on the judge's further findings: a real one first (the
over-temperature switch's gold contacts carried the rectifier contactor coil, 3.5 to 8 times their rating) and then
ever smaller ones (cable glands, terminal end covers, ferrules), while the quote rose from NT$92,925 to NT$99,960,
just under the NT$100,000 budget. It never submitted; the run's final check passed (HS's suite, and 21/21 on
Gemini's blind suite). The judge's last answer still lists open items of that size: multi-wire terminal clamps,
some wire sizes, duct clearance at the analog terminals, and part numbers it could not match to a datasheet. The
judge never said when to stop, so it now begins each answer with the number of blocking defects and the designer
is told to submit at zero.

The run also showed two harness gaps, now fixed: the loop spent eight more turns on a designer whose quota was spent
(it now stops and still checks the latest design), and it discarded the designer's tool requests and HS's answers
(they are now kept with the job, in `agent_run/`).

## Getting the two PLC panels running (15 Dec)

The owner's call: get the panels running first, and the client's budget second. The pump panel on the AS218RX-A,
with the PLC repriced new at NT$12,600, quotes NT$36,687 incl. tax, NT$6,687 over the client's NT$30,000. The
pump suite now reports the overage (`over_client_budget_ntd`) instead of failing on it; the quote must still be
priced truthfully, and the brief tells the designer to say by how much and why it is over.

Passing a simulation does not show that Delta's software would take the program, so both programs were loaded into
Delta's ISPSoft V3.25 (under Wine) on an AS218RX project. Both compile in ISPSoft V3.25 after translation into
Delta's structured-text dialect. The dialect differs from the IEC form HS simulates in ways Delta's manuals
document: timers and edge triggers are the Delta Library blocks DFB_TON and DFB_R_TRIG, whose preset is an integer
in 100 ms steps and which each need a timer device; function-block pins take single operands, with outputs bound
by `=>`; there are no TIME literals; type conversion, square root, MIN and MAX are not functions in expressions
(the FLT, INT and FSQR instructions are statements, and MIN and MAX become IF statements); and Delta's INT rounds
down where IEC's REAL_TO_INT rounds to nearest.

HS now does this translation (`src/hardware_splicer/delta_st.py`). For a Delta AS PLC the suite writes the ISPSoft
files into the build kit (`plc/delta/`: global and local symbol tables to import, the program body, and loading
notes) and simulates that translated program, with Delta's blocks and instructions modelled, instead of the IEC
original. So the program the suite passes is the one the installer loads. Both jobs pass that way: pump 13/13
process and 4/4 panel scenarios, hydrogen 23/23 and 7/7, and Gemini's blind hydrogen suite 21/21 on the translated
program. A design that cannot be translated (a MIN or SQRT inside an IF condition, an expansion-module channel with
no data register given) fails with a message saying what to change.

The translation found three things the IEC simulation could not:

- The hydrogen program's 150 ms low-low level debounce runs as 200 ms on the PLC, since its timers count in 100 ms
  steps. The suite still passes with 200 ms; the I/O list now says so.
- Both programs count time by adding 0.02 s a scan, so the PLC must scan every 20 ms exactly. On the AS series that
  is HWCONFIG's Constant Scan Cycle Time; the pump kit did not mention it and the hydrogen kit named a task setting
  instead. Both I/O lists now give the setting.
- The hydrogen settings live in latched D20000-D20025 and its command word in unlatched D0, as its I/O list says;
  the translation reads each register from the program's declarations, so the loaded program matches the list.

Not yet shown: the program running on a real AS218RX-A; the AS06XA-A modules configured in HWCONFIG with their
channels mapped to D1010-D1015 and D1020 (the compile used plain data registers); and the operator panel's
Modbus link.

## Can a model write the test? The heater panel (15 Dec)

Every suite so far was written by the session that ran the design loop. To see whether HS can write the test for a
job itself, three Gemini 4 runs (Neon on `agy`, Hydrogen on `agy2` and `agy3`) got the heater client's words and the
interface, but none of HS's rules or thresholds, and wrote an acceptance test each. Each test was scored against
the committed design and six copies with one planted fault each (`heater-panel/independent/mutants.py`).

- Neon's test passed the working panel and failed 5 of 6 faults (it misses a stalled queue). On the design as it was,
  its one failure was real: a welded contactor. The firmware ignored current on an open output and gave the welded
  heater's place away, so three heaters drew for over 5 s.
- Both Hydrogen tests found real gaps too (the welded contactor; a satisfied heater jumping the queue; two idle
  heaters calling together while two heat), but each counted a closed contactor as load and so failed every design,
  the working one included.
- HS's own test missed the swapped-sensor fault (two heaters on together cannot tell sensor 1 from 2); it now runs
  each heater alone, and catches 6 of 6.

The firmware now marks a heater whose current outlasts its open output by 1.5 s as `FAULT`, counts it while it draws
and reports `FAULT WELD n` (site test 8 checks it without mains), and a heater calling again while others wait joins
the back of the queue. HS's test gained the two-idle-heaters scenario; the design holds four heaters for about
0.25 s there (1.45x the 50 A main breaker, inside its no-trip region), so a spike two over the limit is judged by its
length (0.5 s). The fixed design passes HS's test and Neon's. Details: `heater-panel/independent/README.md`.

What this says about HS writing its own tests: possible, not yet reliable. One run in three produced a test that can
be trusted, and the only way to tell which one is to score it against a known-good design and planted faults first.

## The pump panel on a PLC (14 Dec)

Taiwanese factories mostly run Mitsubishi, Delta or Omron PLCs, and their maintenance staff edit the program in the
maker's software. The seven jobs above ran on Arduino-based controllers, which HS can simulate chip by chip. HS now
also runs IEC 61131-3 structured text, the textual language those makers' tools accept (Delta's ISPSoft supports
LD, FBD, SFC, ST and IL per Delta's DVP catalogue; Mitsubishi's GX Works3 supports ST): `plc_sim` compiles the program
with matiec (the compiler inside OpenPLC and Beremiz, GPL, run as a separate program) and steps each PLC scan in
simulated time against the same plant models, so the pump suite's six scenarios run in about 20 s. A power cut
restarts the PLC cold with its memory words kept, as a latched area would; a scan that never ends is stopped as a
watchdog would.

Two PLCs are in the catalogue, each with its analog input scale from the maker's document: the Mitsubishi
FX5U-32MR/ES (0-10 V reads 0-4000) and the Delta DVP20EX200R (-10 to +10 V reads -2000 to +2000, registers
D1110-D1113). The FX5U costs NT$29,001 before tax at RS Components Taiwan, the whole of this client's budget, so
for small panels the Taiwanese Delta is the realistic choice.

The pump job was posed again on a PLC: the same plant, scenarios, panel circuit and budget, with the set pressure
written by an operator panel into a latched memory word and read back from another. A reference program passed;
six broken copies were each caught (set pressure not latched, no read-back, the FX5U's scaling on the Delta, a
high-failing transmitter unseen, an output the PLC does not have, the PLC missing from the parts list). The loop's
first round hit a syntax error in my own suite; after the fix, HS's design passed in one round: a Delta
DVP20EX200R with a Delta DOP-103BQ touch panel, the set pressure in D408/D409 (which Delta's manual lists as
latched), the inputs left in voltage mode over a 250 ohm burden (D1115 = 0, as the manual gives it), NT$29,022
including tax with NT$11,000 left for labour.

What this does not show: the program has not been entered in ISPSoft, where Delta's own compiler and its
variable-to-register mapping may object; no ladder diagram is produced (published work finds language models write
ladder poorly; structured text is what this lane checks); the program counts time by adding 0.02 s a scan, which
holds only while the task really runs every 20 ms; the PLC's input filters, scan time and the touch panel's own
program are not simulated; the Delta's price (NT$6,300) is the designer's.

## The hydrogen generator on a PLC (14 Dec)

The client's request asks for exactly this: 產氫設備電控邏輯跟PLC配盤, "the hydrogen equipment's control logic and
PLC panel". The Arduino version above was the stand-in. The control needs seven analog inputs and four analog
outputs; the DVP20EX200R has four and two, so HS's catalogue gained Delta's DVP06XA-E2 module (four inputs and two
outputs on a -32000 to +32000 scale, from Delta's 2024 DVP module manual), and `plc_sim` now numbers a module's
channels after the CPU's, scales each on its own range and gives analog outputs to the plant in volts. The serial
commands became an operator panel: START and STOP written into a command word the program clears when it takes
them, the load written into a second word, the load in use shown in a third.

A reference program (the Arduino reference ported to structured text) passed all 16 scenarios; twelve broken
copies were each caught: the command word never cleared, the load in use never shown, a module channel read or
written on the CPU's scale, the rectifier set point on the wrong scale, a restart on its own after a power cut,
the module's transmitter wires unchecked, the door's Start ignored, the module left out of the design or of the
parts list, an output on a seventh relay the PLC does not have, two panel words on one address.

HS's first two rounds met a gap in my harness, not the design: matiec's library leaves its maths functions
(SQRT, EXPT, the rounding in REAL_TO_INT) to the PLC runtime, and the designer's program used SQRT for a valve
flow feed-forward. With every such function supplied, that design passed 15 of 16; the electrolyte leak left both
separators at 7.8 bar after the shutdown, because the vent flag was set only on the first fault and the make-up
water fault had already fired. Round 3 set it on any trip and passed.

My review of that passing design then found what the simulation could not: its kit told the builder to set
ISPSoft's latched range to cover D0-D2. Delta's DVP-ES2/EX2 manual fixes the latched data registers at D408-D599
and D2000-D3919 ("Latched area cannot be modified"); D0-D407 are cleared at power-up, so the real panel would lose
the operator's load at every power cut while the simulation, which keeps every memory word, passed it. Both PLC
briefs had said the range could be set; they now ask for the register behind each panel setting, and the suite
checks it against the catalogue's latched registers (for the FX5U, whose latch rules HS has not recorded, the
choice is reported unchecked). The pump design already used D408/D409 in its documents; it now has to state them.
HS's hydrogen design then passed in one round with the load in D408 and D409, and it kept the START/STOP word in
unlatched D0 on purpose, "so stale commands never persist across power loss", a point the brief did not make.

The design: Delta DVP20EX200R and DVP06XA-E2, a Delta DOP-107BV touch panel on the door, the panel in a safe room
4 m from the skid, the skid's over-temperature switch Ex db IIC T6; NT$89,072 including tax, parts NT$42,830. The
module and CPU prices (NT$6,200 and NT$8,500) are the designer's: DigiKey China lists the module at CNY 2,057
with VAT, nearer NT$9,000, and no Taiwan listing was found for either.

A finding for the client beyond the job: DigiKey lists the DVP06XA-E2 as no longer manufactured (RS still sells it),
and other DVP-ES2 parts there are obsolete or "not for new designs". Correction (15 Dec): Delta's own DVP catalogue of
19 June 2025 still lists the DVP06XA-E2 for order, so DigiKey's flag is DigiKey's stock, not Delta's. The client
builds to order and means to keep one standard system for years, so stock should still be confirmed with a Taiwan
Delta distributor.

What this does not show: as for the pump, the program has not been through ISPSoft, nothing is in ladder, time is
counted per scan, and the touch panel's own screens are not designed or simulated; the module's control
registers are left at their defaults, which Delta's manual gives as mode 0 (-10 to +10 V) on every input and output
(CR#2-CR#7), as the simulation assumes; its default averaging over 10 samples is not simulated.

## FieldDeck Fold (`fielddeck-fold/`, 15–16 Dec)

An owner-requested DIY dual-screen clamshell handheld in the 3DS XL envelope (benchmarked read-only against DSpi3,
which carries no licence): a Raspberry Pi CM5 driving two 5-inch 720×1280 Waveshare MIPI-DSI touch screens, an RP2040
GP2040-CE controller with dual 3DS slide pads, a 5000 mAh 1S LiPo with CH224K USB-C PD + BQ25895 charger + TPS61089
5 V boost, stereo MAX98357A Class-D speaker amps + PCM5102A headphone DAC, salvaged New 3DS XL hinge barrels, and a
3D-printed 1.8 mm PETG/PA12 shell (164.0 × 94.4 × 24.8 mm closed, 447.3 g total, NT$13,326 Taiwan-first parts).

An independent audit of rev1 against the CM5 datasheet (`RP-008180-DS-7`) caught six real hardware defects that the
structural pass had missed: wrong CM5 J1/J2 pin assignments (including `USB_DM` on `PMIC_Enable` pin 99 and floating
`GPIO_VREF` pin 78), a stand-in Samtec footprint instead of Hirose `DF40C-100DS-0.4V(51)`, shorted USB-C and RP2040
USB buses, both `MAX98357A` amps tied to mono-Left, recessed edge connectors/distant decoupling caps, and an ideal
`tanh()` SPICE deck. Rev2 fixed all six: HS gained custom `footprint_libs` support and a CM5/stereo check in
`buildability_gate.py`; `main_carrier` now uses exact `DF40C-100DS-0.4V` footprints at 34.00 mm spacing, verified
CM5 J1/J2 pinout, split USB-C OTG (`J2.105/103`) and RP2040 (`J2.134/136`) buses, resistive Right-channel `~SD_MODE`
bias (`~1.03 V`), edge-aligned connectors (`elegance: 64.0`), and routes through Copper/FreeRouting 2.2.3 to 0 DRC /
0 ERC / 0 unconnected with 17-file JLCPCB fab outputs; `power_path.cir` upgraded to explicit switch/diode/LC device
models (`component_level` fidelity, 4.974–4.997 V across 1S discharge, 4.918 V / 2.43 A USB-C play+charge).

What this does not show: neither PCB has been fabricated, assembled, or brought up on a bench; MIPI-DSI 100-ohm
differential impedance and 0.15 mm intra-pair skew are not yet tuned on a 4-layer stackup (the current Copper route is
2-layer); the 35 °C thermal margin (69.6 °C vs 85 °C) is a lumped resistance estimate rather than CFD; and hinge
friction torque / FPC flex cycle life depend on physical donor barrels and the flex manufacturer's rating.

## What the simulations do not cover

- Prices come from the designer and are spot-checked only (for example, Mean Well RSP-750-12 near NT$4,000 to
  6,000; the design lists NT$3,900).
- The designer adds 10 MOhm resistors in a few places to keep the simulation well-posed; they are not in the wiring
  or parts lists and would not be fitted.
- The handler: actuator timing, the module's alignment into the socket, and compressed air supply are not
  simulated; the frame exists as a cut list and a top-view drawing, not as CAD.
- The cabinet: motor fixtures and sheet metal exist as drawings and descriptions, not CAD.
- The lift: the base plate's bending, the carriage frame other than its arms, and the mast's own welds are not
  checked; part numbers such as the Shihlin motor breaker are the designer's and are not verified.
- The panel: the current relay and contactor part numbers and their prices (for example a 24 V DC two-pole
  contactor at NT$620) are the designer's and are not verified; site wiring and the heaters themselves are not
  simulated.
- The arm: the strain-wave reducers' low efficiency at light load and their no-load running torque are not
  modelled beyond the efficiency the design states; the links and housings exist as a description and a top view,
  not CAD; the gripper's grip on the part and air supply are not simulated.
- The pump panel and the hydrogen panel: the controller's analog input stage is modelled from its documented range
  (the catalogue in `data/controllers.json`), but not its filtering, input impedance or accuracy. The plants are
  lumped models: no pipe waves, no pump curves measured from a real pump, no electrolyser polarisation curve measured
  from a real stack. The controllers are Arduino-compatible PLCs; Taiwanese factories mostly expect Mitsubishi,
  Delta or Omron PLCs with ladder logic and an HMI, which HS cannot simulate.
- The hydrogen job's process runs about 40 times faster than the real skid, and the firmware's process timings are
  tuned to that, for example its 7 s check that water is arriving. `params.md` exposes them, but they must be retuned
  on the skid; the current ramp limit (2%/s) and the depressurisation limit (0.5 bar/s) are not scaled.
- The hydrogen control's untested points: no watchdog (the simulator cannot hang the chip), no trip on the
  hydrogen-oxygen pressure difference itself (the design trims it with the vents), a stuck valve, the oxygen pressure
  transmitter's broken wire, a purge timed rather than measured, a hydrogen-in-oxygen reading held just under the
  limit by load changes, and `RESET` accepted while the concentration is out of range or no water arrives.
- Nothing has been built or tested on a bench.
