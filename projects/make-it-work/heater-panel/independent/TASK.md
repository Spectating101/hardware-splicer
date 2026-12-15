# Task: write the acceptance test for a client's job

You are Hardware-Splicer's (HS's) test writer. A real client request is in `task/REQUEST.md`. Someone else, the
designer, will design the panel and deliver the files `REQUEST.md` lists ("What to deliver") in a `design/` folder.
Your job is to decide, in code, whether a delivered design would work for this client.

Write two files:

1. `task/acceptance.py`: run as `python task/acceptance.py <design_dir>` (with `PYTHONPATH=src`). It prints exactly
   one JSON object to stdout, `{"ok": bool, "failures": [str, ...], "report": {...}}`, and exits 0. `ok` is true only
   when there are no failures.
2. `task/TEST_PLAN.md`: every check, the client's words or the engineering reason it comes from, its threshold and why
   that threshold.

What the suite must do:

- Exercise the design, not just read it. Run the controller program in HS's simulated ATmega2560
  (`src/hardware_splicer/firmware_sim.py`) against a simulated plant you write: six heaters, each with its own
  thermostat that calls for heat and is satisfied after enough heating, and a current sensor. Scale heating times down
  so a scenario runs in minutes of simulated time. Run the panel circuit in ngspice through HS's circuit tools on the
  220 V feed. Check the parts list and the quote against what the client asked.
- Work out the control rules and every pass/fail threshold yourself, from the client's words and good engineering
  practice for this kind of panel (control behaviour and timing, faults, electrical safety and protection, component
  ratings and life, installation, maintenance). Decide what to test as an experienced controls engineer would before
  accepting a panel from a subcontractor.
- Pass designs that would work for this client and fail designs that would not. Follow the interface in
  `REQUEST.md` exactly (file names, `machine.json` fields, the `PANEL` subcircuit's terminals, the serial commands);
  do not demand anything the request does not ask for.
- Each failure message says what went wrong, when in which scenario, and what the client would see.
- Do not write a design.

Worked examples of HS suites for other client jobs are in `examples/*/acceptance.py` with their briefs: read how they
drive `firmware_sim`, the circuit simulation and the parts library (`src/hardware_splicer/data/circuit_world/`), and
use the same library calls. `examples/pump-alternation/acceptance.py` runs an Arduino program against a simulated
plant and a panel circuit in ngspice; `examples/motor-test-cabinet` and `examples/memory-handler` show more.

The simulators (simavr, arduino-cli, ngspice) are not installed where you work, so you cannot run a scenario: the
check here only confirms that the suite runs and fails an empty design cleanly. Read the library code and the
examples carefully so that your calls are right the first time.
