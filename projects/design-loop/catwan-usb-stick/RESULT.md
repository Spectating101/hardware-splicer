# Design loop, second board: LoRa USB stick, 11 December 2026

Brief in `brief.md` (from the README only), design in `design.json`, the designer's account in `design_notes.md`.

| Step | Result |
|---|---|
| Design JSON | Gemini Hydrogen, one job, lint clean on the first round with no hand fixes (10 minutes, 0.36 M tokens, flat subscription) |
| Brief's pin table, checked exactly against the netlist | 8 of 8 radio signals on the required SAMD21 pins, RX LED on PA14 |
| Brief check | 27 requirements met, 0 not met, 0 not tellable |
| Review gate (settled) | 0 findings |
| Two independent hunters (Claude Opus 5.5 through the API, given the brief and the netlist, not HS's output) | 0 defects from either (US$0.15 in total) |
| Build | parity and ERC clean; every part placed by HS; FreeRouting clean on the third attempt; DRC 0 errors, 1 warning; schematic parity 0; fab files written |

## Against the real board

The reference (ElectronicCats/CatWAN_USB_Stick at 3312726e) has moved on from its README: the checked-in schematic
uses an RP2040 with a W25Q16 flash and a 12 MHz crystal, while the README still describes the SAMD21 version. So only
the shared parts compare: both use the RFM95W-868S2 radio and the AP2112K-3.3 regulator, a reset switch and two LEDs.
The draft adds USB ESD protection and an SWD header and uses the SAMD21's crystal-less USB with a 32.768 kHz crystal.
HS's blind review of the real board raised nothing; nor did the review of the draft.

## Not a board to fabricate as is

- Nothing checks the RF trace from the radio to the antenna connector (impedance, length).
- No seeded defect was run on this board. The clean result rests on three independent reads that agree (HS's review and two hunters), not on a control.

## Layout by the designer (later on 11 December)

Asked to fix positions itself (one Hydrogen job, 5 minutes, 0.30 M tokens, no hand fixes), the designer positioned all
28 parts and shortened the board from 92 to 85 mm; nothing else in the design changed.

| | HS placement | Designer's positions |
|---|---|---|
| Worst capacitor distances | 25.4 mm (VDDCORE), 21.9 mm (radio supply), 12.7 mm (MCU supply) | every one under the 5 mm warning limit |
| Decoupling warnings | 7 | 0 |
| Routing | clean on the third attempt | clean on the first |
| DRC | 0 errors, 1 warning | 0 errors, 6 warnings (5 silkscreen overlaps, 1 footprint differing from its library copy on J2) |

## Plug pointed into the board (found 12 December)

An independent read of the design by Gemini Hydrogen (web) found that the USB-A plug sat at x = 112 with rotation 0:
8 mm inside the board, pointing inward, so the stick could not be plugged in. Checked against the KiCad footprint and
true. The board had built DRC-clean and every HS check had passed; nothing in HS looked at which way a connector faces.

- HS now refuses it: a connector whose footprint marks its board edge must sit with that line on the outline, and
  every pad must be on the board (`design_lint.fixed_placement`).
- The fix here was made by hand, not by the designer (both accounts' designer quota was used up): J1 turned 180 degrees
  to [96.2, 112.5] and named in `board.edge_parts`. Rebuilt: routed on the first attempt, DRC 0 errors, 7 warnings,
  parity 0.
- The design notes gave a 92 mm outline where the design has 85 mm; notes corrected.
- The same read said the 100 nF reset capacitor is too large for SWD. Microchip's schematic checklists for the sibling SAM L22 and SAM R30 give 100 nF with a 10 k pull-up as the typical reset circuit; the SAM D21's own checklist was not read. Not changed.
