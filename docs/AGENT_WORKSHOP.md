# The agent's workshop: `hs-job`

For a strong agent (Claude Code, Codex or any other with a shell or MCP) that designs a machine and wants it tested,
argued with and read by somebody else. You design. HS tests, looks things up, builds the 3D model from your list, and
keeps an honest record. Read this page and start; you need no other file and none of HS's code.

## Set up

```bash
export PYTHONPATH=/path/to/Hardware-Splicer/src        # or: pip install -e .  which gives the hs-job command
alias hs-job='python -m hardware_splicer.agent_job_cli'
```

Python 3.11 or later. The outside tools (arduino-cli, the AVR simulator, a CAD Python, ngspice, Blender) come from `hs-tools`;
`hs-job` finds them by itself. What is missing is said in the answer and never counted as a pass.

Over MCP: `python -m hardware_splicer.mcp_server --workshop` lists twelve tools, `hs_job_new` to `hs_job_keep`, which do what the
commands below do. Every other HS tool is found with `hs_job_tools` and run with `hs_job_use`.

## Working in a project together with the person

A project open in the app can be worked on live: the person writes, points at a part, stops and goes on, and sees each file as it is saved. HS owns the desk (a copy of the
project), the conversation, the events and the memory; the agent is a plug (`work_agents.py`), and another one can take over in the middle.

- **An agent HS starts** runs behind two walls (`work_wall.py`): it writes on the desk and in a scratch folder, reads the system and HS, has the web for reading, and sees nothing else of the
  person's disk, no login and no key. It has a real shell with every tool of `hs-tools`, and skills under `/hs/skills`. `hs-ask check`, `look-over`, `map "NAME"` and `judged` ask HS outside.
- **An agent in your own terminal** joins with `python -m hardware_splicer.work_outside BUILD come --who "Name"`, or `hs_work` over MCP: the answer names the desk. Then `say`, `do`, `did`, `go`; every
  answer has what the person wrote meanwhile. It keeps the rights it has; HS's walls are not round it.

What lies on the desk becomes the project only when the person keeps it. HS then writes standing, tests and reviews itself: what passed on the version before is "not tested" on the changed one.

## What HS does not test

HS tests the firmware, the fit, the prices and the power. **Passing says little about whether the thing works.** A bird feeder made with HS passed and would have jammed at once, on
kernels wider than half its slot; the designer had written "flow: not tested". So before anything else name the three things most likely to make yours fail in reality (physics, the inside
of an old device, a shop part, the person), and try the cheapest test of each: your own simulation, a sum, a look at a page, the first step of the build. They go into the guide under
`## What can still go wrong`: what, the cheapest test, what it costs. HS shows them first, before all that passed.

## Before anybody buys

`hs-job worth path/to/design` says what the thing is worth: what one costs with delivery, tools and hours, what a finished one fetches, who asked for it, what is left on one and on each of ten,
and one verdict by rule (build it to sell, build it for yourself, buy it, mend it, sell the parts, do not, not enough known) with the one thing to find out next. It reads the parts list, `buy_instead` and the
fields in `design/worth.json` (`hs-job help worth`), and opens the named pages itself. `hs-job worth --fields wish.json` answers for a wish with no design yet. A find without page and day counts for nothing,
an asking price is no sale, and it takes no verdict from you.

`hs-job before-buying path/to/design` works on any folder with a parts list and steps, no job needed. It opens each bought line's page and writes three things to read: each part beside
what its page says and shows, the joints, and the order of work. What rules can see it says itself (`WRONG`, `look`); **most real errors are found by reading**, so do that, or give each page to a fresh sub-agent.

`--read` has a fresh Claude read it all, with the shops' pictures (the owner's plan, where he turned that on; about fifteen to twenty minutes). Before that it draws the design's own model of each bought part beside the shop's photograph, from the same angle, and the reader names every difference. It answers with what is wrong, where it was seen and what to do instead, what
could not be checked, and the three things most likely to make it fail. In the app the same is the button "Check before I buy" on a project's parts page; over MCP it is `hs_job_before_buying` with `read: true`.

`hs-job photo design/cad/assembly.step picture.jpg "Relay board" "Relay K" --box 0.1,0.2,0.9,0.8` does that for one part while you draw. It writes a sheet: the photograph, then your bodies from the angles that fit
its outline. Open it and look. The figure for the outline is no verdict: a relay board with its pins in the wrong place had 97 of 100. The part has to stand whole on a plain ground; else it says why it could not.
Over MCP it is `hs_job_beside_photo`. A 3D shape made by AI from one photograph is no source for a size: its front is right and its depth is guessed.

## From a sentence to a design somebody has read

**1. Write the rules, before you design.** They are what HS will hold the firmware to. `hs-job help rules` has the form. Better still, have a
fresh sub-agent write them from the request alone. Every rule quotes the request; HS drops one whose words or figures are not there and says so.

```bash
hs-job new ~/jobs/lamp "A bedside lamp that comes on slowly over 20 s when I tap it, and goes off after 30 minutes" \
   --have "a dead laptop: screen lights up" --budget 600 --rules rules.json
```

This makes the folder in about ten seconds. Read `brief.md` (two pages): what is asked, what is tested, what cannot be, where things go.
Every figure HS assumed is marked as HS's own.

Give each thing under `--have` the name that stands on it ("Xiaomi 11 Lite 5G", "Epson L3110"). The answer says what HS took it for; where the name leaves the kind open it says
"not sure" and never guesses: then say it, `--have "Xiaomi 4C = wifi router: dead"`. Where HS has a map made on that very model, the brief holds its figures with their sources, and HS's tests
hold the parts list to them. For a device without a map, `hs-job map-device "Casio XJ-A142"` (`hs_job_map_device`) has a fresh Claude look it up on the owner's plan, where he turned that on, in ten to forty
minutes; the map says of itself that nobody checked it.

**2. Design.** Everything goes under `design/`. Copy `machine.example.json` to `design/machine.json` and fill it in: it has every field and
every signal name this job needs.

```bash
hs-job help                       # the how-to pages: parts, world, power, model, ...
hs-job tools find "price of a part"
hs-job tools show hs_machine_model
hs-job use hs_price_parts '{"query": "MOSFET 模組", "shop": "ruten"}'
hs-job use hs_machine_model @design/cad/assembly.spec.json
```

Salvage first: a part from a dead device, then a bought one, then a made one. Take prices and links from `hs_price_parts`, or call the figure an estimate.

**3. Check as you go.** Seconds, and each answer names the thing, where it is, how far off, and what would pass.

```bash
hs-job help wiring                # write which pin goes to which; HS knows the volts of some 80 boards
hs-job check                      # files, parts, power, wiring, firmware, fit, model, guide
hs-job check wiring firmware      # just these
hs-job check r2                   # one rule in the simulator, with its moments: what HS did, what the machine did, when
```

**4. Run everything.** `hs-job run`. Only this counts. It repeats only what your changes touch: an unchanged design takes a second.

**5. Argue, if a test is wrong.** `hs-job dispute r2 "why"` writes a case for a reader who is not you. Their JSON goes back with
`hs-job ruling D1 answer.json --by "who"`. Ruled wrong, the test is *not tested*, never *passed*, unless they wrote a corrected rule and your design passes that.
Never bend a good design to a wrong test, and never edit `acceptance.py` or `function_spec.json`: HS sees it.

**6. Have it read.** `hs-job review` writes a pack and one line to give to a fresh sub-agent. Give it nothing else. Then
`hs-job reading answer.md --by "who"`, and for each finding `hs-job answer R1-1 mended "what changed"` or `no-fault "why, with the figure"`, or `left-open "what to do about it"`: true, not mended, and shown with the design.
Run again, and `hs-job review` again: the second reader goes through your answers. This round finds what no test looks for; do not skip it.
A fresh Claude is the reader to have: seven of them brought 40 findings on one design, all of them accepted; Gemini Neon brought two, both wrong.
Without sub-agents, `--ask` has HS find the best reader it can reach: Claude on the owner's plan where the owner has turned that on, then Opus, then Neon. The result says who read it.

**7. Keep it.** `hs-job picture` (look at it), then `hs-job keep --summary "what it is and does"`. The folder becomes a project in the app, with its
true standing (a finished design made without `hs-job` goes in with `hs-project keep`, see AGENT_QUICKSTART.md): *unfinished*, *passes HS's tests, not reviewed*, or *reviewed, not built*. You cannot set that yourself.

**When the request changes midway:** `hs-job change "It should also beep"`, or `--replace "30 minutes" "20 minutes"`, `--budget 800`, `--rules new.json`.
It says which rules are new, changed or gone, which files speak of them, and which of the new words no rule covers yet.

**When one size changes:** `hs-job set ring.bore=155`. For that the design keeps its pieces and sizes in one file, `sizes.json`: named figures, formulas that follow from them, and the
pieces. HS makes the 3D model, dimensioned drawings, cutting list and cutting files, the lines of the parts list that hang on a size, the marked figures in the guide and the checks from it,
and says what changed, what no longer fits and which sentences still name the old figure. It works on any folder, also one that no job made, and piece by piece: what is not in the
file stays as it is. `hs-job help sizes` has the form, `hs-job sizes` lists the figures. A price seen for another size becomes an estimate, and a design that was read before the change is unfinished again.

## What the words mean

| | |
|---|---|
| passed | HS ran it, and the design did it, in every run |
| not tested | nothing was shown, for the reason given. It is still asked for |
| fine | a quick check found nothing. Not a verdict |
| reviewed | a reader who did not design it went through the design as it is now, and nothing that blocks is open |

Nothing HS says means that a thing was built, measured or is safe to power. Who read a case or a design is recorded as you say it; HS marks the readings it asked for itself.

## In the folder

`brief.md`, `request.txt`, `rules.json`, `machine.example.json`, `design/` (yours), `notes.md` (yours: a reviewer does not see it), `result.json` (the last full run),
`disputes/`, `reviews/`, `job_log.jsonl` (each check, with its seconds), `project.json` (after keep).
