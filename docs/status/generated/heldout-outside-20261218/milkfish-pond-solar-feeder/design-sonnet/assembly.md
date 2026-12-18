# Milkfish pond feeder: assembly, wiring, first power-up

## Read first
- Prices are estimates and the shop links are mostly searches. Total NT$4,280, leaving NT$220 for shipping and price changes.
- Nothing has been built. Motor speed, torque and currents, panel weight and masses are assumed until you measure them.
- The auger motor is salvaged: one wheel gearmotor from a dead robot vacuum (Roomba 500/600 preferred). Pay no more than NT$450 for the donor. Listings seen on 2026-11-26 ran NT$230 to 800, and at NT$800 the total would be NT$4,630, over budget. Test it before cutting any parts for it.
- If no donor passes tests 3, 4 and 14, do not force it: ask for a redesign with a new gearmotor.
- Nothing from your pump or power bank is used: the pump is burnt and the power-bank cells are too small. Recycle swollen or damaged cells.
- The battery sits near the pond in heat. Expect to replace an AGM battery every 1.5 to 3 years.

## Mass (estimate, without pellets)
Battery 2500 g, panel 1200 g, enclosure 900 g, hopper and auger 450 g, motor and bracket 350 g, electronics 250 g, wiring 200 g: **5850 g**.
The panel is mounted outside the box. Without it the box is about 4.65 kg, so 1 kg of pellets keeps the box under 6 kg.

## Salvaging the motor
1. Unplug and remove the vacuum's battery. Do not charge a leaking or swollen pack; take it to battery recycling.
2. Remove one wheel module. Keep the gearbox closed. Trace the two motor wires (not the encoder or wheel-drop wires) and extend them. The encoder is not used.
3. Run the donor tests in `test_procedure.md`.
4. Take off the tyre and suspension arm. Fix the gearmotor rigidly to the bracket, and join the wheel hub to the auger shaft with a coupler made to the hub you find. Its size is unknown until opened. Support the auger's end thrust with a washer or bearing on the housing, not on the gearbox.

## Mechanical
`feeder_assembly.step` is a layout model made of plain boxes (320 x 240 x 180 mm, 3 mm walls). Part sizes in it are assumed, not taken from drawings, and it leaves out the shaft, hopper outlet, glands, fuses and wiring. Its fit check shows only that these boxes do not collide: measure the real parts before cutting. Its motor box does not represent the salvaged wheel module, which may well be larger: check it fits the dry bay once you have it.

1. Split the 320 x 240 x 180 mm enclosure with a sealed wall: a **dry bay** (battery, electronics, motor) and a **pellet hopper**.
2. Fit the 40 mm PVC tee under the hopper. The motor turns the auger through a coupler. The motor stays in the dry bay, with a shaft seal where the shaft crosses the wall.
3. Point the outlet down and outward over the water, with a flap or downturned elbow so rain and spray cannot run back in.
4. Strap the battery upright and low. Fit glands on the bottom face only, with drip loops, and one breather vent in the dry bay. Do not seal the lead-acid battery in an airtight space.
5. Mount the box level, above flood height, with a ventilated sun shade. Mount the panel facing south, tilted about 25 to 30 degrees, in a spot with no shade, with stainless hardware rated for typhoon wind. Take the panel down or add bracing before a strong typhoon.

## Wiring
| From | To |
|---|---|
| Battery + | 5 A fuse (at the terminal) to EPEVER BATT+ |
| Battery - | EPEVER BATT- |
| Panel + / - | EPEVER PV+ / PV- (connect the battery first) |
| EPEVER LOAD+ / - | +12 V bus / GND |
| +12 V bus | DRV8874 VIN, buck IN+ |
| Battery + (own 1 A fuse) | 100 kΩ to A0; A0 to 47 kΩ to GND; 100 nF from A0 to GND |
| Buck OUT 5.00 V | Uno 5V pin, DS3231 VCC, DRV8874 SLP and PMODE; 470 uF across the output |
| Uno D5 / D6 | DRV8874 IN1 / IN2 |
| Uno A1 | DRV8874 CS |
| Uno A4 / A5 | DS3231 SDA / SCL |
| Uno D7 | 1 kΩ, LED, GND (LED visible through the lid or in a sealed holder) |
| Uno RESET | waterproof push button to GND (clears a jam lock-out) |
| DRV8874 OUT1 / OUT2 | motor |

Join all grounds at one point. Check the DRV8874 carrier's silkscreen and product page for pin names and its current-limit setting, which must be above the motor stall current.

**PMODE must be high before the driver powers up** (IN1/IN2 mode). It is read only at wake-up.

**DS3231 module:** ZS-042 boards often trickle-charge the coin cell. With a non-rechargeable CR2032, remove the charging resistor or diode.

## First power-up
1. With nothing connected to the buck output, set it to 5.00 V. Do not power the Uno from USB and the buck at the same time: lift the buck's lead while programming.
2. Upload `firmware/feeder/feeder.ino`. In the serial monitor at 9600 baud send `T HH:MM:SS` with Tainan local time.
3. Connect the battery, then the panel. The LED blinks once a second.
4. Do `test_procedure.md` before putting pellets in or leaving the feeder unattended.
5. Coat the boards (not connectors or sensors) and close the lid evenly on a clean gasket.

## Use
- Feeds run at 06:00, 10:00, 14:00 and 17:00 for 25 s. Below 30 % charge only dawn runs; below 15 % none.
- After a jam: switch off the battery fuse, clear the auger, reconnect, press reset. A power loss also clears the lock-out.
- Charge is estimated from battery voltage. Charging raises the voltage, so daytime readings can look high.
- The hopper is small. Check the dose by weighing one 25 s run, then work out how often to refill and whether 4 doses a day suit your stock.
