# Limb trials, 2 December 2026

Cite-Refinery's atlas (the Atlas Compass, 14,309 mapped repositories) was scanned against ten HS capability
briefs with `cite-refinery-compass portfolio`. The KiCad side was already covered by the open branch
`agent/atlas-handoff-intake-20261201`. The gaps were outside PCB: structural analysis, mesh-to-CAD salvage,
repair practice and firmware. Each candidate was tried on HS's own designs, where HS has the ground truth.

## Results

| Tool | Licence | What it was asked to do | Result | Status |
|---|---|---|---|---|
| FieldCraft 0.9.1 | Apache-2.0 | Stall-torque stress on HS-ARM-A's printed parts (STEP) | Links: peak 3.2-8.4 MPa, factor of safety 6.1-16.1 against printed PLA's 51 MPa. Base, turntable, wrist and gripper base: factor of safety 7.4-167. Clamp reaction equals the applied load on every run; 23-883 s per part at the converged 1.8 mm mesh. Gripper jaw unresolved (below) | integrated: `hs_fem_link_check` |
| mesh2cad 0.35.0 | MIT | Turn HS-ARM-A's 7 printed STLs back into STEP, scored against HS's original STEP | 7 of 7 valid solids, volume within 0.6%, overlap 0.965-1.0, editable CadQuery script for 5 of 7 | integrated: `hs_mesh_to_cad` |
| DEADBOARD | Apache-2.0 | Import HS boards and generate repair problems | HS-BUS-A imports (35 parts, 296 tracks); 8 of 8 two-fault problems, but only after HS supplies the 12 V bench supply and fuse objectives | measuring |
| qemu-esp32 | Apache-2.0 | Emulate ESP32 firmware for HS's ESP32 board lane | Not run: HS has no ESP32 firmware image yet, and ESP-IDF (about 2-3 GB) is not installed | candidate |
| Multi-Agent CAD | MIT | Text-to-CAD benchmark against HS's CadQuery generation | Not run: its published runs use a paid Qwen API | candidate |

Records:
- `projects/hs-arm-a/fea/link_stall_proof.json` (stress results, convergence series, material source, limits)
- `examples/limb_trials_20261202/` (scripts and raw results for all three trials)
- `examples/atlas_feedback/*_20261202.json` (returned to the atlas; each passes `verify-feedback`)

## What changed in HS

- HS-ARM-A's stress stage is now measured, where it used to read "not run". Every printed part except the gripper jaw
  survives its own servo stalling against it, the weakest at a factor of safety of 6.1 (rev A upper arm). The arm's limit
  stays the rev B shoulder servo's stall share, not the printed parts.
- The gripper jaw is not settled. Its peak stress keeps rising as the mesh is refined (48.5 MPa at 1.8 mm, 74.2 MPa at
  1.2 mm) while displacement holds at 0.63 mm. The peak sits on a sharp, unfilleted corner that is also the edge of the
  clamp; a hand check of the bar gives about 2.8 MPa. The fix is a fillet at that corner in `build_arm.py` and a clamp on
  the horn disc only, then a rerun. The Machine tab shows the jaw as "not run".
- HS can analyse any printed STEP part under a load. It can bring an STL back to editable CAD and check how close it is.
- HS boards can become checked repair exercises in DEADBOARD. That gives the repair-diagnostics lane a source of test faults.

## What the trials taught

- FieldCraft's default mesh understated the peak stress by about 40%. Only a convergence check (2.5, 1.8 and
  1.4 mm) showed it. The 1.4 mm mesh needs its solver memory limit raised (567M factor entries, about 4.5 GB).
- B-rep booleans in OpenCascade returned an overlap of 0.0 for near-identical solids. Overlap is now measured by point sampling.
- DEADBOARD's importer gave `/VIN_12V` no voltage, read `/DXL_VDD1-3` as signals, and attached no bench supply to a
  board without regulators. HS has to supply those, or the importer needs a fix upstream.
- The atlas lists `bherbruck/solvecraft` and `tangency-labs/solidcraft` separately, but they are the same repository after a
  rename. Its "repair" search returned agrivoltaics anecdotes as practical gaps.

## Not covered

- The stress runs idealise the part as solid (100% infill). They leave out bolt holes and servo cases, and they are static only.
- mesh2cad was scored on HS's own clean meshes, not on noisy real scans.
- No outside tool's output is taken as authority. Each result above is evidence, and its record names its limits.
