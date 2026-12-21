# Hardware Splicer

**Integrated GitHub features:** [available functionality, entry points and combined validation, November 16, 2026](docs/GITHUB_FEATURE_INTEGRATION_2026-11-16.md).

**Where things are:** start at [`docs/README.md`](docs/README.md), an index of the documentation grouped by audience.
Release notes are in [`docs/releases/`](docs/releases/) and dated plans, audits and strategy notes are in [`docs/archive/`](docs/archive/).

**Mission and operating contract:** [`docs/HARDWARE_SPLICER_MISSION_FREEZE.md`](docs/HARDWARE_SPLICER_MISSION_FREEZE.md).

**Hardware Splicer (HS) is an engineering toolbelt and checking layer for AI agents building hardware from whatever parts are on hand: new, off-brand or salvaged from dead equipment.** A part is a part. HS describes a catalog IC and a sub-assembly pulled from a dead device by the same interfaces and electrical and mechanical limits, drives real tools (KiCad, CadQuery, FieldCraft, PrusaSlicer, QEMU) to design and check the missing glue (adapter boards, printable brackets, firmware shims), and flags defects in software before anything is ordered or printed. Nothing is marked build-ready without physical proof.

**Only want a KiCad board checked?** `hs-preflight PROJECT` runs HS's rules, KiCad's schematic and board checks, kicad-happy, the parts check against the distributor's listing and an optional model read of the netlist, and writes one report.

## From a request in plain words to a checked machine design

```bash
hs-request "Hold 2 L of soy wax at 65 C in a steel pot. Cut the heat if the probe fails or the pot passes 80 C." \
  --out jobs/wax --second-reader --run
```

HS reads the request, quotes back each figure it found, writes function tests from those figures, asks a model to design the machine (parts list, wiring, firmware), and runs the firmware in simulation against a model of the heated mass until every test passes or it stops with a reason. Run without `--run` to get the job and its tests only.

| Measured on requests HS had not seen | Result |
|---|---|
| Ten heater and warmer requests, start to finish with no person in the loop | 9 designs passed; 1 request stopped as a question to the client because it contradicted itself |
| Twenty further requests, start to finish | 17 designs passed on the first attempt; 3 were stopped by faults in HS or its remote simulator and passed when run again after the fix |
| The same twenty, request to test plan | 60 of 60 temperatures and 17 of 17 fault reactions read correctly |

Records: [`docs/status/generated/hands-off-heaters-20261221/`](docs/status/generated/hands-off-heaters-20261221/README.md), [`docs/status/generated/hands-off-heaters-20261222/`](docs/status/generated/hands-off-heaters-20261222/README.md) and [`docs/status/generated/generated-function-checks-20261220/`](docs/status/generated/generated-function-checks-20261220/README.md).

**What a pass means.** The firmware held the temperature the request asks for and reacted as asked to a failed probe, a stuck heater and the other faults the request names, in simulation; the parts list, power budget and circuit checks hold.

**What a pass does not mean.**

- **That the parts fit or are the right parts.** Two outside readers went through passing designs. Every design read closely had defects of this kind that HS does not test: a heating pad twice as wide as the cup it wraps, a door switch wired the wrong way round, a fuse whose link is for a different part, a mass figure off by 40%. The findings, with which were checked and which were false, are in [`second_judge/`](docs/status/generated/hands-off-heaters-20261221/second_judge/findings.json).
- **That anything the request asks for outside heat control works.** HS lists those lines as "not tested" in the job and in the result.
- **That it was built.** Nothing was.

**Limits.** HS writes function tests for one machine type today: something heated and held at a temperature. Other machines get the general checks only. The designer and the readers are language models reached through your own sign-ins; HS ships none, and a different model will give different pass rates. An optional second read of a passing design (`--review-model neon`) sends claims back to the designer once; measured on nine designs it was right about one blocking claim in three and found one known defect in six, so it is a reader, not a check.

**Salvage is the hardest case, and the one that proves the engine.** A new catalog part arrives with a datasheet and a standard footprint. A salvaged part arrives with unknown geometry, pinout and ratings, so the same engine has to ask for measurements and compose adapters. For each objective HS therefore tries salvage or adaptation first, a finished or used product second if that costs less, and new design only for what is left. It records why each earlier option was dropped, and its bill-of-materials check (`hs_bom_check`) requires every line to say whether the part is new, used or salvaged, names the donor of each salvaged part, and keeps a list with no salvaged part open until it says why. The rule and its reasons are in [`docs/HOW_HS_WORKS_20261126.md`](docs/HOW_HS_WORKS_20261126.md).

What is in the repository today:

- **A toolbelt of 78 engineering tools.** They cover schematic and board review, salvage planning, build and bench gates, CAD, stress and print checks, and routing. One workbench, served at `/` by `make serve`, runs every one from a single explorer. The same tools are reachable over REST and over MCP (83 tools on MCP: the 78 plus five that call model APIs or read photos from arbitrary paths, which stay on MCP only, for a local trusted agent).
- **Outside tools, installed from pinned recipes.** HS does not rewrite routers, checkers, CAD or slicers. `hs-tools install NAME` installs each one from a recipe that fixes an exact version or commit and writes the paths HS reads. FreeRouting, kicad-happy, DEADBOARD, CadQuery and mesh2cad have been installed this way into a scratch folder and checked. The recipes for Copper, KiCadRoutingTools, KiCAD-Prism, FieldCraft and PrusaSlicer have not been run through the installer yet.
- **A combined schematic review.** `hs_review_kicad_schematic` runs HS's own rules, KiCad ERC and kicad-happy together and reports each checker's counts, or why one did not run.
- **A model read whose wiring claims are checked.** Asked for by name (`also: ["model_read"]`, or `hs-preflight --model-read`), a language model reads the whole netlist for defects no rule lists. Every connection a finding cites is checked against the netlist and the finding is dropped if one is not there; a second call then tries to refute each finding and marks it upheld or disputed. On 61 real bugs from 58 projects that no checker here had seen, it caught 29; KiCad ERC caught 13, kicad-happy 15, HS's rules 7, those three together 20, and all four together 36. On 33 shipped open boards it raised 8 upheld findings, and 26 boards got none. Record: `examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json`.
- **One record of how well each number is known.** Every parameter of a part, catalog or salvaged, carries its basis: datasheet (with the source), measured (with instrument, tolerance and conditions), given, assumed or unknown. `hs_measurements_needed` lists what is missing, unknown or assumed for a check, and turns the unknown findings of a part-substitution report into plain instructions: what to measure, with which instrument, under what conditions, with the safety warning, and what only a datasheet can give. `hs_record_readings` keeps typed readings on the project after checking unit, shape and plausible range. Recording a reading never passes a check: every earlier check on the project becomes open until it is run again, unless the reading names the checks that used it.
- **A printed adapter from measured hole patterns.** `hs_adapter_bracket` takes the mounting holes of the parts as measured and writes STEP, STL and a 1:1 paper template to lay on the parts before printing. It makes a flat plate carrying two to six patterns, an L bracket, or a spacer two parts share one pattern through; a side may have a round opening such as a fan's air path, a plate side may have a collar for a duct, and a side can take its pattern from the readings recorded for a part, basis included. Holes are drawn 0.2 mm over the ISO clearance because printed holes come out small. Falling short of a rule of thumb (edge distance, web, rim, screw-head clearance) is reported as unknown with the plastic that is left; only geometry that cannot be made stops the solid. With a load and an allowable stress it checks bending at the root. It holds no strength figure for any printed plastic, and an input marked as assumed keeps the verdict at unknown.
- **One command before ordering.** `hs-preflight PROJECT` runs every check that can run on a KiCad project (the schematic review, the parts check against the distributor's listing, KiCad's board check with schematic parity) and writes one report: what to stop and look at, what ran, what did not and why, and what no check covers. It never says a board is good.
- **A wiring check for builds with no board.** `hs_harness_check`, and `hs-preflight --harness FILE`, check a declared point-to-point harness (endpoints with their pins, wires between pins) for shorted supplies, missing references, voltage and current limits on whole nets and single-driver signals, and write a cut list and a WireViz document. Run this way, with no bill of materials and no registered sources behind it, the check never passes: it lists the harness's own open issues and says once what it did not assess.
- **Authority is never implicitly upgraded.** Importing, composing, diffing and reviewing report state; none of them marks a design build-ready. A model's suggestion never becomes a physical instruction on its own say-so, and simulated bench readings are labelled as simulated.

Measured limits:

- **On four builds other people made, the bracket generator could take none of the joints.** A replay on documented builds (a fan-to-duct adapter, three fans on a heatsink plate, a shaft-to-wheel hub, a two-fan spacer), with the outcomes sealed until HS's outputs were hashed, found that two hole patterns on a plate or an L is narrower than what people build. HS passed nothing wrongly. The harness check was usable on both builds with wiring and blocked the one topology a builder suspected. Record and rubric: `examples/replay_trial_20261206/`. It is replay evidence, not physical proof, and those four cases are now spent.
- **Nothing has been fabricated or measured.** The JLCPCB order for HS-BUS-A, a USB to DYNAMIXEL bus board, is prepared but not placed or paid. Every result here is software evidence, not proof that a board works.
- **The measurement instructions are untested bench advice, and few tools read the basis of a number yet.** The table behind `hs_measurements_needed` was drafted by a language model, edited, and corrected after one review by a second model; no entry has been tried on a part. The sizing tools report which inputs were assumed, and `hs_adapter_bracket` reads a recorded hole pattern with its basis. The part-substitution check now reads a basis per field: a check that would pass on an assumed or unknown number is reported as unknown, with what the given numbers would have produced, and that number is added to the list of things to measure. The harness check and the module resolver do not read these records yet, and the substitution check is not on the agent tool surface, so a number's basis does not yet follow a part through a whole design.
- **HS's own schematic rules catch little; the model read catches more and is a model's judgement.** On the 61-bug set HS's rules alone found 7, and on an earlier 35-bug set 4 to 5. The model read's 29 of 61 was judged by reading each finding against the recorded fix, each board was run once, and a model's output varies between runs. Its eight upheld findings on shipped boards were then checked against datasheets, PCB files, BOMs and firmware by two judges: seven were right about the schematic, four are defects on the built board (one confirmed by the maintainer), two are schematic errors the built board corrects, one is true but harmless by design, and one was wrong (`examples/schematic_bug_benchmark/shipped_board_adjudication_20261207.json`).
- **Route metrics are review evidence.** Differential-pair length skew is judged only against limits that have a source, and only for the interface class the caller names. It is never an impedance, EMC or fabrication sign-off.

Start with [`docs/HANDOFF_20261205.md`](docs/HANDOFF_20261205.md) for the current state and open work, and [`docs/GITHUB_START_HERE.md`](docs/GITHUB_START_HERE.md) for the reading order. The reference design below, an SPI flash adapter, is one worked example of the checks, not the scope of the project.

![SPI flash adapter reference design, top copper layer](docs/product/media/spi_flash_adapter_v1-top.svg)

*The SPI flash adapter reference design: a routed two-layer board with 18 test points, produced and checked through the workflow.*

The offline manufacturing catalog covers 270 product offers. Its engineering reader links 153 of them to editable designs or models, replay results and the next physical check. Extract the ZIP and open `catalog/index.html`. [Offline catalog](projects/engineering-opportunity-portfolio/HS-manufacturing-catalog.zip) · [Portfolio guide](projects/engineering-opportunity-portfolio/README.md)

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-splice-v1.txt -e '.[digital]'
.venv/bin/hs-digital cases
```

**Engineering operator pilot:** `python3 scripts/hs_workshop_operator.py --list` exposes
reviewed, bounded workflows that reuse the existing native verification and
repair/salvage engines. The [two real work-order runs](examples/workshop_operator/README.md)
show a successful SPI design check and a correctly blocked donor repair. This is
software-level engineering evidence, **not** an autonomous physical repair or
fabrication approval.

**Headless digital engine:** `hs-digital` and `hardware_splicer.sdk.digital_engine`
create/resume studies, change requirements, execute native CAD/physics jobs,
compare revisions, audit their evidence and export verified packages. Registered
cases include the HS-3G-B drone, [Fielddeck 7 cyberdeck](projects/cyberdeck-real-trial-20261020/digital_v1/README.md),
[Fielddeck 5 display revision](docs/status/generated/fielddeck-5-registered-20261118.json)
and [Ender-3 reference-donor pen plotter](projects/ender3-penplotter-digital/README.md).
`hs-digital cases` lists their supported requirements. Failed
requirements retain their artifacts. The current focus is the backend engine;
frontend work is deferred. See the [engine guide](docs/ENGINE.md#headless-digital-engine).
No HTTP server, browser, physical parts or model-service key is required.
See the [backend install and deployment guide](docs/PACKAGING_AND_DEPLOYMENT.md#current-headless-backend)
for the native dependencies, optional HTTP service and persistent state setup.

**Native source splicing:** uploaded KiCad boards can become editable project
revisions with their original footprints, pad/net identities and supplied project
rules. Engineering actions can import those sources and propose native edits;
reviews retain their original base, and native ZIP exports include the rule
companions. Source changes invalidate inherited verification results. See the
[native editing workflow](docs/ENGINE.md#native-source-editing-and-splicing).

**Part substitution:** compare a supplied replacement against the whole declared
assembly. HS reports electrical and mechanical conflicts, required adapters and
missing donor specifications, then exports the revised BOM, connection plan and
optional nominal STEP/STL. See the [substitution workflow](docs/ENGINE.md#part-substitution-across-a-declared-assembly).

**Robot donor example.** Can the passive servo from a SO-ARM102 leader drive the
follower shoulder? Run `hs-digital so102-drive shoulder --passive-leader`.
The result identifies the required motor, shared printed mount, bus wiring and
simulation joint, and explains which requirement the donor fails. Supply your
own servo profile or check a target joint angle using the [worked example](docs/ENGINE.md#so-arm102-follower-drive).

The [unseen Sweep keyboard challenge](eval/unseen_sweep/README.md) records what
HS got right, missed, and left open when assessing a previously unused split
keyboard. It includes donor decisions sealed before scoring, a reproducible
switch-to-controller map, and a PCB/schematic disagreement on both controllers.

The [five-device challenge](eval/unseen_devices/README.md) tests whether a tray
fits a printer, a robot joint can reach an angle, and parts of a handheld,
sensor logger and stereo amplifier can be reused. It includes an editable tray
model, the sealed decisions, the manufacturers' answers and board trace checks.

The [HS PCB inspection nest](projects/pcb-inspection-nest/README.md) is an
HS-authored digital hardware release candidate. One common dock accepts
three board-specific carriers. Its package includes editable CAD, print meshes,
source, and nominal fit checks.

Design principles and the full authority model: [`docs/DESIGN_PRINCIPLES.md`](docs/DESIGN_PRINCIPLES.md).

## Earlier external-proof material

The September 2026 evaluator package (frozen SPI corpus, external-agent proof, the bounded semiconductor test-hardware application and the submission doctrine) described an earlier framing of the project. It is kept unchanged in [`docs/archive/README_EXTERNAL_PROOF_2026Q3.md`](docs/archive/README_EXTERNAL_PROOF_2026Q3.md) and is not the current description of HS.

## Developer quick start

```bash
.venv/bin/python -m pip install -e '.[dev]'
make verify-headless-backend
```

See the [headless backend verification scope](docs/PACKAGING_AND_DEPLOYMENT.md#headless-backend-verification) and [developer navigation](docs/GITHUB_START_HERE.md).

## Canonical generated artifacts

Representative durable outputs include:

- `PROJECT_PACKAGE.json`;
- KiCad carrier / DRC evidence;
- `SPLICE_PLAN.json`;
- `SPLICE_BENCH_SESSION.json`;
- `COMPILE_CASEFILE.json` on failure;
- revision-bound evidence and authorization records;
- external-agent trace/replay artifacts when a live run is executed.

## License

Software license: **MIT** — see [`LICENSE`](LICENSE).

The system assists engineering and evidence workflows; **physical authorization remains explicitly bounded and human-scoped.**


### Mechanical engineering — connected to normal HS workflow

Mecha-Splicer now reports structural screening applicability in its ordinary
build bundle, MECH_CHECK, SIM_RESULTS, BUILD_RECIPE and RISK_REGISTER.
It does **not** run FEM by default. A two-hole plate can opt in to bounded,
local curved CAD/FEM and two-pin contact screening using
the Mecha runner parameter `structural_screening="run"`, with optional
mesh targets, assumed pin displacement and clearance.

The HS mechanism pack propagates this evidence to the mechanical and
whole-system mechatronics release authority. Neither an inconclusive
contact calculation nor disabling the analysis authorizes load-bearing release.

A local operator command is available after optional dependency installation:

```bash
pip install -e '.[dev,physics,cad-meshing,physics-validation]'
hs-mechanical --spec-json examples/mechanical/mecha_simple_plate_bracket.json --output-dir ./pilot-bracket-01 --mesh-study-mm 8 6 5 --drive-mm 0.02 --clearance-mm 0.005
```

This outputs STEP geometry, raw evidence, a readable offline HTML review,
a simulated (uncalibrated) force–displacement curve and a physical test
checklist. Expected nonzero screening status is **not** numerical failure,
and a numerical pass is **not** an engineering load rating.

[Integrated Mecha/HS workflow and scope](docs/MECHANICAL_HS_CORE_INTEGRATION_2026-10-20.md)
