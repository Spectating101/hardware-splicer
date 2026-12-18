# First-unit bench tests

Use clean water, a multimeter, a measuring jug, a kitchen scale and a stopwatch. Stop at the first failure.

## A. Pump pickup (before buying anything else)

| ID | Test | Pass |
|---|---|---|
| PICKUP-AQPUMP-12V-SUB-V_NOM | Read the donor pump's label | Rated 12 V DC (not USB/5 V, never mains) |
| PICKUP-AQPUMP-12V-SUB-I_DRAW_A | Run at 12.0 V submerged, open outlet, meter in series | 0.40 to 0.65 A |
| FT-AQPUMP-VOLT | Run on 12.0 V for 2 min | Runs steadily, no leak, smell or heating |
| FT-AQPUMP-DRAW | Current under water with the outlet raised 1 m | Within 0.40 to 0.65 A; record it |
| A1 | Stand a clear hose vertically on the outlet and note where the water stops | At least 3.5 m above the water (design figure 4.0 m) |
| A2 | Free flow at outlet level into the jug | At least 4 L/min (design figure 5 L/min) |

A pump that fails any of these is not used. Try another donor, or buy a 12 V pump with the same figures.
The owner's bilge pump fails the current limit (2 A or more) and is not used.

## B. Electrical and fluid

| ID | Test | Pass |
|---|---|---|
| B1 | Buck output, no load and with a 10 ohm 25 W resistor, supplied at 16.8 V and 12.4 V | 11.4 to 12.6 V in all four cases (set 12.05 V) |
| B2 | Uno powered, nothing pressed | Pump and all valves off, also during reset and upload |
| B3 | Each valve on 12 V, inlet fed by only 0.2 m of water head | Opens and passes water; closes without dripping. Coil power 5.3 W or less |
| B4 | Each level switch with its bottle on the scale | LED/input turns on at 248 g of water, accepted 240 to 255 g; off when empty |
| B5 | Pump current through A0 (voltage across the 1 ohm resistor): wet with a valve open, all valves shut, and dry (10 s at most) | Wet 0.40 to 0.65 A; dry under 50 % of wet. Put the wet value in `NOMINAL_MA` in the sketch |
| B6 | Delivered flow, pump 1 m below the bottle inlets, full 3.5 m hose | 0.8 to 2.5 L/min through each valve |
| B7 | Supply current at 12 V while pumping with one valve open | Total 13.4 W or less |

## C. Complete machine

| ID | Test | Pass |
|---|---|---|
| C1 | Three runs with all bottles empty | Fill order 1, 2, 3; each 240 to 260 mL; each within 60 s; pump off at the end |
| C2 | Partly clamp the hose (about 60 % flow), one run | Same as C1 |
| C3 | Lift the pump out of the water during bottle 2; return it after 30 s; press start | Pump stops within 10 s and stays off; restarts within 2 s of the press; bottle 2 completes |
| C4 | Unplug one level switch, run | Pump stops with a fast-blinking LED after 45 s on that bottle. The bottle overflows first, so do this over a tray with electronics covered |
| C5 | Weigh the whole unit with pump, hose and cable, bottles empty | Under 2000 g |
| C6 | Measure the closed box outside | Within 250 x 200 x 180 mm |
| C7 | Run time: cycle continuously (or an equal 13.4 W load) from a full pack until the BMS cuts off | At least 6 h |
| C8 | 30 min of operation in shade at about 36 C with the lid closed | Cell surface under 60 C, regulator under 85 C |
