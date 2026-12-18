# Assembly, wiring and first power-up

## Layout
Outside 349 x 319 x 339 mm, plus a 40 mm electronics box on the right side (389 mm total). Allow up to 390 x 335 x 345 mm with hinge, latches and guards. Inside 280 x 250 x 270 mm.
Wall, outside to inside: 4 mm plywood, 30 mm XPS, 0.5 mm aluminium.

Heights from the inside floor:

| Height | Contents |
|---|---|
| 15-53 mm | Fan, lying flat, hung under the fan deck, blowing up. 15 mm open below it for the inlet |
| 53 mm | Fan deck: aluminium sheet with a 112 mm square opening over the fan |
| 62-65 mm | Stainless flat bar across the cabinet, carrying the heatsink |
| 65-165 mm | Heater on its heatsink, 100 mm cut length upright, fins vertical |
| 170-172 mm | Stainless flat bar carrying the 65 C thermostat |
| 180 mm | Shelf 1 (rails below) |
| 225 mm | Shelf 2 (rails below) |
| 270 mm | Ceiling |

A 35 mm return duct runs up the back: an aluminium baffle standing on the rear edge of the fan deck, up to
30 mm below the ceiling. The deck stops at the baffle, so the duct is open down into the space under the deck.
Air goes fan -> heater -> shelf 1 -> shelf 2 -> over the baffle -> down the duct -> under the deck -> fan.
Seal the deck to the side walls and front door so air cannot leak back, and fit side strips so air cannot
bypass the shelves (at most a 3 mm gap).

`cad/tea_dryer_assembly.step` is a layout model made of envelope blocks, not a cutting drawing: walls are
solid composites, shelves and the electronics box are solid, and the deck is four strips. Hinge, latches,
guards, vents, screws, wiring, the TMP36 and the external adapter are not modelled. Heatsink envelope
(100 x 30 x 100 mm) and thermostat sizes are assumed: check them against the delivered parts before drilling.

**Vent (about 2 m3/h):** one 12 mm hole in the return duct near the top (outlet, suction side is lower), and one
12 mm hole below the fan deck (inlet). Fit slide covers, open by default. Do not close both while heating.
Set the opening at the bench (test T7).

## Mechanical
1. Cut the plywood shell, glue XPS inside it, then line with aluminium. Seal liner joints with food-safe silicone and let it cure fully.
2. Hinge the front door, fit the gasket and two draw latches.
3. Fit shelf rails with their tops at 180 and 225 mm. Shelves slide out from the front.
4. Screw the salvaged fan under the deck with finger guards on **both** faces. Check the airflow arrow points up.
5. Fix the HS50 to the heatsink with thermal paste and two M3 screws. Mount the heatsink on the stainless flat bar, at least 20 mm from any XPS, plywood or plastic. The sink can reach about 90 C.
6. Fix the 100 C thermostat to the heatsink. Fix the 65 C thermostat on its own bar in the air just above the sink, not touching it.
7. Fix the TMP36 on an insulated lead between the shelves, not touching metal and out of direct heater radiation. Protect its pins with heat-shrink.

## Wiring (18 AWG silicone for 12 V power, ferrules on screw joints)
| From | To |
|---|---|
| Adapter +12 V, at the DC inlet (rated 7.5 A or more) | 7.5 A fuse |
| Fuse output (+12 V rail) | 100 C thermostat -> 65 C thermostat -> HS50 terminal 1 |
| HS50 terminal 2 | IRLZ44N drain |
| IRLZ44N source | GND star point (adapter negative) |
| Uno D6 | 220 ohm -> gate; 10 k from gate to GND |
| Fuse output | fan +12 V, Uno VIN (10 uF + 100 nF at VIN) |
| GND star | fan GND, Uno GND, TMP36 GND (separate thin wire) |
| Uno D9 | fan PWM wire (25 kHz) |
| Uno D2 | fan tach wire |
| Uno 5V | TMP36 +Vs (100 nF across the sensor supply) |
| TMP36 Vout | Uno A0 |

Fan wire colours differ between makers. Read the label or data sheet before connecting.

Check that the DC plug and inlet of the adapter are rated for 5 A. If not, cut the plug off and wire through a gland to a terminal block.

## Flash and first power-up
1. With the 12 V adapter unplugged, flash `firmware/tea_dryer/tea_dryer.ino` over USB (board: Arduino Uno).
2. Unplug USB. Run the fan bench test and the cold checks in `test_procedure.md`.
3. Power up with the door open and watch. The fan starts, then the heater. The serial monitor (115200) prints temperature, duty and fan state.
4. A `FAULT` (fan stopped or sensor broken) keeps the heater off until power is cycled. Find the cause first.

## Use
Spread one thin layer of leaves per shelf. Do not cover the return duct or vents. The cabinet holds 40 C;
it does not measure humidity, so judge dryness by weight or feel. Wipe water off trays before loading.
Do not leave it unattended until the bench tests have passed.
