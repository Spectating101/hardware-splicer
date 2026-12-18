# Request reading, batch 2 (19 Dec 2026)

Ten client requests with answer keys, written by Gemini Neon from `author_brief.txt`. HS had not seen them. The brief
asked for labelled sides in any order, footprints with a height, number words, distractor figures (material handled,
an old machine's size, a price per kilo) and requests that say size or weight does not matter.

## First read, before any change

| Reader | Requests fully right | Fields right |
|---|---|---|
| HS patterns (`prompt_to_job.scope_prompt`) | 2 of 10 | 62 of 70 |
| Second reader (`request_reader.read`, Claude Sonnet 5.5, subscription login) | 9 of 10 | 69 of 70 |

The patterns' eight misses are in `pattern_reader_first_read_misses.json`: five sizes (sides named before the figure,
a footprint plus a height, an old machine's size taken as the limit), two power limits (a breaker named before its
amps, "max power limit of 350 W") and a price per kilo taken as the budget. The patterns had been fitted to batch 1,
and that fit did not carry over.

The second reader's one miss was HS's own arithmetic, not the model's: it kept "at most 20 A" on a 12 V vehicle line
and did not multiply it into watts because the supply was not mains.

`second_reader_sonnet.json` holds each reading and its reconciliation against the patterns as they were. All eight
pattern misses came out as open rows. One further row was open where the patterns were right (the 20 A case).

## What changed because of it

- The patterns now read those forms. They score 10 of 10 here, which is a fit to this batch and says nothing about the
  next one.
- A current limit times the named supply voltage is a power limit on any supply.
- A scaffolded job enforces a limit the patterns did not read when the second reader's words and figure are in the
  request. Where the two readers both read the request and differ, the patterns' limit stays and the row is open.

The first-read row is the measurement. Fields scored: budget, size, weight, ambient, runtime, supply voltage, power
limit. Setpoints, schedules, owned devices and fault behaviours are in the keys but are not scored here.

## Neon's review of the adoption rule

Neon (thinking high) was given the first version of the rule, which took any quote-checked figure where the patterns
read nothing. It found that this could replace one of HS's own defaults (165 x 95 x 35 mm, 500 g, 2 h) with a looser
figure, so a design could pass that failed before, and that the scaffold trusted the reader to have checked its own
quotes. Both are fixed: a second reading may add a limit or tighten a default and never loosens one, and the scaffold
re-checks every fact against the request and converts the limits itself. Neon also advised keeping the patterns'
value where the two readers differ, not the stricter of the two; that is what HS does.

Still true after the fix: a distractor the second reader takes for a limit ("use a 120 g fan") is enforced when the
patterns read no weight at all. The job then fails naming the field and the quote, which a person can overrule.
