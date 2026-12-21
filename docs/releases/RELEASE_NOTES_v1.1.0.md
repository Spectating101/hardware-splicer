# Release notes — v1.1.0

- **Product:** Hardware-Splicer
- **Predecessor:** [v1.0.2](RELEASE_NOTES_v1.0.2.md)
- **Date:** December 2026

---

## Summary

**v1.1.0** packages Hardware-Splicer's December 2026 engineering surface — route-split Workbench UI, dual wheel and source-backed operator bundles, the `hs-request` CLI front door, pinned `hs-tools` host provisioning, and an optional local SolidCraft `v0.67.1` reference CAD workspace — while preserving the software-evidence-only claim boundary.

> Self-hosted hardware engineering workbench: inspect schematics, simulations, salvage fits, and build kits **before** fabrication or power-on.

---

## What ships in v1.1.0

### 1. Route-split `apps/splice-ui` Workbench

- **Lighter initial bundle:** route-split `App` views, lazy-loaded 3D viewers & Design Studio, and Latin-only self-hosted IBM Plex fonts (`~219 kB` initial entry JS / `~56 kB` initial entry CSS — `-68%` JS and `-66%` CSS vs. the earlier monolithic entry).
- **Front-door alignment (`/`):** Overview brief scoper surfaces the canonical `hs-request "<prompt>" --out jobs/<slug> --second-reader --run` CLI workflow alongside `hs_prompt_to_job` (enabled only when connected to a local `hs-serve` engine; disabled cleanly in static showcase mode).
- **Interactive browser Preflight, Jobs & Held-out Delivery views:** zero-upload KiCad/SPICE/PLC preflight, closed-loop process trace inspection, and read-only held-out delivery records.

### 2. Dual distribution & packaging

- **Standalone Python wheel (`~4.6 MB`) with embedded SHA-256 `ui_dist`:** installs the Python engine, FastAPI/uvicorn `hs-serve --ui` workbench, MCP server (`hs-mcp` / `hs-backend-mcp`), deterministic checkers, and `hs-request` scaffolding without bundling Node or upstream binaries.
- **Source-backed operator archive (`.tar.zst`, `~104 MB`):** self-contained repository snapshot with `projects/`, `examples/`, test fixtures, offline datasheets, and `third_party/simavr_step_harness` for full `HARDWARE_SPLICER_REPO_ROOT` operation.
- See [`docs/PACKAGING_AND_DEPLOYMENT.md`](../PACKAGING_AND_DEPLOYMENT.md) for the exact boundary between wheel-only capabilities and host-tool / repo-backed workflows.

### 3. `hs-request` CLI & `hs-tools` pinned host installer

- **`hs-request`:** one command from a plain-language hardware request to a scaffolded job directory, multi-reader requirement extraction, generated physics/firmware acceptance checks, and optional closed-loop design execution (`--run`).
- **`hs-tools` (`hardware_splicer.outside_tools_setup`):** pinned, checksum-verified installer for external engineering tools that writes `tools.env` for deterministic local execution (`kicad-cli`, `ngspice`, `simavr` step harness, `CadQuery`, and optional `SolidCraft`).

### 4. Optional local SolidCraft `v0.67.1` reference CAD workspace

- Opt-in reference CAD pane inside HS Design (`Open SolidCraft (optional)`), keeping the existing HS 3D viewer as the default.
- Hash-bound prepared reference documents served from `/v1/scenes/{project_id}/{revision}/solidcraft`; scratch edits are temporary, can be downloaded or reset, and never overwrite HS revisions.
- Upstream SolidCraft web/CLI assets are provisioned separately on the host (`hs-tools install SolidCraft` + `HARDWARE_SPLICER_SOLIDCRAFT_ROOT`) and are never committed to Git or bundled into the wheel.

---

## Core verification & deploy

```bash
# UI verification
cd apps/splice-ui && npm run typecheck && npm test && npm run build

# Engine / product verification (with host tools on PATH / tools.env)
make verify-product-internal
```

Deploy from a release checkout or operator bundle:

```bash
bash scripts/install_splice_v1.sh
source .venv/bin/activate
hs-doctor
hs-serve --ui --host 127.0.0.1 --port 8787
```

See [`docs/PACKAGING_AND_DEPLOYMENT.md`](../PACKAGING_AND_DEPLOYMENT.md) and [`deploy/DEPLOY.md`](../../deploy/DEPLOY.md).

---

## Out of scope & claim boundary (unchanged)

- Software simulation and rule checks only — **nothing in a passing software suite certifies physical fabrication, wiring safety, or bench bring-up.**
- Public multi-tenant SaaS, native Windows installer (use WSL2), and automatic production autoroute remain out of scope.
- Distributor prices require live vendor verification before procurement.

---

## Upgrade from v1.0.2

No breaking changes to core `/v1/build-files/*` or splice endpoints. Rebuild `apps/splice-ui` (`npm run build`) or install the v1.1.0 wheel with embedded `ui_dist`, and set `HARDWARE_SPLICER_REPO_ROOT` + `tools.env` when running full repo-backed scenes and simulations.

---

## Documentation

- [`docs/PACKAGING_AND_DEPLOYMENT.md`](../PACKAGING_AND_DEPLOYMENT.md) — wheel vs. source bundle matrix, `hs-tools`, and host deployment
- [`docs/RELEASE_v1.1.md`](../RELEASE_v1.1.md) — install, verify, deploy
- [`docs/CLAIMS_BOUNDARY.md`](../reference/CLAIMS_BOUNDARY.md) — allowed claims
