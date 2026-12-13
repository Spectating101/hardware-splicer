# design_notes.md

## Overview
This is a 60 x 20.3 mm Pmod Type-6 module around one TCA6424A (U1). All 24 IO pins go to two 1x12 headers and each also drives its own LED. The host plug J1 is on the left edge and the chaining socket J2 on the right. Both are rotated 180° so the mating ends point outward and pins 1 to 6 sit in the same order on both. J1 and J2 are the only parts allowed to hang over the edge.

I could not check the layout geometry against the pipeline. Courtyard sizes for the DIP switches, the right-angle header and the socket are from memory. I placed parts with margin, but expect to adjust positions after the first checker run.

## Each brief line and the part that meets it
- **24 IO over I2C:** U1 TCA6424A. P00 to P07 are U1 pins 1 to 8, P10 to P17 are pins 9 to 16, and P20 to P27 are pins 17 to 24.
- **Pmod Type-6 plug:** J1, a 1x6 right-angle header. Pin 1 is Reset, 2 is Int, 3 is SCL, 4 is SDA, 5 is GND and 6 is VCC (net "VCC", 3.3 V).
- **Negative-logic LEDs:** the LED anode goes to VCC and the cathode to a 680 Ω resistor, which goes to the IO pin. A pin at 0 sinks current and lights the LED. A pin at 1 leaves no voltage across the LED, so it is off. There are 24 red 0402 LEDs (D1 to D24) with 24 resistors (R6 to R29).
- **IO breakout:** JP1 and JP2 are 1x12 vertical headers along the top and bottom edges.
  - JP1 pins 1 to 12 carry P00 to P07 and P10 to P13.
  - JP2 pins 1 to 12 carry P14 to P17 and P20 to P27.
- **Pull-up DIP switch:** SW1 (2 positions).
  - Position 1 (pins 1-4) connects R3 (4.7 k) from VCC to SCL.
  - Position 2 (pins 2-3) connects R4 (4.7 k) from VCC to SDA.
  - Both off means no pull-ups on this module. 4.7 k at 3.3 V is 0.7 mA per line.
- **Address DIP switch:** SW2.
  - Position 1 (pins 1-4) connects ADDR to VCC.
  - R5 (47 k) pulls ADDR to GND whenever switch 1 is off.
  - Position 2 (pins 2-3) is not used and is listed in "unused".
  - ADDR is therefore never floating.
  - 47 k draws about 70 µA from VCC when ADDR is high.
- **Chaining:** J2 carries the same six nets as J1, so signals pass straight through (Reset, Int, SCL, SDA, GND, VCC). A second module plugs into J2. Switch the pull-ups on in only one module on the bus. The second module's address must differ, and its switch gives 0x22 or 0x23 only, so you can make two modules different but not more than two.
- **Reset:** R1 (10 k) pulls RESET to VCC, so the chip is enabled with no host drive. R2 (10 k) pulls INT to VCC.
- **Three test points:** TP1 is SCL, TP2 is SDA and TP3 is GND.
- **Mechanical:** the outline is 60 x 20.3 mm and all passives and LEDs are 0402.
- **Decoupling:** C1 (100 n) is at VCCI pin 31 and C2 (100 n) is at VCCP pin 27, both within 3 mm. I left out a bulk capacitor because the total load is under 50 mA.

## Addresses
| SW2 position 1 | ADDR | I2C address |
|---|---|---|
| off | low (via R5) | 0x22 |
| on | high (VCC) | 0x23 |

## LED current
- Supply is 3.3 V, red LED Vf is about 1.9 to 2.0 V, and the pin's low-level drop is about 0.1 V.
- I = (3.3 − 1.9 − 0.1) / 680 ≈ 1.9 mA per LED. With Vf = 2.0 V it is about 1.8 mA.
- That is far below the 25 mA per-pin limit.
- With all 24 lit the total is about 24 × 1.9 ≈ 46 mA, call it 48 mA worst case.
- **Total-current limits:** I used about 200 mA continuous through GND and about 160 mA through VCCP, from my memory of the TI TCA6424A / TCA95xx absolute-maximum table. The supplied text only gave the 25 mA per-pin figure.
- **Confidence:** medium. I could not check the datasheet SCPS193D here. Verify before release. Even at half those figures 48 mA is within them.

## Not met or uncertain
- Whether the checker accepts my layout and whether FreeRouting can route the 0.5 mm-pitch QFN is untested.
- The DIP switch footprint name and its origin and courtyard are assumed.
- The 10 k and 47 k pull resistors and the 4.7 k pull-ups are my choices, not stated in the brief.
- Manufacturer part numbers were written from memory. Check them before ordering.

## Changes in the later rounds (designer's words)

# design_notes.md

## Changes in this revision
- **Net name:** the supply net is now `VCC_3V3`. It was `VCC` and then `+3V3`.
  - The courtyard errors are gone. The one remaining failure is the same in both earlier attempts: the schematic read-back merges GND and the supply, and ERC then reports two power outputs joined.
  - The merge appeared with both names. So it is probably not the name but the schematic drawing. J1 and J2 pins 5 (GND) and 6 (supply) are adjacent, and my guess is that a ground symbol hanging down from pin 5 touches a supply symbol rising from pin 6.
  - `VCC_3V3` is not a KiCad power-symbol name, so the pipeline may draw it as a net label instead of a symbol. I have not confirmed this fixes the merge.
- **What did not change:** no pin assignments, positions or values changed from the previous revision. Pmod pins 5 and 6 are fixed by the brief, so I could not separate them.

## Each brief line and the part that meets it
- **24 IO over I2C:** U1 TCA6424A. P00 to P07 are pins 1 to 8, P10 to P17 are pins 9 to 16, and P20 to P27 are pins 17 to 24.
- **Pmod Type-6 plug:** J1, a 1x6 right-angle header. Pin 1 is Reset, 2 is Int, 3 is SCL, 4 is SDA, 5 is GND and 6 is VCC (3.3 V, net `VCC_3V3`).
- **Negative-logic LEDs:** the LED anode goes to VCC_3V3 and the cathode to a 680 Ω resistor, which goes to the IO pin. A pin at 0 lights the LED and a pin at 1 turns it off. There are 24 red 0402 LEDs (D1 to D24) with 24 resistors (R6 to R29).
- **IO breakout:** JP1 and JP2 are 1x12 vertical headers along the top and bottom edges.
  - JP1 pins 1 to 12 carry P00 to P07 and P10 to P13.
  - JP2 pins 1 to 12 carry P14 to P17 and P20 to P27.
- **Pull-up DIP switch:** SW1 (2 positions).
  - Position 1 (pins 1-4) connects R3 (4.7 k) from VCC_3V3 to SCL.
  - Position 2 (pins 2-3) connects R4 (4.7 k) from VCC_3V3 to SDA.
  - Both off means no pull-ups on this module. 4.7 k at 3.3 V is 0.7 mA per line.
- **Address DIP switch:** SW2.
  - Position 1 (pins 1-4) connects ADDR to VCC_3V3.
  - R5 (47 k) pulls ADDR to GND whenever switch 1 is off, so ADDR is never floating.
  - Position 2 (pins 2-3) is not used and is listed in "unused".
  - 47 k draws about 70 µA from the supply when ADDR is high.
- **Chaining:** J2 carries the same six nets as J1, so signals pass straight through. A second module plugs into J2. Switch the pull-ups on in only one module on the bus. The two modules need different addresses, set with their SW2 switches; the TCA6424A offers only 0x22 and 0x23, so two modules is the maximum.
- **Reset and interrupt:** R1 (10 k) pulls RESET to VCC_3V3, so the chip is enabled with no host drive. R2 (10 k) pulls INT to VCC_3V3.
- **Three test points:** TP1 is SCL, TP2 is SDA and TP3 is GND.
- **Mechanical:** the outline is 60 x 20.3 mm and all passives and LEDs are 0402.
- **Decoupling:** C1 (100 n) is at VCCI pin 31 and C2 (100 n) is at VCCP pin 27, both within 3 mm. I left out a bulk capacitor because the total load is under 50 mA.

## Addresses
| SW2 position 1 | ADDR | I2C address |
|---|---|---|
| off | low (via R5) | 0x22 |
| on | high (VCC_3V3) | 0x23 |

## LED current
- Supply is 3.3 V, red LED Vf is about 1.9 to 2.0 V, and the pin's low-level drop is about 0.1 V.
- I = (3.3 − 1.9 − 0.1) / 680 ≈ 1.9 mA per LED. With Vf = 2.0 V it is about 1.8 mA.
- That is far below the 25 mA per-pin limit.
- With all 24 lit the total is about 24 × 1.9 ≈ 46 mA, call it 48 mA worst case.
- **Total-current limits:** I used about 200 mA continuous through GND and about 160 mA through VCCP, from my memory of the TI TCA6424A / TCA95xx absolute-maximum table. The supplied text only gave the 25 mA per-pin figure.
- **Confidence:** medium. I could not check the datasheet SCPS193D here, so verify before release. Even at half those figures 48 mA is within them.

## Not met or uncertain
- The GND / supply merge in the schematic read-back is not yet confirmed fixed. If it persists, the cause is in how the schematic stage draws adjacent power pins, and I would need the pipeline's symbol placement rules to fix it.
- J2's courtyard against the LED field and the new header positions is not yet confirmed. FreeRouting on the 0.5 mm-pitch QFN is untested.
- The 4.7 k, 10 k and 47 k values are my choices, not stated in the brief.
- Manufacturer part numbers were written from memory. Check them before ordering.

## Changed after review (hand edit, not the designer's)

- The review gate found Reset and Int the wrong way round against Digilent's Pmod Interface Specification 1.3.1
  (section 5.5, Type 6: pin 1 NC/INT, pin 2 NC/RESET). The brief's table, copied from the reference README, has them
  the other way, and so does the reference board. J1 and J2 now carry INT on pin 1 and RESET on pin 2; every line above
  that says pin 1 is Reset predates this change.
- The layout was then revised by the designer (Claude Sonnet 5.5 through the API, three rounds) so the board routes:
  each resistor and LED now sits beside the header pin that carries its IO, with a clear lane between the two rows.
