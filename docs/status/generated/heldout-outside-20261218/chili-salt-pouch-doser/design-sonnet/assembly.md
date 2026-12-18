# Assembly, wiring and first power-up

## Before building
- The doser sits under your existing hopper. Measure the hopper outlet and the pouch mouth height first; the gate chute and cup are made to suit them.
- The old flatbed scanner is **not used**. Its stepper is not needed: the shuttle runs on the wiper motor with two end switches.
- Pick up the wiper motor first (tests T1-T3). The pulley hub is ordered only after its shaft is measured. The shaft fit has not been checked by any tool, because no geometry is on file for this donor.
- Safety: the worm motor can push very hard. Keep the clear lid over the belt and carriage, and never reach in while it is powered. Chili dust irritates eyes and lungs: wear a mask and goggles. Salt corrodes: keep electronics in the sealed box and wipe the rail after each shift.
- The power supply is a used ATX computer supply. If you have no old PC, buy one second-hand; the NT$300 in the parts list is an allowance, not a quoted price. Run tests P0, FT-ATX-PSON and P1 before fitting it. Never open its case: capacitors inside stay charged.
- The mains wiring at the inlet (J1) must be done by someone qualified to wire mains.

## Mechanical
`doser_assembly.step` is a layout model made of simple boxes: base plate, rail posts and beam, rail, carriage, load cell, cup, motor and power supply. Panels, lid, gate, belt, pulleys, switches, fasteners and your hopper are not in it. The motor and cup sizes are placeholders until the parts are measured. Do not cut or drill from it.

1. Build a 2020 frame on the base plate, about 520 x 330 x 340 mm, with 2 mm panels and a clear hinged lid. Keep the finished weight under 12 kg.
2. Fix the MGN12H rail level along the 520 mm side. Carriage travel is 150 mm between the two switches.
3. Mount the wiper motor at one end. Fit the clamp hub and 60T pulley, supporting the pulley shaft on its own two bearings so belt load is not carried by the motor shaft alone. Mount the idler at the other end and tension the belt.
4. Mount the load cell on the carriage with spacers so only the free end carries the cup bracket. Add a hard stop about 1 mm below the free end as overload protection.
5. Cup (SUS304): hang it on a pivot on the load-cell bracket, with the pivot placed so the **full** cup is front-heavy and the **empty** cup returns by itself. A latch holds it level. A fixed pin at home trips the latch, so the cup tips into the pouch in about 0.5 s, swings back and re-latches. A small rubber damper stops bouncing. The pin must not touch or load the cup anywhere else.
6. Gate: stainless slide blade under the hopper spout, pulled open by the solenoid and closed by its spring. It must open and close in 0.1 s or less, with no gap that leaks when closed.
7. Switches: home at 0 mm and fill end at 150 mm, adjusted so each clicks within 1 mm of the end, with a solid stop just beyond. The cup must sit centred under the spout (within 5 mm) at the fill end.
8. Route the load-cell cable in a loose drag loop, separate from the motor wires.

## Wiring
Mains: C14 inlet J1 (5 A fuse, switch) -> the wires of a short IEC C13 lead -> the ATX supply's own inlet. Earth goes through the lead to the supply and, from J1, to every metal frame part. **If the supply has a voltage selector, set it to 115 V before first power.** Leave its own rear switch on. It can share a household circuit (about 3.3 A estimated peak).

ATX leads: join PS_ON (green) to a black wire so it runs whenever J1 is on. Yellow is +12 V, black is COM (-V below). Join at least three yellow wires for +12 V and three black for -V (one ATX wire cannot carry the 10 A stall; if the label lists several 12 V rails, take all three from the rail rated 13 A or more). Cut back and insulate every other wire separately (red 5 V, orange 3.3 V, purple 5VSB, grey, blue). Keep the supply's fan and vents clear and out of the chili dust path, behind a mesh or filter cloth that you clean.

12 V branches from +12 V (yellow):
- F 10 A -> E-stop (NC) -> IBT-2 B+. B- to -V.
- F 2 A -> same E-stop output -> solenoid +. Solenoid - -> IRLZ44N drain; source to -V. 1N5408 across the solenoid (cathode to +).
- F 1 A -> INA125P V+ (pin 1), alarm +, and through a 1N4007 (band towards the Uno) to Uno VIN. The controller stays powered when the E-stop is pressed and will report a fault.

Screw the Uno (about 69 x 53 mm) on standoffs in the electronics box beside the perfboard, wire its headers to the perfboard with soldered pin strips, and tie the wires down so vibration cannot loosen them. The ATX 12 V rail can read up to 12.6 V and cannot be adjusted; the 1N4007 in series with VIN keeps the Uno near its recommended 7-12 V (within its 6-20 V limits). Draw nothing from the 5V pin beyond the loads listed here.

| Uno | Connects to |
|---|---|
| D2 | IBT-2 RPWM, plus 10 k to GND |
| D3 | IBT-2 LPWM, plus 10 k to GND |
| D4 | 100 ohm -> IRLZ44N gate; 10 k gate to GND |
| D5 | 2N7000 gate (10 k to GND); it switches the buzzer and red lamp |
| D8 | home switch NC contact -> GND (COM to D8) |
| D9 | fill switch NC contact -> GND (COM to D9) |
| A0 | INA125P output through 1 k; BAT85 from A0 to 5 V; 10 uF to GND |
| A1 | IBT-2 R_IS and L_IS joined, resistor to GND set in test T5 |
| 5V | IBT-2 VCC, R_EN, L_EN |
| GND | common with the supply's -V (black) |

Motor: two brush leads to IBT-2 M+ / M-. Neither may be connected to the motor case; ignore the park-switch terminals. Swap the leads if D2 high moves the carriage away from the hopper.

INA125P: VREFOut set to 5 V (tie VREF5 pin 15 to VREFOut pin 4); SLEEP pin 2 -> V+; V- pin 3 and VREFCOM pin 12 -> GND. Excite the cell from it: E+ to VREFOut, E- to GND. S+ to VIN+ (pin 6), S- to VIN- (pin 7). IAref (pin 5) to GND. VO (pin 10) tied to Sense (pin 11). Gain resistor between pins 8 and 9: 27 ohm + 10 ohm multi-turn trimmer (gain about 2000). Zero adjust: 470 k + 1 M trimmer from one signal lead to E+ or E- (whichever moves the zero the right way) to bring the empty-cup output to 0.50 V. Check the pin numbers against the TI datasheet before soldering.

## First power-up
1. Motor belt off, hopper empty. Check the supply selector (if fitted), power on, check 11.4-12.6 V on the 12 V branches and 5.0 V on the Uno.
2. Run tests T4-T6 (amplifier, current sense, switches).
3. Flash `firmware/doser/doser.ino` (Arduino IDE, board "Arduino Uno"; USB-A to USB-B data cable; serial 115200). Enter the calibrated constants at the top of the sketch.
4. Fit the belt, set the carriage at home, stand clear, power on. `READY` is printed, then it cycles. With the hopper empty it must stop with `FAULT: NO WEIGHT CHANGE...`.
5. Fill the hopper and run tests T7-T11.

## Running and faults
- Power on starts cycling: put a pouch in place under the home position first. The pouch must be changed while the carriage is away (about 10 s per cycle).
- About 120 pouches take roughly 35 minutes of cycling at 30 g/s, if the pouch is changed in time.
- A fault latches the buzzer on. Press E-stop or switch off, read the cause on the serial monitor, clear it, empty the cup, then switch on again.
