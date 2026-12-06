# Replay rubric (written before any sealed file was opened)

HS commit under test: 625669e7 (origin/main). Runner: run/run_cases.py, which uses only cases/*/intake.json.
The agent (Claude) chose every tool input from the intake alone; choices are in the script.

Per case, four questions, each answered yes / partly / no with the evidence line:

A. Expressible: could the joint be given to HS's tools at all (hs_adapter_bracket for the mechanical part,
   hs_harness_check for wiring), without inventing geometry the intake does not have?
B. Measurement recall: for each item in the sealed "measurements_that_mattered", did HS's output name that specific
   quantity for that specific part (in to_measure, to_look_up, an assumed-input line, or a check's dependency)?
   A generic "unknown" or a not_checked boilerplate sentence does NOT count.
C. Problem flagged: if the sealed file has a first_attempt_problem or wiring_problem, did HS produce a finding that
   names the same cause (same part and same quantity or same wiring fault)? Generic lines do not count.
D. Geometry match: where HS produced a solid, do its hole positions and opening agree with the as-built adapter's
   published numbers within 0.5 mm? Not applicable when A is no.

Also recorded: anything HS asserted that the sealed outcome contradicts (a wrong pass or a wrong number).
Scoring is done once, after run/outputs.sha256 is written. A case later used to change HS is spent.
