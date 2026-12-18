# Request reading, batch 1 (18 Dec 2026)

Ten requests for small machines, each with an answer key, written in one call by Gemini Neon (web, account a) without
sight of HS's code. `requests.json` holds them as received. HS's reader (`prompt_to_job.scope_prompt`) was run on each
unedited: `scope_before.json` at b2049b57, `scope_after.json` with the fixes this batch led to.

| | Before | After |
|---|---|---|
| Requests whose budget, size, mass, room temperature, runtime and power limit all match the key (`tests/test_request_reading_batch1.py`) | 3 of 10 | 10 of 10 |

What was wrong, by kind:

- **Size.** "45 cm long, 30 cm wide, and 28 cm tall" and sizes in inches were not read, and the pocket-sized default (165 x 95 x 35 mm) was held against them. The same default was applied to a tray indexer that gave no size, because "one step" matched the word for a STEP file.
- **Mass.** Pounds were not read. "500 g of rolls" became the machine's weight limit although the client wrote "no weight cap".
- **Wall limit.** "A 20 amp shop circuit" and "a 10 amp limit" on wall power were read as a load on a 5 V rail (50 W) instead of the circuit's limit (2200 W and 1100 W).
- **Room temperature.** The first temperature in the text was taken as the room's: an air setpoint (45 C) instead of "the shed gets up to 38 C", a vent trigger (26 C) in a van, and the default instead of "ambient heat up to 45 C".

After the fixes the seven earlier held-out jobs read exactly as before.

What the reader still does not do, and this test does not score:

- **Devices the client owns.** Eight are named across six requests; two are in the donor catalogue and were offered (hair dryer, power-window motor). The other six (cash-drawer motor, barcode scanner, e-scooter, microwave turntable motor, solar garden lamp, bilge pump) are dropped without a word.
- **Schedules, setpoints and fault behaviours.** "At 07:00, 13:00 and 18:30 for 20 minutes", "between 40 and 45 C", "if the drum stops turning, cut the heater" are not read at all. They reach a job only through a hand-written `function.py`.
- **Solar and vehicle power** are not told apart from a battery.

The fixes are tuned to these ten requests. The measure that counts is the next unseen batch.

## Second reader (19 Dec)

`request_reader.py`: a model lists the facts with the request's own words, HS keeps a fact only if its words are in the
request and its figure is in those words, converts the units itself, and lays the result beside the pattern reader's.
Trial with Claude Sonnet 5.5 (subscription), which did not write the keys: `second_reader_sonnet.json`.

| | Pattern reader | With the second reader |
|---|---|---|
| Requests read | 10 | 10 (7-11 s each) |
| Fields where the two readers disagree | | 0 |
| Devices the client owns, found (key: 8) | 2 | 8 |
| Schedules read (key: 2 requests) | 0 | 2, same times as the key |
| Fault behaviours read (key: 10) | 0 | 10 |
| Setpoints read (key: 27) | 0 | 27 kept |
| Facts dropped by HS | | 3 of 139 |

The three dropped facts were real but gave a figure the client wrote as a word ("beep three times", "once per minute",
"one sticker at a time"); HS only accepts a figure that is in the quoted words as digits. Not scored here: whether each
setpoint's role (target, minimum, range) matches the key, and whether the model missed a fact the key has only in prose.
A first attempt with Gemini Hydrogen did not run (the model is no longer offered on the web); the reader reported "no
model answered" for each request and settled nothing.
