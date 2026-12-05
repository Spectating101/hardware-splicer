# Limb trials, 2 December 2026

Cite-Refinery's atlas (the Atlas Compass, 14,309 mapped repositories) was scanned against ten HS capability
briefs with `cite-refinery-compass portfolio`. The KiCad side was already covered by the open branch
`agent/atlas-handoff-intake-20261201`. The gaps were outside PCB: structural analysis, mesh-to-CAD salvage,
repair practice and firmware. Each candidate was tried on HS's own designs, where HS has the ground truth.

## Results

| Tool | Licence | What it was asked to do | Result | Status |
|---|---|---|---|---|
| FieldCraft 0.9.1 | Apache-2.0 | Stall-torque stress on HS-ARM-A's printed parts (STEP) | Links: peak 3.2-8.4 MPa, factor of safety 6.1-16.1 against printed PLA's 51 MPa. Base, turntable, wrist and gripper base: factor of safety 7.4-167. Gripper jaw, after two rounds of fillets: 5.78 (rev A) and 3.55 (rev B), from 1.2 as first designed. Clamp reaction equals the applied load on every run; 13 s to 15 min per part | integrated: `hs_fem_link_check` |
| mesh2cad 0.35.0 | MIT | Turn printed STLs back into STEP, scored against the designer's STEP: HS-ARM-A's 7 parts, then SO-101's 10 published parts | 7 of 7 valid solids, volume within 0.6%, overlap 0.965-1.0, editable CadQuery script for 4 of 7 (5 before the jaw's fillets). SO-101's 10 published parts: 9 valid solids, volume within 0.34%, overlap 0.979-0.999, but all faceted with no editable script | integrated: `hs_mesh_to_cad` |
| DEADBOARD | Apache-2.0 | Import HS boards and generate repair problems | HS-BUS-A imports (35 parts, 296 tracks); 8 of 8 two-fault problems, but only after HS supplies the 12 V bench supply and fuse objectives | measuring |
| qemu-esp32 | Apache-2.0 | Emulate ESP32 firmware for HS's ESP32 board lane | Not run: HS has no ESP32 firmware image yet, and ESP-IDF (about 2-3 GB) is not installed | candidate |
| Multi-Agent CAD | MIT | Text-to-CAD benchmark against HS's CadQuery generation | Not run: its published runs use a paid Qwen API | candidate |

Records:
- `projects/hs-arm-a/fea/build_stall_cases.json` (3 Dec: every part on both revisions from the build's own load cases, by print direction)
- `projects/hs-arm-a/fea/link_stall_proof.json` (2 Dec: whole-face clamps, in-plane yield only; convergence series, material source)
- `examples/limb_trials_20261202/` (scripts and raw results for all three trials; `mesh2cad/so101_score.json` for the SO-101 parts)
- `examples/atlas_feedback/*_20261202.json` (returned to the atlas; each passes `verify-feedback`)

## What changed in HS

- HS-ARM-A's stress stage is now measured, where it used to read "not run". Every printed part that was run survives its
  own servo stalling against it. The arm's limit stays the rev B shoulder servo's stall share, not the printed parts.
- The trial found a real weak part and HS fixed it. The gripper jaw as first designed reached 42.6 MPa at gripper stall
  on rev A, a factor of safety of 1.2, and more on rev B. Behind the cheek plates' front edge only the two cheeks carry the
  jaw's bar, so its sharp corners there took the whole grip moment. An 8 mm fillet on those corners moved the peak to the
  bar's edges along the cheeks' inner faces, where it kept rising with mesh refinement. 3 mm fillets there settled it:
  rev A 8.2-8.8 MPa (factor of safety 5.78) and rev B 14.1-14.4 MPa (3.55) across five meshes. `build_arm.py` now cuts
  both fillets; the jaw gains under 0.1 g and the collision sweeps are unchanged.
- HS can analyse any printed STEP part under a load, and `hs_fem_link_check` now does it the way the jaw needed: a
  2.5, 1.8 and 1.4 mm mesh study by default, a flag when the factor of safety is under 2 or the peak has not settled,
  a clamp that holds only the area a servo horn grips, and faces picked by a point on them instead of an internal
  number. Rerun on the jaw as first built, it reports a factor of safety of 1.1 and flags it; on the upper arm it
  reproduces the record exactly (`tool_check` in the stress record).
- The arm's build now writes its own stress load cases (`fea/load_cases.json`): each part held where its driving horn
  grips it and loaded by the next servo's stall, faces given as points. `hs_fem_build_cases` runs them all, with the
  progress of each mesh shown in the tool panel as it finishes. The check also allows for print direction: printed PLA
  is far weaker across its layers (Prusament: 17 MPa interlayer adhesion against 51 MPa in-plane yield), so each build
  direction gets its own factor of safety and a part that does not hold every way up is flagged.
- Run on all 16 cases, it found a second weak part. Rev B's gripper base reached a factor of safety of 1.43 at best:
  the web under its servo bracket ended in a sharp corner, and the peak there rose with every finer mesh. A 5 mm fillet
  settles it at 3.11 printed y up. It also found a sharp corner left on the jaw (the bar's back end), now filleted.
  Every part on both revisions now holds at 3.1 or more printed the right way up. Rev B's gripper base holds only
  y up (1.69 x up, 1.44 z up); rev B's jaw fails x up (1.6) and its wrist fails z up (1.75).
- HS can now plan how each part goes on the bed. `hs_print_check` slices every part six ways with PrusaSlicer 2.9.2
  (Prusa's MK4S profiles, fully filled to match the strength data) and measures the filament each way lays as support.
  With the stall record it picks, per part, the direction that holds at 2 or more with least support (settled figures
  first). Both revisions have a direction for every part: 78.1 g of support and 25.1 h for rev A, 98.7 g and 30.4 h for
  rev B (`projects/hs-arm-a/print_plan.json`). Strength and printing pull apart on the jaws: rev B's is strongest y up
  (3.7) but y up lays 28% of its filament as support, so the plan prints it z up (2.21, 17%). The unsettled corners
  cost plastic: rev B's base housing would print flat with no support but goes on its side (about 40 g), because its
  flat direction's figure did not settle.
- The slicer also exposed a mismatch between two of HS's own checks. The strength figures assume fully filled parts
  (the data sheet's specimens); the servo sizing assumes 60% of solid. Sliced, fully filled parts weigh 1.004-1.017
  times the CAD solid, and at the profile's own 15% infill 0.47-0.66 of it. Rebuilt with those measured masses, rev A's
  shoulder works at 0.493 of stall (limit 0.5); fully filled it needs 0.561. Rev A can be strong as checked or light as
  sized, not both, until its links are checked at the infill they will print with (they now are; see below).
- HS can now judge a printed part as it will actually print, not as solid plastic, and the arm needed it.
  `hs_printed_part_check` takes any STEP part, where it is held and what loads it. It checks the part solid for each
  build direction, slices it six ways, picks the direction that holds with least support, then checks that direction
  as printed: it draws the G-code's solid extrusions (perimeters, top and bottom layers) layer by layer, gives each
  element solid PLA and sparse core by share, and smears the core by Gibson-Ashby scaling. The shell sets the factor of
  safety; the core's crush is a range. It recommends the lightest of three print profiles that holds (Prusa's default,
  4 perimeters, SO-101's own 4 walls and 30% gyroid). Outside parts are healed first and holes too small to mesh filled,
  and the result says so. Method after Porter et al. (2018) and Ashby (2002); record `projects/hs-arm-a/fea/as_printed.json`.
- Checked on an outside part first: SO-101's moving jaw, a published design with no breakage reports. At its own print
  settings and LeRobot's 50% gripper torque limit, HS gives it 4.12 (2.06 at full 12 V stall, converged; 0.98 at the
  README's 15% infill). The check does not condemn a part at the settings and limit it is used with. An earlier direct
  run read 2.33 at full stall but had not converged. Run: `examples/printed_part_check/so101_moving_jaw.py`.
- On HS-ARM-A it found the solid figures far too kind at Prusa's default (2 perimeters, 15% grid): rev B's jaw falls
  from 2.21 to 0.71, rev A's from 2.79 to 1.31, rev B's gripper base from 3.11 to 1.56 and rev A's turntable from 5.48
  to 1.6, all on the layer bond or yield of the shell. The links and base housings hold at 2.55 to 15. SO-101's settings
  bring the weak ones back (2.2 to 4.01), and LeRobot's 50% gripper limit doubles the gripper parts' figures. Denser
  printing costs rev A's shoulder (0.515-0.535 of stall against 0.493), except for the turntable, which sits below it.
  So rev A holds everywhere printed at Prusa's default but for the turntable at SO-101's settings, with the gripper
  limited to 50% torque; rev B needs SO-101's settings for its jaw and turntable.
- Sloping the links' cheek ends down to the tube (instead of a 4 mm step) lowered their peaks by 25-30% but moved them
  to the next square corner, and the wrist's corner (untouched) swung with the mesh; not kept. The box-built links need
  real blends.
- HS can bring an STL back to CAD and check how close it is.
- HS boards can become checked repair exercises in DEADBOARD. That gives the repair-diagnostics lane a source of test faults.

## What the trials taught

- FieldCraft's default mesh understated the peak stress by about 40%. Only a convergence check (2.5, 1.8 and
  1.4 mm) showed it. The 1.4 mm mesh needs its solver memory limit raised (567M factor entries, about 4.5 GB).
- The first version of `hs_fem_link_check` would have passed the original jaw: it meshed once at 2.5 mm, warned only
  below a factor of safety of 1, held whole faces and took faces by number. Face numbers also change when a part is
  edited (the jaw went from 22 faces to 34 with its fillets), so a saved face list can silently point at the wrong face.
- How a part is held matters as much as the mesh. Clamping the jaw's whole cheek face put the clamp's edge on the sharp
  corner, and the peak climbed from 48.5 to 74.2 MPa with refinement. Clamping only the nodes the servo horn covers gave a
  steady answer. An earlier hand check also used the bar's full 52.4 mm width, giving 2.8 MPa; only the cheeks carry it
  at that edge, about 18.5 MPa nominal.
- B-rep booleans in OpenCascade returned an overlap of 0.0 for near-identical solids. Overlap is now measured by point
  sampling. On mesh2cad's faceted output (6,000-17,000 faces) even that timed out, so the points are now tested against
  a tessellated mesh, which reads up to 0.013 lower than the exact test on HS's parts.
- mesh2cad recovers accurate geometry from outside parts but not editable features. All nine SO-101 parts it finished
  came back as faceted solids; it wrote an editable script only for simple CAD-made parts (and refused HS's jaw once it
  had fillets). Its run time does not follow file size: Base_SO101 did not finish in 30 minutes.
- DEADBOARD's importer gave `/VIN_12V` no voltage, read `/DXL_VDD1-3` as signals, and attached no bench supply to a
  board without regulators. HS has to supply those, or the importer needs a fix upstream.
- The atlas lists `bherbruck/solvecraft` and `tangency-labs/solidcraft` separately, but they are the same repository after a
  rename. Its "repair" search returned agrivoltaics anecdotes as practical gaps.

- A rigid clamp's rim is a stress singularity: held only where the horn grips, the upper arm's peak sat on the disc's
  edge and rose with every mesh. The check now leaves the nodes within 2.5 mm of the rim out of the judged peak and
  keeps the raw value. What then shows up are the parts' own sharp inside corners: the arm is built from box unions.
  Fillets fixed two of them; on the links, a fillet where the cheeks end on the tube moved the peak to the fillet's end
  and raised it (7.0 MPa against 5.75), so it was dropped. Six cases still do not settle, with factors of 3.8 to 197.

## Not covered

- The stress runs idealise the part as solid (100% infill). They leave out horn screws and servo cases, check no shear
  between layers and no printability of the recommended directions, and they are static only. Nothing has been printed.
- mesh2cad was scored on clean STLs exported from CAD (HS's and SO-101's designers'), not on noisy real scans.
- No outside tool's output is taken as authority. Each result above is evidence, and its record names its limits.
