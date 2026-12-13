# Source of the brief

- Reference board: fm4dd/pmod-i2c24io at 176afafd, Type-6 variant (hardware CERN-OHL-1.2; OSHWA self-certified JP000012).
- Brief facts come from its README only: TCA6424A over I2C, Pmod Type-6 per Digilent's Pmod specification 1.3.1, an
  LED per IO pin lit at logic 0, 0402 parts, DIP switches for the I2C pull-ups and for the address (0x22 / 0x23), all
  connector signals passed to an opposite socket so two modules chain, three I2C test points, the six-pin table, the
  reset pull-up of hardware version 1.1, 60 mm x 20.3 mm.
- The README states which address goes with which level of the address pin; that line is left out of the brief because
  the designer is to take it from the TCA6424A datasheet.
- TCA6424A pin table and electrical facts given to the designer: TI SCPS193D (January 2023).
