# A split keyboard from two old keyboards

Two full-size keyboards, one straight cut in each. The left half of one and the right half of the other are kept; a key the saw
destroys on one half survives on the other. Tracks that cross the cut may still have to be joined by wire: see `BUILD.md`. Each half gets a Pro Micro
(ATmega32U4); the right one sends its state down the donor's own USB cable, used as four plain wires, and the left one is the USB keyboard. The sawn
sides are closed with the finished ends of the cases that are thrown away.

| File | What it does |
|---|---|
| [`BUILD.md`](BUILD.md) | the guide: parts with prices, each step with a check and a way on, the first week |
| `drawings.py`, `pictures/` | the drawings in the guide, to scale from `layout.py` |
| `layout.py` | where to cut, which keys stay on which half, how close the saw comes to a switch |
| `donors.py` | six of the cheapest used keyboards on Ruten (22 and 24 Dec 2026), which are usable and which pairs work |
| `firmware/finder/` | run first: asks for each key and prints how the donor's tracks are wired, before the cut and again after it |
| `firmware/left/`, `firmware/right/` | the two halves. `wires.h` in each is the table of its wiring: the hand-wired one, until the finder's is pasted over it |
| `firmware/split_core.h`, `split_pins.h` | what the sketches share (copied into each sketch folder, as the Arduino tools need) |
| `test_core.cpp` | both halves with bouncing contacts and a bad cable, and the finder on 400 made-up keyboards: `g++ -std=c++17 -O2 test_core.cpp` |
| `whole.py` | the sketches on simulated chips with every key, the cable and USB, by HS's behaviour checks; copies broken on purpose; and two keyboards with scrambled tracks, read by the finder. Results in `proof.json` |
| `model.py` | the 3D model (CadQuery) |

**Checked, all in simulation:** the cut loses no key of the standard main block. `test_core.cpp` passes. The sketches run whole on simulated ATmega32U4s
(`proof.json`): each of the 74 keys that send something sends itself once with bouncing contacts, ten held at once all register with no others, Shift on
the left makes a right-hand letter a capital, and with the cable out no key stays down. The same holds for two keyboards with tracks in no order and
diodes either way, once each half has the table the finder printed for it.

**Not checked:** nothing has been opened, cut or built, and no real computer has read it; the Fn layer has run only in `test_core.cpp`. The simulator
cannot type into a chip's USB port, so where the finder is typed to, it listens on the other serial port there. It also knows no track capacitance, diode voltage or
leakage. The inside of each donor (stiff board, a diode for every switch, 17 tracks or fewer for a half, lamps on the same tracks) and the model's
inside heights must come from a real keyboard.
