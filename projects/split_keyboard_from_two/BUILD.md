# Building it

Nothing here has been built yet. Do the three tests first: each can end the job before anything is cut.

## Parts

| Part | Number | Note |
|---|---|---|
| Used full-size ANSI keyboard with contact switches | 2, the same model | Cooler Master CK350, NT$190 used on Ruten (22 Dec 2026). Only one was seen for sale; buy one, test it, then look for the second |
| Pro Micro, ATmega32U4, **5 V / 16 MHz** | 2 | not the 3.3 V version |
| Telephone handset cord, 4 wires, and 2 matching sockets | 1 set | 4P4C |
| Diodes 1N4148 | about 80, only if the board has none | one at each switch |
| Thin insulated wire (30 AWG), solder, flux, polyimide tape | | |
| Acrylic or ABS sheet, 2 mm | about 50 x 140 mm, 3 pieces | closes the cut sides |
| M2 or M3 screws, nuts and standoffs | about 12 | where the cut removes the case's own screw posts |

## Test 1: open one keyboard (NT$190)

Unplug it. Take off the caps with a puller, and take the long Space bar off together with its wire.

- **Go on:** a stiff green or black circuit board, metal-contact switches soldered to it, and about 5 mm of room under or behind the board for a Pro Micro.
- **Stop:** printed plastic film, or optical switches.

## Test 2: find the matrix with a meter, before cutting

The program expects 6 rows and 7 (left) or 8 (right) columns in the keyboard's visible order. **A factory board is almost certainly wired in another order.** So:

1. Set the meter to continuity. Number the tracks that leave the old controller chip: these are the rows and columns.
2. For each key you will keep, write down its two tracks:

   | Key | Track on one leg | Track on the other leg (after the diode) | Do both still reach the controller's side after the cut? |
   |---|---|---|---|
   | Esc | | | |

3. In diode mode, find which way the diodes point. The program pulls a **row** low and reads the columns, so current runs from the column to the row: the stripe (cathode) is on the row's side. If yours point the other way, call the rows columns and the columns rows.
4. Mark the cut: **11.0 mm to the right of the Space switch's centre** on the keyboard you keep the left of, and **11.0 mm to the left of it** on the one you keep the right of. That leaves about 2.5 mm between the saw and the nearest switch body.
5. Every track that crosses the mark needs a wire across to what is left of it.

- **Go on:** each half needs 16 tracks or fewer (a Pro Micro has 16 pins free beside the cord's two), and few of them need a wire.
- **Otherwise:** ignore the factory tracks and wire the kept switches by hand as 6 rows and 7 or 8 columns. It is slower and always works; then the program needs no change.

If you use the factory tracks, `LEFT_KEYS`, `RIGHT_KEYS`, `ROWS`, `COLS`, and `ROW` and `COL` in each sketch have to be rewritten from your table. Ask HS to do it from the table.

## Test 3: one controller on the uncut board

Desolder the old controller chip. Left in place without power it pulls the tracks and gives false keys; its empty pads are good places to solder to. Wire one Pro Micro to two rows and three columns and flash the left sketch.

- **Go on:** each of those keys types once, and nothing types by itself.
- **Stop:** anything else. Find out why before cutting.

## Wiring

| Pro Micro pin | Left half | Right half |
|---|---|---|
| 2, 3, 4, 5, 6, 7 | rows 1 to 6, top to bottom | the same |
| 8, 9, 10, 14, 15, 16, A0 | columns 1 to 7 | columns 1 to 7 |
| A1 | not used | column 8 |
| VCC | cord wire 1 | cord wire 1 |
| GND | cord wire 2 | cord wire 2 |
| RX (0) | cord wire 3 | not used |
| TX (1) | not used | cord wire 3 |

**Handset cords usually swap the order of their wires from one end to the other.** Meter the cord with both sockets fitted, and connect by what the meter says, not by position or colour. Before the right Pro Micro is connected, check with the left one plugged in to USB that 5 V and ground arrive on the right pins. Reversed, they destroy it.

- Never plug USB into both halves while the cord joins them.
- Unplug USB before pulling the cord.

## Flash both boards before closing anything

Arduino IDE, board "Arduino Leonardo" (a 5 V Pro Micro answers to it). `firmware/left` goes on the left one, `firmware/right` on the right one. Test every key again with the halves open.

## Cut and close

1. Take out the board and the plate. Unsolder the switches the saw would pass through. Wear eye protection and a dust mask: circuit-board dust is glass.
2. Cut the board, plate and case along the marks with a fine hacksaw. File the edges, brush off every chip, and check with the meter that no two neighbouring tracks touch at the cut.
3. Fit standoffs where the cut took away screw posts. Put the Pro Micro on polyimide tape with its USB socket at an opening in the back.
4. Cut the acrylic to the open sides (one on the left half; two on the right, which also loses the arrow and number keys) and screw it to the standoffs. Leave a hole for the cord's socket, and tie the cord so that a pull does not reach the solder.
5. Each thumb gets a small spare cap on its Space switch in place of the long bar.

## Before daily use

Type every key; hold ten at once; pull out the cord while holding a key on the right and check that it lets go.
