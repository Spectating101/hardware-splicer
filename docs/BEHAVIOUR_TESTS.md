# How HS tests what a machine is asked to do

`behaviour_reader` turns a request into rules; `behaviour_checks` runs a design's compiled firmware against them. Neither knows
what kind of machine it is. The four older checks (`function_checks` for a heated mass, `tank_checks`, `actuator_checks`,
`energy_checks`) still judge jobs written for them and are the fallback when no model could read the rules.

## 1. Rules, before any design

A model that is not the designer reads the request and writes **signals** and **rules**. A signal is an `event` (a button, a lid, a
jam), a `quantity` (a temperature, a level, a joystick), an `output` (what the machine switches; also a phone that is told to sleep) or a
`report` (what a phone or computer sees). Rule types:

| Type | Says |
| --- | --- |
| `when` | when these are so (and have been for `held_s`), these become so `within_s`, `after_s`, `for_s`, `until`; `only` if every condition is necessary |
| `hold` | keep a quantity at a figure, give or take |
| `never` | these are never so together |
| `toggle`, `count`, `together` | one button on and off; the n-th one; several pressed at once |
| `every`, `at`, `always` | at intervals; at a time of day (needs a DS3231); whenever there is power |
| `fault` | when a sensor is cut off, an output stops working, or the power is cut |

Three things are read from a rule's own words, not from the model: "beep three times" is counted, "briefly" need not last, and what is
*paused* may go on by itself when the reason ends, while what is *stopped* may not.

HS keeps a rule only if its words are in the request and its figures are in those words. A limit the client named without a figure
stays open: the designer must choose it (`function.behaviour.figures`) and the report says so. What no rule covers is listed as not tested.

## 2. A world, declared by the designer

`machine.json` `function.behaviour` binds every signal to a pin, a USB control or a printed line, and says what each output does to each
state: a flow in units per second, a drain, a leak towards rest, end stops, one state filling from another. The full form is
`behaviour_checks.HOW`, which goes in every brief. The client's figures come from the rules, so a design cannot loosen them.

## 3. Runs, made by HS

For each rule HS brings the machine to where the rule could be broken, causes what the rule waits for and watches the pins, the world
and the USB reports. It also tries: each necessary condition missing; asking for a start while there is a reason to stop; the reason to
stop going away (nothing may start by itself); a start asked for while something is locked out until a reset; too short a cause for a
`held_s` rule; contacts that bounce for 9 ms; a sensor that reads lowest and highest when cut; a figure to hold, with the world at 0.6 and
1.6 times its declared speed and the drive 15% weaker and stronger, so a fixed drive worked out beforehand does not pass. What starts by a
button or a clock is started that way before it is judged; what comes round at intervals must stop coming round while there is a reason to stop.
Every `never` is watched in every run, and a limit on a quantity gets a run of its own, long enough to get there.

- **USB.** The simulator has a USB host for ATmega32U4 boards, so HS reads the reports a phone would receive (`usb_hid`).
- **Time-lapse.** Long waits are jumped by moving the firmware's `millis()`, the clock module and the world on together. Where hours are
  asked for in a world that moves within seconds, the world plays on for some minutes and then stands still while the clock runs.
- **Several controllers** run in one world (`controllers` in place of `controller`). A wire carrying messages between them is not simulated.

## 4. Two guards against an empty pass

Every run is also played with **no firmware**: outputs all off, all on, each alone. A rule that passes too is reported *not tested*. And a rule HS
cannot bring about is *not tested*, with why. "Not tested" is never shown as a pass.

## Evidence

`docs/status/generated/behaviour-checks-20261222/`: eleven unlike machines (`tests/behaviour_cases.py`), each with firmware that is right
and copies broken on purpose; its README has the first-try result of the five the engine was not built with. Rerun with
`PYTHONPATH=src:. python -m tests.behaviour_cases [name ...]` (needs the simavr harness; about twenty minutes on an idle machine).

## What a pass does not say

That the declared figures are the real ones, that a sensor is mounted where it sees what it should, that parts survive, or anything the rules leave
out. A person still measures and tries the machine. In particular:

- **What no rule says is not looked for.** Firmware that drives a motor's two directions at once passes when the request never mentions it.
- **Rules are taken at their word.** "If it jams, reverse" is tried by jamming the machine whether or not it was running; firmware that
  only listens for a jam while it runs fails, although a client might accept it.
- **A fault the declared world makes harmless is not seen.** A thermostat set too high passes when the vent, as declared, cools faster than it heats.
- **Hours are sampled.** In a long run in time-lapse, something that goes wrong only after the first minutes, and only through the
  physics, can be missed; a wrong clock cannot. A jump may also fall between firmware noting the time and comparing it, so a time-out of its
  own that is shorter than the jump (seconds, in a run of hours) can trip where a real machine would not. Jumps are kept below every time
  the client gives.
- **Times are judged with a margin**: 10% on how long something lasts, 2% and 2 s on an interval, 5 s to act where the client gave no time.
