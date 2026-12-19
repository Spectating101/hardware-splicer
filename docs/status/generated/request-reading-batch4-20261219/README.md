# Request reading, batch 4: requests written to make the readers disagree (19 Dec 2026)

Twelve client requests with answer keys from Gemini Neon (`author_brief.txt`). Each was to hold at least two traps: a
limit beside a distractor of the same unit, a breaker beside what the old motor drew, a carried weight beside a courier
limit, a figure corrected later in the same message, two currencies where one is the budget, a daily duty time that is
not a battery life. HS had not seen them, and nothing was changed in HS before the numbers below were taken.

The requests came out shorter (65 to 116 words) and more alike than asked. Two were repaired in transit and nothing
else was touched: the web page rendered the text between two `$` signs as maths in the guava and cassava requests
(rebuilt from the characters).

## What a scaffolded job enforces, against the keys (first read)

Scored by batch 3's `score_enforced_limits.py`: seven limits per job, each right, tighter than the client asked (the
job fails closed, naming the field), or looser or missing (a design could pass that should not).

| | Jobs with every limit right | Right | Tighter | Looser or missing |
|---|---|---|---|---|
| Patterns only | 1 of 12 | 62 of 84 | 11 | 11 |
| With the second reader (Sonnet) | 2 of 12 | 70 of 84 | 12 | 2 |
| With the second reader and the tie-break as shipped (Haiku third) | 2 of 12 | 71 of 84 | 12 | 1 |

The second reader again does its work in the last column: limits silently not enforced fell from 11 to 2. Whole jobs
right stay low because almost every job keeps one limit tighter than the client asked.

## Rows where the patterns and the second reader both read a limit and differ

`disagreement_rows.py` lists them. Six rows:

| Request | Limit | Key | Patterns | Second reader | Third reader (Haiku) |
|---|---|---|---|---|---|
| aquarium | budget NT$ | 9000 | 9 ("NT$9k") | 9000 | none |
| tofu press | size mm | 600 x 500 x 400 | 600 x 450 x 400 (the corrected typo) | key | key |
| dragonfruit | size mm | 700 x 500 x 450 | 400 x 300 x 200 (the crate it holds) | key | key |
| nori box | power W | 120 | 1100 (10 A x 110 V) | 120 | 120 |
| sesame | budget NT$ | 11000 | 11 ("NT$11k") | 11000 | 11000 |
| cassava | budget NT$ | 10200 | 8800 (the figure taken back) | 10200 | 10200 |

- The second reader gave the key's value on 6 of 6; the patterns on 0 of 6. With batch 3: 8 of 8 and 0 of 8.
- Two of three agreed on 5 rows, all on the key's value. One (nori) is the harder ask and is now enforced. Four are
  looser than the patterns' reading: nothing enforced changes and the brief puts them first for a person to confirm.
- No row here, or in batch 3, has two model readers agreeing on a wrong figure. Seven agreeing rows is still too few
  to let a majority loosen a limit, and both models are the same maker's.

## Neon as the third reader: did not work

Neon read 5 of the 12 requests (`third_reader_neon.json`); the other 7 came back as "not the JSON asked for", among
them all six requests above. The cause is the Gemini web page, not the model: a reply that quotes two currency figures
has the text between the `$` signs rendered as maths, and the JSON is lost. Asking for the JSON in a code block made
it worse (the page shows a collapsible tree that cannot be read back). So there is no reading from a second maker on
any disagreement row, and Gemini through the web page cannot be relied on as a reader for requests that give two
prices.

## What still goes wrong, by cause

- **"Runs 5 hours a day on mains" read as a battery life** by the patterns (five requests). Tighter, fails closed.
  The second reader says nothing about runtime there, so the row is not a disagreement and no tie-break is asked.
  Three of the five are on a battery, solar kit or car socket, where reading "3 hours a day" as how long the battery
  must last is a fair reading and the key's "not a limit" is mine to dispute; left as it is.
- **"NT$9k" read as NT$9** by the patterns (two requests). The reader accepted "k" since batch 3; the patterns did
  not. Fixed after this batch was scored (a fit, not a measurement): the last row of the first table becomes 3 of 12
  jobs, 73 right, 10 tighter, 1 missing, and the aquarium and sesame rows above are no longer disagreements.
- **Keys I would dispute**, not counted differently above: rice-bran oil (fuse 10 A at 12 V is 120 W, the key takes
  the 160 W "peak surge"; HS enforces 120 and is marked tighter), dragonfruit ("nominal 65 W" keyed as the cap), sago
  ("normal draw 22 W" keyed as the cap), aquarium ("the inverter peaks at 250 W" keyed as the cap).

## Cost

Neon wrote the batch on web quota. Sonnet read 12 requests for a notional US$2.46 and Haiku for US$0.13, both through
`claude -p` on the subscription; no API key was used.
