# Brief: USB-stick LoRa sniffer and transceiver

Written only from the public README of a board that is sold today (source in `source.md`). The designer does not see
that board's schematic.

## What the board must do

- Work as a LoRa packet sniffer and LoRaWAN device (classes A, B and C) that plugs into a computer's USB port.
- Use a SAMD21 ARM Cortex microcontroller (48 MHz, native USB, 256 KB flash, Arduino and CircuitPython compatible).
- Use an RFM95 LoRa radio module.
- Connect the microcontroller to the radio and the LED on exactly these pins:

  | SAMD21 pin | Goes to |
  |---|---|
  | PA04 | RFM95 DIO0 |
  | PA23 | RFM95 DIO1 |
  | PA27 | RFM95 DIO2 |
  | PA15 | RFM95 DIO5 |
  | PA22 | RFM95 MISO |
  | PA18 | RFM95 MOSI |
  | PA19 | RFM95 SCK |
  | PA17 | RFM95 SS (chip select) |
  | PA14 | RX LED, programmable by the user |

- Have a power LED.
- Supply the radio's transmit current: the board draws 140 mA typical when transmitting and 20 mA idle.
- Be reprogrammable over USB.

## Connectors

- A USB plug so the board goes straight into a PC, Raspberry Pi or BeagleBone port (USB 2.x full speed).

## Mechanical

- USB-stick form factor, two layers.

## Not stated, left to the designer

- The SAMD21 variant and package, the RFM95 frequency band, the 3.3 V regulator, the antenna connector type, the
  programming/debug connection, the reset arrangement and the board outline (state the outline you choose in
  `board.outline_mm`).

## What to hand back

One design JSON (`design.json`) in the format of `src/hardware_splicer/component_board_pipeline.py`, and a short
`design_notes.md`: the 3.3 V regulator choice with its current budget and dropout from USB 5 V, the LED resistors with
the arithmetic, the USB data-line and crystal-or-crystalless clock decision for USB, the decoupling each supply pin
gets, and the pin table above as built.
