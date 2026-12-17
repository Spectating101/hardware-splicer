# Brief: 24-bit I2C digital IO expander Pmod

Written only from the public README of a board that is published as certified open hardware (source in `source.md`).
The designer does not see that board's schematic.

## What the board must do

- Give a host 24 digital IO pins controlled over two-wire I2C, using the Texas Instruments TCA6424A.
- Plug into a Pmod Type-6 (I2C, single row of six) host port, per Digilent's Pmod interface specification 1.3.1:

  | Pin | Signal |
  |---|---|
  | 1 | Reset (TCA6424A reset pin) |
  | 2 | Int (TCA6424A interrupt pin) |
  | 3 | SCL |
  | 4 | SDA |
  | 5 | GND |
  | 6 | VCC (3.3 V) |

- Show each IO pin's state on its own LED with negative logic: logic 0 lights the LED, logic 1 turns it off.
- Let the user switch I2C pull-up resistors in when the bus needs them, with a DIP switch.
- Let the user choose between I2C addresses 0x22 and 0x23, with a DIP switch.
- Pass all six connector signals to a socket on the opposite side so a second module can be chained on the same bus
  (two modules, 48 IO signals).
- Run without the host driving Reset: pull-up resistors (10 k) enable the chip by default.
- Have three test points for I2C bus troubleshooting.

## Mechanical

- 60 mm x 20.3 mm, 0402-size passives and LEDs to fit.

## Not stated, left to the designer

- How the 24 IO pins are brought out for the user, the LED colour and current, the DIP switch type, decoupling, and
  which signals the three test points carry.

## What to hand back

One design JSON (`design.json`) in the format of `src/hardware_splicer/component_board_pipeline.py`, and a short
`design_notes.md`: each brief line and the part that meets it, the LED current with the arithmetic and the total when
all 24 are lit against the TCA6424A's limits, the address for each switch position, the pull-up values, how chaining
works, and anything you could not meet.
