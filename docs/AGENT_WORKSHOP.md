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

Over MCP: `python -m hardware_splicer.mcp_server --workshop` lists ten tools, `hs_job_new` to `hs_job_keep`, which do what the
commands below do. Every other HS tool is found with `hs_job_tools` and run with `hs_job_use`.

## From a sentence to a design somebody has read

**1. Write the rules, before you design.** They are what HS will hold the firmware to. `hs-job help rules` has the form. Better still, have a
fresh sub-agent write them from the request alone. Every rule quotes the request; HS drops one whose words or figures are not there and says so.

```bash
hs-job new ~/jobs/lamp "A bedside lamp that comes on slowly over 20 s when I tap it, and goes off after 30 minutes" \
   --have "a dead laptop: screen lights up" --budget 600 --rules rules.json
```

This makes the folder in about ten seconds. Read `brief.md` (two pages): what is asked, what is tested, what cannot be, where things go.
Every figure HS assumed is marked as HS's own.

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
