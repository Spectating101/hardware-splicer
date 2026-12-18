# Held-out delivery judge review — headless real-archive screenshots

Desktop 1440×1000 and phone 390×844, captured using the real product API with an isolated project store and the production-built Workbench. Each width has history and detail screenshots for three recorded rounds.

- Orchid greenhouse mister round 1: controller ID/FQBN validation stopped simulation; all seven scenario names have no recorded verdict. Their status is “Not run this round.”
- Coffee sample cooler round 2: seven recorded scenario passes, but two merged salvage objections attributed to `gemini-neon:b` blocked the round. The view explicitly distinguishes the acceptance suite from the independent judge.
- Coffee sample cooler round 3: seven recorded scenario passes, zero merged objections, recorded overall pass.

The older archives have aggregate judge counts and attributed objections, **not** per-judge summary rows. The new optional per-judge schema is exercised by a synthetic backend and UI fixture only; no archive was fabricated or edited. The merged recorded objections and overall result are not reconstructed from per-judge counts.

`browser-receipt.json` records two successful archive requests at both widths, the selected cases, no browser page errors, no archive/agent/project mutation requests and no horizontal overflow in the delivery pane.

## Reproduce

From the repo root, with the project Python dependencies, Node dependencies and Playwright Chromium installed:

```sh
npm --prefix apps/splice-ui run build
export REVIEW_OUT="$PWD/outputs/heldout-judges-review"
export REVIEW_PORT=8898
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

In a separate terminal, with Playwright resolvable by Node (set NODE_PATH if needed):

```sh
REVIEW_BASE=http://127.0.0.1:8898 \
REVIEW_OUT="$PWD/review-ui/heldout-delivery-judges-20261218" \
node review-ui/heldout-delivery-judges-20261218/walkthrough.cjs
```
