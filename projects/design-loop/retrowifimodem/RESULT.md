# Design loop, third board: RS-232 WiFi modem, 11 December 2026

Brief in `brief.md` (from the README only), design in `design.json`, the designer's account in `design_notes.md`.
40 parts: a Wemos D1 mini, MAX3237, 74HC32, 74HCT245, DFPlayer Mini sockets, DE-9, barrel jack, eight LEDs.

| Step | Result |
|---|---|
| Design JSON, circuit and positions in one job | Gemini Hydrogen. All four rounds failed, on an HS bug and not on the design: the schematic writer could not draw a multi-unit symbol (the quad OR gate). After the fix the same draft passed every circuit check; only layout overlaps were left, which the designer had never been shown |
| Layout | Second job, one round (4 minutes): no overlaps, patch touched positions only |
| First build | Stopped by a second HS bug: positions were truncated when written (130.2 became 130.199999), so the router's rewritten number read as a moved part. Fixed; then routed on the second attempt, DRC 0 errors, 3 silkscreen warnings |
| Brief check, first draft | 16 met, 1 not met (through-hole where practical: passives were 0603), 2 not tellable |
| Review gate, first draft | 2 findings. One real: the MAX3237 receivers were always enabled, so R1OUT fought the D1 mini's USB-serial chip on RX. One false, from a rule: "U1 on 5 V drives U2 on 3.3 V" (the module is fed 5 V but its pins are 3.3 V logic) |
| Revision by the designer | Third job, two rounds (7 minutes), given the finding and the unmet requirement: /EN moved to the boot-high mask GPIO; resistors and seven capacitors made through-hole; the 74HCT245 moved to TSSOP to keep the fill |
| After the revision | Builds, routed on the second attempt, DRC 0 errors, 4 silkscreen warnings, parity 0. Brief check 17 met, 0 not met, 1 not tellable (case fit). Review gate: the false rule finding again, settled "not a defect"; nothing else |

Hydrogen used about 2.2 M tokens over the three jobs (flat subscription). No paid API calls.

## Against the real board

The reference (mecparts/RetroWiFiModem at 93ae395d) ties the MAX3237's /EN to the same pulled-up GPIO as the OR
gate's mask input, so its receivers are off at boot. The first draft tied /EN to ground; the review gate raised the
contention without seeing the reference, and the designer's revision arrived at the reference's arrangement. The
reference also has what the README does not mention and the draft lacks: a diode from the DFPlayer's BUSY pin to a
GPIO. It uses an L4931 regulator where the draft uses an MCP1700.

## Not a board to fabricate as is

- Case fit is unchecked: no Hammond 1593N dimensions, column cutouts or standoff positions are in the design.
- Two of the four decoupling warnings are false (they count /SHDN and DIR, control pins tied to a rail, as supply
  pins); the other two are 6.0 mm and 5.0 mm against a 5 mm limit.
- The review gate's remaining finding was a false alarm of the supply-domain rule; the rule now reads a module's logic
  level from its own 3V3 pin even when that pin is left open, and no longer fires on this board.

## Connectors at the edge (later on 11 December)

The layout lint used to require every courtyard inside the outline, which pushed the DE-9 inward. With `board.edge_parts`
the designer moved the DE-9 and the barrel jack to hang over the rear edge (one job, one round, 13 minutes, 0.49 M
tokens). Rebuilt: routed on the first attempt, DRC 0 errors, 2 warnings (the barrel jack's silkscreen at the board
edge), parity 0. Whether the overhang matches the case wall is unchecked.
