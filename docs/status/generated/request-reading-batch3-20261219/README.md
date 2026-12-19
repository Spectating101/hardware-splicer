# Request reading, batch 3 (19 Dec 2026)

Ten more client requests with answer keys from Gemini Neon (`author_brief.txt`), written to be unlike batches 1 and 2:
chat messages with typos, forwarded emails, bulleted lists, long single sentences, limits stated indirectly ("wife
says keep it under 12 lb"), "NT$8.5k", mixed units. HS had not seen them. This is the first measurement of the
readers as they stood after the batch 2 fixes.

Two requests were repaired in transit and nothing else was touched: the web page rendered the text between two `$`
signs of the pineapple request as maths (rebuilt from the characters), and one request had unescaped quotes.

## What a scaffolded job enforces, against the keys (first read)

`score_enforced_limits.py` grades each of seven limits per job (budget in each currency, size, weight, ambient, runtime,
power limit): right, tighter than the client asked (the job fails closed, naming the field), or looser or missing (a
design could pass that should not).

| | Jobs with every limit right | Right | Tighter | Looser or missing |
|---|---|---|---|---|
| Patterns only | 3 of 10 | 61 of 70 | 4 | 5 |
| With the second reader (Sonnet), adoption rule on | 5 of 10 | 64 of 70 | 4 | 2 |

The patterns alone are at 2 or 3 jobs in 10 on every unseen batch, whatever they were fitted to before. The second
reader's value is in the last column: limits silently not enforced fell from 5 to 2.

## The misses, by cause

- **Both readers read the request and differ; the patterns' value is kept, and it was wrong all three times**
  (rinse water at 45 C taken as the room's 39 C; "NT$8.5k" read as NT$8.5; "110v" missed, so 10 A became 50 W on a
  5 V rail). All three fail closed and are listed as open in the brief. Across batches 2 and 3 the second reader was
  right on every row where the two differ (3 of 3). A third reader as tie-break is the next step; HS still does not
  pick between two.
- **HS's own conversion, fixed after this batch** (a fit, not a measurement): "8.5k" was not accepted as the figure
  8500, a size in "m, mm, mm" could not be converted, and "three vials" was not accepted as 3. With those fixed and
  the same recorded model rows, the second row of the table becomes 6 of 10 jobs, 65 right, 4 tighter, 1 missing.
- **A size given in one or two sides** ("fit thru a 60 cm hatchway and sit on a 35 cm deep bench") has no limit in
  HS to hold it. Three requests. The brief now quotes these to the designer; nothing checks them.
- **Both readers took the chamber's 37 C for the room's** (microplate lid): tighter, fails closed, not flagged.
- **The one limit still missing is a disputed key**: "Runtime: at least 3.5 hours per day" on a wall plug is keyed as
  3.5 hours without charging. Neither reader took it so.

`second_reader_sonnet.json` is the first read, unmodified.

## Third reader as tie-break (added later on 19 Dec)

Where the patterns and the second reader both read a limit and differ, a third reader is asked. A figure that two of
the three give, each from words that are in the request, replaces the patterns' figure; the brief lists it first with
both quotes. If the third reader gives the patterns' figure the row closes with nothing changed; if it gives neither,
the row stays open. The supply rail is never taken from a reader.

Two rows in this batch qualified. The third disagreement above, "NT$8.5k", did not: in the recorded reading that fact
was dropped before HS accepted "k" as thousands, so the patterns' NT$8.5 has no second figure beside it and stays open. The third
reader was Claude Haiku through `claude -p` on the subscription (notional US$0.023 for both), not Neon, because Neon
wrote these requests. `third_reader_haiku.json` is its reading, unmodified.

| | Jobs with every limit right | Right | Tighter | Looser or missing |
|---|---|---|---|---|
| With the second reader | 6 of 10 | 65 of 70 | 4 | 1 |
| With the second reader and the tie-break | 7 of 10 | 67 of 70 | 2 | 1 |

Both rows went to the key's value: the cart's 39 C in place of the rinse water's 45 C, and 1100 W (10 A at 110 V) in
place of 50 W. Both changes loosen what the job enforced, on the agreement of two model readers against the patterns.
That is the direction that needs watching, and two rows is not a measurement of how often the two models are wrong
together. Batches 1 and 2 have no row where the readers differ, so they add nothing here. Haiku and Sonnet are the
same maker's models; a reader from another maker would be a more independent third.

Rerun from the repository root with `PYTHONPATH=src`: `python docs/status/generated/request-reading-batch3-20261219/score_enforced_limits.py` followed by the paths of `requests.json`, `second_reader_sonnet.json` and `third_reader_haiku.json` in this folder.
