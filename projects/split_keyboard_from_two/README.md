# A split keyboard from two old keyboards

Two full-size keyboards, one straight cut in each. The left half of one and the right half of the other are kept; a key the saw
destroys on one half survives on the other. Tracks that cross the cut may still have to be joined by wire: see `BUILD.md`. Each half gets a Pro Micro
(ATmega32U4); the right one sends its state down a 4-wire telephone handset cord and the left one is the USB keyboard.

| File | What it does |
|---|---|
| [`BUILD.md`](BUILD.md) | parts, wiring, the three tests to do before cutting, and the build |
| `layout.py` | where to cut, which keys stay on which half, how close the saw comes to a switch |
| `donors.py` | five of the cheapest used keyboards on Ruten (22 Dec 2026), which are usable and which pairs work |
| `firmware/` | both sketches and the shared `split_core.h` (copied into each sketch folder, as the Arduino tools need) |
| `test_core.cpp` | both halves with bouncing contacts and a cable that is garbled or pulled out: `g++ -std=c++17 -O2 test_core.cpp` |
| `whole.py` | both sketches on two simulated chips with every key, the cable and USB, by HS's behaviour checks; and eleven copies broken on purpose |
| `model.py` | the 3D model (CadQuery) |

**Checked:** the cut loses no key of the standard main block; the logic passes its ten tests; both sketches run whole on simulated
ATmega32U4s (`whole.py`, recorded in `docs/status/generated/split-keyboard-whole-20261223/`): each of the 74 keys that send
something sends itself once with bouncing contacts, ten held at once all register with no others, Shift on the left makes a right-hand letter a capital, and with the
cable out no key stays down. **Not checked:** nothing has been opened, cut or built, and no real computer has read it; the Fn layer has run only in `test_core.cpp`. The inside of each donor (stiff board, a diode for every
switch, which copper a cut breaks) and the model's inside heights must come from a real keyboard.
