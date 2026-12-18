# Assembly, wiring and first power-up

## Read first
- **Weight:** about 1.8 kg empty, about 4.0 kg with a full 2.2 L tank (both estimates). The 2.5 kg limit is met only with the tank empty. Move the unit drained, or fill it after placing it.
- **Your aquarium pump is not used.** It reaches about 0.5 bar; misting needs 1.5 bar or more.
- **Battery:** the rail must have at least 180 Wh usable for 6 h (for example a 12 V 30 Ah lead-acid at 50 % discharge). Confirm yours. A lead-acid on charge reaches 13.8 V or more; do not run the unit while charging without a 12 V regulator.
- **Not splash-proof by itself:** keep the electronics bay above and apart from the tank, use glands and drip loops, and coat the sensor board. No mains anywhere.
- Prices, and pump, fan and sensor ratings, are unverified estimates. Shop links are searches. Check the datasheet before ordering, especially pump current (designed for 1.6 A at 12 V or less).

## Mechanical
1. Divide the box into a lower wet bay (tank, pump) and an upper dry bay (Uno, MOSFET, fuse) with a sealed baffle. `mister_assembly.step` shows the layout as plain boxes of estimated size (not vendor models); it leaves out the outlet and inlet cuts, tube, wiring, screws, MOSFET, fuse, sensors, guards and the outside nozzles. Measure your parts before cutting.
2. Cut a combined outlet of about 0.03 m² (for example 300 x 100 mm) facing the bench, and an inlet of at least that size on the dry, upwind side.
3. Mount both fans with four M4 screws each, guards on both faces. Keep the mist nozzles outside the box, downstream of the fans, aimed across the bench.
4. Fix the tank on the floor of the wet bay. Fit the strainer and bulkhead, run tube to the pump inlet, then pump outlet to a tee and the two nozzles (1.5 m total). Fit the pump on its rubber feet.
5. Stick the XKC-Y25 to the outside of the tank wall about 20 mm above the outlet.
6. Put the leaf-wetness sensor on the bench at cutting height, face up at about 45 degrees, where it receives mist like the leaves do.

## Wiring
| From | To |
|---|---|
| Battery + | 3 A fuse, then the +12 V bus |
| Battery - | GND bus |
| +12 V bus | Uno VIN, DFR0457 power input +, both fan +12 V |
| GND bus | Uno GND, DFR0457 GND, fan GND, sensor GNDs |
| Uno D4 | DFR0457 signal |
| DFR0457 output | Pump (1N5408 across the pump, stripe to pump +) |
| Uno D9 | Fan 1 PWM wire, plus 680 ohm to GND |
| Uno D10 | Fan 2 PWM wire, plus 680 ohm to GND |
| Fan tach wires | Not connected (insulate) |
| Uno 5V | SEN0121 VCC, XKC-Y25 VCC |
| SEN0121 signal | A0 |
| XKC-Y25 output | D2 (firmware uses the internal pull-up; HIGH means dry or broken wire) |

Set the XKC-Y25 so that it pulls its output low when water is present; check this with a meter before connecting the pump.

## First power-up
1. Upload `firmware/mister/mister.ino` (board: Arduino Uno) over USB with the 12 V disconnected.
2. With the pump unplugged, apply 12 V through a current-limited supply set to 2.5 A. Both fans should spin at a middle speed.
3. Fill the tank, prime the pump, plug it in, and run the tests in `test_procedure.md`.

## How it behaves
Fans run all the time. The pump gives 0.5 s pulses with 2 s rests while the bench is below 66 % wetness, and never runs at 74 % or more. From the second hour, a 3-minute soak window each hour raises the start point to 72 %. A wet bench gets no water on the hour; this is what protects the roots. Pump time is capped at 10 minutes per hour in case the sensor fails. The resistive sensor corrodes over time: inspect monthly and replace as needed.
