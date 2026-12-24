# Hardware-Splicer setup

For the headless service and CLI, follow the [backend installation](PACKAGING_AND_DEPLOYMENT.md#current-headless-backend). The following setup also installs the dashboard and developer tools.

## Prerequisites

| Tool | Required for | Install |
|------|----------------|---------|
| Python 3.12+ | compiler, intake, tests | system package or pyenv |
| Node.js 18+ | dashboard and TypeScript catalog maintenance | [nodejs.org](https://nodejs.org/) |
| KiCad 9+ (`kicad-cli`) | Gerber export + honest fab audit | [kicad.org](https://www.kicad.org/download/) |
| npm | dashboard demo | bundled with Node |

Optional:

- **The outside tools HS drives** (routers, checkers, stress solver, slicer, CAD): install them with `hs-tools`, below.
- **A text or vision model** for the few features that use one (written briefs, free-text circuits, photo reading);
  see [Models](#models-optional). Every check runs without one.

## Quick install

```bash
cd Hardware-Splicer
make setup
source .venv/bin/activate   # created by setup_demo.sh
```

`make setup` creates a venv, installs Python deps, runs `npm install` in **both** `apps/circuit-ai/circuit-ai-frontend` (TypeScript catalog and parity tools) and `apps/hardware-splicer-demo` (dashboard), then runs doctor.

Expected `doctor` output for a full fab demo:

- `demo_ready=True` (Python + Node)
- `fab_export_ready=True` (`kicad-cli` on PATH)
- `dependencies=node:ok, kicad_cli:ok, fastapi:ok, uvicorn:ok`

## Outside tools

HS drives outside programs as separate processes: FreeRouting, KiCadRoutingTools and Copper for routing, KiCad's ERC
and kicad-happy for schematic review, KiCAD-Prism for route metrics, FieldCraft for stress, PrusaSlicer for printing,
CadQuery and mesh2cad for CAD, DEADBOARD for repair exercises. `hs-tools` installs each at the version HS was tested
with, without root, into one tools folder (`~/.local/share/hardware-splicer/tools`, or `HARDWARE_SPLICER_TOOLS_DIR`):

```bash
hs-tools status                  # what is installed, missing (and why), bundled with HS, or set up by hand
hs-tools install kicad-happy FreeRouting    # by name, as status lists them
hs-tools install --all --dry-run # what --all would fetch and build, and how big
```

To compile firmware for ESP32 boards (`hs_firmware_compile` says "ESP32 core missing" without it):

```bash
hs-tools install arduino-esp32       # ESP32 and ESP32-S3, 1.1 GB on the disk
hs-tools install arduino-esp32-c3    # the ESP32-C3 as well, 2.1 GB; takes the place of the first
```

They leave out the debuggers and the other chips, which would make it 4 GB. HS compiles for these boards; it simulates only AVR ones.

To check a KiCad project before ordering it:

```bash
hs-preflight path/to/project            # schematic review, parts check, board check; one report
hs-preflight path/to/project --model-read --out report/   # adds the model read; writes preflight.md and preflight.json
hs-preflight --harness harness.json       # a point-to-point wiring harness, with or without a KiCad project
```

### Installed without a checkout

`pip install .` (or a built wheel) gives the same commands with no repository around them. Checked on a clean
environment: `hs-preflight --harness`, the measuring and reading tools, `hs_harness_check`, and `hs_adapter_bracket`
with `hs_print_check` (which need the CAD interpreter and PrusaSlicer that `hs-tools` installs). Two things differ from
a checkout:

- A tool that takes a file path reads it from the folder the program was started in, or from the folder named by
  `HARDWARE_SPLICER_WORKSPACE`. In a checkout it reads from the repository and the project only.
- `hs_capability_search` and the bundled examples need a checkout; set `HARDWARE_SPLICER_REPO_ROOT` to one to use them.

Installs write `tools.env` in the tools folder. `hs-serve`, `hs-mcp`, `hs-backend-mcp` and `hs-doctor` read it at start
(variables you set yourself win), so nothing else has to know where the tools live; `hs-doctor` reports each tool's
state under `outside_tools`. Some recipes need a system program first: `git`, `uv`, `npm`, `java` (21+), Rust's
`cargo` (KiCadRoutingTools' router and KiCAD-Prism are built from source), `docker` (KiCad 10's image), and
`apt-get`/`dpkg-deb` for PrusaSlicer's Debian packages; `status` names what is missing. The recipes and their pins are in
`src/hardware_splicer/outside_tools_setup.py`; a test keeps them in step with `data/external_tools.json`.

## Run the app

One app serves the whole product: `hardware_splicer.product_api:app`. It carries
the engine routes from `hardware_splicer.api` (health, jobs, examples, vision,
splice, build files, project scenes), every product router (projects, digital
studies, machine and electrical design, reviews, packages), and the built UI behind
them. `hs-serve` runs it; nothing else is needed for the UI.

```bash
make splice-ui-build   # once per UI change: npm test + Vite build into apps/splice-ui/dist
make serve             # hs-serve --ui on http://127.0.0.1:8787
make serve HS_SERVE_ARGS="--port 8796"
```

With the package installed, `hs-serve` does the same. Its UI options:

- no flag: serve the UI when a build is found, else API only;
- `--ui`: require a build and refuse to start without one, listing the paths tried;
- `--no-ui`: API only.

The build is looked up in this order: `--ui-dist PATH`, `HARDWARE_SPLICER_UI_DIST`,
the packaged copy `hardware_splicer/ui_dist/` (staged by `make ui-package`, which
also writes a SHA-256 `manifest.json`), then `apps/splice-ui/dist` in a source
checkout. Re-run `make ui-package` after UI changes if you staged one, or the
packaged copy wins with stale assets. `/health` reports `ui.served`, `ui.dist` and
`ui.index_sha256`. API routes always win over the UI's catch-all, and an unknown
`/v1/...` path is a JSON 404, never `index.html`.

For a wheel that serves the UI without Node: `make ui-package`, then
`python -m build` (or `python -m pip wheel --no-deps . -w dist`). The wheel carries
the API, the UI and the package data, but registered digital cases, project scenes
and examples stay in the checkout: run `hs-serve --repo-root <checkout>` (or set
`HARDWARE_SPLICER_REPO_ROOT`) and check with `hs-doctor --repo-root <checkout>`,
whose `install` block names the checkout, UI build, state and scratch directories
in use. Registered Fielddeck and plotter studies need the `digital` extra
(`pip install 'hardware-splicer[digital]'`) or `HARDWARE_SPLICER_DIGITAL_PYTHON`.

`hs-serve` refuses a non-loopback `--host` (or `HARDWARE_SPLICER_HOST`) unless
`--allow-remote` is given; there is no in-app authentication yet, so remote access
needs the nginx front in [DEPLOY.md](../deploy/DEPLOY.md). `HARDWARE_SPLICER_PORT`
changes the default port.

The older entry points still work as aliases, not separate products:
`make splice-ui-serve` builds the UI and runs the same `hs-serve --ui`;
`uvicorn hardware_splicer.product_api:app` with `HARDWARE_SPLICER_SERVE_UI=1` (or
`auto`) is what `hs-serve` runs. `hardware_splicer.api:app` remains the engine-only
app for tests and embedding: it lacks the product routes, so the UI does not work
against it.

## Where server state lives

The job database, saved projects and API build outputs are durable state. Their
default location depends on how Hardware-Splicer runs, so separate checkouts and
worktrees never share a job database:

1. `HARDWARE_SPLICER_STATE_DIR`, `HARDWARE_SPLICER_JOB_DB`,
   `HARDWARE_SPLICER_OUTPUT_ROOT` and `HARDWARE_SPLICER_PROJECT_ROOT` win when set.
2. In a source checkout: `.cache/hardware-splicer/state/` inside that checkout
   (gitignored, next to the `HARDWARE_SPLICER_TMP_ROOT` scratch default). The job
   database is `state/jobs.sqlite3`, outputs are `state/api/`, projects are
   `state/api/projects/`.
3. For an installed package: `$XDG_STATE_HOME/hardware-splicer`, else
   `~/.local/state/hardware-splicer`, with the same layout.

Nothing defaults to `/tmp`. Setting only `HARDWARE_SPLICER_STATE_DIR` moves the job
database, outputs and projects together. Scratch trees stay under
`HARDWARE_SPLICER_TMP_ROOT` (see [TESTING.md](TESTING.md)); they are disposable,
state is not. The resolver is `hardware_splicer.state_paths`.

## 3D-Splicer (optional mechanical path)

```bash
cd apps/3d-splicer
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The compiler auto-detects `apps/3d-splicer/.venv/bin/python` when present.

## Dashboard demo

```bash
cd apps/hardware-splicer-demo
npm install
npm run dev -- --port 5177
```

Open http://127.0.0.1:5177 — seeded from backend tier scoring snapshots.

## Models (optional)

HS's checks need no model. A model is used only to turn a written brief into a design, for the free-text circuit path,
and to read photos. HS tries, in order, accounts that cost nothing per call:

1. **Claude** through Claude Code's headless mode, on a Claude Pro or Max plan (`claude` on PATH, signed in). HS calls it
   with no tools, settings or MCP servers (about 600 tokens a call instead of Claude Code's whole setup) and removes
   `ANTHROPIC_API_KEY` from the call, because in that mode a set key bills the API instead of the plan.
2. **agy** (Antigravity CLI, on a Google AI Pro plan).

Photos are read with Gemini on Google AI Studio's free tier. Put the key, from a project with **no billing account
linked** (AI Studio lists it as "Free tier"), in a private file HS loads on its own:

```bash
mkdir -p ~/.config/hardware-splicer && chmod 700 ~/.config/hardware-splicer
printf 'GEMINI_API_KEY=%s\n' '<your key>' > ~/.config/hardware-splicer/keys.env && chmod 600 ~/.config/hardware-splicer/keys.env
```

`HARDWARE_SPLICER_KEYS_FILE` points elsewhere; the repository's `.env.local` is still read too. Alibaba's Qwen
(DashScope) bills pay-as-you-go and runs only if `HARDWARE_SPLICER_LLM_PROVIDER` names it (`qwen` or `qwen_then_agy`).

Offline dev (no model at all):

```bash
export HARDWARE_SPLICER_OFFLINE_COMPOSE=1
export HARDWARE_SPLICER_OFFLINE_SALVAGE=1
```

## Verify everything

```bash
make verify
```

Runs doctor, unit tests, backend benchmark, strict functional-delivery audit, and tier scoring.
