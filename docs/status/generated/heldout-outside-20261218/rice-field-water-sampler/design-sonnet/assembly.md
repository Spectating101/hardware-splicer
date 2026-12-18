# Three-bottle ditch sampler: assembly

## How it works
The small pump sits in the ditch and pushes water up a 3.5 m hose into the box. There a tee manifold
feeds three solenoid valves, one per bottle. A level switch on each bottle wall closes that valve at
250 mL and opens the next. If the pump runs dry, it stops.

## Read before buying
- **Bilge pump:** your old one is too large. It draws 2 A or more, over the 15 W limit. The design uses a small salvaged aquarium pump instead. Test it first (test procedure, part A).
- **Battery:** the pack is 4S Li-ion (14.4 V nominal) regulated down to a 12 V rail, not a single 12 V battery. A lead-acid 12 V battery of this capacity would break the 2 kg limit.
- **Prices and ratings:** prices are estimates, and the BOM links are marketplace searches. Valve, pump head and box figures must be confirmed on the parts you actually get. Money and weight margins are both small.

## Layout (box 248 x 198 x 178 mm outside)
- Front row: bottles 1, 2, 3 in a holder (each about 62 mm diameter, 135 mm high). Glue or screw the holder to the floor.
- Rear: battery pack on the floor; electronics in a sealed bag or inner tub above it, raised so spills cannot reach them.
- Above the rear: a shelf with the manifold and three valves, each outlet going through a short tube into its bottle cap. Drill a second small vent hole in each cap.
- Drain holes (3 mm) in the floor under the bottles. A vertical divider separates the bottles from the electronics.
- Glands or grommets for the hose and pump cable; switch and button on the side wall under a drip lip.
- Tape a level switch on the outside of each bottle holder wall, against the bottle, at the 250 mL line. Find the exact height with water on a scale (test B4).

`sampler_assembly.step` shows this layout with nominal box-shaped envelopes (octagons for the
bottles). Tubes and cables are not modelled. Check every size against the delivered parts.

The divider and the two shelves (electronics at 50 mm, valves at 100 mm above the outside floor) are
cut from 2-3 mm corrugated plastic scrap, such as an old sign board, and glued in. They have no BOM
line: if you have to buy the sheet, the total goes over NT$3,500.

## Wiring
| From | To |
|---|---|
| Pack + | 3 A fuse, then power switch, then buck input (BMS in the pack leads) |
| Buck output (12 V) | Pump +, all three valve + terminals |
| Buck output (12 V) | Uno VIN |
| Buck output - | Common ground: Uno GND, sensors, shunt, MOSFET sources |
| Pump - | MOSFET Q1 drain; Q1 source to 1 ohm resistor to ground |
| Q1 source (top of 1 ohm) | 1 k to A0, with 10 uF from A0 to ground |
| Valve 1, 2, 3 - | Drains of Q2, Q3, Q4; sources to ground |
| D9, D4, D5, D6 | 100 ohm to the gates of Q1 to Q4; 10 k from each gate to ground |
| 1N5819 | Across the pump and each valve coil, band to +12 V |
| Level switch 1, 2, 3 | Power from Uno 5V and GND; outputs to D10, D11, D12 with 10 k to ground. Set the mode wire for high when liquid is present |
| Start button | 5V to D2, 10 k from D2 to ground |

Check the output voltage and logic of the level switches and the lead colours against the delivered part.

## Assembly steps
1. Do test part A on the pump.
2. Build the 4S2P pack with cells of the same age and state of charge, BMS connected per its diagram. Insulate everything. Never solder directly to a cell unless you know the technique; use holders.
3. Set the buck to 12.05 V **before** connecting anything to its output (test B1).
4. Wire the board, then check for shorts with the meter before fitting the fuse.
5. Upload `firmware/sampler/sampler.ino` (Arduino Uno) with the pump and valves unplugged.
6. Fit valves, manifold, bottle holder and sensors. Clamp every hose joint.
7. Splice the pump cable with a waterproof (resin or adhesive heat-shrink) joint. Tie the cable to the hose and use a strain relief so neither pulls on the pump.
8. Run test parts B and C.

## First power-up
Fuse out, meter the rail for shorts. Fit the fuse, switch on: nothing should move. Put the pump in a
bucket 1 m below the box, fit three empty bottles and press start.

## Field use
1. Sink the pump in the ditch, off the mud, inside a mesh bag as a strainer. Keep the box about 1 m above the water, level and shaded.
2. **Rinse between sites:** water from the last ditch stays in the hose and manifold. At each new site, run one full cycle into three waste bottles, then fit the labelled sample bottles and press start again.
3. Fit empty bottles, press start. A steady LED means filling or finished.
4. Slow blink: the pump ran dry. Re-submerge it and press start; filling resumes.
5. Fast blink: a bottle never read full. Switch off and check the switch, valve and strainer.
6. Level switches read through the bottle wall: keep the walls clean and dry outside.

## Charging
Switch off, charge with the 16.8 V 1 A charger through a connector on the pack side of the switch,
with the lid open, in shade, on a non-flammable surface. Do not charge a swollen or damaged cell.
The box is splash resistant, not waterproof: do not submerge it or leave it in rain with the lid open.
