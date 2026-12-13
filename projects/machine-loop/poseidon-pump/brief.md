# Brief: a three-channel laboratory syringe pump

What a lab needs, in its own terms. This brief states the function and constraints only; it does not say how to
build the pump.

## Use

A biology lab runs droplet-generation microfluidics chips (monodisperse emulsions for single-cell work) and, on
other days, higher-flow jobs such as protein purification. It needs syringe pumps it can build itself, change and
repair.

## Functional requirements

1. **Precision.** Precise enough to make monodisperse emulsions on droplet-generation microfluidics chips, with flow
   rates on the order of 1 mL/hr. Droplet size spread should be comparable to a commercial laboratory syringe pump.
2. **Flow range.** Reliable from a few hundred microlitres per hour up to several hundred millilitres per minute,
   across the syringe sizes below (the user may accept a hardware setting change between the extremes).
3. **Syringes.** Standard disposable laboratory syringes from 1 mL up to 60 mL.
4. **Channels.** At least three pumps, each run independently (own flow rate, direction and volume).
5. **Both directions.** Each pump can infuse (push) and withdraw (pull).
6. **Control.** Driven over USB from a Windows, Mac or Linux computer or a Raspberry Pi. Host software must let the
   user set flow rate, choose syringe type or inner diameter, set direction and volume, and run gradient pumping
   (flow rate changing over time). A graphical interface is out of scope for this brief; a scriptable host program
   and a documented command protocol are enough.
7. **Safety.** A clogged line must not break the pump or burst the syringe: with a 1 mL syringe the drive must stall
   at about 4 MPa line pressure, below any failure of the pump's structure or the syringe. State how that limit is set
   and what the structure sees at that load.
8. **Rigidity.** The pump body must not bend or let its guides shift under the drive force; flow accuracy depends on
   it.

## Constraints

- Custom parts are 3D printed on an ordinary desktop FFF printer (PLA). Everything else is common off-the-shelf
  parts a lab can order online from a general retailer; no custom circuit board and no soldering if it can be
  avoided.
- A new user assembles one pump in about 15 minutes with pliers and screwdrivers.
- Budget: three pumps with their controller and power supply for under US$200 in parts.
- Pumps are separate units (one per syringe) so a lab can add or remove channels.

## Out of scope

The microscope station and the graphical user interface.
