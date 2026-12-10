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

- Placement: the build's own report puts the nearest capacitor 25 mm from the SAMD21's VDDCORE pin and 22 mm from the
  radio's supply pin. The outline the designer chose is 92 x 25 mm, long for a USB stick, and too narrow for a
  capacitor to sit above or below the radio module.
- Nothing checks the RF trace from the radio to the antenna connector (impedance, length).
- No seeded defect was run on this board. The clean result rests on three independent reads that agree (HS's review and two hunters), not on a control.
