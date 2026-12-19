# Tofu soak bath: the job's plant rebuilt on the plant library (19 Dec 2026)

The held-out tofu job's check simulated its tub with a plant written by hand for that job. It now uses
`plant_models.ThermalMass` and `plant_models.LiquidTank`. This folder is the evidence that the check still judges a
controller the same way.

## What was run

`run_controllers.py` runs the job's seven scenarios against the archived design
(`docs/status/generated/heldout-outside-20261218/tofu-soybean-soak-bath/design-sonnet`) with its real sketch compiled
and simulated, and against six copies of that sketch each with one fault put in. About 4 minutes a controller.

| Controller | Failure messages, hand-written plant | Failure messages, library plant | Scenarios failed (same in both) |
|---|---|---|---|
| as designed | 0 | 0 | none |
| setpoint 52 C instead of 48 C | 2 | 2 | steady_hold, probe_glitch |
| probe lock-out removed | 2 | 2 | probe_drop_out |
| dead-heater check disabled | 3 | 3 | heater_fails_open |
| low-level lock-out removed (heater still held off while low) | 0 | 0 | none |
| both low-water protections removed (library plant only) | - | 2 | supply_cut_and_leak |
| 20 ms heater window | 7 | 7 | all seven |
| high-level lock-out removed | 3 | 3 | drain_stall |

Every verdict and every failure message (they carry measured figures) is the same for all seven.

## What is not identical, and why

The simulator repeats exactly: `hand_written_plant_second_run.json` reran two controllers and all 196 measurements
match the first run. So the differences below come from the rewrite.

Of 686 measurements, 260 differ: water temperature by at most 0.03 C, level by at most 0.01 % of the tub, mean wall
power by at most 1 W in about 945 W, the count of heater switchings by at most 2, the count of steps at partial duty
by at most 17 in about 240.

Cause: the library computes the probe's lag exactly, `1 - exp(-dt / tau)`; the hand-written plant used the one-step
form `dt / tau`. Driven by one command stream the two plants agree on temperature, level and power to 1e-9 and on the
probe voltage to under 1 mV (`tests/test_tofu_plant_on_library.py`). Under a real controller that sub-millivolt
difference sometimes falls on the other side of an ADC step, so a switching moment moves by a sample. The library's
form is the exact answer for a first-order lag and is kept.

## The low-water fault that passed

The sketch with its low-level lock-out line removed passes all seven scenarios on both plants. That is not a hole in
the scenarios. The sketch has two low-water protections: a line that holds the heater off while the low switch reads
low, and the lock-out that latches everything off and sounds the alarm. Removing only the latch leaves the heater held
off, and the dead-heater check then raises the alarm, so the request's rule for that scenario ("within 3 s of low
water the heater is off and stays off, and the alarm sounds") is still met.

With both protections removed (`library_plant_no_low_water_protection.json`) the suite fails the sketch on
supply_cut_and_leak: "heater still on at 226.1 s, more than 3 s after the tub fell to 50% at 222.2 s" and "no alarm
after the tub ran low".

Gemini Neon was asked to design a scenario that only the latch can pass. Its proposal restored the supply before the
level reached the switch, so the level would never trip it, and it tested latching after the water returns, which the
request does not ask for. Not adopted.
