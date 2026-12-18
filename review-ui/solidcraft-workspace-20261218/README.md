# Optional SolidCraft workspace — integration review

Real HS product API and production-built UI, pinned SolidCraft v0.67.1, actual Ender-3 plotter reference geometry. The test project explicitly declares a retained clamp linked to the repository scene; this does not assert physical identity or fit.

Desktop 1440 × 1000: `desktop-cad.png` shows the embedded editor after programmatic body selection and the HS selection handoff. `desktop-substitution.png` shows the existing substitution study opened for the linked retained part. The walkthrough uses SolidCraft's selection API, not manual mouse picking of a rendered face. It demonstrates the explicit handoff; it does not run a substitution assessment or approve a replacement.

The browser receipt records 24 bodies, exact target `fixture-clamp`, rejection of selection from edited scratch CAD, scratch download, reset and return to the existing viewer. No project writes, browser page errors or external requests. The saved project is unchanged. The exported scratch document is deliberately not tracked.

## Provisioning (local, opt-in)

Download the two v0.67.1 artifacts and SHA256SUMS.txt from the official release:
https://github.com/tangency-labs/solidcraft/releases/tag/v0.67.1

- solidcraft-web-0.67.1.zip
- solidcraft-cli-0.67.1-linux-x86_64.tar.gz (or the matching platform CLI)

Check the two exact filenames against the published SHA256SUMS.txt before extracting or executing. Keep the unmodified upstream web tree, including all notices and brand assets, at a trusted local directory `BUNDLE/web`. Do not point the optional same-origin mount at arbitrary or untrusted web assets. No upstream binaries, UI assets or licences are copied into HS by this PR. Any combined distribution must separately review applicable upstream attribution/branding terms.

With HS's Python environment active, run from its repository root:
```sh
export PYTHONPATH="$PWD/src"
export HARDWARE_SPLICER_REPO_ROOT="$PWD"
export HARDWARE_SPLICER_SOLIDCRAFT_ROOT="/absolute/path/to/BUNDLE"
python scripts/prepare_solidcraft_reference.py \
  "$HARDWARE_SPLICER_SOLIDCRAFT_ROOT" /absolute/path/to/solidcraft-cli \
  ender3-penplotter-digital v1
npm --prefix apps/splice-ui run build
```

Launch the local HS product API with its UI enabled. Open a project explicitly linked to the Ender-3 reference scene, then choose **Open SolidCraft (optional)** in Design. The original viewer is the default and remains available. The prepared document is hash-bound to the declared STEP and parts sidecar; stale inputs are refused. No automatic conversion on GET, no design write API, no public deployment or production configuration change. Only this explicitly declared reference is provisionable in the first slice.

The editor is a temporary scratch workspace. Edits may be downloaded; they are never treated as the current HS design. To link a part, the user selects one named body and explicitly chooses **Use selected reference part**. If the scratch document changed, reset first. Existing HS rules decide whether a unique retained project part can open a substitution study.

## Reproduce headless review

With the same environment and a fresh isolated state directory:
```sh
export HARDWARE_SPLICER_SERVE_UI=1 HARDWARE_SPLICER_JOB_WORKERS=0
export HARDWARE_SPLICER_OFFLINE_LLM=1 HARDWARE_SPLICER_OFFLINE_VISION=1 HARDWARE_SPLICER_OFFLINE_SALVAGE=1
export D="$PWD/outputs/solidcraft-review" PORT=8903
export HARDWARE_SPLICER_STATE_DIR="$D/state"
python review-ui/select-substitute-20261218/seed_review.py
```
In another terminal with Playwright Chromium available:
```sh
REVIEW_OUT="$PWD/review-ui/solidcraft-workspace-20261218" \
node review-ui/solidcraft-workspace-20261218/walkthrough.cjs
```

## Remaining gates

Independent CAD-kernel geometry parity, mouse-driven selection testing, mobile usability, packaging of verified upstream artifacts, broader scene support, and reviewed return of changed geometry to HS remain separate work. This experiment does not retire the existing viewer or change build/acceptance authority.
