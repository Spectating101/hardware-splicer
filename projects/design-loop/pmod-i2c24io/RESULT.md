# Design loop, fifth board: 24-bit I2C IO expander Pmod, 12-13 December 2026

Brief in `brief.md` (from the README only), design in `design.json`, the designer's account in `design_notes.md`.
65 parts on 60 x 20.3 mm, two layers: a TCA6424A, 24 red 0402 LEDs each with a 680 Ω resistor, two 1x12 IO headers,
two 2-position DIP switches (I2C pull-ups, address), three test points, a Pmod Type-6 plug and a chaining socket.

| Step | Result |
|---|---|
| Design JSON, circuit and positions in one job | Claude Sonnet 5.5 through the API (agy quota was used up), four rounds, US$1.08. Every round failed on an HS bug, not on the design: when supply and ground sit on neighbouring pins of one connector, the two power-flag stubs overlapped and KiCad read them back as one net. Fixed in HS; the fourth round's design then passed with no hand fixes. About US$0.33 went on a first round that ran out of output tokens |
| Brief check, first draft | 13 met, 0 not met, 1 not tellable: the LED current total against the chip's limits. The designer quoted 200 mA through GND and 160 mA through VCCP from memory; TI's datasheet (SCPS193D, 6.1 Absolute Maximum Ratings) gives exactly those figures, against about 48 mA with all 24 LEDs lit. Met |
| Review gate, first draft (settled) | 1 finding, "confirmed defect": INT and RESET are the wrong way round on both Pmod connectors. Real: Digilent's Pmod Interface Specification 1.3.1, section 5.5, Type 6, gives pin 1 NC/INT and pin 2 NC/RESET. The brief's table, copied from the reference README, has Reset on pin 1, and so does the reference board's netlist. The gate raised it without seeing either |
| First builds | Routing failed. FreeRouting timed out at 600 s twice, once with the CPU to itself; run directly it made 48 passes and never got below 17 unrouted connections. A timeout ended the whole build instead of passing the board on to the next router (HS bug, fixed: KiCadRoutingTools then left 349 DRC errors and Copper 11 unrouted connections) |
| Pin fix | Hand edit: INT on pin 1 and RESET on pin 2 of J1 and J2 |
| Layout revision by the designer | Sonnet 5.5 through the API, three rounds, US$0.81 (the first round again ran out of output tokens). It moved each resistor and LED beside the header pin carrying its IO, with a clear lane between the two rows |
| Final build | FreeRouting 43 DRC errors, KiCadRoutingTools 161, Copper clean: 0 errors, 0 unconnected, 116 warnings (60 footprints differing from KiCad 10's library after the upgrade, 56 silkscreen). Fabrication files written from Copper's board (see below) |
| Brief check, final | 18 met, 4 not met, 2 not tellable. All four "not met" rows are the pin swap: the brief's table says pin 1 is Reset, and the designer's notes said so too until the swap was recorded at their end |
| Review gate, final (settled) | 0 findings |

Design-loop API spend on this board: US$1.89 (ledger `api_spend.jsonl`).

## Two HS bugs this board found in the build itself

- A FreeRouting timeout raised out of the pipeline, so KiCadRoutingTools and Copper never ran. It now counts as a
  failed attempt and hands the placement on; a stage that no router finishes reports `ok: false` with
  `router_error` instead of raising.
- When Copper was the router that finished, the fabrication stage still exported `<name>.kicad_pcb`, the KiCad 9 board
  FreeRouting had left with DRC errors, and the build reported success. Fabrication files now come from Copper's board
  through KiCad 10's kicad-cli in its container; the schematic exports stay on KiCad 9. The KiCad 10 container has no
  3D models, so `preview.png` shows bare pads.

KiCad 10's DRC could not run schematic parity on Copper's board (it could not read the schematic's netlist). Checked
instead by script: all 188 net endpoints in `design.json` sit on the same net on Copper's board, and the only other
netted pads are the two unused switch contacts.

## Against the real board

The reference (fm4dd/pmod-i2c24io at 176afafd, Type-6 variant, 89 parts) and the design agree on the chip, the
negative-logic LEDs, the switched 4.7 k pull-ups, the 10 k reset and interrupt pull-ups, the address switch, the
pass-through socket, the three test points and the outline. Differences:

- The real board has a 100 k resistor from each IO pin to 3.3 V, in parallel with the LED branch. TI's datasheet shows
  exactly this (9.1.1.1, Figure 9-2): with an LED to VCC, an IO that is off sits about 1.2 V below VCC, which adds standby
  current (the datasheet's ΔICCP is up to 60 µA per input at 0.6 V below VCCP) and leaves an undriven input between the logic thresholds. The design has
  none. Neither the brief check nor the review gate raised it.
- The real board's IO header carries 3.3 V and ground beside the 24 IO; the design's two headers carry IO only.
- 470 Ω LED resistors (about 2.8 mA) against 680 Ω (about 1.9 mA); one 3-way DIP switch against two 2-way; three
  decoupling capacitors against two. Choices the brief left open.
- The address switch works the other way round (pull-up with switch to ground against pull-down with switch to 3.3 V);
  the design's table follows TI's Table 8-3 (ADDR low = 0x22).

## The 65% fill limit

This board was the trial of the courtyard fill limit raised from 45% to 65%. At 59% fill, none of the three routers
finished the first layout; after the designer opened lanes, at about the same fill, Copper routed it clean and FreeRouting still did
not. The fill figure alone does not tell routable from unroutable; the layout does.

## Note on the settled verdict

The gate's "confirmed defect" stood on a verified TI quote about the INT and RESET pins, while the two quotes giving
the Pmod pin order were unverified (Wikipedia refused the fetch; Analog Devices' page did not contain the quoted
text). HS's entailment check reported the pin order as an open link. That is HS's documented rule (open links are
reported, not used to overturn a verdict). Here the open link was true: Digilent's specification, downloaded
afterwards, confirms it.

## Not a board to fabricate as is

- The 100 k IO pull-ups the datasheet recommends are missing.
- The Pmod pin order now follows Digilent's specification, not the reference board; a host wired like the reference
  board would see them swapped.
- 56 silkscreen warnings; manufacturer part numbers are the designer's, unchecked.
