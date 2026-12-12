# Source of the brief

- Reference board: ElectronicCats/Cat-Sink at a71d6692 (hardware CERN-OHL-1.2).
- Brief facts come from its README only: a USB-C PD sink up to 20 V 5 A on the Cypress CYPD3177, a 2-pin screw
  terminal or direct soldering, voltage settable to 5, 9, 12 or 20 V and current to 1, 2, 3 or 5 A, other settings by
  changing resistors, no programming. The README is short, so the agent wrote the brief directly.
- The CYPD3177 symbol in `../parts/HS_DesignLoop.kicad_sym` was written for this board from the pin table of the
  maker's datasheet (002-25383 Rev. *B, table 1). The designer was also given that datasheet's facts in the request:
  the resistor-divider steps for voltage and current, the gate-driver behaviour, the regulator capacitors.
