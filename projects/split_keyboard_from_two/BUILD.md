# Building the split keyboard

24 December 2026. Nobody has built this yet, and nobody has published the inside of this keyboard. The program has typed every key on simulated chips. The places where only your hand can tell are marked **CHECK**, with what to do either way.

![the keyboard](pictures/split_keyboard.jpg)

**The idea.** Two old keyboards of the same model. From one you keep the left part, from the other the middle part, from H and N to Enter. The parts you throw away give the closed ends, the thumb caps and the joining cable, so nearly nothing new is bought.

| | |
|---|---|
| Keys | the whole main block, 34 on the left and 41 on the right, with a Space for each thumb: letters, numbers, F1 to F12. Arrows, Home, End, Page Up and Down, Delete are on **Fn** (the Menu key) with I J K L, U O P ; and Backspace |
| Left half | 148 x 140 mm |
| Right half | 168 x 140 mm |
| To the computer | one USB cable. No software. It does not type in BIOS screens: keep any other keyboard for those |

Allow six evenings (my estimate). Two of them come before the first cut, and each can stop the job cheaply.

---

## What to buy: about NT$1,320

The budget was NT$1,000. The second keyboard is what breaks it; see below how to save.

| What | How many | Search words | NT$ | Seen 24 December 2026 |
|---|---|---|---|---|
| **First keyboard:** Cooler Master CK350, for parts, cable broken | 1 | 酷碼 CK350 零件機 (parts unit) | 190 + 60 | [Ruten](https://www.ruten.com.tw/item/22649336068616/), asking price |
| **Second keyboard:** CK350, works | 1 | CK350 二手 (used) | 490, postage in | [Carousell](https://tw.carousell.com/p/1467772157), asking price. Another at 500: [Carousell](https://tw.carousell.com/p/1480182465) |
| Pro Micro, ATmega32U4, **5 V 16 MHz** | 2 | Pro Micro 5V 16MHz | 199 | [Ruten, diy_lab #2023](https://www.ruten.com.tw/item/show?21824210330208) |
| Thin wire, 30 AWG, 5 m | 1 | OK線 30AWG | 8 | [diy_lab #2212](https://www.ruten.com.tw/item/show?21937788961449) |
| Diodes 1N4148, 50 | 1 | 1N4148 | 10 | [diy_lab #90](https://www.ruten.com.tw/item/show?21402201092250). Only a reserve: the board should have its own |
| Delivery from diy_lab | 1 | | 65 | Free of extra cost if ordered with the test box |
| Epoxy glue, two parts | 1 | 環氧樹脂 AB膠 | 58 | [shop price](https://biggo.com.tw/s/%E7%92%B0%E6%B0%A7%E6%A8%B9%E8%84%82%20AB%E8%86%A0/) |
| Hacksaw blade, 32 teeth per inch | 1 | 鋼鋸條 32T | 45 | [shop price](https://biggo.com.tw/s/JTC%203745%20%E9%8B%B8%E6%A2%9D/) |

**You have already:** soldering iron, hot air, multimeter, solder, flux, wick, polyimide tape, heat-shrink sleeve, a micro-USB cable that carries data, alcohol, files, side cutters. **From around the house:** masking tape, clear nail varnish, two straight strips of wood, two clamps, a dust mask, glasses.

**Buy the first keyboard alone. Open it. Buy the second only when step 2 says go.**

**How to save**
- Wait for a second parts unit. One was sold for NT$199 this year. That brings all of it to about NT$1,090.
- Order the Pro Micros with other things from the same shop.
- Any CK350 that comes into the shop dead is as good as a working one: only switches, board and case are used.

**Why this keyboard.** Standard key places, metal-contact switches, a metal plate that keeps the board stiff, and always several on sale in Taiwan. A repair shop in Kaohsiung offers to [solder its switches](https://shopee.tw/product/16268730/4638312862), so they are soldered to a real circuit board. Not taken: the CK351 (light switches, no contacts), membrane boards (printed film cannot be cut), Razer and HyperX (odd bottom row, or a case of solid metal), and the many "87 keys, cable cut, hot-swap" at NT$304 to 399, which are one stock photo under eight seller names.

---

## Rules

1. **Before every solder joint: USB out.**
2. **Never plug USB into both halves** while the cable joins them.
3. Dust from circuit board is glass. Mask, glasses, vacuum cleaner beside the saw, wet cloth afterwards.
4. Measure from the middle of the **Space switch**. Never from the edge of the case.

---

## Step 1. Which part of which keyboard

![cut](pictures/cut.png)

Mark both keyboards with tape before you do anything else, so that they are never mixed up. **"L"** gives the left part, **"R"** the right part. Take L from the keyboard with the better-looking left side.

## Step 2. Open the first one

1. Pull off all caps. The long Space bar comes with its wire: push the wire out of its two holders.
2. Undo the screws in the metal plate. They sit between the switches. Lift plate and board out **together**; unplug the cable.
3. Look at the board from below.

**CHECK**
| You see | Do |
|---|---|
| A stiff board, two solder points at each switch | Go on. Buy the second keyboard |
| A tiny part with two or three legs beside each switch | Those are the diodes. Good |
| Many short bridges of wire or black print | Copper on one side only. It still works, but the cut breaks more tracks: count on step 7 taking two evenings |
| Printed film instead of a board, or no metal contacts | Stop. It is not a CK350, or it is a CK351. Sell it on |
| Less than 6 mm between board and case, 20 to 55 mm from the back | The Pro Micro does not fit there. Look for another place; under the wrist side of the front row there is only 3 to 5 mm |

**Take the old controller chip off** with hot air. Left on, it pulls at the tracks. If it is a black blob instead of a chip, cut every track that runs into it with a knife.

## Step 3. Let the program find out how the keys are wired

![finder](pictures/finder.png)

You need no drawing of the board. The program `firmware/finder` asks for each key and works out the rest.

1. Arduino program, board **"Arduino Leonardo"**. Load `firmware/finder` onto one Pro Micro, then unplug it.
2. Choose six keys far apart on the part you will **keep**: for the left Esc, 4, W, G, Z, Space. Solder one thin wire to each of the two points of each switch, and the other ends to any pins of the Pro Micro. **Left half: leave RX (0) free. Right half: leave TX (1) free.** The joining cable needs it. These wires stay for good; lay them flat.
3. Plug in, open the serial monitor. For the right half type `right`. Press the key it asks for. No answer: type `skip`.
4. At the end it names the keys it missed and the free pins. Unplug, one more wire from a free pin to one of those keys, plug in, go on. It remembers.
5. When it says **READY**, copy what it prints over the whole file `firmware/left/wires.h` or `firmware/right/wires.h`.

**CHECK**
| It says | Do |
|---|---|
| READY | Go on |
| pins 3 and 9 are joined, and no key should be down | Both wires are on one track: take one off. If **many** are joined: look for a row of equal tiny resistors beside the old chip and lift them with hot air |
| the same two pins | You pressed another key than asked. Type its name to do it again |
| no diode | Solder a 1N4148 at that switch, then type the key's name |
| do not all point the same way | One diode is the wrong way round |
| needs 18 pins | One too many. It names the track with the fewest keys: lift those switches' legs off it and wire each to another track |
| It never gets there | Use the table "Wired by hand" at the end. Slower, but always works |

## Step 4. Type with it, before any cut

Load `firmware/left` on the same Pro Micro, without moving a wire. Open a text editor.

**CHECK:** every key of the left part types once, and nothing types by itself. If not: load the finder again and type the name of the wrong key. **Do not saw before this works.** The right part has no USB keyboard of its own; READY is its test.

Do steps 2 and 3 with the second keyboard, for the right part.

## Step 5. Saw

A builder in Japan [sawed a keyboard in two by hand](https://nomolk.hatenablog.com/entry/2025/03/29/124129) and it types; he then looked for one bad joint for three days. So test after every step.

**Metal plate and board, still soldered together**
1. Unsolder every switch and lamp that the line touches. On L that is 7, H and N, with F5 and Y only a hair away; on R it is 6, T and G, with B close by. Take off the Space bar's holders, and every small part within 4 mm of the line.
2. Tape the Pro Micro down on the part you keep. Masking tape over **everything** you keep, both faces: a metal chip in a switch never comes out again. Draw the line on the tape: **L: 11.0 mm to the right of the middle of the Space switch. R: 11.0 mm to the left of it.** R gets a second line just right of Backspace, Enter and the right Ctrl, in the middle of the gap.
3. Clamp between two strips of wood, close to the line, the part you keep on the table. The front edge of the plate is folded down: start there.
4. Long light strokes, blade almost flat. Hold the waste for the last centimetre. **Never score and snap.**
5. File along the edge, never outwards. Brush with alcohol. Look with the phone's camera: no copper hair may touch its neighbour.
6. Clear nail varnish on the board's edge. Black marker on the bright edge of the plate.

**Plastic case**
7. Cut it **30 mm short** of the plate's line. The last 30 mm come from the waste, in step 8.

**CHECK**
| You see | Do |
|---|---|
| The nearest switch is still about 2.5 mm from the edge | Right |
| A switch was hit | Take one from the waste. Every key exists twice |
| The board's layers open like a book at the edge | Thin superglue in, press for a minute, file again |

## Step 6. Mend what the saw cut off

Load `firmware/finder` again and type `cut`. It asks for every key once more. For each dead one it names **the two pins it was on, and another key that still works on each.** Meter from the dead key's points to those keys' points: the pair that does not beep needs a wire across. Unplug, solder, plug in, type `go`, until READY.

Copy the new table, load `firmware/left` on L and `firmware/right` on R.

**CHECK:** L alone on USB types all its keys.

## Step 7. The joining cable

![cable](pictures/cable.png)

It is the keyboard's **own USB cable**: four real copper wires in one black sleeve. (Not a telephone cord: its wires are foil round a thread and do not take solder.)

1. Cut 60 cm from the good one. For a coil: wind it tight on a pencil-thick rod, tape the ends, hot air at 100 degrees from a hand's width away until warm all round, let it go cold on the rod. No two wires may beep afterwards. A straight cable does the same job.
2. Solder it to the two Pro Micros as drawn. Same colour, same pin on both sides, **except the white one: TX on the right goes to RX on the left.** Green stays free.
3. **Before the right Pro Micro is soldered on:** USB into the left one, meter on the loose ends. Red to black must say **+5 V**. The wrong way round kills the right one.

**CHECK:** both halves typed through, 34 keys and 41 keys. Hold ten at once. Then unsolder the white wire while a right key is held: it lets go by itself.

## Step 8. Close the ends with the keyboards' own ends

![ends](pictures/ends.png)

The saw leaves three open sides. The waste has the same three sides, finished, with their rubber feet. From photos the case looks the same from end to end; its inside ribs nobody has shown, so lay the pieces together before you glue.

1. From the waste of L cut the **right-hand 30 mm** of the case. From the waste of R the **left-hand 30 mm** and the **right-hand 30 mm**.
2. Take off with side cutters every post inside them that the board would hit.
3. Lay the half on glass, set the end piece against it. File until the joint is closed and the wall stands level with the edge of the plate.
4. Two strips of metal, 15 x 40 mm, cut from the waste plate: roughen, glue them **inside** across the joint with epoxy, one near the back, one near the front. Epoxy in the joint. Weight on it, leave it a day.
5. Scrape the outside flush with a blade, sand with 400, wipe with a black marker or a little trim restorer.
6. Pro Micro under the board, 20 to 55 mm from the back, on polyimide tape. Left: its USB socket through a filed hole in the back wall; its far end in epoxy, or the socket pushes in, and a drop of epoxy on both sides of the metal socket: these tear off easily. The cable goes in through a hole in the back wall of each half, 22 mm from the cut side, sleeve round it, a cable tie inside so that a pull never reaches the solder.
7. Plate and board in, screws in. A small piece of foam tape under the plate at the new ends stops it from ringing.

**CHECK**
| You see | Do |
|---|---|
| Both halves stand on four feet and do not rock | Good |
| An end piece breaks or does not fit | Close that side with an aluminium angle, 25 x 25 x 1.5 mm, cut to the traced edge. It looks more like a workshop, but it holds |
| Meter: plate or metal strips to 5 V or GND | must not beep. If it does, tape between them |

## Step 9. Caps

All caps go back. Each thumb gets a **1.25-wide cap from the waste** (its Menu, Win or Alt key: the same row, so the same height) on the Space switch, in place of the long bar. The two thumb caps are 24 mm wide: enough for a thumb, and nothing rattles any more.

The Menu key on the right is **Fn**. Mark it.

---

## The first week

| Day | Try | Good | If not |
|---|---|---|---|
| 1 | An hour of real text | no double letters, none missing | Double: that switch is worn, take one from the waste |
| 1 | Shift on the left with letters on the right, fast | capitals | the finder's table for the left half |
| 2 | Fn with I J K L in a terminal | arrows | Fn is the Menu key, second from the right end |
| 3 | Carry it | the joints stay closed | more epoxy inside, a third strip |
| 7 | Sleep and wake of the computer | types at once | another USB socket; no hub |

## Wired by hand

If the board's own tracks cannot be used: one thin wire along each row, one along each column, a 1N4148 at each switch with its stripe towards the row. The `wires.h` files that come with the project are for exactly this.

| Pro Micro pin | Left half | Right half |
|---|---|---|
| 2, 3, 4, 5, 6, 7 | rows 1 to 6, top to bottom | the same |
| 8, 9, 10, 14, 15, 16, A0 | columns 1 to 7 | columns 1 to 7 |
| A1 | not used | column 8 |
| RX (0) | the cable's white wire | free |
| TX (1) | free | the cable's white wire |

## What goes wrong, in one line each

- **A whole row or column is dead:** one wire between board and Pro Micro, or a track the saw cut.
- **Keys type by themselves:** a copper hair at the sawn edge. Brush, alcohol, look closer.
- **The right half is dead:** 5 V on the right Pro Micro? Then the white wire: TX right to RX left.
- **The computer does not see it:** the micro-USB cable carries only power. Take another.
- **The sketch does not compile:** read the first red line; it says what is wrong with the table.
