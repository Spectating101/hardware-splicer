# Soybean soak bath: assembly, wiring, first power-up

**Mains and water together.** Have a licensed electrician (水電技師) do or inspect the 110 V wiring.
Never run without the ground-fault plug and the earth wire.

## Read first
- **Batch size.** Soybeans swell to roughly 2 to 2.5 times their dry volume. This 18 L bath takes about
  **7 to 8 L of dry beans**, not 12 L. 12 L dry would need roughly 25 to 30 L plus water, which does not
  fit the shelf with the machine around it. Soak 12 L as two batches, or ask for a bigger shelf and a redesign.
- **The kettle may not qualify.** Its element must measure 900 to 1050 W (see test procedure). Many 110 V
  kettles are 1200 W or more. If yours is outside, do not use it: get another donor or a new 1000 W plate.
- **One more donor to get** (you have only the kettle and fridge): a 110 V inlet valve from a scrapped
  top-load washer, NT$150 at most (no price on record). The parts total is NT$1,795 of the NT$1,800 budget.
- **Bought new:** the 5 V USB adapter (BSMI mark, 1 A or more) and the alarm buzzer, not taken from an old phone (reasons in `machine.json`).
- **The used valve is not certified for food contact.** It carried a washer's tap water. Flush and descale it
  (step 8). If your health inspector requires certified parts, buy a certified valve instead.
- **Bought new on purpose:** the two floats (reason in `machine.json`). Ask the seller to confirm food contact.
- **Mini-fridge:** not used. Nothing in it has been verified for this job.
- Prices are estimates and the shop links are searches, not quotes. Confirm before buying.

## Layout (415 x 310 x 250 mm)
- Pan (330 x 300 x 200) on the left, raised on feet about 40 mm so the heat plate fits under it.
- IP65 box on the right, upright (75 wide, 120 deep, 200 tall), bolted to the pan's side wall near the top
  (above the high-float level, sealed), cable glands facing down.
- SSR inside the box, its base plate against the heatsink through a cut-out in the box's **rear end face**
  (seal the cut-out). Heatsink outside, pointing back, under a vented finger guard, above any splash line.
  It does not fit on the box's side face: that would be about 455 mm wide.
- Fill valve and needle valve behind the heatsink, on the pan's side wall. Standpipe drain goes to the floor drain.
- `mechanical/soak_bath_envelope_assembly.step` shows this layout as **plain boxes**, to check space only. It is
  not fabrication CAD: the kettle plate (assumed 150 x 150 x 30), valves and heatsink must be measured before
  drilling. It leaves out tubes, cord, glands, the finger guard and the parts inside the pan and box.
- **Check on the shelf:** the fill spout's air gap (step 9) is above the lid, and the shelf leaves only 10 mm
  over the 250 mm lid. If the spout and its bend do not fit, do not lower it into the pan: ask a plumber for a
  backflow preventer (not in the parts list).
## Mechanical
1. Cut the floor out of the kettle (the steel disc with the element bonded under it). Keep the element,
   its terminals, thermostat and thermal fuse intact. Dress the edge flat.
2. Clamp the disc flat under the centre of the pan floor with thermal paste and a stainless backing bar.
   No gap. Do not drill through the pan floor inside the disc area.
3. Keep the thermostat and fuse pressed to the disc where the kettle had them.
4. Cover the underside with a drip-proof metal shield, earthed. The terminals must not be reachable or splashable.
5. Standpipe through a bulkhead fitting: **lip 150 mm** above the inside floor (75%). Bore at least 12 mm,
   with a strainer so beans cannot block it.
6. Low float at **100 mm** (50%), high float at **176 mm** (88%), each inside a perforated guard. Turn each
   float so its contact is **closed (conducting) in the normal state** and opens at the trip level
   (low float opens when water falls to 100 mm, high float opens when water rises to 176 mm).
7. LM35 probe mid-depth, on the side away from the fill inlet, in the strainer guard. Never on the floor over the plate.
8. Before fitting the washer valve: clean its inlet screen, soak the water side in citric acid (about 5%,
   30 minutes, coil and terminals kept dry), then run clean water through it for 5 minutes. Discard a cracked
   valve. Plumb it as tap -> washer valve -> needle valve -> spout. On a two-coil valve use one coil and cap
   the other inlet.
9. Fit the fill inlet with an air gap above the 200 mm rim, so dirty water cannot siphon into the supply.
10. Fix the buzzer inside the box with its sound port over a few small holes in the bottom face, with thin
    polyester film between buzzer and holes, sealed round the edge, to keep steam out.

## Mains wiring (1.25 mm2 or heavier for heater and earth)
`wall -> ground-fault plug -> cord -> 10 A fuse (on L) -> then three branches:`
- **Heater:** L -> SSR-25DA load terminals -> kettle thermal fuse -> thermostat -> element -> N.
- **Fill valve:** L -> relay COM, relay NO -> valve -> N. The relay is the SRD-05VDC-SL-C-MODULE (5 V, high-level
  trigger, driven from D6). Its contacts carry 110 V: keep its screw terminals and traces with the mains wiring.
- **5 V adapter:** L and N -> a socket inside an enclosed, splash-proof position for the USB adapter's plug.
- **Earth:** pan, bottom shield, SSR heatsink, to cord earth.

## Low-voltage wiring (keep apart from mains, 10 mm or more)
| Uno pin | Connects to |
|---|---|
| 5V, GND | 5 V adapter output, through its USB cable (add 470 uF across it). Do not power from a computer's USB and the adapter at once |
| D5 | SSR input (+). SSR input (-) goes to the **D2 node** |
| D2 node | SSR input (-), 4.7 k to 5 V, and one low-float wire. Other low-float wire to GND |
| D3 | high-float wire, 10 k to 5 V. Other high-float wire to GND |
| D6 | relay module IN (VCC 5 V, GND) |
| D7 | 1 k to the base of Q1 (buzzer driver below) |
| A0 | MCP6002 output; 100 k from A0 to GND |

The low float is in the heater's drive path, so low water stops the heater even if the program hangs.
A broken float wire reads as the fault, not as normal.

**Probe amplifier:** LM35 to 5 V and GND, its output through 75 ohm with 1 uF to GND, then into MCP6002
(+). Feedback 30 k output to (-), 10 k (-) to GND: gain 4, 40 mV per C. 100 nF across the MCP6002 supply.

**Buzzer driver:**
- Q1 (2N2222) base: 1 k to D7, and 10 k to GND. Emitter to GND.
- 5 V -> buzzer (+). Buzzer (-) -> Q1 collector. 1N4148 across the buzzer, cathode on the 5 V side.
- The unused half of the MCP6002: (+) to GND, (-) tied to its own output.

The buzzer sounds while D7 is high.

## First power-up
1. Flash `firmware/soak/soak.ino` (board: Arduino Uno) over USB with the machine unplugged from the wall.
2. Do the dry and low-voltage tests in `test_procedure.md` before connecting the heater.
3. **Fill the pan by hand to the standpipe lip before plugging in.** An empty pan locks out at once.
4. Load beans before plugging in. Adding a cold load during a run can trip the no-heat lockout.
5. Open the supply tap and set the needle valve to 0.4 L/min (400 mL in 60 s at the outlet).
6. A steady alarm tone means a lockout or a high-water fill cut. Unplug, find the cause, plug in again. Never bypass a float, fuse or thermostat.
7. Heating from cold water takes a long time (about 30 minutes from 25 C); fill with warm water to start sooner.
