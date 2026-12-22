# A split keyboard on two controllers, run whole (23 Dec 2026)

`projects/split_keyboard_from_two/firmware`: two compiled Arduino sketches on two simulated ATmega32U4s, 75 switches with their diodes, the
serial wire between the halves and a USB host, judged by HS's behaviour checks. How that works: [`docs/BEHAVIOUR_TESTS.md`](../../../BEHAVIOUR_TESTS.md).
Everything here is simulation; nothing was built. Rerun with `PYTHONPATH=src python projects/split_keyboard_from_two/whole.py`.

| File | Holds |
|---|---|
| `proof.json` | the firmware as designed, and eleven copies broken on purpose, each with what HS said |
| `reading.json` | the rules a model (Gemini Neon) read from the client's request with the reader as it is now |

**Before this, HS had passed another design for the same request that does not work** (job `7d09f9d3006b`): its left half's scanning stood behind a
commented-out `#define`, and three made-up buttons were tested in its place. It is now refused, with the line and the name. With the left half
switched on and its real keys bound, that firmware can be tested, and fails on one thing: ten keys held at once, of which its report carries six.

**What went wrong on the way**

- The first run failed firmware that was right: two names for one switch were taken for two keys, so the letter counted as a stray report. Fixed in HS.
- simavr joined two USB reports sent within a millisecond into one, so a key could seem to stay down after it was let go. The harness now takes them apart.
- A first version of the reader's new instructions made the model leave out two rules it had read before (Shift with a letter, and letting go within
  50 ms). With an example of each it reads all five; one reading each, so how often it does is not known.
- No fault was found in the split keyboard's own firmware. All eleven broken copies were caught on the first try.
