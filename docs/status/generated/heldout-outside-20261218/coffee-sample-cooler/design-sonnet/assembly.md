# Sample-roast cooler: assembly, wiring, first power-up

## Get the two salvaged parts first (before buying or cutting anything else)
Neither is in the DVD drive or phone. Both need a donor machine; what is inside it is unknown until it is opened.
- **Supply (broken inkjet printer):** take only an enclosed external brick or a sealed plug-in pod labelled 24 V DC, 1.5 A. Reject open mains boards, damaged cases or cords, and pods that need a signal wire to switch on. Cut off the printer plug, check polarity with a meter, and fix the DC lead into screw terminals with a strain relief.
- **Blower (scrapped laser printer or copier):** 24 V, at most 0.35 A, at most 80 x 80 x 30 mm. Look up the label part number: at least 25 m³/h free flow (0.42 m³/min) and 120 Pa static pressure. No data sheet, no use. Do not open the copier's mains or fuser section.
- If a donor yields no part that fits, do not substitute by eye. Buy a new part that meets the same figures.

## Read first
- **Hot air goes through the blower.** Beans drop at about 200 °C. Check the blower's temperature rating; this design assumes 70 °C. The bypass opening (step 3) mixes in room air. The estimate is a peak near 90 °C at the blower inlet for under a minute. It was made for an earlier axial fan with more airflow, and has not been redone for the blower. It is not a measurement: test T6 must pass before regular use.
- Everything above the pan floor is metal. No PETG may touch the pan, the tray or the exhaust stream.
- Hot surfaces and a turning tray: keep the finger guard fitted. Chaff is flammable. Empty it after every session and do not leave the cooler unattended.
- Prices and most shop links in `machine.json` are estimates and search pages. Check the price, the part code and the fan and motor data sheets before ordering.

## Layout (210 x 210 x 178 mm)
| Height (mm) | Contents |
|---|---|
| 0-90 | PETG base shell (3 mm walls, open slots on two sides): gearmotor, fan exhaust, electronics |
| 90-135 | Aluminium square cake pan: suction plenum |
| 135 | 1.5 mm aluminium top plate with a 173 mm hole |
| 89-134 | Motor shaft, flange hub and four 25 mm standoffs carrying the basket |
| 135-175 | Stainless perforated basket (170 mm), turned by the motor |
| up to 177.5 | Fixed stir finger on a bracket from the top plate |

`cooler_assembly.step` is a simplified envelope model of this layout with nominal sizes. It leaves out screws, wires, perforations, vent slots, the bypass opening, the jack, the button and any finger guard. It shows that the modelled bodies do not collide, not that the bought parts have these sizes: measure them first.

## Mechanical steps
1. Pan floor: drill the shaft clearance hole (10 mm) at the centre and four M3 motor holes to match the gearbox face (its shaft is off-centre by about 7 mm: turn the gearbox body away from the fan).
2. Cut a hole matching the blower's inlet, centred no more than 58 mm from the shaft (the STEP shows the largest 76 mm opening). Bolt the blower flat under the floor, inlet up against the floor with a thin gasket, so that it pulls air **out of** the pan. Turn its outlet along the wall (+y or -y), not at the nearer side wall 4 mm away, and cut a slot in the base there to match.
3. Cut a bypass opening of about 36 mm high x 140 mm long (about 50 cm²) in the pan wall opposite the fan; a 45 mm wall cannot take a taller one. Fit a 1.5 mm aluminium sliding shutter, 150 x 40 mm, outside the wall. It must slide clear to open fully within the 220 mm space, so lift it off or hinge it if it cannot. Start fully open.
4. Fit the motor under the floor with two fibre washers per screw as a heat break.
5. Measure the shaft first: the model assumes its tip is 20 mm above the gearbox face. Press the hub on the D shaft with its top level with the tip, and tighten its set screw on the flat. Screw four M3 x 25 mm metal standoffs to the hub, then the basket to the standoffs through a fibre washer. Adjust with washers, or a different standoff length, until the basket floor sits at 135 mm, level in the top plate hole with a 1-2 mm gap all round, without rubbing.
6. Fix the stir finger 5 mm above the basket floor, from the centre region to the rim at an angle, so it turns the beans over. Its tip must not catch the basket holes.
7. Keep the electronics in the corner of the base away from the fan exhaust, behind a small aluminium baffle.

## Wiring
| From | To |
|---|---|
| Salvaged supply + (screw terminal) | 2 A fuse, then the +24 V rail. 470 µF from rail to GND |
| Salvaged supply - (screw terminal) | GND star point |
| +24 V / GND | MP1584EN input. **Set its output to 9.0 V before connecting the Uno** |
| MP1584EN 9 V | Uno VIN, GND to GND |
| Uno 5V | L298N pin 9 (logic supply) and pin 6 (ENA), 100 nF to GND |
| +24 V | L298N pin 4 (motor supply), 100 nF to GND |
| L298N pin 8 | GND |
| Uno D7 / D8 | L298N pin 5 (IN1) / pin 7 (IN2), each with 10k to GND |
| L298N pins 2 / 3 | motor + / - |
| Pins 2 and 3 | four 1N5819 flyback diodes: one from each to +24 V (cathode at +24 V), one from GND to each (anode at GND) |
| L298N pin 1 (SENSE A) | 1 Ω 5 W to GND. Also 1k to Uno A0, 100 nF from A0 to GND |
| L298N pins 10, 11, 12, 15 | unused bridge B: pins 10, 11, 12 and 15 to GND |
| Uno D9 | 100 Ω to IRLZ44N gate, 10k gate to GND |
| Blower + / - (power leads; leave tach or control wires unconnected, and reject a blower that will not run that way) | +24 V / IRLZ44N drain. Source to GND |
| 1N5819 | across the fan, cathode to +24 V |
| Start button | between Uno 5V and D2, with 10k from D2 to GND |

The L298N tab is at GND potential. Use wire of 0.5 mm² or heavier for motor, fan, sense resistor and supply.

## Firmware
Upload `firmware/cooler/cooler.ino` to the Uno (`arduino:avr:uno`) over USB with the supply unplugged.

## First power-up
1. With the Uno and motor disconnected, power the board and set the buck to 9.0 V.
2. Connect the Uno. Check that nothing moves before the button is pressed.
3. Press start with an empty tray. The fan starts, and the tray starts 0.6 s later.
4. Work through `test_procedure.md` before any hot beans.

## Operation
Drop the beans, press start once. The cycle runs 600 s. Beans should be cool in about 4 minutes. If a bean jams the tray, the cooler reverses briefly; if it stays jammed it retries every 20 s while the fan keeps running. To stop early, unplug the supply.
