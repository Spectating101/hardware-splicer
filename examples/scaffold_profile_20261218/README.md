# Scaffold fixture profiling and DC cache review — 2026-12-18

Optiplex, isolated interface worktree, baseline 1917a99e (merged origin/main 1ceb4fb5). Optimization 59ae47e2; explicit unique directory path/inode assertion 2ac0e401. No changes to prompt_to_job.py after 59ae47e2.

Same sensor-node prompt and verify_mutants=True: before 103.540 s, after 80.581 s (22.2% less wall time). Reference generation 10 calls / 53.630 s versus 1 call / 2.878 s. Both runs execute ten acceptance subprocesses, including the reference. Complete mutation receipts equal: reference passed, all nine planted faults caught, identical first failures. No cached verdicts. This is a single comparison with different concurrent workstation load, not a controlled median. The after run used the optimization implementation immediately before commit 59ae47e2; the final commit additionally determines missing-STEP mutant presence from the pristine seed rather than the reference checker's copy. Fixture is present in both, so the tested mutant set is unchanged.

Real Fielddeck full buildability audit 111.905 s: KiCad DRC 45.273 + 4.327 s, CAD audit 48.865 s. Gate passed on the checked-out recorded design; not physical approval. Not optimized or bypassed.

Circuit DC native binding cache bd159d22: retained ABI handle keyed by resolved path; changed explicit library override selects a different handle; failed loads are not cached; replacing the loaded binary requires restarting the process. Before/after circuit timings are noisy under concurrent load; the 128-node opt-in auto threshold remains conservative and unproven. Python production default unchanged. No direct caller in src/hardware_splicer; synthetic linear networks only, not the actual HS hot path.

Reproduce from repo root with PYTHONPATH=src, HARDWARE_SPLICER_REPO_ROOT pointing to this checkout and isolated state directory. Use the provisioned CAD runtime and ngspice; run profile_hs.py with a fresh output directory (optional --gate for full Fielddeck audit). The two receipts in this directory retain the measured data.
