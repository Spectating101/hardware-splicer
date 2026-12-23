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
| `toggle`, `count`, `together` | one button on and off; the n-th one; several pressed at once, or, of keys in general, every key alone and ten (or the client's number) at once |
| `every`, `at`, `always` | at intervals; at a time of day (needs a DS3231); whenever there is power |
| `fault` | when a sensor is cut off, an output stops working, or the power is cut |

"One press must give one letter, never two" is a `when` from the press to its report with `once`, not a count; a reading that calls it a count of one is
put right. Three things are read from a rule's own words, not from the model: "beep three times" is counted, "briefly" need not last, and what is
*paused* may go on by itself when the reason ends, while what is *stopped* may not.

HS keeps a rule only if its words are in the request and its figures are in those words. A limit the client named without a figure
stays open: the designer must choose it (`function.behaviour.figures`) and the report says so. What no rule covers is listed as not tested.

## 2. A world, declared by the designer

`machine.json` `function.behaviour` binds every signal to a pin, a USB control or a printed line, and says what each output does to each
state: a flow in units per second, a drain, a leak towards rest, end stops, one state filling from another. The full form is
`behaviour_checks.HOW`, which goes in every brief. The client's figures come from the rules, so a design cannot loosen them.

### Real keys

A key is bound as it is wired, and pressed there: `key` joins the pin the firmware reads to the one it strobes, with its diode or without one;
`chains` are 74HC595 and 74HC165 rows; `links` are serial wires between controllers; `cable` says what goes when a cable is pulled out. The simulator
works the circuit out on every write to a port, so a scan sees its keys within microseconds. An input nothing pulls floats: it keeps its level for
some milliseconds, then wanders in stretches of 2 to 40 ms, long enough to pass a debounce. Outputs that drive against each other through closed keys
are a failure. For a `together` rule about keys in general the designer lists every key, and the key the cable rule holds must be on its far side.

## 3. What is tested is what ships

Before any run HS refuses a sketch that holds code the chip would not (`firmware_compile.not_shipped`), naming the line and the reason: code under a
name nothing defines or that is defined only in a comment, `#if 0`, the losing side of a switch the sketch sets itself, an `if` on a constant that never lets it run,
a function nothing calls, a header nothing includes, and a comment or a design paper that says to uncomment something. Include guards, `#ifndef X` /
`#define X`, `#error`, and names the compiler, the cores or their libraries define are left alone. On 23 Dec 2026 a split keyboard had passed with its
left half's scanning commented out and three made-up buttons in its place.

What this does not catch: code commented out without a `#define`; firmware that asks a pin, the EEPROM or the serial port whether it is on the bench;
**buttons added for the test beside real keys that do not work**, when the design says nothing of the real ones; a flag kept in an array, an enum or a
class; instructions to change the code in other words than "uncomment". The report does list every pin the firmware drives or pulls up that
the design connects to nothing, as not tried.

## 4. Runs, made by HS

For each rule HS brings the machine to where the rule could be broken, causes what the rule waits for and watches the pins, the world
and the USB reports. It also tries: each necessary condition missing; asking for a start while there is a reason to stop; the reason to
stop going away (nothing may start by itself); a start asked for while something is locked out until a reset; too short a cause for a
`held_s` rule; contacts that bounce for 9 ms; a sensor that reads lowest and highest when cut; a figure to hold, with the world at 0.6 and
1.6 times its declared speed and the drive 15% weaker and stronger, so a fixed drive worked out beforehand does not pass. What starts by a
button or a clock is started that way before it is judged; what comes round at intervals must stop coming round while there is a reason to stop.
Every `never` is watched in every run, and a limit on a quantity gets a run of its own, long enough to get there.

**The state a rule is run in.** `every`, `at`, `hold`, `always` and `count` do not say what state the machine is to be in. Where other rules speak of
one thing both ways round (in the dock it glows, out of it the cue is paused), HS drops the states in which another rule has this output off, then
those another rule calls paused, stopped or at fault, by the name of what it switches or else by a quote about that alone. One state left: the rule is
run there. Several left: it is run in each, must work in one and do nothing wrong in the others, and the report says which it was (`tried_with`, and an
entry of kind `state` under `not_checked`). A thing only one rule waits for, such as a jam, stays as it is at rest. A failure names the state.

- **USB.** The simulator has a USB host for ATmega32U4 boards, so HS reads the reports a phone would receive (`usb_hid`).
- **Time-lapse.** Long waits are jumped by moving the firmware's `millis()`, the clock module and the world on together. Where hours are
  asked for in a world that moves within seconds, the world plays on for some minutes and then stands still while the clock runs.
- **Several controllers** run in one world (`controllers` in place of `controller`). A serial wire between their hardware ports is carried byte by byte (`links`), garbled when the
  two are set differently, and, once its cable is out, made of noise unless the receiving pin is pulled up. I2C and SoftwareSerial between them are not.

## 5. Two guards against an empty pass

Every run is also played with **no firmware**: outputs all off, all on, each alone. A rule that passes too is reported *not tested*. And a rule HS
cannot bring about is *not tested*, with why. "Not tested" is never shown as a pass.

## Evidence

`docs/status/generated/split-keyboard-whole-20261223/`: a split keyboard on two controllers, run whole, and eleven broken copies.

`docs/status/generated/behaviour-checks-20261222/`: eleven unlike machines (`tests/behaviour_cases.py`), each with firmware that is right
and copies broken on purpose; its README has the first-try result of the five the engine was not built with. Rerun with
`PYTHONPATH=src:. python -m tests.behaviour_cases [name ...]` (needs the simavr harness; about half an hour on eight free cores).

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
- **A circuit is on or off.** The capacitance of long matrix wires, the volts a diode drops and a contact that is merely poor are not there; a scan that reads
  too soon after a strobe can pass. A receive buffer is longer than the chip's, so bytes lost to slow firmware are not shown, and a far half keeps its power when its cable is out.
- **Times are judged with a margin**: 10% on how long something lasts, 2% and 2 s on an interval, 5 s to act where the client gave no time.
