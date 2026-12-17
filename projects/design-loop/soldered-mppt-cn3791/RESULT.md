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
| Connectors | spring terminals, JST | WAGO spring terminals (after the brief check sent the first revision's screw terminals back), JST PH, 1x05 header |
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

## After the pilot: brief check, and a placement experiment that did not pay

**Brief check (`brief_check`, tool `hs_check_design_brief`).** A model lists every requirement in the brief's own words
and judges it against the design; HS drops requirements whose words are not in the brief and parts not in the design.
On this design: 18 met, 3 not met, 3 not tellable, none dropped. The three not met are the ones found by hand:
screw terminals for the panel and for the battery where the brief asks for spring-lever terminals, and 2 A where the
product lists 4 A.

The two terminal rows were sent back to the designer as they stood. One round (2 minutes, 0.16 M tokens) replaced both
with WAGO 804-102 spring terminals; the design lints at 44% fill, builds DRC-clean on the first routing attempt, and
the re-run brief check reads 25 met, 2 not met, 1 not tellable. The two left are the brief's own loose ends, and the
real board shares both: 2 A against the product table's "4 A maximum" (the brief says to choose the current; the real
board is set to 3 A), and the 4.5 V bottom of the supply range against a lowest tracking point of 6 V (the real board's
is also 6.0 V). The second row was not raised on the first run: the check is a sampled model read, and its rows vary
between runs.

**Placement.** Three changes to the placer were tried on this board, each built and routed, measured by the farthest
two pads of each power node and the nearest capacitor to each controller supply pin (mm):

| Placer | SW | SW_FET | CSP | DRV | cap to VG / VIN / VBAT pin | route attempts |
|---|---|---|---|---|---|---|
| as merged in this branch | 22.4 | 6.1 | 11.6 | 17.0 | 9.0 / 9.6 / 5.8 | 1 |
| nets weighted by size and current, search centre weighted | 11.2 | 15.8 | 13.4 | 13.7 | 7.4 / 8.5 / 9.2 | 4 |
| the same, plus each large part's small parts placed with it | 22.0 | 6.2 | 15.0 | 19.1 | 6.7 / 6.8 / 4.1 | 1 |

No version is better overall; each moves the spread from one node to another. The changes were not kept. What was kept
is the measurement: the build now reports `power_net_span_mm` and a `power_loop_warnings` line for any current-carrying
node spread over more than 10 mm, so a poor power layout is stated rather than hidden behind a clean DRC. A greedy,
one-part-at-a-time placer does not make a converter layout; that needs either the designer's positions for the power
stage (`pcb_xy`) or a placer that treats a loop as one object.

## Open before scaling to the other four boards

1. Done: the brief check above. Feed its "not met" rows back to the designer as lint problems are.
2. Power-stage placement, as above. Until then a converter board from this loop is a DRC-clean draft.
3. The first-draft fixes were made by hand; give the designer the pad-mismatch answer in the same loop (the lint now
   does) and measure how many rounds a board takes without help.

## Layout by the designer (later on 11 December)

The placer changes above did not fix the power stage, so the designer was asked to fix positions itself: one job
(Hydrogen, 5 minutes, 0.43 M tokens, no hand fixes) added `pcb_xy` and `pcb_rot` to 19 parts (connectors, the
switching loop, the controller and its capacitors) and changed nothing else. The linter checks those positions for
overlap and the board edge (`design_lint.fixed_placement`); HS placed the remaining 14 parts around them.

| | HS placement | Designer's positions |
|---|---|---|
| Switch node spread | 25.1 mm | 7.0 mm |
| Sense node spread | 15.2 mm | 7.6 mm |
| Capacitor to controller pin 1 / 9 / 7 | 15.6 / 7.5 / 6.7 mm | 2.9 / 2.0 / 2.0 mm |
| Power-loop and decoupling warnings | 2 and 3 | 0 and 0 |
| Routing | clean, first attempt | clean, first attempt |
| DRC | 0 errors, 0 warnings | 0 errors, 7 silkscreen warnings (labels overlapping near the controller) |
| Narrow track on a 2 A net | 0.51 mm on two nets | 0.51 mm on one net (needs 0.55 mm) |

Still open: the one narrow track, the silkscreen overlaps, and nothing here checks the loop area or thermal copper,
so this is a better layout by HS's own measures, not a reviewed converter layout.

## Outside read (12 December)

An independent read by Gemini Hydrogen (web) raised four points; each was checked against the datasheets.

- **Switch FET runs hot at the top of the input range: holds, not fixed.** The revision's DMP4015SSS (SO-8) has Ciss
  4234 pF, Qgd 13.5 nC, 1.45 W at 88 C/W (Diodes DS35416). The CN3791 rates its driver at 40 ns into 2000 pF with a
  6.3 V swing. The reference board's AOD4185 (DPAK) has Ciss 2550 pF, Qgd 8.6 nC, 50 C/W. Estimated transition loss
  at 28 V, 2 A, 300 kHz with about 80 ns edges is 1.3 W, near the SO-8's limit in a 25 C room; at an 18 V panel about
  0.9 W. The loss figure is an estimate, not a measurement or simulation. A revision to the DPAK part was tried
  (Claude Sonnet 5.5 through the API, three rounds, US$0.35): it fits under HS's 45% courtyard limit only by replacing
  the battery's spring terminal with a screw terminal, which the brief rules out, so it was discarded. The designer
  had moved from DPAK to SO-8 for the same reason. Fixed below.
- **Surge diodes clamp above the chip's limits: true, and inherent.** CN3791 absolute maximum is 30 V on VCC and 6.5 V
  on BAT. A diode that stands off the 28 V working input cannot break down below 30 V, so the input diode protects the
  FET and capacitors more than the chip. The reference board fits no surge diodes.
- **JST polarity: false.** Pin 1 positive, pin 2 ground is the SparkFun convention, which is what the design has.
  There is no formal standard; Adafruit-style packs are reported to match.
- **Reverse battery: not in the brief.** Nothing protects against a reversed cell, on this design or the reference.

## The switch FET, checked and changed (12 December)

HS now estimates this itself (`fet_switching_loss`, `board.switching_fets`, tool `hs_fet_switching_loss`): edge time from
the gate charge and the driver's rated edge, transition and conduction loss, junction temperature; the lint refuses a
part within 25 C of its limit in 40 C air. On this board:

| Part | Package | Edge | Loss at 28 V, 2 A | Junction in 40 C air |
|---|---|---|---|---|
| DMP4015SSS (the revision's) | SO-8, 88 C/W | 65 ns | 1.11 W | 137 C of 150 C: refused |
| AOD4185 (the reference board's) | DPAK, 50 C/W | 38 ns | 0.66 W | 73 C of 175 C |
| FDS4685 (now fitted) | SO-8, 125 C/W on minimum pad | 28 ns | 0.50 W | 102 C of 150 C |

Asked for a part that passes in the same footprint, the designer (Claude Sonnet 5.5, API) named FDS4685 as a candidate
but declined to enter figures it could not vouch for and returned the file unchanged (US$0.39, three of the four rounds
wasted by the harness repeating the question). The figures were then read from onsemi's datasheet and the swap made by
hand: value, MPN and the `switching_fets` figures only; footprint, nets and positions are unchanged, so the board was
not rebuilt. The estimate is first-order (within about a factor of 1.5), not a simulation or a measurement. The
design notes still describe the DMP4015SSS.
