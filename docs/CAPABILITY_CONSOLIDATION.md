# HS capability consolidation: which module does which job (2026-11-26)

Read this after `docs/CAPABILITY_MAP.md` (generated). The map says what each module is and how it is reached; this page
says, for each job where several modules compete, which one to use and what the others are. It was written by reading
the modules' own descriptions, imports and tests on branch `agent/capability-consolidation`; regenerate the map before
trusting any number here.

**What was checked, and what was not.** Docs in this repo were written during the work, not after it, so they are
claims. Checked in the code: every count, status and reach figure (the import graph), test and importer counts, the
planner chain (each imports the next), that the toolbelt is served by `mcp_server` and by `product_api` (and through it
`backend_mcp_server`), the `*_compat` history (`git log -S`), and the five new tools (tests). Not checked: the one-line
summaries of what a module does, which come from its own docstring. Before relying on one, read the module.

**Agents: do not read the area pages or 130 docs to find something. Run**
`PYTHONPATH=src python -m hardware_splicer.capability_map find <words>` (or the `hs_capability_search` tool) and
`... show <module>`. Each answer is a few lines.

## 1. The measurement, corrected

The first map (2026-11-26, earlier the same day) matched modules by bare file name and counted only three entry points.
It reported 21 modules reached by the toolbelt, 321 by REST and 262 engineering modules reached by nothing. Resolved by
full dotted name, with the package's lazy re-exports, every console command, helper scripts run by path and tools the
toolbelt runs in the native interpreter:

On 2026-11-26, before wiring: 453 modules shipped, 117 reached only from scripts, 8 runnable only, 37 only from tests, 2
from nothing (deleted, §4). On 2026-11-27, after §5: **467 shipped, 140 in declared research lines, 0 undecided**; the
remaining 8 unshipped modules are plumbing (script and test helpers). Regenerate the map for current numbers.

Copy-paste is not the problem: identical helper functions total under 500 lines of 176,000. The problem is **parallel
subsystems for the same job** and an agent tool list that called only 9 modules. §2 names the canonical module per job.

## 2. One job, one canonical module

| Job | Use | The others, and what they are |
|---|---|---|
| Agent tools | `engineering_toolbelt` (33 tools; one envelope; every run recorded on an objective project) | `mcp_server` (`hs-mcp`) serves the toolbelt plus the historical compile-engine tools; `backend_mcp_server` (`hs-backend-mcp`) generates MCP tools from every REST operation, toolbelt included. **New agent tools go in the toolbelt only**, never as hand-written wrappers in either server. |
| HTTP API | `product_api` (`hs-serve`; builds on the engine app in `api`, adds 61 routers) | `extended_product_api` is a compatibility alias. |
| Programmatic (no HTTP) | `sdk` (compose, salvage, verify; 23 tests) | `workshop_operator` composes vetted capabilities for SPI checkpoints only (script). |
| An agent's work on one objective | `objective_project` (append-only step ledger behind the toolbelt) | Different grain from the next row; not a duplicate. |
| An engineering design and its revisions | `machine_project` + `project_store` (the spine; 44 and 112 tests, 62 and 75 importers) | `digital_project`, `mission_store`, `project_thread_store`, `engineering_plan_store` persist their own records beside a project. **Open decision:** an objective project should be able to point at a machine project id; today the two never meet. |
| Boards from real KiCad parts (new work) | `component_board_pipeline` → `kicad_component_board` (`hs_component_board`) | The older catalogue path (`build_compiler` → `netlist.*` → `pcb.*`, served by `sdk`, `api` and `mcp_server` compile tools) builds boards from HS's own module catalogue; keep it for module-carrier boards. Placement: `_pcbnew_helpers.place_free_footprints` is still a script, not a tool. |
| Check a circuit: one short list of what looks wrong and who found it | `circuit_check` (HS's netlist reader `circuit_facts`, with KiCad ERC, kicad-happy, akcli and pcbkit looked up against it; the first part of `hs_review_kicad_schematic`'s result, and "Check a circuit" in the workbench). On 21 fresh boards 11 of 33 known faults in the first ten lines, 8 for the best outside checker, 26 with a fresh Claude's reading in the same list (`circuit_read`; `examples/schematic_bug_benchmark/circuit_check_benchmark_20261224.json`) | `kicad_design_review`, `kicad_level_check`: its older rules, read by it; `kicad_model_review`: a model's reading with evidence settling, for a finding that must be proved |
| Say what each component of a circuit does, where its pins go and how the power runs | `circuit_explain` (from the connections alone: a KiCad circuit, a board without one, or a wiring table that a builder follows; `hs_circuit_explain`, and the Circuit panel of a project) |
| Review a KiCad schematic | `kicad_design_review` (any schematic, from KiCad's netlist; `hs_review_kicad_schematic`; `also` adds KiCad ERC and kicad-happy, which together with HS caught 14 of 35 held-out bugs against 9 for either alone, docs/CHECKS_AGAINST_OUTSIDE_DATA_20261127.md) | `netlist.erc` and `pcb.safety_rules` check HS's own netlist IR; `electrical_design` is the pin/net/power-domain model; `integrations.engineering_review` runs kicad-happy as a sidecar; `pcb.kicad_cli_erc` runs KiCad's ERC. Different inputs, not copies. |
| Review a device plan (board + sensors + case) | `device_engineering` (now `hs_device_review`) | `device_plan` builds the plan it reviews; `device_lab` packs a plan into a build folder (runnable only). |
| Identify a salvaged chip | `part_lookup` (KiCad symbol library, offline; now `hs_identify_part`) | `board_vision_salvage`, `donor_capture` work from photos. |
| Which junk gives which modules | `junk_catalogue` (`hs_junk_lookup`, device level) | `salvage_plan`, `salvage_intelligence`, `salvage_bridge` work at board level on a known donor. |
| What is known against a design as it is now | `not_finished.open_points` (faults, a part without a product page that is `critical` or that no reader has called a thing any shop has, the main job untried, the cost over the budget) on `second_reading.of` (every reading, by version) | `agent_job.standing` answers for a job in a workshop folder; `buy_check` is the last look before buying |
| Is the shop's product what the line asks for | `asked_and_sold` (kind, size, length, count, from the title, at the time it is priced; in `price_evidence.judge` and `price_clerk`) | `bought_part_check` holds the whole page's price, variant and figures to the list before buying; whether it is the right kind of thing, whether a glue holds and whether every tool is there is asked of the fresh reader (`buy_reader`), not of tables |
| Which parts of an old device a request uses, leaves out or calls broken | `request_parts` (fields answered in the reading of the request that is made anyway; "not said yet" before it) | `splice_facts.left_out` reads "without its battery" by rule, only to hold the design to a map's limits |
| What a list costs with delivery, by seller | `whole_bill` | `bom_pricing_audit` for distributor spreads |
| How long a design takes, and who works on it | `build_time` | |
| Would a parts list burn something or starve | `loads_and_supplies` (a load on a bare pin, volts at every input, the supply's watts, an opened mains supply; in `hs_job_check`, `hs_job_run` and generated suites) | `agent_job_checks.rails` adds up declared rails; `shared_supply` answers for several devices on one supply; `behaviour_checks.unswitched` is the older, coarser form. |
| What the pins of a bought board need, give and stand | `board_facts` (`data/board_facts.json`, 82 boards and parts, each figure with its page and words, or marked as an estimate; `hs_part_signal`) | `device_plan`'s module library and `pcb.module_registry` hold shapes and pin roles for drawing a board, without limits; `signal_match` says what a sensor puts on its wire. |
| Does the wiring give a pin what it stands | `board_wiring` (parts list + connections, nobody types a voltage; in `hs-job check wiring`, "Check before I buy", `hs_harness_check`, the schematic review and `/v1/builds/{id}/wiring`) | `wiring_harness` adds up typed contracts, wire sizes and lengths; `loads_and_supplies` reads currents and supplies from the parts list. |
| What voltage a part stands, by whose word | `part_facts` (one answer from quoted lines of makers' sheets, the open parts list in `part_catalogue`, KiCad's descriptions and `board_facts`; the parts list may only make HS ask; `hs_part_signal`, `hs_part_confirm`). `part_limits` holds a schematic to it, `loads_and_supplies` a parts list | `kicad_level_check` compares supplies without knowing the parts; `part_ratings_check` does capacitors, resistors, inductors and surge diodes. |
| What the inside of a device needs, gives and can do without | `splice_map` (the file format and its checker, `data/splice_map/`), asked through `splice_ask` (`hs_splice_map`, `/v1/splice-maps`, `python -m hardware_splicer.splice_map ask`); `splice_lines` holds a parts list to it | `junk_catalogue` stays the list of donors by capability; `module_resolution_truth` decides which bought or found module a marking is, not how a device comes apart. |
| Sizing | `drive_sizing`, `arm_actuator_sizing`, `propulsion_check`, `energy_budget`, `battery_runtime`, `prop_static` (all tools now) | `engineering_analysis` runs bounded calculations inside the planner chain. |
| Mechanical strength | `mechanical_cad_fem` (STEP → Gmsh → FEM; `hs-mechanical`) | `mechanical_fem` (small linear-tet solver), `mechanical_quadratic_fem`, `mechanical_fem_crosscheck`, `mechanical_cad_convergence` are its chain: second order, independent check, mesh sensitivity. Tool: `hs_fem_screen` (native venv). |
| Arm kinematics | `robot_arm_kinematics` on `robot_arm_design` (PyBullet; `hs_arm_kinematics`) | `arm_actuator_sizing` (tool) sizes the actuators; `motion_sweep` (tool) checks link collisions on a URDF. |
| Engineering plan for a project | `guided_engineering_planner` → `complete_engineering_planner` → `engineering_planner` | A layered chain (each wraps the next), not three planners. `engineering_status` is the single status and next-action surface. |
| Circuit topology from intent | `circuit_synthesis.planner.plan_circuit` (typed semantic selection over 8 bounded planners) | Served over REST (`api`, `semantic_circuit_api`), `sdk`, and `hs_plan_circuit` (six kinds; not motors, because the catalogue rates no driver). `hs_plan_circuit_synthesis` and `hs_synthesize_circuit` are not offered any more (`sdk_tools.WITHDRAWN`). |
| Text LLM calls | `integrations.llm_text_client` (cache, usage ledger, provider chain) | `qwen_text_client`, `agy_text_client`, `copilot_cli_text_client` are its providers; the billing guard is `qwen_model_policy`. New code calls `llm_text_client` only. |
| Benchmarks | `engine_benchmark` scores toolbelt runs on varied briefs | `robot_guidance_benchmark`, `robotics_benchmark`, `source_agnostic_benchmark`, `electronics_foundation_benchmark`, `robot_arm_reference_benchmark` are research instruments run from scripts; merge their scoring into `engine_benchmark` only when one is next used. |
| Existing 3D models | `model_library` (`hs_model_search`; sources and licences in `docs/MODEL_LIBRARIES.md`) | `part_shapes` fetches KiCad shapes for one board; `salvage_fit` holds hash-checked donor CAD. |
| Solids of bought parts | `part_models` (`hs_part_model`: 67 kinds, each with where its figures come from and whether it is a stand-in) | Board parts come through `part_shapes`, two motors from the files named in `data/part_model_files.json`, screws from cq_warehouse where installed. |
| The model of a whole machine | `machine_model` (`hs_machine_model`: a written list in, `design/cad/assembly.step` out; examples in `examples/machine_models/`) | `fold_deck`, `fold_case`, `clamshell_case` and `adapter_bracket` draw their own kinds of thing; their STEP files can be put in the list. |
| Is the model more than blocks | `assembly_quality` (`hs_assembly_quality`, and section 9 of generated suites) | `step_fit` finds overlaps and loose parts, `form_check` judges size and shape beside real products. |
| Prior art | `hs_prior_art_search` (HS's own docs and modules, landscape register, GitHub, BoardRepo) | `landscape_watch` (weekly job) feeds it; `github_data_sources` is a runnable helper. |

Research lines that are deliberately not shipped and should stay out of agents' way: `keyboard_splice*` and its pcbnew
helpers, `spi_*` and `cleanroom_*` (SPI-flash virtual lab), `codex_astra_*` (one investigation's adjudication),
`restoration_*` (video/board restoration assistant, mostly tests-only). The map marks them script or tests-only.

## 3. Wired into the toolbelt on 2026-11-26

Five tools, each a thin adapter over an existing, tested module, so the engine calls what HS already had instead of
new code:

| Tool | Module | Closes |
|---|---|---|
| `hs_capability_search` | `capability_map` | Agents search HS's own modules (status, tests, importers) instead of reading docs |
| `hs_device_review` | `device_engineering` | Thermal, RF, power, fit and printing review (benchmark gap) |
| `hs_identify_part` | `part_lookup` | Identify salvaged chips from their marking (benchmark gap) |
| `hs_battery_runtime` | `battery_runtime` | Duty-cycled battery life with cited self-discharge |
| `hs_prop_hover` | `prop_static` | Propeller thrust and power from UIUC measured data (needs `HARDWARE_SPLICER_UIUC_PROPDB`) |

## 4. Deduplicated on 2026-11-26

* Deleted `engineering_action_revalidation_compat` and `engineering_plan_store_audit_compat` (252 lines). Both were
  monkeypatch installers written on 2026-08-04 and never imported by any commit. Their guards are native now:
  `engineering_action` revalidates in `prepare_engineering_action` and marks the wrapper installed, and
  `engineering_plan_store` refuses rewritten audit history itself (`_assert_audit_history_not_rewritten`). The other
  eight `*_compat` installers are imported by their target modules (re-homed when the package went lazy on 2026-11-19).
* Identical helpers now have one home: `circuit_synthesis.common` (`dedupe`, `float_or_none`) for the motor-driver
  planner, `integrations.qwen_text_client.extract_json_object` for three Qwen integrations, and
  `operator_identity.header_token` for four REST routers.
* Left alone on purpose: `text_usage_ledger` / `vision_usage_ledger` (74% shared) sit on the LLM billing path; merge
  them only with the billing guard's tests in view. The remaining identical helpers (`_to_dict`, `_current_level` and
  similar across the `*_authority` and `robotics_*` modules) are under 10 lines each.

## 5. Connected on 2026-11-27: the tools now feed each other

The toolbelt has 33 tools. Each one below wraps an existing, tested module, and each chain passes one tool's output to the
next as a project file, so work on an objective builds on itself instead of starting over:

| Chain | Tools, in order | Modules |
|---|---|---|
| Parts on hand to a buildable device | `hs_what_can_i_build` → `hs_device_review` (applies the planner's own repair suggestions to a broken spec and returns `suggested_spec`) → `hs_device_lab` (plan, review, case, firmware, status ladder on the project) | `device_lab`, `device_suggestions`, `device_engineering` |
| Arm | `hs_size_arm_actuators` → `hs_arm_kinematics` (same cited servos and stall share; URDF on the project; PyBullet FK/IK/workspace; closes the workspace finding only when the sampled reach covers the requirement) → `hs_motion_sweep` | `arm_actuator_sizing`, `robot_arm_design`, `robot_arm_kinematics`, `motion_sweep` |
| Multirotor | `hs_pick_propulsion` (every cited motor and prop, each with its own motor mass, props checked against the frame) → `hs_check_propulsion` with the chosen table id |
| Printed part | `hs_rover_chassis` (or any STEP/STL) → `hs_fem_screen` (full field saved on the project, summary to the agent; optional mesh study) | `mechanical_cad_fem`, `mechanical_cad_convergence` |
| Board | `hs_plan_circuit` (agent names the planner: HS makes no model call) → `hs_component_board` (unplaced parts placed by HS, re-routed up to 6 times until DRC is clean) → `hs_check_board_parts` (LCSC listing vs footprint and value) → `hs_price_parts` / `hs_bom_check` | `circuit_synthesis`, `component_board_pipeline`, `_pcbnew_helpers.place_free_footprints`, `distributor_check` |
| Salvaged modules | `hs_identify_part`, `hs_import_eagle_module` (geometry from the maker's board, electrical gaps listed) | `part_lookup`, `eagle_board_import` |
| Design spine | `hs_project_link_design` → `hs_project_status` shows the stored machine project's release blockers beside the objective's checks; `hs_salvage_resources` lists the design's donors and the bench tools | `machine_project`, `project_store`, `salvage_resource_graph` |
| Is it worth making, buying, mending or selling | `worth` (rules and verdict) over `worth_case` (reads a design or a wish, opens the named pages) | `commercial_value_routing` and `commercial_materials` screen routes for one bought asset from a typed case with a success probability; `derivative_economics` compares development with and without reuse. Neither gives an answer to a person, and `worth` uses neither; `commercial_outcomes` stays the ledger for what was really sold. |
| Money | `hs_route_economics` (estimates per route) → `hs_record_outcome` (receipted sales on an append-only ledger) | `commercial_value_routing`, `commercial_outcomes` |

Native tools (`hs_fem_screen`, `hs_arm_kinematics`, `hs_motion_sweep`, `hs_rover_chassis`) run through `native_call` in the
interpreter named by `HARDWARE_SPLICER_DIGITAL_PYTHON` (`.cache/hardware-splicer/digital-native-venv` has CadQuery, Gmsh
and PyBullet; not scikit-fem). Board layout needs `HARDWARE_SPLICER_FREEROUTING_JAR` (a jar sits in
`.cache/hardware-splicer/extended-verification-20261116/`).

**Every engineering module is now either shipped (467) or in a declared research line (140; see the map).**
`tests/test_capability_map.py` fails when a new engineering module is neither, so nothing piles up unconnected again.

## 6. Open issues found by connecting things

1. **Netlist-to-PCB parity: now a gate (2026-11-27, closed).** A board compiled from a netlist must carry every netlist
   connection, or the compile fails. Getting there fixed three real defects: the MAX98357A footprint lacked its `GAIN`
   pad; the `usb_esp_ch340` example wired the adapter's own USB plug to the board's 5 V rail (it now takes power from its
   plug and crosses TX/RX with the ESP32); and the auto-wirer could land a wire on the ESP32-CAM's GPIO4, which its
   footprint keeps off copper. Pins with no pad now say why in the catalogue (`offBoard`), the auto-wirer skips them,
   and a test holds every catalogue pin to "has a pad or says why not". Parts with no catalogue module (raw chips from
   an imported KiCad netlist, synthesized pull-ups) are drawn as preview packages, still checked pin by pin, and named
   in `netlist_pcb_parity.unmapped_parts`. All 18 example netlists pass. Found on the way: `engine_pcb_data.json` had
   been hand-edited (cited currents and logic voltages) without its TypeScript source; those edits now live in the
   source and the export reproduces the file. The topology-lowering tests reach a live model call (`agy`) whenever the
   deterministic path's compile fails, so a compile regression there shows up as "planner selection unresolved".
2. **FEM size.** The bounded solver takes up to 5,000 elements and 2,000 nodes; the rover chassis is too large even at
   a 40 mm mesh. Screen a bracket or boss cut from a part, or add a sparse solver.
3. **FEM stays open.** Linear tetrahedra are not conservative in bending, so every `hs_fem_screen` result keeps an open
   blocker; installing scikit-fem in the native venv would let `mechanical_quadratic_fem` (second order) be wired next.
4. **Routing varies; a finisher now exists (2026-11-27).** On HS-BUS-A only 5 of 14 FreeRouting attempts came back
   DRC-clean, and 2 of 5 on one fixed placement in a rerun; the board tool retries up to six times. Copper
   (copper-kicad-mcp, MIT) routed that placement 5 of 5 with 0 DRC errors: Freerouting 2.2.3 leaves 6 connections and its
   guided router closes them. HS calls it as a separate program in KiCad 10's container (`copper_route`, tool
   `hs_route_copper`; record in `examples/routing_trial/`). The board pipeline now hands the same placement to Copper
   when every FreeRouting attempt fails and Copper is configured: every net routed, ground poured and stitched on both
   layers, 0 DRC errors and 0 unconnected on HS-BUS-A. Leaving ground to the pour alone (Copper's documented 2-layer flow)
   left one fragment unconnected there. Copper's board is KiCad 10: point HARDWARE_SPLICER_KICAD_CLI at
   `scripts/kicad10-cli` (KiCad 10's container, no network) and HS's DRC and fabrication export read it.
