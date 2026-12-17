# Held-out jobs from outside authors

These are jobs HS's own developers did not write. The aim is to test HS on requests nobody tuned it for.

| Job | Request and delivery checks by | Suite reviewed by |
|---|---|---|
| `tea-drying-cabinet` | ChatGPT (gpt-6-luna, Codex account b), 18 Dec 2026 | Gemini (Desktop Commander chat), 18 Dec |
| `rice-field-water-sampler` | ChatGPT (gpt-6-luna, Codex account b), 18 Dec 2026 | not yet |

Each job has five files:

- `job_spec.json`, `brief.md` and `generic_acceptance.py`: written by `prompt_to_job.scaffold_job` from the client's words, unedited. The generic checks cover budget, power path, runtime, heat, size and mass, the parts list and salvage.
- `function.py`: what the machine must DO. These are the author's delivery checks, run as physics from the design's declared hardware, plus the design's own firmware in a simulated chip (firmware_sim, simavr) against a plant model. Constants HS had to add are marked (HS) in the file.
- `acceptance.py`: runs both, through `_shared/wrap.py`.

## What the outside authors changed

- **Parsing bugs.** The first two requests broke `prompt_to_job`'s reading of numbers: "2,000 g" became 0 g, "NT$3,500" was also read as US$3,500, and a stated power limit was never enforced. All three are fixed in a294e4a3.
- **A withdrawn check.** ChatGPT first required a 20-minute warm-up. The physics showed 60 W cannot heat a wet load that fast, so it withdrew the check: the client never asked for one. The warm-up is now reported, not judged.
- **Gemini's review.** It confirmed that generated suites let a salvaged part from an unknown donor pass at NT$0 (fixed in 1a80efad). It also found that firmware choosing a fixed heater duty once at start-up could pass the dryer's hold test, and that several declared numbers could be gamed. All of these were fixed before any designer ran.

## Suites checked against known designs (scratch, 18 Dec)

| Suite | Good reference | Broken designs, all failed |
|---|---|---|
| Dryer | passes: 0.22 m/s per shelf, 46.2 W at full heat | 7: no stall cut-out; heater always on; 36–44 °C band; fan at full speed (65 W); fan claimed bigger than any donor; under-declared load; open-loop firmware |
| Sampler | passes: 1.59 L/min, 248 mL per bottle, 11.3 W | 4: no dry-run stop; all valves open at once; bilge pump (41 W); hose too short to reach the ditch |
