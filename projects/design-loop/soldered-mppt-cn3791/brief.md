# Brief: solar MPPT charger for one Li-ion cell

Written only from the public README and product page of a board that is sold today (source in `source.md`). The designer does
not see that board's schematic.

## What the board must do

- Charge a single Li-ion cell (4.2 V full) from a solar panel, tracking the panel's maximum power point.
- Be built around the CN3791 charge controller (symbol `HS_DesignLoop:CN3791`, datasheet: Consonance DSE-CN3791, Rev 1.0; its text is given to the designer, not kept here).
- Accept panels sold as 6 V, 9 V, 12 V and 18 V. The stated supply range is 4.5 V to 28 V.
  The user must be able to set the board for each of those four panel voltages without a soldering iron rework of
  SMD resistors (solder jumpers or similar are fine).
- The product table lists a maximum output current of 4 A. Choose the charge current, state it, and size the
  power path (switch, diodes, inductor, sense resistor, capacitors) for it and for the 28 V input.
- Show charge status (charging, finished).
- "Overvoltage protection" is a listed feature.

## Connectors

- Spring-lever quick terminals for the solar panel (2-way) and for the battery (2-way).
- A JST connector for a single-cell Li-ion pack, in parallel with the battery terminal.
- 2.54 mm header pads so the board plugs into a breadboard: every external signal (panel +/-, battery +/-, and the
  status outputs if you expose them) reaches a header pin. Headers are supplied unsoldered.

## Mechanical

- Board outline 54 mm x 38 mm, two layers.

## What to hand back

One design JSON (`design.json`) in the format of `src/hardware_splicer/component_board_pipeline.py`, and a short
`design_notes.md`: chosen charge current, the MPPT divider values for each panel voltage with the arithmetic, the
sense resistor and inductor values with the arithmetic, and the voltage/current rating you require of each power part.
