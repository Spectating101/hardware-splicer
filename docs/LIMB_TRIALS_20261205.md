# Outside-tool candidates, 5 December 2026

Nine tools sat in `data/external_tools.json` as `candidate`, never tried. Each was cloned and read before anything ran;
third-party code ran only in a bwrap sandbox with no network; no model or paid API was called and no key was read. Each
verdict is in the registry (`status`, `licence`, `measured`, `record`), and the raw results are in
`examples/limb_trials_20261205/<tool>/`. No candidate is left.

## Verdicts

| Tool | Licence (from its LICENSE file) | HS job | Result | Status |
|---|---|---|---|---|
| kicad-mcp-pro 4.26.2 | AGPL-3.0 | HS-BUS-A, read-only checks, then an edit in a running KiCad | Its ERC and DRC equal kicad-cli (0 errors, the same 2 silkscreen warnings); its quality gate raised 5 FAIL findings on the clean board, none real (a net-name convention, the four mounting holes). With KiCad's PCB editor on a virtual display it gains 69 live-edit tools (274 to 343): add text, move D4, save took 8.6 s, and HS's recheck saw DRC go from 2 to 6 violations and 0 to 1 unconnected | integrated: `hs_kicad_live_edit` |
| qemu-esp32 (Espressif QEMU 9.2.2) | GPL-2.0 (the `mluis/qemu-esp32` Dockerfile is Apache-2.0) | The salvage rover's decision logic, 43 result lines | MicroPython 1.29 boots on the emulated ESP32-C3 in 0.3 s and the run takes 2.3 s; 23 lines identical, 20 differ only in 32-bit float digits or JSON key order, 0 differ (every duty, status code and body matches) | integrated: `hs_firmware_c3_check` |
| Seeed kicad-mcp-server | MIT declared, no LICENSE file | HS-BUS-A | ERC and DRC equal kicad-cli; its power table misses the 12 V input; device-tree and pinmux tools need an MCU schematic and HS has none | dropped |
| text-to-cad 0.11.22 | MIT | HS-ARM-A gripper jaw and 7 printed parts | CalculiX deflection within 0.8% of FieldCraft; least-support orientation equals PrusaSlicer's on 7 of 7 parts, in about the same time; no moment loads, partial clamps or layer checks | dropped (duplicate) |
| sand3d | Apache-2.0 | HS-BUS-A bare board | Runs headless (volume within 0.01%) but writes meshes, never STEP | dropped |
| ForgeCAD public kit | MIT (kit only) | none | The repository is a README and a licence pointing at a hosted service | dropped |
| CADAM | GPL-3.0 | none | Needs an Anthropic key and a Supabase stack for every generation | dropped |
| open-dronelog | AGPL-3.0 | none | HS has no flight log; it reads DJI, Litchi, Airdata and DroneDeploy files | dropped |
| Multi-Agent CAD | MIT | none | Every stage is a model call (default endpoint: the Alibaba account that billed); would need wiring to HS's model client | dropped |

## What was found in HS

- `kicad_diff` read footprints, tracks, vias and zones only. A silkscreen text added in KiCad showed as "added 0". Fixed
  the same day: the diff now reads free text, text boxes, drawn shapes and curved tracks, and the rerun of the live edit
  (`kicad-mcp-pro/live_edit.json`) reports the text as added beside the moved D4. Dimensions, images, groups and the text
  and shapes inside a footprint are still not read; the live edit result keeps its top-level item counts for those.
- FieldCraft and CalculiX agree on stiffness (0.8%) and disagree on the peak at a held face's edge (35 to 55%): that peak is
  a singularity in both. HS's rim exclusion is what makes its number usable; `cad` has no equivalent.
- The rover logic's only differences on the target interpreter are digits and dictionary order. Any code that compares a
  float for equality, or relies on key order, should be run through `hs_firmware_c3_check` before it is trusted on a board.

## Traps

- KiCad's PCB editor needs `TMPDIR=/tmp` (its IPC socket lives in `/tmp/kicad`) and a global `fp-lib-table` and
  `sym-lib-table` in a fresh home, or it opens a first-run dialog and never answers on its socket. The integration seeds both.
- `python -I` ignores `PYTHONPATH`: it is for reading scripts, not for running a server from a checkout.
- The `cad` wheel on PyPI trails the repository's head by a few DFM and drawing modules.

Reopen a dropped tool when its record's `reopen_if` comes true.
