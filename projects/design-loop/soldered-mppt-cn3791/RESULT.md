# Design loop pilot: solar MPPT charger, 11 December 2026

One board, to see whether the loop is worth measuring on more. Brief in `brief.md` (from the product's README and product
page only), design in `design.json`, the designer's arithmetic in `design_notes.md`, render in `preview.png`.

## What ran

| Step | Who | Result |
|---|---|---|
| Brief | agent, from public pages | `brief.md` |
| Design JSON, first draft | Gemini Hydrogen (agy, account b), 4 lint rounds | circuit complete; one MOSFET symbol with pins the footprint lacks (fixed by hand); parts covered 60% of the board and could not be placed |
| Design JSON, revision | Hydrogen, 2 lint rounds, given the fill figure | smaller packages, 36% fill, lint clean |
| Build | `component_board_pipeline` | schematic parity and ERC clean, every part placed by HS, routed by FreeRouting on the first attempt, DRC 0 errors, schematic parity 0, fab files written |
| Review gate | `kicad_model_review.review_schematic(settle=True)` | 0 findings on the first draft and on the revision |
| Gate control | the same design with the series blocking diode removed | 1 finding, exactly that defect ("battery back-feeds VIN through Q1's body diode"), settled as "decide on the bench" |

Spend: about 1.6 M Hydrogen tokens on the flat subscription (two jobs, 12 and 7 minutes), three review runs on the
Claude subscription (24 s, 24 s and 227 s). No API credit.

## Against the real board

The reference is Soldered's CN3791 charger at 1f21d672, which HS reviewed in blind set 4.

| | Real board | This design |
|---|---|---|
| Topology | CN3791 buck, P-MOSFET, freewheel Schottky, inductor, sense resistor | the same |
| Reverse blocking diode | none: HS's review confirmed the battery back-feeds the panel input | fitted (D1) |
| MPPT setting | 300 k top, 75 k fixed bottom (6.0 V), three selectable parallel bottoms for 8.8, 11.9 and 18.1 V | 120 k top, 30 k fixed bottom (6.0 V), three selectable parallel bottoms for 9.0, 12.0 and 18.0 V |
| How it is selected | 4x2 pin header with a jumper | three solder jumpers |
| Charge current | 3 A (40 mOhm) | 2 A (60 mOhm) |
| Inductor | 47 uH | 22 uH |
| MOSFET | AOD4185, DPAK | first draft chose the same part; revision uses DMP4015SSS, SO-8, to fit |
| Compensation, gate capacitor | 120 Ohm + 220 nF, 100 nF VG to VCC | the same |
| Input protection | none | TVS on the panel input and on the battery |
| Connectors | spring terminals, JST, | screw terminals (the revision dropped the spring type the brief asks for), JST PH, 1x05 header |
| Power LED | yes | no |

## What this shows

- An agent with the brief, the datasheet and the lint loop produced a complete, correct-topology charger that matches the
  sold board's architecture and avoids the one real defect that board has.
- The review gate did its job in both directions on this board: silent on the design, and it raised the seeded defect.
  Its settled verdict on the seeded defect was weaker than on the real board ("decide on the bench" against
  "confirmed defect").
- The layout passes DRC but is not one to fabricate as is. HS's own warnings: the controller's capacitors sit 9 to 10 mm
  from its pins (HS's rule of thumb is 5 mm), one 2 A net has a 0.51 mm neck where 0.55 mm is wanted, and nothing checks
  the switching loop area. Placement for a switching converter needs more than connectivity.
- The brief was not fully met: screw terminals instead of spring terminals, and 2 A where the product lists 4 A maximum.
  Nothing in the loop checks a design against its brief.

## What the pilot fixed in HS

- A design can name its own symbol library (`symbol_libs`); the controller is not in KiCad's libraries.
- `design_lint` (tool `hs_lint_board_design`): wrong symbol, footprint and pin names answered with the real ones, symbol
  pins with no pad in the footprint, and board fill from the footprints' courtyards.
- The placer: a design with no fixed parts crashed it; large parts now go largest first; region hints written as the
  pipeline documents them were ignored; supply nets were never recognised under KiCad's `/NAME` form, so decoupling
  capacitors were never pulled to their IC on pipeline boards; and positions are written as exact hundredths of a
  millimetre, because pcbnew's `FromMM` truncates and the routing check then read the router's rewrite as a moved part.

## Open before scaling to the other four boards

1. A brief check: each stated requirement against the design, so a dropped requirement is reported.
2. Converter-aware placement (input capacitor, switch, diode and inductor as one tight group), or the layout stays a
   DRC-clean draft.
3. The first-draft fixes were made by hand; give the designer the pad-mismatch answer in the same loop (the lint now
   does) and measure how many rounds a board takes without help.
