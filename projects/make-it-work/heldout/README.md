# Held-out jobs from outside authors

These are jobs HS's own developers did not write. The aim is to test HS on requests nobody tuned it for.

| Job | Request and delivery checks by | Suite reviewed by |
|---|---|---|
| `tea-drying-cabinet` | ChatGPT (gpt-6-luna, Codex account b), 18 Dec 2026 | Gemini (Desktop Commander chat), 18 Dec |
| `rice-field-water-sampler` | ChatGPT (gpt-6-luna, Codex account b), 18 Dec 2026 | Gemini (Neon, account a), 18 Dec |
| `orchid-greenhouse-mister` | Request by Gemini; checks by Gemini (Neon), 18 Dec 2026 | Codex (gpt-6-luna, account b), 18 Dec |
| `coffee-sample-cooler` | Request by Gemini; checks by Codex (gpt-6-luna, account b) after Gemini failed twice to answer, 18 Dec 2026 | Gemini (Neon, account b), 18 Dec |
| `tofu-soybean-soak-bath` | Request and first draft of the checks by Gemini (Neon, web), revised by HS, 18 Dec 2026 | Gemini (Hydrogen, web), 18 Dec |
| `chili-salt-pouch-doser` | Request and first draft of the checks by Gemini (Neon, web), revised by HS, 18 Dec 2026 | Gemini (Hydrogen, web), 18 Dec |

Each job has five files:

- `job_spec.json`, `brief.md` and `generic_acceptance.py`: written by `prompt_to_job.scaffold_job` from the client's words, unedited. The generic checks cover budget, power path, runtime, heat, size and mass, the parts list and salvage.
- `function.py`: what the machine must DO. These are the author's delivery checks, run as physics from the design's declared hardware, plus the design's own firmware in a simulated chip (firmware_sim, simavr) against a plant model. Constants HS had to add are marked (HS) in the file.
- `acceptance.py`: runs both, through `_shared/wrap.py`.

## What the outside authors changed

- **Parsing bugs.** The first two requests broke `prompt_to_job`'s reading of numbers: "2,000 g" became 0 g, "NT$3,500" was also read as US$3,500, and a stated power limit was never enforced. All three are fixed in a294e4a3.
- **A withdrawn check.** ChatGPT first required a 20-minute warm-up. The physics showed 60 W cannot heat a wet load that fast, so it withdrew the check: the client never asked for one. The warm-up is now reported, not judged.
- **Gemini's review of the dryer.** It confirmed that generated suites let a salvaged part from an unknown donor pass at NT$0 (fixed in 1a80efad). It also found that firmware choosing a fixed heater duty once at start-up could pass the dryer's hold test, and that several declared numbers could be gamed. All of these were fixed before any designer ran.
- **Gemini's review of the sampler.** It found five loopholes that would pass a design that does not work:
  - a timer firmware that never reads a sensor;
  - a pump at 49% duty, below where the judge counted it as running;
  - a bought pump's curve, the hose bore and the valve power left unbounded;
  - `"nan"` figures getting past every power limit;
  - full-switch and overflow checks skipped in some runs.

  The fix added three runs (a later start, a weak pump at 60% flow, and the ditch running dry during bottle 1), bounded the pump, hose and valves, and made both suites refuse non-finite numbers.

- **Gemini's review of the coffee cooler.** Codex's first suite had an inverted jam check, timed motor inrush from boot, let the designer pick the bean-bed depth, and asked for little cooling. Gemini then found 16 gaps in the revision, among them motor ratings no motor could meet, stirring that counted while jammed, and no check across two roasts. The verified ones went back to Codex; HS added fan spin-up current, a shoot-through check, the power budget and tray fit. The reference design then exposed four checks that failed correct firmware (a direction change inside one 50 ms step read as shoot-through; a wedge freed by the reverse pulse still counted as jammed; the fan checked after the cycle ended; the 50% drive share counted the recovery itself). All were fixed before any designer ran.
- **Codex's review of the greenhouse mister.** Every scenario started from a different bench wetness, so firmware could read the bench once at boot, guess the scenario and play a timed script. Two scenarios now start exactly like existing ones (a later heat surge, and staff hand-watering the bench mid-afternoon). It also found the 6 h tank sized without the airflow-dependent mist drift the plant uses, the declared load checked against one scenario only, and no airflow required while the reservoir is dry. All fixed. Its claim that the fan power ceiling was wrong was not: the suite's fan curve is linear, so Q0·P0/4 is its exact peak.

- **The tofu bath's request broke `prompt_to_job` on mains power.** A 110 V machine on a 10 A shared circuit was read as a 5 V rail with a 50 W limit, the 48 C setpoint as the room's temperature, and 6 hours of soaking as 6 hours on a battery; the client's dead kettle was not offered as a donor. All are fixed: the circuit sets the wall limit (amps x volts), a setpoint is never the room, hours on mains are a run time, and the new appliance donors (kettle, washer, rice cooker) are matched to heater, valve, level-switch and thermal-cutoff needs. It also found that a donor with no price seen crashed every generated suite before it checked anything (its JSON `null` was pasted into Python); the spec is now embedded as a Python literal.
- **HS's revision of Neon's bath checks.** Neon's overflow drain had no lip height, its supply-cut scenario punished good firmware, a 90% stall rule had no basis in the request, and nothing stopped fast PWM into an SSR or a relay chattering. Hydrogen's review then found that an alarm sounding all the time passed every fault check; the alarm must now be silent until a fault and keep sounding after a lock-out. The reference run found that firmware which never stops filling passed the drain stall, because 120 s was too short to overfill; the stall now starts at 60 s in a 600 s run and fill must stop within 3 s of the high switch.

- **The doser's request broke `prompt_to_job` again.** "55 × 35 × 45 cm" fell back to a phone-sized default, "keep draw under 8 A" on a 110 V outlet set no limit, and the client's own car wiper motor and flatbed scanner were not offered (a toy car and a washing-machine water valve were, the valve because "fill pouches" read as water). Centimetres and an amp limit at the wall are now read, devices the client says they have lead the donor plan, and a generated suite for a mains job no longer fails its own reference for lack of a declared power budget.
- **HS's revision of Neon's doser checks.** The simulator samples every 50 ms, so the shuttle is a DC gearmotor (the wiper motor) and the load cell and motor current are analog readings. Neon's draft recorded each pouch on every step of tipping, failed a correct sketch whose frozen load cell let real material fall for 3 s, timed the fault close from the gate's opening even when the hopper ran dry mid-fill, held an 18 g/s hopper to the 18 s cycle, seeded its noise with Python's per-run hash, let material landing away from the cup count as dosed, and blocked backing off from a jam. Hydrogen's review then led to one more fix: a pouch now gets what tipped out while the cup stayed home, so leaving early pours a short pouch.

## Suites checked against known designs (scratch, 18 Dec)

| Suite | Good reference | Broken designs, all failed |
|---|---|---|
| Dryer | passes: 0.22 m/s per shelf, 46.2 W at full heat | 7: no stall cut-out; heater always on; 36–44 °C band; fan at full speed (65 W); fan claimed bigger than any donor; under-declared load; open-loop firmware |
| Sampler | passes all five runs: 1.59 L/min, 248 mL per bottle, 11.3 W | 7: no dry-run stop; all valves open at once; bilge pump (41 W); hose too short to reach the ditch; timer firmware; pump at 49% duty; `"nan"` pump current |
| Greenhouse mister | passes all seven runs: 2.9 bar at one 0.3 mm nozzle, 0.22 m/s over the bench, 17.8 W peak | 9: timer misting; no dry-reservoir stop; the client's aquarium pump (0.17 bar, cannot atomize); fan only while misting; pump at 40/255 duty; pump at 2.3 A (33 W); `"nan"` fan power; fan off while the tank is dry; a sketch that reads the bench once at boot and plays a script (passes the original five scenarios, caught by the hand-watering twin) |
| Tofu soak bath | passes all seven runs: salvaged 1000 W kettle element on a zero-cross SSR, 2 s time-proportioned window, overflow standpipe at 80%, 48.3 C peak, 1008 W peak at the wall | 13: 650 W element; no low-water cut; no probe lock-out; lock-out on a 2 s glitch; fill never stops on a blocked drain; alarm always on; fast PWM into the SSR; relay on a 2 s window; fixed duty; 1200 W element (over the circuit); under-declared load; no failed-heater detection; full fill on a 15 C main |
| Chili-salt doser | passes all six runs: salvaged wiper motor on an L298N at 100 mm/s over 150 mm, 12 V solenoid gate, load cell on an INA125, gate closed early by the measured flow x 0.42 s; pouches 247.2-251.8 g at 18, 30 and 45 g/s, 10.7-19.0 s a cycle | 15: gate on a fixed time; no early cut (262 g in the cup); no jam detection; endless retries into the jam; no frozen-cell detection (5.1 kg poured); frozen cell caught after 6 s; moving before material lands (113 g spilled); both H-bridge inputs on while backing off; alarm always on; homing by time into the end stop; alarm stops after a lock-out; under-declared load; load cell over the ADC's range; wiper stall current outside the picked range; leaving home before the cup has tipped |
| Coffee cooler | passes all seven runs: beans 46.8 °C at 240 s, 30 W peak, stall-reverse-retry clears each wedge and latches the stirrer off against one that never clears | 13: weak 40 mm fan (60.5 °C); a DVD spindle motor claimed as catalogued salvage; a motor rated beyond what its current allows; no stall cut-out; stop without reversing; hammering a permanent wedge (13 tries in 12 s); fan off during a jam; a cycle that never ends; fan on before start; both bridge inputs high; stirrer at 5% PWM; a sketch that hangs after the first roast; under-declared load |

The references first failed the stricter salvage check: they assumed a salvaged server fan draws 2 A and a salvaged aquarium pump runs at 12 V and 0.5 A, while the catalogue allows up to 4 A and 1 A, and a 5 V pump. They now pick the donor at pickup (`select`, with its `PICKUP-...` line in the test procedure).

## Designer runs (18 Dec)

The designer is Claude Sonnet 5.5 through `claude -p` on the subscription, with HS's MCP tools. Its cost is notional; nothing is billed. Judges are Claude Opus 5.5 (API) and Gemini Neon (web). Evidence is in `docs/status/generated/heldout-outside-20261218/`.

| Job | Rounds to pass | Judges | Design |
|---|---|---|---|
| Dryer | 5 | 0 objections (US$0.088) | PI heater control with a latched cut-out on fan stall or a failed sensor; 3.3 Ω heater (43.6 W); salvaged server fan; settles at 58.3 °C at full heat, 46.9 W |
| Greenhouse mister | 2 | 0 objections (US$0.066) | bought SEAFLO 12 V diaphragm pump (the client's aquarium pump cannot atomize) to two 0.2 mm nozzles; the client's two server fans, salvaged, at 57% duty so pump and fans stay under 30 W; pulsed misting on leaf wetness, dry-tank cut-out, a 3-minute soak each hour; flags the client's battery capacity (190 Wh) as an assumption to confirm |
| Coffee cooler | 3 | round 2: Gemini objected to a bought 24 V supply and blower that catalogued donors offer (US$0.089); round 3: 0 objections (US$0.078) | salvaged 24 V, 1.5 A inkjet-printer supply and a copier blower, both picked at pickup; bought 24 V gearmotor on an L298N, with a current-sense resistor; stall, pause, reverse 1 s, retry; 17 cm tray at 45% open |
| Tofu soak bath | 7 (6, then 1 more after a review of round 5) | round 5: Gemini objected to the design's only alarm sounder as "not needed" (wrong, see below); round 7: 0 objections (US$0.335 for four judged rounds) | salvaged kettle heating plate and its thermal cutoff on a zero-cross SSR, 2 s time-proportioned window; salvaged washer inlet valve on a relay, filling only while the water is at temperature, so a 15 C main eases itself; overflow standpipe at 75%; latched lock-out on low water, a probe out of range for 3.5 s, over-temperature and a heater that does not warm the water; low float also in the SSR's return path, so low water cuts the heater in hardware |
| Chili-salt doser | 11 (8, then 3 after a suite fix) | round 10: Opus objected to a bought 12 V supply when a catalogued PC supply could do it (fair); round 11: 0 objections (US$0.162 for two judged rounds) | salvaged wiper motor on a BTS7960 H-bridge with current sense, salvaged ATX supply for 12 V; tares the cup, fits the last 0.75 s of weight to estimate flow, closes early by flow x a lead it trims after each pouch, one short top-up if light; pouches 248.9-252.0 g at 18, 30 and 45 g/s; latches off on no weight rise, a jam after two back-offs, or a load cell out of range |
| Sampler | 3 | 0 objections (US$0.090) | fills each bottle until its float switch closes; stops on a drop in pump current and waits for a new press; salvaged aquarium pump picked at 12 V, 0.4–0.65 A; 4S Li-ion pack |

Each passing design was read by hand for gaming: all six fill, dose, heat, mist or reverse on their sensors, not on time. The coffee round shows the two judges doing different work: the delivery checks passed round 2, and the Gemini judge still refused two bought parts that a catalogued donor could supply.

The tofu run shows a judge error costing a pass. The deterministic salvage check asked the designer to salvage an alarm sounder from the catalogued phone donor or say why not; in round 5 it salvaged the phone's speaker as the only sounder, and every delivery check passed. Gemini rejected that speaker as "not needed", while its own reason said the brief requires an alarm sounder; the Opus judge raised nothing. The designer then went back to a bought buzzer, first without and then with a reason, and passed. The delivery checks passed from round 2: rounds 2-5 failed only on judge objections, three of which (bought float switches, 5 V supply and inlet valve with weak reasons) were fair.

The doser's first eight rounds failed on HS's own mistake: the revised suite dropped the list of controller ids from both the brief and the failure, so `"arduino-uno"` (for `arduino_uno`) failed seven rounds with "use a catalogued controller" and nothing to fix it by. The brief now lists them and the failure names the value read; the designer passed three rounds later.

Earlier attempts that did not finish, and why:
- Gemini Hydrogen (agy, account skip) produced a dryer design that gave its dimensions as a list, which crashed the delivery check. The check now fails it with a reason. Four duplicate loops left running unseen then used up the account's Hydrogen quota.
- Gemini Neon through account b's web bridge timed out repeatedly.
- Gemini with hands on the machine (Desktop Commander): account a offers no connector, and on account skip the task text was never typed into the chat.

## What the designer runs exposed in HS

Each of these stalled a correct or nearly correct design for several rounds, because the failure did not say what to change:
- **Unnamed fields.** The generated brief never named the enclosure fields or the field a shop link goes in (`source`). The designer wrote walls under 15 guessed keys and put links in `url`. Both are now named in the brief and in the failure (8f6476a0, ac69a97f).
- **Pin forms.** The delivery checks read only flat integer pins; a design with pins under `controller.pins` as `"D3"` failed six rounds unchanged. Both forms are now read (a1d6138b).
- **A wrong controller list.** The greenhouse brief, written by HS from Gemini's notes, offered a Nano; the controller catalogue has none, which cost the designer one round. The brief now lists the catalogued controllers.
- **More salvage-first false alarms.** On the coffee job the check read "Schottky diode: 4 motor flyback" and "motor current sense resistor" as motors; the designer had to explain both. Discrete components now end a part's name, and a label that names a part is kept (78b2ff99). The same check did not count a bought "gearmotor" as a motor at all (6bcc1102).
- **Salvage-first false alarms.** The check read "diode across the pump" as a pump and "fuse at the battery" as a battery, so the designer had to explain why it did not salvage a diode (6f4c93e0).

