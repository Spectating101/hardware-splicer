# Job: memory-module handling machine

A real request posted on Tasker (出任務), Taiwan, 8 September 2026, budget NT$200,000. The client's words, then a
translation. Design the machine so that it works and can be built from what you deliver.

## The client's request (original)

自動機台製作 ｜ 用於哪個行業： 記憶體 ｜ 細節說明： 自動機台製作: 做的陽春點就好,不須太高階 可抓取記憶體, ,放進連接器,放進盤子,放進指定位子,
以上是基本功能, 實際功能會再追加,費用也會額外提供

## Translation

Build an automatic machine for the memory industry. Keep it basic, nothing high-end. It must pick up a memory module,
put it into a connector, put it into a tray, put it into a designated position. Those are the basic functions; more
will be added later and paid for separately.

## What the machine must do (HS checks every point in simulation)

The machine takes DDR4 memory modules (UDIMM, 133.35 mm long, 31.25 mm tall) standing on edge in an input tray, puts
each one into a DDR4 test socket on the client's tester, starts the tester, and when the tester answers puts the module
into an output tray (pass) or a reject bin (fail). On power-up the axes are wherever they were left.

- **Homing.** Every axis homes to its endstop at 0 before anything else moves.
- **Run.** The PC or operator sends `RUN n` (a line at 115200 baud) and the machine handles the modules in input slots
  1..n, in order. Answer however you like on the serial port.
- **Into the socket.** The head carries the module to the socket, pushes it fully home (to the socket's seat depth),
  and **releases it** before the test.
- **Test handshake.** The machine raises START and holds it until the tester raises DONE; PASS is valid while DONE is
  high (the tester answers in about 0.8 s). Then it drops START.
- **Out of the socket.** The socket's latches hold the module: raise the ejector (which opens them) before the gripper
  takes the module out.
- **Sort.** A passed module goes into the next free output slot (slot 1, then 2, ...); a failed module goes into the
  reject bin.
- **No crashes.** The head crosses the machine only with Z up at or above the safe height: the lowest module top
  (the smallest station z) minus a module's height minus 2 mm, so a carried module clears modules standing in the
  trays. Z goes down only over a station (an input or output slot, the socket, the reject bin) and never past that
  station's depth.
- **Drives that can do it.** The Z axis pushes at least 1.25x the socket's insertion force at its driver current (DDR4
  sockets: 106.8 N max mating force in TE and Amphenol product specifications; use your socket's figure if higher);
  every axis has at least 2x the torque its working force needs at the fastest speed the firmware drives it, and Z
  still has the insertion force at the speed it goes into the socket.
- **Price.** Parts, in NT$ with a Taiwan source for each line, leave room in the NT$200,000 price for building,
  programming and installing it: say what you would quote.

HS runs two scenarios: four modules where the second fails, and three modules where the first and third fail with the
axes starting somewhere else. It follows every module from the input tray to where it ends up. Each run is
simulated for 240 s: a basic machine, but one that finishes four modules in four minutes.

## The machine HS simulates

A Cartesian gantry: X, Y and Z stepper axes (belt or lead screw, your choice), each with STEP and DIR from the
controller and an endstop at 0; z = 0 is the top of Z's travel and z increases downward. Modules lie along X; slots
in a tray are spaced along Y. A gripper (pneumatic or electric) on one output pin, high = closed. A socket ejector on
one output pin, high = latches open. The tester's START (output), DONE and PASS (inputs).

The controller is an Arduino Mega 2560 or Uno (`arduino:avr:mega` or `arduino:avr:uno`) running your sketch; HS
compiles it with arduino-cli and runs it in a simulated chip (simavr) where each STEP pulse moves its axis by
1/steps_per_mm toward + when DIR is high, the endstop pin reads its active level while the axis is at or below 0,
and the tester answers START. Name pins by their Arduino numbers (22, A3).

Station positions are yours: an input tray, the socket, an output tray (each tray at least 4 slots, slots at least
8 mm apart along Y), and a reject bin at least 143 mm x 40 mm; nothing may overlap (a module footprint is 133.35 mm
along X; the socket body about 145 mm x 12 mm). A slot's or the socket's z is where the gripper closes on a module
standing in it (its top edge); for the socket that is the fully seated depth.

## What to deliver (the build kit)

In `design/`:

- `machine.json`:
  - `firmware`: `{"sketch": "firmware/<name>/<name>.ino", "fqbn", "pins": {"gripper", "ejector", "tester_start",
    "tester_done", "tester_pass"}, "axes": {"x"|"y"|"z": {"step", "dir", "endstop", "endstop_active" (0 or 1),
    "steps_per_mm", "travel_mm"}}}`
  - `layout`: `{"input_slots": [[x, y, z], ...], "socket": [x, y, z], "output_slots": [[x, y, z], ...],
    "reject_bin": {"xy_min": [x, y], "xy_max": [x, y], "z_floor": z}, "socket_part", "socket_force_n",
    "socket_force_source"}` (mm, in the axes' own coordinates)
  - `drives`: per axis, HS's axis-sizing input: `{"transmission": {"kind": "screw", "lead_mm", "pitch_diameter_mm",
    "thread": "metric"|"trapezoidal"|"acme"} or {"kind": "belt", "travel_per_rev_mm"}, "motor": {"holding_torque_nm",
    "rated_current_a", "steps_per_rev", "inductance_mh"}, "microsteps", "driver_current_a", "supply_v",
    "working_force_n"}` (steps_per_rev x microsteps / travel per rev must equal the firmware's steps_per_mm)
  - `bom` (part, maker and part number, qty, unit_price_ntd, source in Taiwan) and `quote` (`total_ntd` and how it
    breaks down)
- the firmware sketch at the path named
- `wiring.md`: every connection (controller, drivers, motors, endstops, valve or gripper driver, ejector, tester
  connector, power), with wire sizes and connector pins
- `layout.svg`: top view of the machine with the frame, axes and travel, trays, socket and reject bin, dimensioned
- `frame.md`: the frame and mechanics: cut list, brackets, how each axis and the head are built and mounted
- `test_procedure.md`: how the client commissions it (homing, teaching or checking the station positions, a dry run)
