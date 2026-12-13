# Evidence for the Hardware Splicer paper (branch paper/hs-evidence-20261213)

Kept apart from the live HS agent's branches. Nothing here is pushed.

- rerun_heldout3.py: reruns the frozen 6 Dec model read (60a7e154) on held-out 3. `fixed` mode reviews the 32 fixed boards never reviewed (false-alarm side); `repeat` mode measures run-to-run spread. Claude Code headless only, fresh cache, stops at a usage limit.
  Status 13 Dec 20:07: blocked. Claude Code's default sign-in on optiplex has expired ("OAuth session expired"), so every call failed; see runs/failed-signin-20261213. Rerun the same command once the owner signs in again.
- kicad10-cli: KiCad 10 container wrapper (not needed when the saved netlist.net is used).
- blind_sets/: judging files, index and HS commit of blind sets 1 to 8 (board clones left out).
- make_human_sample.py and human_check_sample.json: the seeded 30-case sample for an outside engineer.
- LOOP_RECORD.md: board-loop and machine-loop results, with the commit each was read at.
- Caveat for every rerun: the "sonnet" alias may now point at a newer model than on 6 Dec; record the model each run reports.
