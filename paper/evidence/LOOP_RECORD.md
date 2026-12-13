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

## Findings these give the paper
- The reviewer catches real wiring faults on new designs (pin swaps, receiver contention, switching loss), not only on benchmark boards.
- It misses what is not in the netlist or in its rules: mechanical orientation, strap values, recommended-but-optional parts. Outside reads found each of those.
- Routing and placement still fail on power stages and dense boards; a human or a second router finished them.
- Paid API calls were used on three boards (about US$2.20 in total so far).
- No board or machine has been fabricated or bench-tested.
