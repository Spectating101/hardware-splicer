# Building it

Nothing here has been built yet. Do the three tests first: each can end the job before anything is cut.

## Parts

| Part | Number | Note |
|---|---|---|
| Used full-size ANSI keyboard with contact switches | 2, the same model | Cooler Master CK350. Buy **one** first, about NT$250 delivered: see below |
| Pro Micro, ATmega32U4, **5 V / 16 MHz** | 2 | not the 3.3 V version |
| Telephone handset cord, 4 wires, and a matching socket | 1 of each | 4P4C. The socket goes on the left half; the right half's end is wired in for good |
| Diodes 1N4148 | about 80, only if the board has none | one at each switch |
| Thin insulated wire (30 AWG), solder, flux, polyimide tape | | |
| Aluminium angle, 25 x 25 x 1.5 mm | 3 pieces of 140 mm | closes the cut sides |
| M3 x 8 screws, nuts and washers; small L-brackets with M2 screws | 9; 3 | three screws and one bracket for each angle |
| Stick-on rubber feet, 3 mm or thicker | 6 | the cuts remove most of the keyboard's own |
| Saw blade, 32 teeth per inch; masking tape; two straight wood strips; clamps | | |

## Which keyboard to buy (listings opened 24 Dec 2026)

Buy the first one below by itself, open it, and buy the second only if it passes Test 1. The two together cost about **NT$740 delivered**.

| | Price | Condition, as the seller says |
|---|---|---|
| **First:** [Ruten 22649336068616](https://www.ruten.com.tw/item/22649336068616/) | NT$190 + 60 shipping | for parts, cable broken (the old cable and controller are not used) |
| **Second:** [Carousell 1467772157](https://tw.carousell.com/p/1467772157) | NT$490, postage included | works, little used |
| If the second is gone: [Carousell 1480182465](https://tw.carousell.com/p/1480182465) | NT$500 + 60 | lightly used |

No picture of a CK350's inside was found. What is known, and what is not:

- **Stated by reviews:** contact switches ([TechBroll](https://techbroll.com/2019/07/cooler-master-ck350-mechanical-keyboard-review.html), [Pokde](https://pokde.net/review/cooler-master-ck350-review)), every key registers at once, one lamp in each switch.
- **Seen in photos:** the brushed aluminium top is the switch plate, and it is screwed down from above, under the caps ([photo](https://techbroll.com/wp-content/uploads/2019/07/DSC05316.jpg)). One screw is about 17 mm left of the Space switch's centre. That is only about 6 mm (give or take 3) from the right half's cut: look before sawing.
- **Estimated:** a stiff board with a diode at each switch. Room under the board is about 8 mm near the back and 6 mm at 60 mm from it, but only 3 to 5 mm further forward, so the Pro Micro goes in the rear 60 mm, without pin headers.
- **Unknown until opened:** one copper layer or two, where the controller is, whether lamps and keys share tracks, and how many tracks the cut breaks.

If it opens badly, the fallback is the 87-key Rapoo V500 alloy, whose inside is [documented](https://post.smzdm.com/p/a876qv7/); expect to add diodes.

## Test 1: open one keyboard (about NT$250)

Unplug it. Take off the caps with a puller, and take the long Space bar off together with its wire.

- **Go on:** a stiff green or black circuit board, metal-contact switches soldered to it, and at least 6 mm of room under the board, 20 to 55 mm from the back, for a Pro Micro.
- **Stop:** printed plastic film, or optical switches.
- **Many short black or white printed bridges on the back** mean one copper layer. The cut will then break more tracks, so expect to wire by hand.

## Test 2: let the finder read the matrix, before cutting

Nobody has a drawing of the donor's tracks, and you do not need one. `firmware/finder` asks you to press each key, one at a time, works out which
two tracks the key joins and which way its diode points, and prints the finished table for the keyboard. Which wire goes to which pin does not matter.

1. Mark the cut: **11.0 mm to the right of the Space switch's centre** on the keyboard you keep the left of, and **11.0 mm to the left of it** on the
   one you keep the right of. That leaves about 2.5 mm between the saw and the nearest switch body.
2. Unplug the keyboard and desolder the old controller chip. Left in place without power it pulls the tracks and gives false keys.
3. Flash `firmware/finder` on a Pro Micro, then unplug it. **Always unplug before soldering**: the finder remembers what it has found.
4. On the side you will **keep**, choose five or six keys spread over the half (for example Esc, 4, W, G, Z and Space). Solder a thin wire to both
   legs of each, and the other ends to any pins of the Pro Micro. Leave pin **RX (0)** empty on the left half and **TX (1)** on the right: the cord needs it.
   These wires stay for good, so lay them where the case can close.
5. Plug in USB and open the serial monitor. For the right half type `right`. Press each key it asks for. If nothing happens, type `skip`.
6. At the end it lists the keys it did not find and the pins nothing uses. Unplug, run a wire from such a pin to a leg of one of those keys, plug in
   again, and it asks for the missing ones. Repeat until it says **READY**.
7. Copy the table it prints over the whole of `firmware/left/wires.h` or `firmware/right/wires.h`.

What it may say on the way:

| It says | Do this |
|---|---|
| pins 3 and 9 are joined, and no key should be down | both wires are on one track: take one off. If not, there is a short, or lamps share the tracks: then wire by hand |
| that is what Esc gave | you pressed Esc again: press the key it asks for |
| the same two pins | you pressed one key for another: type the name of either to do it again. If it stays, two tracks touch |
| no diode | fit a 1N4148 at that switch, then type the key's name |
| do not all point the same way | one diode is in backwards: turn it, then type the key's name |

- **Go on:** it says READY. A half can have **17 tracks**: a Pro Micro has 18 pins and the cord takes one.
- **A half needs 18 or more:** give up the track with the fewest keys (at 18 the finder names it). Lift those switches' legs off it and wire each to
  another track, so that no two keys share the same pair, then type their names: the finder says if a choice was wrong.
- **It never gets there:** ignore the factory tracks and wire the kept switches by hand, as in the table below. It is slower and always works; the
  `wires.h` files that come with the project are for exactly that.

## Test 3: type with it, still before cutting

Flash `firmware/left` with the finder's table on the same Pro Micro, without moving a wire, and open a text editor.

- **Go on:** each key of the left half types once, and nothing types by itself.
- **Stop:** anything else. Flash the finder again (it still remembers) and type `table`, or the name of the key that is wrong.

If the sketch does not compile, read the first red line: it says what is wrong with the table. The right half has no USB keyboard of its own; the
finder's READY is its test until both halves are joined.

## Wiring

**With the finder's table** the tracks stay where you soldered them; only the last four rows below apply. **Wired by hand**, all of them do,
with a diode at each switch, its stripe towards the row.

| Pro Micro pin | Left half | Right half |
|---|---|---|
| 2, 3, 4, 5, 6, 7 | rows 1 to 6, top to bottom | the same |
| 8, 9, 10, 14, 15, 16, A0 | columns 1 to 7 | columns 1 to 7 |
| A1 | not used | column 8 |
| VCC | cord wire 1 | cord wire 1 |
| GND | cord wire 2 | cord wire 2 |
| RX (0) | cord wire 3 | free for a track |
| TX (1) | free for a track | cord wire 3 |

**Handset cords usually swap the order of their wires from one end to the other.** Meter the cord from the socket to the bare wires at the other end, and connect by what the meter says, not by position or colour. Before the right Pro Micro is connected, check with the left one plugged in to USB that 5 V and ground arrive on the right pins. Reversed, they destroy it.

- Never plug USB into both halves while the cord joins them.
- Unplug USB before pulling the cord.

## Flash both boards before closing anything

Arduino IDE, board "Arduino Leonardo" (a 5 V Pro Micro answers to it). `firmware/left` goes on the left one, `firmware/right` on the right one. Test every key again with the halves open.

## Cut

The method is put together from what others report; it has not been tried on this keyboard. Sawing a keyboard by hand has been done:
[video](https://www.youtube.com/watch?v=8VDWwFVJIfA), [notes](https://nomolk.hatenablog.com/entry/2025/03/29/124129). He then spent three days on one bad joint, so test as you go.

1. Photograph both sides. Unsolder every switch and lamp within 5 mm of the line. Take off the Space bar's wire and its holders.
2. Lift plate and board out of the case together and **leave them soldered to each other**: the plate keeps the board from bending.
3. Put masking tape on both faces and draw the line. Clamp between two straight wood strips close to it, with the side you keep fully supported.
4. Wear eye protection and a dust mask (circuit-board dust is glass) and run a vacuum beside the cut. Saw with long, light strokes at a shallow angle, and hold
   the waste side for the last 10 mm. Do not score and snap it: that bends the board and cracks parts.
5. File along the edge, never outwards, or the copper lifts. Clean with alcohol and a brush, then check with the meter that no two neighbouring tracks touch.
6. Saw the plastic case separately, just outside the line, and file it to fit.
7. **Run the finder again on each half**: flash `firmware/finder` and type `cut`. It asks for every key once more; type `skip` for one that does nothing.
   For each key the saw cut off it names the two pins it was on, and a key that still works on each. Hold the meter from the dead key's legs to
   those keys' legs: the track that does not beep needs a wire across. Unplug, solder, plug in, type `go`, until it says READY. Copy its table again
   and flash the half's own sketch.
8. Seal the edge with clear nail varnish.

## Close

One aluminium angle for each cut side: one on the left half, two on the right (which also loses the arrow and number keys). Sizes marked * are estimated from photos.

1. Trace the real sawn edge of the case onto card, and cut the upright side of the angle to it (about 21 mm high at the back, 14 mm at the front*).
2. Trim the other side to 15 mm. It goes under the case floor, held by three M3 screws about 8 mm in from the cut. Move them if they meet a rib or the cable groove.
3. Tie the plate to the angle with one small L-bracket between the F row and the number row, about 6 mm in from the cut.
4. Cover the inside of the angle with polyimide tape and keep the board's edge 1 mm back from it. Check with the meter that it touches no track, 5 V or ground.
5. Put the Pro Micro under the board on tape, 20 to 55 mm from the back*, with its USB socket through a hole in the angle: a cable groove runs along the back. Fix its far end with
   epoxy; tape alone lets the socket push in.
6. The cord's socket is about 13 mm high and does not fit under the board. On the left half it goes beside F4, where the cut leaves space*. On the right half, solder the cord in and
   lead it out where the old cable came out. Tie it down inside so that a pull does not reach the solder.
7. Stick two rubber feet at the left half's cut side and four under the right half. Each thumb gets a small spare cap on its Space switch in place of the long bar.

## Before daily use

Type every key; hold ten at once; pull out the cord while holding a key on the right and check that it lets go.
