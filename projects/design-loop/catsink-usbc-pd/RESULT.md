# Design loop, fourth board: USB-C PD sink, 11 December 2026

Brief in `brief.md` (from the README only), design in `design.json`, the designer's account in `design_notes.md`.
40 parts: CYPD3177 controller, two P-FETs back to back in the 5 A path, two DIP switches (voltage, current), a TVS
diode, fault and output LEDs, a USB-C receptacle and a screw terminal.

| Step | Result |
|---|---|
| Design JSON, circuit and positions in one job | Gemini Hydrogen, lint clean on the first round with no hand fixes (8 minutes, 0.84 M tokens). The request carried the controller's facts from the maker's datasheet |
| Brief check | 10 met, 0 not met, 1 not tellable (the voltage setting, below) |
| Review gate (settled) | 1 finding, "probably fine, unproven": VBUS_MIN is strapped to VDDD (20 V), above the maximum the switch selects. The datasheet (002-25383 Rev. *B, note 1 under table 2) says the VBUS_MAX setting is then used for both, so the design is right; HS had no datasheet text for the part to settle it |
| First build | Failed. The 5 A nets asked for 2.8 mm tracks, which cannot enter the receptacle's 0.3 mm pads or the SOIC-8 pads; the router left them unconnected, and removing 63 leftover segments then broke KiCad's Python API before the zones were poured |
| HS changes | Zones are poured in a fresh process after leftovers are removed. A design can state pours (`board.pours`); a poured net's tracks are held to 0.3 mm. `board.rules.hole_clearance` (the receptacle's own holes sit 0.19 mm from two pads). An edge part must reach a side of the board |
| Pours by the designer | Second job, two rounds (6 minutes): five rectangles on VBUS, VSW_MID and VOUT. Routed on the first attempt, DRC 0 errors, nothing unconnected |
| Receptacle to the edge | Third job, one round (2 minutes), after the new lint rule reported it 1.3 mm in from the edge. Rebuilt: routed on the second attempt, DRC 0 errors, 15 warnings (13 silkscreen, 2 dangling ground vias), parity 0, fab files written |

Hydrogen used about 1.5 M tokens over the three jobs (flat subscription). No paid API calls.

## The 5 A path

HS now measures each pour: the narrowest width of the filled copper between the parts that carry the net's current
(`trace_capacity.pour_widths`; the last 1 mm into each pad is not judged). On the final build: VBUS 2.44 mm (12 C rise
at 5 A), VOUT 3.65 mm (6 C), and VSW_MID 1.64 mm between the two FETs' source pins (24 C), which the build reports as
`pour_too_narrow_for_current` (1.85 mm keeps it under 20 C). The same pour measured 2.44 mm on the previous build:
the routing differs between runs and a track took some of its room. 
Sent back to the designer with that finding (one job, one round, 4 minutes, 0.27 M tokens): it merged the two VSW_MID
rects into one 6.8 x 12.2 mm pour. Rebuilt: routed on the first attempt, DRC 0 errors, 13 warnings, parity 0, no
decoupling warnings; pours now VSW_MID 5.27 mm (3 C), VBUS 2.71 mm (10 C), VOUT 3.65 mm (6 C).

## Against the real board

The reference (ElectronicCats/Cat-Sink at a71d6692) also uses two P-FETs back to back, two switches, fault and power
LEDs. It differs in two ways that matter:

- It ties VBUS_MIN to ground through 5.1 k (minimum 5 V), so it accepts any voltage from 5 V up to the switch setting.
  The draft asks for exactly the selected voltage; an adapter without that voltage gives a fault and no output, since
  the draft leaves SAFE_PWR_EN unused. The brief does not say which behaviour is wanted.
- It clamps the FET gates with a 10 V zener. The draft has none and relies on FDS6675BZ FETs rated 25 V gate to
  source against a 20 V swing.

Neither HS check raised either point.

## Not a board to fabricate as is

- Nothing checks the receptacle's and FETs' pad current, or the last 1 mm of copper into each pad.
- The gate-voltage margin and the exact-voltage behaviour above are unreviewed design choices.
- 13 silkscreen warnings; two ground stitching vias left dangling.

## Outside read and second revision (12 December)

An independent read by Gemini Hydrogen (web) raised four points. Two hold and were sent back: VBUS_MIN strapped above
VBUS_MAX makes the sink accept only the exact switch voltage (datasheet Table 2 note 1; HS's gate had rated this
"probably fine"), and the FET gates had no clamp against the full bus voltage. Both are what the real board does
differently. One was false (pours trapping the CC and gate pads: the board routes with nothing unconnected) and one is
outside the brief (no overcurrent protection).

The designer for this revision was Claude Sonnet 5.5 through the API, because the Gemini designer quota was used up:
one round, US$0.135 (an earlier run was lost to a harness fault, US$0.48). It removed R1, set R2 to 5.1k to GND, added
a 10 V Zener D4 from VSW_MID to FET_GATE and raised R8 to 10k; nothing else changed. Rebuilt: routed on the first
attempt, DRC 0 errors, 11 warnings, parity 0; pours VSW_MID 5.27 mm, VBUS 2.70 mm, VOUT 3.71 mm. The FET's gate
rating was taken from the reviewer, not read from its datasheet.
