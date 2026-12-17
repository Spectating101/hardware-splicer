# Salvaged mechanical interface fit

`hardware_splicer.salvage_fit.check_fit(path, interface)` returns `pass`, `fail` or `hold` for a digital axial gauge in the **donor-native millimetre frame**. For a female donor (hole/slot), diameter is the mating pin diameter; for a male donor (pin/shaft), diameter is the mating bore diameter. Clearance is radial, not diametral. `origin_mm` is the start of the seated engagement cylinder, `axis` points along its length, `insertion_direction` is the moving part's direction towards the seat, and `insertion_travel_mm` is the declared straight translation, at least the engagement length. For slots, `slot_wall_axis` additionally declares the normal to the opposed walls; only round pins in slots are modelled, not rectangular tongues.

## Registered standard interfaces

In `design/machine.json`, each salvaged BOM part_number maps to a list of interface declarations. Match `part_key` to the BOM line's `provides` key and choose the specific donor variant based on its maker/model or measurements. For example, a gantry plate screwed to a 2020 profile's tapped end hole (the 3 mm `mate` gauge only places the hole; `fastener` names the M5 screw that goes in, and a BOM line must supply it):

```json
{"salvage_interfaces":{"ENDER3-CHASSIS-STEPPERS":[{"part_key":"aluminum_frame","interface":"extrusion2020.center_bore","mates_with":"GANTRY-PLATE","fastener":"M5","mate":{"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_travel_mm":5}}]}}
```

A name resolves to catalogue-owned coordinates, axis, direction and, for a mounting pattern, all of its holes. `mate.diameter_mm` is required and must describe the actual intended mating part; optional `length_mm`, `required_clearance_mm` and `insertion_travel_mm` override the registered gauge defaults. A unique name selects its variant; an explicit `variant` may also be supplied. An unknown or ambiguous name, mismatched BOM provides, unsupported coordinates or missing evidence produces HOLD. Pattern checks use the registered nominal pitch; do not use a pattern name if the actual mate has a different pitch. Every gauge in the pattern must pass. These are separate axial pin gauges, not a rigid multi-pin assembly simulation.

| Donor / provides | Registered names |
| --- | --- |
| printer-3d-broken / aluminum_frame | extrusion2020.center_bore, extrusion2040.center_bore_1, extrusion2040.center_bore_2 |
| printer-3d-broken or office-copier-laser / stepper_linear | nema17.face_mount_m3, nema17.shaft_5mm, rod8.clearance_bore, bearing608.bore_8mm, lm8uu.bore_8mm, gt2_idler20.bore_5mm, gt2_pulley20.bore_5mm |
| server-rack-fans / cooling_blower or pc-power-supply / cooling_fan_atx | fan80.mount_holes, fan92.mount_holes, fan120.mount_holes |
| ups-dead-battery / ups_enclosure_inverter | HOLD: no sufficiently dimensioned mating feature yet |

The same declaration works with the `hs_salvage_fit` engineering tool when using a catalogue donor. Read `src/hardware_splicer/data/donor_geometry.json` for exact standard_mate dimensions, pattern pitch, model variant, source and scope. In particular, NEMA17 M3 holes use conservative tap-drill gauges, not thread geometry; nominal LM8UU/8 mm shaft contact and 5 mm pulley/shaft precision fits are **not** established by oversized clearance gauges. Fan models represent the dimensioned front flange only, not the rear mounting, cable or rotor. Model selection and actual dimensional tolerances remain physical inspection requirements.

Explicit native-frame declarations still work; use a variant when the part key has variants. Simplified generated models only support the registered feature origins/axes/directions and at most their documented gauge engagement/travel, even for explicit declarations. The original full STEP alias remains supported:

```json
{"salvage_interfaces":{"ENDER3-CHASSIS-STEPPERS":[{"part_key":"ender3-2020-profile","mates_with":"GANTRY-PLATE","kind":"hole","frame":"donor_native_mm","origin_mm":[0,0,0],"axis":[1,0,0],"diameter_mm":3,"length_mm":5,"required_clearance_mm":0.2,"insertion_direction":[1,0,0],"insertion_travel_mm":5}]}}
```

`check_salvaged_geometry(design_dir,bom,catalogue)` is used by the three station suites and generated prompt-to-job acceptance. A declared interface always runs, even on a non-mechanical line. BOM descriptions/locations and explicit `mechanical: true` identify mechanical lines; free-text detection is conservative but not exhaustive, so use the explicit flag. Every such line requires evidence; unknown donor IDs or part keys, missing interface, fetch/hash failure or unresolved fit block acceptance. References in `data/donor_geometry.json` are keyed by donor ID and structured provides key (plus the historical Ender-3 alias). Published GPL-3.0 CAD is fetched temporarily over HTTPS with SHA-256 verification, never vendored. Original MIT-licensed parametric STEP models are packaged with dimensions, source drawings, stated tolerances or explicitly unknown tolerances, native frames and SHA-256 verification. Regenerate using the HS CAD Python interpreter and `scripts/generate_donor_geometry.py`. No arbitrary design-supplied URL is fetched.

Uses STEP assembly import from `step_fit` (single-solid STEP fallback), `scene_fit` manifold overlap, and `integrations.mesh2cad` for STL reconstruction. A single valid closed solid is required. Identity registration checks native-frame bounds and volume (0.1 mm and 1%); STL additionally compares original and reconstructed tessellations by sampled bidirectional nearest-surface distance (0.1 mm). No rotation, translation, or scale is guessed. The seated nominal gauge, guarded clearance envelope (+0.05 mm tessellation allowance), and exact axial swept envelope are intersected independently against CAD and mesh. Absolute overlap disagreement >0.05 mm³ or differing interference classification means HOLD, as does positive overlap below the interference decision threshold (>1e-5 mm³). On STEP CAD/mesh disagreement the checker attempts one finer tessellation (0.002 mm, 0.02 rad), with the same registration and overlap thresholds; original STL evidence is not replaced. A local material probe gate prevents vacuous free-space passes. Interrupted cylindrical bores require actual coaxial boundary patches with opposed support in two directions at each of three axial stations; missing confinement remains HOLD. CAD seated distance is reported; no mesh distance precision certification is claimed. These are bounded digital tests, not physical donor identity, tolerances, full assembly/obstacle completeness, thread fit, structural safety, or manufacturing authority. A grouped BOM line may contain other unmodelled components; a passing gauge is not proof of all components in that line.

Existing acceptance receipts were produced before this gate and must not be relabelled as current. Rerun the suites with actual evidence before claiming a new passing design.

## The mate must be a real part

Every declaration names `mates_with`: the part_number of another BOM line in the same design that engages this feature, with the mate dimensions of that part. A declaration without it, or naming a part not in the BOM, is HOLD; a gauge that no part of the design uses proves nothing about the build.

## Tapped features name their screw

Some registered interfaces are tapped holes (the catalogue records `"fastener": {"kind": "tapped", "thread": "M3"}`, e.g. `nema17.face_mount_m3` (M3) and the Ender-3 extrusion end bores `extrusion20x0.center_bore*` (M5, per Creality's assembly instructions)). Their gauge is a placement pin smaller than the thread, so it proves where the holes are, not that a screw fits. A declaration on a tapped feature must also name the thread, `"fastener": "M3"`, and another BOM line with a quantity above zero must supply that screw: its own name gives the thread and the screw together (`M3x8 socket cap screw`), not a standoff, T-nut, leadscrew or a "screws not included" note. A missing or different thread, or no such line, is HOLD. Explicit coordinates do not avoid this: a gauge whose axis runs along a tapped hole's axis (parallel, within 3 mm) is treated as that tapped feature. Naming a fastener where the catalogue records no thread is also HOLD.

## Independent review of the mates

The checks above prove a gauge fits a donor feature; they cannot tell whether the part named in `mates_with` really engages that feature (a linear rail does not go into an extrusion's end bore) or whether its declared dimensions are its real ones. `machine_loop.run_loop(..., judge=...)` asks an independent model (`salvage_judge`; off unless a judge is given, e.g. `machine_loop --judge-model claude-opus-5-5`, and Opus is the recommended model: in a 2-trial comparison Sonnet disagreed with itself and twice returned no readable verdict) about each declared mate, only after the acceptance suite passes. It can only block: an objection, a missing verdict, an unreadable reply or a judge that does not answer makes the round fail with `independent salvage review: ...`; it never passes anything the suite failed.

## Salvage first, line by line

The salvage jobs no longer gate on a share of salvaged lines: a share threshold rewarded adding donors the machine did not need. Instead `salvage_spec.check_bought_lines` asks every bought line whose part (read from its name, not the loads it switches or protects) is of a kind some catalogued donor provides (supply, fan, stepper or linear motion, motor or spindle, pump, camera, battery, extrusion, enclosure...) to state `why_not_salvaged`. A part is what its name ends on, so a fan relay, fan guard, stepper driver or NEMA17 bracket is not asked, while a 4-wire stepper motor, a fan with guard or each part of `24 V PSU + 3 A fuse` is. The part number is read too. A missing, non-text or token reason fails. The share is still reported.

## Independent review of necessity

The judge also reads the job's `brief.md`, the whole parts list and a summary of the donor catalogue, and decides (with `necessity`, the default) for each salvaged line whether it does a job the brief requires that no other part already does, and for each bought line with a `why_not_salvaged` whether that reason holds. A salvaged line judged not needed, or a reason judged not to hold, fails the round as `salvage first: ...`; like the mate review it can only block. With no `brief.md` beside the design, or parts-list lines without their own distinct `part_number`, the review HOLDs instead of guessing. The designer's text is given to the judge as evidence, with an instruction to answer false where it tries to direct the verdict.
