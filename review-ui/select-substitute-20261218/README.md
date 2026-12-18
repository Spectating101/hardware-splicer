# Select a reference part, then prepare a substitution

Headless Chromium / Playwright, 1440×1000 and 390×844. The canonical product API serves the locally built UI, an isolated project store, and the tracked Ender-3 plotter scene and GLB. No mock routes or visible browser.

The fixture explicitly binds the declared assembly's fixture-clamp to v1:part:pen-clamp. The other assembly row is intentionally unlinked. The reference model is not physical fit evidence. The walkthrough selects the part through the scene's real assembly tree, checks the target selector, captures both states, and verifies no project write before explicit assessment. The submitted assessment is unresolved (missing engineering declarations); the saved project envelope remains byte-equivalent as JSON and its revision stays 1. No proposal or acceptance is invoked.

- desktop-selection.png, desktop-substitution.png: desktop interaction.
- phone-selection.png, phone-substitution.png: phone interaction.
- browser-receipt.json: both sizes, actual response status and authority flags.
- seed_review.py and walkthrough.cjs: reproduction scripts.

Run from the repo root, with the HS Python environment and Playwright plus Chromium installed:
```sh
npm --prefix apps/splice-ui run build
export D="$PWD/outputs/select-substitute-review"
mkdir -p "$D"
export PORT=8896
export PYTHONPATH="$PWD/src"
export HARDWARE_SPLICER_REPO_ROOT="$PWD"
export HARDWARE_SPLICER_STATE_DIR="$D/state"
export HARDWARE_SPLICER_JOB_WORKERS=0 HARDWARE_SPLICER_SERVE_UI=1
export HARDWARE_SPLICER_OFFLINE_LLM=1 HARDWARE_SPLICER_OFFLINE_VISION=1 HARDWARE_SPLICER_OFFLINE_SALVAGE=1
python review-ui/select-substitute-20261218/seed_review.py
```

In another terminal, set NODE_PATH to the installed Playwright node_modules directory if required:
```sh
export REVIEW_BASE=http://127.0.0.1:8896
export REVIEW_OUT="$PWD/outputs/select-substitute-review"
mkdir -p "$REVIEW_OUT"
node review-ui/select-substitute-20261218/walkthrough.cjs
```

Verification: 390/390 UI tests, 124 backend tests passed, 1 skipped across the scene and substitution API/core/geometry suites; production UI build succeeded. This change does not create geometry links automatically, and only an explicitly linked, unique retained assembly row can start this flow. The evaluator hash changes with the contract fix; old assessments must be reassessed before proposing, per existing policy.
