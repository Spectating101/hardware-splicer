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
| low-level lock-out removed | 0 | 0 | none |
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

## What this run also shows

The sketch with its low-level lock-out removed passes all seven scenarios on both plants: when the supply is cut and
the tub leaks, the dead-heater check raises the alarm instead. The suite has no scenario that only a low-level
lock-out can pass. That gap is in the job's scenarios, not in the plant, and is not changed here.
