# Brief: USB-C power delivery sink

Written only from the public README of a board that is sold today (source in `source.md`). The designer does not see
that board's schematic.

## What the board must do

- Act as a USB-C PD sink: negotiate power from a compatible USB-C power supply and pass it to any device.
- Be based on the Cypress CYPD3177 USB PD controller.
- Deliver up to 20 V at 5 A.
- Let the user set the voltage to 5 V, 9 V, 12 V or 20 V, and the maximum negotiable current to 1 A, 2 A, 3 A or 5 A.
- Allow other voltage or current settings by changing resistors.
- Need no programming.

## Output

- A 2-pin screw terminal, which can be left off so a power connector or wires are soldered straight to the board for a
  lower profile.

## The designer chooses

- How the user makes the voltage and current settings (jumpers, switches, solder bridges).
- The USB-C receptacle, the power switch transistors, the passives and any indicator.
- The board size.
