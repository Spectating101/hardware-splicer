# Job: FieldDeck Fold, a DIY dual-screen clamshell handheld

The owner's request (15 Dec 2026), in his words: "one thing im thinking of that fielddeck there? basically a cheap
version or diy version of the foldable phones, but much more on 3ds styling and all there". No budget cap for the
design; no tools on hand yet, so everything is designed and checked in simulation first and built later.

Read as: a pocket clamshell the size of a 3DS XL. Two screens: the top one in the lid, a touch screen in the base
with game controls around it. A Raspberry Pi Compute Module 5 runs Linux (a small computer, emulators, apps). A 4G
module for phone-like use is a later option and is left out of this round.

Benchmark: DSpi3 (github.com/borpendy/Dspi3, no licence: read only, nothing copied), a CM5 clamshell with two 5-inch
1280x720 touch displays, an RP2040 controller on GP2040-CE with two 3DS slide pads, a 5000 mAh cell with USB-PD
charging (BQ24192, HUSB238), a PCM5102 DAC with speaker and headphone amplifiers, GBA SP hinges and a printed case.

## What the device must do (HS checks every point in simulation or by calculation)

1. **Size and mass.** Closed, no larger than about 165 x 95 x 25 mm (a New 3DS XL is about 160 x 94 x 22 mm), mass
   at most 450 g with the battery.
2. **Screens.** Two 4.5 to 5.5 inch displays the CM5 drives at the same time over its two MIPI DSI interfaces, touch
   on the lower one at least.
3. **Controls.** D-pad, A/B/X/Y, L/R, Start, Select, Home, two analog slide pads; seen by the CM5 as a USB gamepad.
   Every control reachable with the thumbs or index fingers while the device is held open (HS checks positions
   against the hand reach of the 3DS XL layout).
4. **Power.** Runs from a 1S lithium cell; charges from USB-C while in use; the 5 V rail for the CM5 stays within
   its supply tolerance from a full to an empty cell at the gaming load (simulated in ngspice); shuts down cleanly
   before the cell is over-discharged. At least 2 hours at a sustained emulation load.
5. **Heat.** The CM5 stays below the temperature where it throttles at a sustained emulation load in a 35 C room,
   inside the closed shell (estimate from its power, the case and any fan).
6. **Hinge.** The lid swings from closed to at least 150 degrees and holds at any angle (friction or detents); the
   halves clear each other through the swing; the display cable through the hinge is never pulled tight or bent
   tighter than its rating (`clamshell_hinge`).
7. **Sound.** Stereo speakers and a headphone jack.
8. **Fit.** Every part fits in its half with the boards, cables and battery placed, nothing overlapping
   (`step_fit`), walls at least 1.5 mm, printable on a common FDM or resin printer or through a print service.

## What to deliver (the build kit)

- `machine.json`: parts list (each with maker, part number, quantity, unit price and where it is sold, Taiwan first),
  the boards, the case files, power budget.
- `electrical/`: KiCad projects for every custom board with fab outputs; ngspice decks for the power path.
- `firmware/`: controller firmware and its configuration; the CM5 OS configuration (display overlays, audio,
  gamepad, power button and shutdown).
- `mechanical/`: case halves and hinge parts as STEP and STL, the assembly with parts placed.
- `assembly.md`: step-by-step build, wiring and first power-up.
- `test_procedure.md`: what to measure on the first real unit and the pass figures.
