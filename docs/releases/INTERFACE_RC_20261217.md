# Interface release candidate — 2026-12-17

Engine baseline: `b092fa1af90ac5fdca614c6438c0512ebb7bd1fa`.
Isolated worktree: `agent/interface-release-20261217`. No merge, push or deployment.

## Build and smoke evidence

- `npm ci` and Vite production build succeeded; `scripts/package_ui.py` staged 82 manifest-hashed assets.
- Vitest: 59 files, 365 tests passed. Backend route coverage: 3 passed, one dependency deprecation warning.
- `pip wheel --no-deps` succeeded using build isolation. A first no-build-isolation attempt failed because the shared development venv lacked setuptools; no shared dependencies were changed.
- Wheel installed into an isolated target with existing runtime dependencies; verified package import path, all 82 UI hashes, fault catalogue, PLC harness and donor registry. Root, referenced JS/CSS, health, toolbelt, jobs and digital cases returned 200. Toolbelt exposes salvage fit, salvage spec and prompt-to-job.
- Headless Chrome rendered the installed workbench at 1440x900 with Engine connected, 93 HS tools, 32 outside tools and 13 registered client jobs; screenshot and DOM saved. Not a visual sign-off or interactive end-to-end build.

## Local artifacts

Under `outputs/interface-rc/` in the worktree (ignored build outputs):

- `wheel/hardware_splicer-1.1.0-py3-none-any.whl` (5 MB), SHA-256 `f3e727085d0fe3b67634b590405d0a60ff1aada9ce7e1ead8ac478e1566dd62b`
- `source/Hardware-Splicer-b092fa1af90a-backend.tar.zst` (103 MB), SHA-256 `6f58fc537208b3922bffa042f96a629ab5a8ad351640761f6421a58885dd7a3b`
- `ui-tests.log`, `api-tests.log`, `wheel-build.log`, `wheel-smoke.log`, `workbench.png`, `browser-dom.html`

## Release blockers / next checks

- Rebase or merge only after the engineering integration is frozen; rerun all checks and build both artifacts from the same final revision.
- Three station design receipts are on other branches; do not present their old acceptance state as current release evidence.
- Validate fresh dependency install, clean-host launch, full interactive salvage-to-job workflow and physical claim boundaries. Native CAD/ECAD dependencies are separate. No public deployment before authentication and isolation are addressed.
- Promote salvage-first from a generic tool list to a guided workflow (donor inventory, candidate/fit/spec decisions, evidence/HOLD, design and export). Do not invent or hide evidence to create a passing demo.
