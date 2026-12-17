# Brief: RS-232 WiFi modem for retro computers

Written only from the public README of a board that exists (source in `source.md`). The designer does not see that
board's schematic.

## What the board must do

- Bridge an RS-232 serial port to WiFi, using a Wemos D1 mini (ESP8266) module plugged into the board.
- Shift between the module's 3.3 V logic and RS-232 levels with a MAX3237 transceiver.
- Bring all eight RS-232 signals to a DE-9 female connector: RTS, CTS, DSR, DTR, DCD, RI, TxD and RxD.
- Gate the ESP8266's serial output through a 74HC32 OR gate: the gate's other input is a GPIO that is high at boot,
  masking the boot-time output on Tx, until the firmware drives it low.
- Show the eight RS-232 signals on front-panel LEDs, driven by a 74HCT245.
- Carry a DFPlayer Mini module for dialling and connection sounds, with a speaker connection.

## Power

- 5 V in, centre positive, on a barrel jack for a 2.1 mm inner, 5.5 mm outer plug.
- A separate 3.3 V regulator powers the RS-232 transceiver and the 74HC32.

## Mechanical

- Fits a Hammond 1593N case, with mounting holes for standoffs.
- Through-hole parts where practical; the MAX3237, 74HC32 and 74HCT245 are surface mount.

## The designer chooses

- The 3.3 V regulator, the passives and LEDs, and the surface-mount packages.
- Which D1 mini GPIO carries each signal (the firmware's pin definitions can be changed to suit).
- The DE-9 connector style (board-mounted, or a 10-pin header for a ribbon-cable connector).
- The board outline inside the case.
