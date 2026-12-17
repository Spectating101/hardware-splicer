# Splice UI (v1.0)

Real **consumer-facing** web interface for Hardware-Splicer — plain-English project start, guided wizard, async builds, and project package tabs.

## Quick start

### Single port (auditor / demo)

```bash
make splice-ui-serve
```

Open http://127.0.0.1:8787 — API and built UI on one origin.

### Installed operator release (one port)

Build the wheel once on a packaging machine with Node and Python 3.12+:

```bash
make ui-package
python -m pip wheel --no-deps -w dist .
```

Distribute the wheel together with the matching source archive from
`scripts/package_headless_backend.sh HEAD`. The archive supplies the registered
projects, scenes and other checkout-backed evidence; the wheel supplies the
Python runtime and compiled interface. Extract the archive, then install and
launch in a dedicated environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install /path/to/hardware_splicer-1.1.0-py3-none-any.whl
.venv/bin/hs-serve --repo-root /path/to/extracted-source --ui --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787. Check `/health` for `ui.served: true` and
`ui.source: packaged`. Node is not needed on the installed operator machine.
Native engineering jobs still require their documented tools and optional Python
extras. This is a trusted local operator interface, not a public multi-user service.

### Dev (hot reload)

Terminal 1 — API:

```bash
pip install -e ".[mcp]"
hs-serve --host 127.0.0.1 --port 8787
```

Terminal 2 — UI:

```bash
cd apps/splice-ui
npm install
npm run dev
```

Open http://127.0.0.1:5178

## Consumer flow

1. **Projects** opens the saved project list. Search by name, reopen a revision, or choose **New project** to enter a build goal. **Design library** holds the runnable studies, reference assemblies, and examples.
2. **Wizard** — goal in plain English → clarifier questions → salvage vs new → parts list → donor fixture → power → review
3. **Async build** — `POST /v1/jobs/splice-build` with progress polling (30–90s KiCad compile)
4. **Results** — Overview · Parts list · Wiring · Build steps · Safety gates · Bench
5. **Recent builds** — sidebar history + download zip

## Product interface direction

The next design target is a workspace for one build. Keep the project name and revision visible as the user moves between the assembly, parts list, connections, and checks. A selection should follow the user across these views. The current app implements the project list, library, intake, and individual engineering views. The shared selection and change-review workflow below is proposed.

| User action | Pattern to adapt |
|---|---|
| Select a part in the assembly and find its exact parts-list row | Link geometry and table selection in both directions. [InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom/wiki/Usage) |
| Choose between a salvaged part and an orderable one | Show donor identity, quantity and condition alongside the manufacturer's part number and supplier offer. [InvenTree stock items](https://docs.inventree.org/en/stable/stock/) · [Flux project tables](https://docs.flux.ai/reference/project-tables) |
| Connect a replacement inside the assembly | Keep attachment points visible while choosing a compatible connection. [Vention MachineBuilder](https://docs.vention.com/docs/inserting-and-connecting-parts) |
| Ask the agent for a change | Pass the selected component and revision into the request so the user can point to what needs editing. [Zoo Design Studio](https://zoo.dev/docs/zoo-design-studio/features/ml-ai/zoodle/edit-parts) |
| Decide whether to keep a variant | Show changes to the design and the corresponding simulation results. [Onshape Compare](https://cad.onshape.com/help/Content/Document/compare.htm) · [SimScale run comparison](https://www.simscale.com/docs/post-processing/new-integrated-post-processor/) |

A practical acceptance check is to open a project, select a component, choose a candidate from a donor or supplier, inspect the affected geometry and connections, and see which checks have fresh results. Repeat on a second device category using the same controls. Each saved revision should reopen with its part identities, source records, and results intact.

## API surface (UI)

| Endpoint | Purpose |
|----------|---------|
| `GET /v1/examples/splice-intakes` | Demo projects |
| `GET /v1/examples/donor-fixtures` | Donor board picker |
| `POST /v1/intent/clarify` | Follow-up questions |
| `POST /v1/jobs/splice-build` | Start build |
| `GET /v1/jobs/{id}/result` | Load package |
| `GET /v1/jobs/{id}/bundle` | Download artifacts |
| `POST /v1/splice-bench/*` | Gate workflow |

## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `VITE_API_BASE` | `/api` (dev) · `""` (prod build) | API prefix; empty = same origin |
| `HARDWARE_SPLICER_SERVE_UI` | auto for `hs-serve` | When `1`, require a built UI; packaged assets take precedence over checkout assets |

Production: `make splice-ui-build` then `HARDWARE_SPLICER_SERVE_UI=1 hs-serve`, or serve `dist/` behind the same origin as the API.

## Related

- `docs/reference/UI_V1.md` — product UI scope for v1.0
- `docs/PACKAGING_AND_DEPLOYMENT.md` — install and deploy
- `hs-mcp` — optional agent/MCP path alongside this UI
