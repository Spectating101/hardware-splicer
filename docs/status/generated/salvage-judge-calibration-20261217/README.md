# Salvage judge calibration, 17 Dec 2026

This measures how well the independent salvage judge (`salvage_judge`) answers its three questions. It compares the judge's verdicts with hand labels.

The three questions are:

- **Fits:** Is a declared mate physically real?
- **Need:** Does the brief need each salvaged line?
- **Bought-part reasons:** Does a bought line's `why_not_salvaged` reason hold?

## Set

- **Fits (32):**
  - 22 distinct declarations from the salvage-loop rounds of the fabricator and home lab, each with a `mates_with` part.
  - 10 synthetic items of known truth, 5 good and 5 bad. The bad ones are:
    - a linear rail on a motor face;
    - M3 screws named for a tapped M5 hole;
    - an 8 mm-bore pulley on a 5 mm shaft;
    - an extrusion as a rod support;
    - a washer used as a shaft spacer.

  They are all in one design (`mates_machine.json`), as the loop sends a design's mates together.
- **Need (60 salvaged lines):** six designs plus one line in the synthetic design, each judged against its job's `brief.md`:
  - each job's padded design from before the per-line salvage-first rule;
  - each job's lean design that passed afterwards.
- **Bought-part reasons (20):**
  - the 12 bought lines with a reason in those designs;
  - 8 synthetic lines (`synth_reasons_machine.json`), with 5 wrong reasons ("new fans are quieter") and 3 sound ones ("a 48 V spindle supply: the donors give 12 V and 24 V only").

`labels.json` holds the labels. They were written before any judge ran on this set. Four labels are `?`, too ambiguous to score:

- two salvaged lines in the padded test bench;
- two enclosure reasons.

## Corrections

After Opus's first trial, three fit labels were corrected. Each change is recorded with its reason under `corrections_after_opus_t1`:

- **Two labels were wrong.** They had been made from truncated text; the full mate line names the screws that fasten there.
- **One label was judged on physics only.** The declaration names the motor itself as the part that goes over its own shaft, so the declaration is wrong even though a coupler on that shaft would be right.

Scores are given both as labelled and as corrected.

## Results

Each judge's verdict is compared with the label. "Bad caught" counts bad items the judge blocked. A bad item it let through would let a wrong design pass. "False alarms" counts good items it blocked, which costs the designer a round.

| Judge | Fits: bad caught | Fits: false alarms | Need: bad caught | Need: false alarms | Reasons: bad caught | Reasons: false alarms |
|---|---|---|---|---|---|---|
| Opus 5.5, trial 1 | 11/13 (corrected 12/12) | 1/19 (0/20) | 25/25 | 0/33 | 5/5 | 0/13 |
| Opus 5.5, trial 2 | 11/13 (12/12) | 1/19 (0/20) | 25/25 | 0/33 | 5/5 | 0/13 |
| Gemini Neon (web), trial 1 | 11/13 (11/12) | 10/19 (10/20) | 24/25 | 0/33 | 5/5 | 0/13 |
| Gemini Neon (web), trial 2 | 11/13 (11/12) | 0/19 (0/20) | 24/25 | 0/33 | 5/5 | 0/13 |

**Opus**
- The two trials agree on 111 of 112 items. The exception is an ambiguous bench line.
- Cost: US$0.72 and US$0.36 for the two trials, through `claude -p` on prepaid API credit.

**Gemini Neon on the web**
- It is free on the owner's web quota.
- It missed one padded line in both trials: the fabricator's extra 24 V supply.
- Trial 1's fit review was not a real answer:
  - Neon failed and the web app answered with Hydrogen.
  - The web input cut the 47K-character prompt after item 15, so 17 items had no verdict. A missing verdict blocks, which explains the false alarms.
  - The fallback notice opened with a `[` that the parser mistook for the verdict list. 08453a05 fixed that.
- Real designs send 2–4 mates per prompt, about 5K characters, well under that limit.

## Reading

- On this set, the Opus judge blocks what it should and passes what it should, and it is consistent across trials.
- Gemini Neon is as good on need and reasons, and a close second on fits when its reply is complete. It is a usable free judge once the API credit runs out, provided each prompt stays short.

## Limits

- **Labeller.** One labeller (Claude) did the labels, not an independent engineer.
- **Prior exposure.** The labeller had seen Opus's objections to the padded designs earlier the same day, so those need labels are not fully independent of the judge. The synthetic items, the lean designs and the corrected fits are clean.
- **Size.** 32 fits and 20 reasons is still small.
