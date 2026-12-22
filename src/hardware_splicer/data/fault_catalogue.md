# Defects found in earlier designs

Each line is a defect that a passing design really had, found later by a review, an independent test or a stricter
suite (see `projects/make-it-work/RESULT.md`). Check your design against every one that applies to it. A design can
pass its suite and still have them: the suite did not stage the situation.

## Reading the world

- **The controller's input stage, not the bare chip.** A controller scales its analog inputs (0-10 V, 0-26.4 V, a
  module's own counts). Firmware written as if the chip saw 0-5 V read every value at half or a fifth, raised false
  alarms or pumped a header to 5.9 bar. Use the documented range of the controller you chose.
- **A broken wire read as a safe value.** 0 V or 0 mA read as "no pressure" started a pump; read as "0% hydrogen in
  oxygen" hid a leak. Every 4-20 mA input needs both limits: under about 3.6 mA (wire broken, transmitter failed low)
  and over about 21 mA (failed high; NAMUR NE43 puts the fault band at 20.5-21 mA up). Check every input, not most.
- **Acting on a reading before the fault check has confirmed it.** A debounced fault check (300 ms) let the first
  scan act on the bad value. Gate actions on the reading being in range now, and debounce only the alarm.
- **A transmitter still starting at power-up** latched a fault. Give inputs a short power-up grace.
- **Switches bounce.** A float switch on waves chatters for seconds; act on a debounced state.

## Motors, pumps and duty limits

- **A start limit broken "to protect the process".** An override restarted a pump inside its 60 s lockout whenever
  pressure sagged. A stated limit has no exception the brief does not give; make the process hold without breaking it.
- **Staging so eagerly that everything locks out.** Starting all pumps at once (or adding while the pressure is still
  rising) overshoots, stops them all, and then none may restart within its lockout: the pressure falls to zero.
- **Rotation that repeats.** A lead-pump pointer advanced on every start (lag starts too) made the same pump start
  first twice after a multi-pump spell. Advance it once per start from idle.
- **An actuator limit on operations** (a cooling solenoid at most 6 operations a minute) needs a minimum dwell.

## Sizing across the whole operating range

- **Sized for the default set point only.** A tank precharge (2.2 bar) above the cut-in at the lowest set pressure
  the client may choose (2.0 bar) left the tank empty there. Check the extremes the client can select, with light and
  heavy demand, not only the default.
- **A protective switch at the edge of normal running.** An 80 °C thermostat on a stack that runs up to 80 °C trips a
  healthy machine. Leave margin between the running band and the trip.
- **Peaks on sudden stops.** When demand stops dead at the highest set point, every running pump dead-heads: check
  the peak against the absolute limit, with margin for contactor drop-out time the simulation may not model.

## Power cuts, resets and latches

- **Settings lost on a power cut.** A set point kept in ordinary RAM or a non-latched PLC register is gone at restart.
  Name the latched register or EEPROM, and the exact address on the real controller.
- **Unsafe restart after a power cut.** After a cut, START threw both vents wide open at 8 bar. Decide the restart
  state from what the process is in now.
- **A safety cut-out that releases by itself** when its contact recloses. Latch it until an operator resets.
- **No reset short of cycling power.** Give a reset that clears a fault only once its cause has gone.
- **A hardwired safety chain the program cannot see.** After an emergency stop the program held its set point and
  restarted at full output on reset. Wire the safety relay's state to an input and trip on it.

## Documents and the panel

- **Parts listed and wired to nothing** (door Start and Stop buttons). Every part in the list appears in the wiring.
- **Placeholders left in.** "D9900+" in an I/O list, ambiguous wire sizes ("2.0 mm² or 3.5 mm²"). Every address and
  size must be one value.
- **Channel counts.** Four 0-10 V signals and a one-channel converter. Count channels against the parts list.
- **Placement in a hazardous area.** A panel with sparking contacts inside a hydrogen zone; a thermostat on the skid
  without Ex marking. Place panel and devices against the area classification.
- **Prices from memory.** Quoted prices without a source were low by a third. Say where each price comes from.

## Built by a person, from used things
- **A cut through a part nobody was told to remove.** Lay the cut over the real positions of everything near it, half
  the saw's width included, and list each part to take off first.
- **Closed before it was finished.** The steps screwed a half shut and then asked for its USB socket. Walk the steps in
  order: is everything the next step needs still in reach, and is every opening cut before it is used?
- **Holes left where parts were.** What is cut away or taken off leaves openings. Say what covers each one, with sizes.
- **Used things taken as known.** Inner wiring, pin order, board outline and screw places of an owned thing are guesses
  until measured. For each one the design rests on, give a measuring step, the range that works, and what to change
  when it differs.
- **A fallback that contradicts the design.** "If it is the other way round, swap the wires" would have needed other
  firmware. Follow each "if not" through firmware, wiring and parts before writing it.
- **Screws that cannot grip.** An M2 screw in a 2.0 mm hole in plastic holds nothing. Give screw, hole and depth
  together, and the same figures in the model and the steps.
- **A limit that lets a bad part through, or fails a good one.** Work each accepted range out from both ends, and a
  time to recover from the slowest thing that must happen first, such as a board starting from cold.
- **Not enough of it.** Two short pieces of trim were listed for an edge twice as long. Work lengths, areas and counts
  out from the drawing.
- **A part number that is not the part at the link.** A leaded resistor's number beside a page for a surface-mount one.
  Read the page: package, size, rating.
