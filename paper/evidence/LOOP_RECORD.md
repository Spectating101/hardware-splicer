# Design-loop and machine-loop record (for the paper)

Read-only summary of the other agent's RESULT.md files, so the paper cites fixed versions. Each entry names the commit it was read at.
Add a line when a new loop result lands; never edit the other agent's worktrees.

## Board loop: brief in, designed board out (branch agent/design-loop-20261211)

| Board | Read at | Outcome | HS caught | HS missed (found later) |
|---|---|---|---|---|
| catsink-usbc-pd (CYPD3177 USB-C PD sink) | 559184f1, 12 Dec | First build failed (2.8 mm tracks into 0.3 mm pads), fixed with pours; switch-node pour widened 1.64 to 5.27 mm after a 24 °C rise check | Pour too narrow for current | VBUS_MIN strap and missing gate zener, found by an outside Gemini read; revised with paid Sonnet 5.5 API (US$0.135) |
| catwan-usb-stick | c4c489f0, 12 Dec | 27 of 27 brief requirements met, 0 review findings; two paid Opus hunters also found 0 (US$0.15) | Nothing to catch in its own checks | USB plug faced into the board, found by an outside read; a new lint rule followed |
| pmod-i2c24io (TCA6424A) | cb589a90, 13 Dec | Built; FreeRouting failed, Copper router finished clean; two HS pipeline bugs fixed; paid Sonnet 5.5 API, US$1.89 total | INT/RESET swapped against Digilent Pmod spec 1.3.1 (the reference design had it wrong too) | Datasheet's recommended 100 k IO pull-ups |
| retrowifimodem | 82e1e2b7, 11 Dec | Revision matched the reference design | Real MAX3237 receiver contention | One false rule finding, since fixed |
| soldered-mppt-cn3791 | f92ac64e, 12 Dec | Correct topology; placer could not lay out the power stage, designer positions fixed it | Seeded defect caught; fet_switching_loss refused DMP4015SSS (137 of 150 °C), FDS4685 fitted by hand | Gate silent on the design itself |

## Machine loop: brief in, machine out (branch agent/machine-loop-20261213)

| Machine | Read at | Outcome |
|---|---|---|
| poseidon-pump (3-channel syringe pump) | 20e7a29e plus an uncommitted RESULT.md edit, 13 Dec ~20:00 | Gemini Hydrogen as designer. New HS tools: linear_axis, firmware_compile (arduino-cli), firmware_sim (simavr). Firmware 12/12 checks in simulation. HS found the T8x4 lead screw is not self-locking; fit check found a 232 mm³ clash; printed parts' safety factor 2.6 to 16, mesh not converged. The reference Poseidon firmware fails in simulation (STOP doesn't stop; a second pump halts the first). Contamination: the folder name gave away the target design. Nothing built; droplet quality can't be judged. |

## Make-it-work: commercial machine jobs (branch agent/make-it-work-20261213)

Read at `d41e074e` (14 Dec; `37eeb118` adds only the regenerated capability map; `RESULT.md` unchanged). Designer: Gemini 4 Hydrogen on flat-rate agy (file tools only, clean workspace, no paid API). Each acceptance suite was checked against a separate reference design and broken copies of it.

| Job (`projects/make-it-work/`, budget) | Rounds | Outcome in simulation | Quote (parts) | Broken copies caught | Hand / outside-review faults that closed suite gaps |
|---|---|---|---|---|---|
| `motor-test-cabinet` (NT$395,000) | 3, then 1 | 7/7 circuit scenarios, mains 14.4 A, air rise 8.0 K | NT$383,250 (NT$163,162) | 6 of 6 | E-stop wired in 20 A mains line through 10 A contacts with auto-restart (`MAINS` subcircuit added) |
| `memory-handler` (NT$200,000) | 2 | 2/2 firmware runs, all modules sorted, 18 s/module | NT$145,000 (NT$23,915) | 6 of 6 | — |
| `electric-lift` (NT$1,500,000) | 2, then 1, then 1 | 8/8 control scenarios; drive, mast, arms, welds, guides, anchors within limits | NT$1,180,000 (NT$318,930) | 6 of 6, +2 overload, +3 arms | Missing motor overload protection (breaker + aux in safety chain added); cantilever arms and root welds unchecked |
| `heater-panel` (NT$120,000–150,000) | 4 (brief lacked library path), then 2 | 3/3 program scenarios, 4/4 panel scenarios | NT$125,601 incl. tax (NT$35,620) | 6 of 6 | Brief omitted parts-library path (designer guessed pin order until prompt listed reference files) |
| `planar-arm` (NT$100,000) | 2, then 1 | Both start poses, 6 parts in 77 s, 25 mm clearance, 0.085 mm repeatability | NT$97,670 (NT$73,670) | 6 of 6 | Quote equalled parts with zero labour; 40 h at NT$600/h left no margin/warranty at 0.1 mm repeatability |
| `pump-alternation` (NT$30,000) | 5, then 3, then 1 | 6/6 closed-loop process scenarios (`simavr` + Python plant), 4/4 panel scenarios | NT$28,140 incl. tax (NT$17,200) | 10 of 10 (round 2: float debounce not caught — masked by 3 s restart lock) | Firmware scaled 1–5 V transmitter as bare chip instead of CONTROLLINO 0–26.4 V stage; Schneider prices (~NT$42k) forced switch to CHINT; round 2 added transmitter-fails-high alarm |
| `hydrogen-control` (NT$100,000) | 1, then 3, then 2, 3, and 3 (+ re-check) | 16/16 closed-loop process scenarios, 7/7 panel scenarios | NT$96,912 incl. tax (NT$53,897, 64 h) | 11 of 11, then 7, then 9 | Round 1 missed 80 °C cut-out inside normal band and M-Duino 0–10 V input scaling; round 2 added N2 purge, H2-in-O2 min load, valve rate limit, flow switch, latching E-stop, zone-2 placement (4 m / 5 m); round 3 closed 8 outside-review faults (H2-in-O2 broken wire reading 0%, `SET LOAD` reply mismatch, slow ramp on low-low, vents opened on post-power-cut `START`, unwired door buttons, 4× 0–10 V on 1-ch converter, uncertified skid thermostat, non-latching cut-outs) |

- **Claude API designer pilot (`hydrogen-control`, round 2):** Claude Sonnet 5.5 (file tools only, no shell) failed the same 27 checks on round 1 and passed in round 2 for US$0.78 (142 s + 103 s), matching flat-rate agy (2 rounds). Both missed the same two stated rules on round 1; no evidence a paid designer beats flat-rate agy on these jobs.

## Findings these give the paper
- The reviewer catches real wiring faults on new designs (pin swaps, receiver contention, switching loss), not only on benchmark boards.
- It misses what is not in the netlist or in its rules: mechanical orientation, strap values, recommended-but-optional parts. Outside reads found each of those.
- Routing and placement still fail on power stages and dense boards; a human or a second router finished them.
- Closed-loop `simavr` + ngspice + mechanics suites drove 7 real Tasker machine requests to passing designs on flat-rate agy, but hand/outside review of passing designs uncovered major real-hardware gaps in 6 of the 7 suites (controller input stages, overload/E-stop wiring, hazardous-area placement, uncertified skid parts, channel counts); limits remain unverified designer prices, lumped/40×-scaled plants, Arduino-class PLCs vs factory ladder/HMI, untested hydrogen edge cases, and zero bench builds.
- Paid API calls were used on three boards (about US$2.20 in total so far) and one hydrogen pilot (US$0.78).
- No board or machine has been fabricated or bench-tested.
