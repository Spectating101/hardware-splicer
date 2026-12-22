# A split keyboard from two old keyboards

Two full-size keyboards, one straight cut in each. The left half of one and the right half of the other are kept; a key the saw
destroys on one half survives on the other, so nothing has to be reconnected across a cut. Each half gets a Pro Micro
(ATmega32U4); the right one sends its state down a 4-wire telephone handset cord and the left one is the USB keyboard.

| File | What it does |
|---|---|
| `layout.py` | where to cut, which keys stay on which half, how close the saw comes to a switch |
| `donors.py` | five of the cheapest used keyboards on Ruten (22 Dec 2026), which are usable and which pairs work |
| `firmware/` | both sketches and the shared `split_core.h` (copied into each sketch folder, as the Arduino tools need) |
| `test_core.cpp` | both halves with bouncing contacts and a cable that is garbled or pulled out: `g++ -std=c++17 -O2 test_core.cpp` |
| `model.py` | the 3D model (CadQuery) |

**Checked:** the cut loses no key of the standard main block; the logic passes its ten tests; both sketches compile for the
ATmega32U4. **Not checked:** nothing has been opened, cut or built. The pin scanning and USB have not run on a simulated or real chip,
since HS does not simulate a message cable between two controllers. The inside of each donor (stiff board, a diode for every
switch, which copper a cut breaks) and the model's inside heights must come from a real keyboard.
