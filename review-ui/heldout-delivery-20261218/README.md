# Held-out delivery checks — headless review

Captured against the built Workbench and the real checked-in delivery archives, not a mock API. The two archived jobs on the requested base are the tea drying cabinet and rice-field water sampler. Their recorded failure counts over rounds are 8 → 4 → 3 → 2 → 0 and 8 → 2 → 0 respectively. Zero recorded failures does not mean acceptance or build readiness.

- Desktop: 1440 × 1000, history and failures/review.
- Phone: 390 × 844, history, scenarios and failures/review.
- Dryer screenshots select recorded round 4; sampler screenshots select its latest recorded round.
- `browser-receipt.json` records successful actual archive requests at both widths, no page errors, no archive/agent/project mutation requests, and no horizontal overflow in the delivery pane.

Reproduce from the repository root, using the installed Python dependencies, Node dependencies and a Playwright installation with Chromium:

```sh
npm --prefix apps/splice-ui run build
export REVIEW_OUT="$PWD/outputs/heldout-delivery-review"
export REVIEW_PORT=8897
export PYTHONPATH="$PWD/src"
export HARDWARE_SPLICER_REPO_ROOT="$PWD"
export HARDWARE_SPLICER_STATE_DIR="$REVIEW_OUT/state"
export HARDWARE_SPLICER_JOB_WORKERS=0
export HARDWARE_SPLICER_SERVE_UI=1
export HARDWARE_SPLICER_OFFLINE_LLM=1
export HARDWARE_SPLICER_OFFLINE_VISION=1
export HARDWARE_SPLICER_OFFLINE_SALVAGE=1
python review-ui/heldout-delivery-20261218/serve_review.py
```

In another terminal, with Playwright resolvable by Node (set NODE_PATH if necessary):

```sh
REVIEW_BASE=http://127.0.0.1:8897 \
REVIEW_OUT="$PWD/review-ui/heldout-delivery-20261218" \
node review-ui/heldout-delivery-20261218/walkthrough.cjs
```

The recorded scenario verdicts are displayed literally; missing data is not a fail or pass. Named judge objections appear only where the log names a judge. Older log entries may only preserve aggregate judge counts; the view says per-judge results are not recorded rather than inventing attribution. A named machine field is displayed when the record names it; generic messages may have a separately labeled current brief reference. Designer statements are self-reported, not verified results.
