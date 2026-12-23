# Agent quickstart — 15 minutes to DRC truth

**Audience:** MCP clients, HTTP callers, Cursor/Claude agents.  
**Prereq:** Python 3.11+, KiCad CLI on PATH, repo cloned.

**Full runbook:** [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) · **Scale plan:** [`PRODUCT_SCALE_PLAN.md`](archive/strategy/PRODUCT_SCALE_PLAN.md) · **Cold exit:** [`COLD_INTERNAL_EXIT.md`](COLD_INTERNAL_EXIT.md)

---

## 1. Start the API

```bash
cd Hardware-Splicer
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Optional: Qwen for AI-first compose (create .env.local — do not commit)
# QWEN_API_KEY=...
set -a && [ -f .env.local ] && source .env.local && set +a
export HARDWARE_SPLICER_OFFLINE_COMPOSE=0
export HARDWARE_SPLICER_QWEN_COMPOSE=1

PYTHONPATH=src python3 scripts/hardware_splicer.py serve --host 127.0.0.1 --port 8787
```

Verify:

```bash
curl -s http://127.0.0.1:8787/health | jq '{ok, version, qwen_configured, offline_compose}'
```

---

## 2. Three HTTP curls (agent spine)

### Curl 1 — Module catalog

```bash
curl -s http://127.0.0.1:8787/v1/modules/catalog \
  | jq '{count, sample: .modules[0] | {id, label, pins: (.pins | length)}}'
```

### Curl 2 — Canvas agent loop (deterministic, no LLM)

```bash
curl -s -X POST http://127.0.0.1:8787/v1/compose/agent-loop \
  -H 'Content-Type: application/json' \
  -d '{
    "phrase": "ESP32 DHT22 logger quickstart",
    "canvas_nodes": [
      {"id": "m1", "moduleId": "esp32-devkit"},
      {"id": "m2", "moduleId": "dht22"}
    ],
    "allow_llm_first": false,
    "max_manual_retries": 2,
    "finalize_package": true,
    "project_name": "agent_quickstart_canvas"
  }' | jq '{
    resolved: .agent_loop.resolved,
    drc_errors: .agent_loop.final_kicad_drc_errors,
    copper: .agent_loop.copper_tier,
    package: (.project_package != null),
    out_dir
  }'
```

### Curl 2b — Salvage `donor_context` agent loop (robot drive intake)

Offline salvage — no LLM. Payload from [`scripts/salvage_agent_loop_payload.py`](../scripts/salvage_agent_loop_payload.py):

```bash
curl -s -X POST http://127.0.0.1:8787/v1/compose/agent-loop \
  -H 'Content-Type: application/json' \
  -d "$(PYTHONPATH=src python3 scripts/salvage_agent_loop_payload.py)" \
  | jq '{
    mode,
    build_id,
    resolved: .agent_loop.resolved,
    drc_errors: .agent_loop.final_kicad_drc_errors,
    salvage: (.salvage_package != null),
    package: (.project_package != null)
  }'
```

Expect `mode: salvage_catalog`, `build_id: robot_drive_base`, 0 DRC errors, package present.

### Curl 3 — AI phrase agent loop (Qwen when configured)

```bash
curl -s -X POST http://127.0.0.1:8787/v1/compose/agent-loop \
  -H 'Content-Type: application/json' \
  -d '{
    "phrase": "ESP32 soil moisture logger with OLED display",
    "allow_llm_first": true,
    "max_manual_retries": 2,
    "finalize_package": true,
    "project_name": "agent_quickstart_ai"
  }' | jq '{
    mode,
    compose_mode,
    module_ids,
    resolved: .agent_loop.resolved,
    drc_errors: .agent_loop.final_kicad_drc_errors,
    qwen_tokens: .qwen_usage.total_tokens
  }'
```

### Async job — agent loop (for long compiles / agents that poll)

```bash
JOB=$(curl -s -X POST http://127.0.0.1:8787/v1/jobs/compose-agent-loop \
  -H 'Content-Type: application/json' \
  -d '{
    "phrase": "ESP32 DHT22 async job demo",
    "canvas_nodes": [
      {"id": "m1", "moduleId": "esp32-devkit"},
      {"id": "m2", "moduleId": "dht22"}
    ],
    "allow_llm_first": false,
    "max_manual_retries": 2,
    "finalize_package": true,
    "project_name": "agent_job_demo"
  }')
echo "$JOB" | jq '{job_id, status, links}'
JOB_ID=$(echo "$JOB" | jq -r .job_id)
until [[ $(curl -s http://127.0.0.1:8787/v1/jobs/$JOB_ID | jq -r .status) =~ ^(succeeded|failed)$ ]]; do sleep 1; done
curl -s http://127.0.0.1:8787/v1/jobs/$JOB_ID/result | jq '{
  status,
  resolved: .result.agent_loop.resolved,
  drc_errors: .result.agent_loop.final_kicad_drc_errors,
  package: (.result.project_package != null)
}'
```

Repeat on alien WSL:

```bash
bash scripts/deploy_alien_quickstart.sh v1.1.0-alpha.16
```

**Cold-internal dry-run (no strangers required):** fresh archive on a second machine, follow only this doc + [`AGENT_DRY_RUN_CHECKLIST.md`](AGENT_DRY_RUN_CHECKLIST.md), then fill an install report.  
**Operator real-bench:** [`REAL_BENCH_OPERATOR.md`](reference/REAL_BENCH_OPERATOR.md)  
**Live vision (keyed):** steps 6b/6c in `scripts/agent_quickstart_verify.sh` when `.env.local` present.  
**Public-web DMM:** `scripts/public_web_bench_capture.py` (Wikimedia meter photos).

See [`INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-09.md`](install_reports/INSTALL_REPORT_desktop-fgedhgv-wsl_2026-07-09.md).

Start MCP (separate terminal):

```bash
PYTHONPATH=src python3 -m hardware_splicer.mcp_server
```

Or configure in Cursor/Claude per [`MCP.md`](reference/MCP.md).

### MCP 1 — `hs_modules_catalog`

```json
{}
```

Expect `count` ≥ **50** and each module has `id`, `pins`.

### MCP 2 — `hs_compose_drc_agent` (canvas)

```json
{
  "phrase": "MCP canvas quickstart",
  "canvas_nodes": [
    {"id": "m1", "moduleId": "esp32-devkit"},
    {"id": "m2", "moduleId": "dht22"}
  ],
  "allow_llm_first": false,
  "max_manual_retries": 2,
  "finalize_package": true,
  "project_name": "mcp_quickstart"
}
```

**Salvage (same tool):** pass `donor_context` + `parts` + `goal` from intake — no separate compile path:

```json
{
  "goal": "Splice salvaged robot drive donor into carrier board",
  "salvage_mode": true,
  "parts": [{"name": "ESP32 dev board", "type": "microcontroller"}],
  "donor_context": {"circuit": {"boards": []}},
  "allow_llm_first": false,
  "finalize_package": true,
  "project_name": "salvage_quickstart"
}
```

Use a full intake JSON (`examples/intakes/splice_robot_drive_brief.json`) for real donor blocks.

### MCP 3 — `hs_design_quality`

Use `out_dir` from compose result:

```json
{
  "build_dir": "/tmp/hardware_splicer_api/.../build"
}
```

**Path policy:** If `build_dir` is outside the API output root, set `HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1` for local dev. See [`AGENT_BUILD_DIR_POLICY.md`](reference/AGENT_BUILD_DIR_POLICY.md).

---

## 4. Python SDK (optional)

```python
from hardware_splicer.sdk import compose_design_agent_loop

result = compose_design_agent_loop(
    phrase="SDK quickstart",
    canvas_nodes=[
        {"id": "m1", "moduleId": "esp32-devkit"},
        {"id": "m2", "moduleId": "dht22"},
    ],
    allow_llm_first=False,
    max_manual_retries=2,
    finalize_package=True,
    project_name="sdk_quickstart",
)
print(result["agent_loop"]["resolved"], result.get("project_package") is not None)
```

---

## 5. Recommended agent flow

```text
hs_modules_catalog
  → hs_compose_drc_agent (finalize_package: true)
  → hs_design_quality (if build_dir path allowed)
  → hs_splice_bench_capture_template
  → optional hs_bench_capture_vision_assist (photos → draft; gates stay open)
  → hs_splice_bench_submit_capture (instrument readings)
  → hs_splice_bench_status (power_on_authorized)
```

**Do not claim fab-ready** from DRC alone. Check `copper_tier`, `design_quality_gate`, and `bench_session.power_on_authorized`.
Vision drafts are **not** evidence.

---

## 6. Put a finished design into the app

A design made outside HS's own designers can sit in "My projects" beside the builds. Put `project.json` at the top of its folder:

```json
{"schema": "hs.project.v1", "slug": "desk-lamp", "title": "Desk lamp from a scanner", "summary": "A lamp that lights a desk.",
 "standing": {"state": "design", "says": "Designed, not built", "why": "Nobody has reviewed it."},
 "goal": "Make me a desk lamp from my old scanner.", "have": [{"name": "old scanner", "note": "glass cracked"}],
 "pictures": [{"path": "pictures/lamp.png", "caption": "The lamp, lit", "kind": "picture"}],
 "models": [{"path": "cad/lamp.step", "name": "The lamp"}],
 "parts": [{"name": "Light bar", "qty": 1, "from": "salvage", "donor": "old scanner"},
           {"name": "12 V adapter", "qty": 1, "from": "buy", "unit_ntd": 120, "price": "estimate"}],
 "steps": [{"title": "Take out the light bar", "text": "Four screws.", "check": "It lights at 12 V."}],
 "tests": [{"says": "Stays under 50 C", "result": "not_tested", "how": "by hand"}],
 "reviews": [], "open": [{"says": "Which plug the adapter needs", "blocks": true}],
 "docs": [{"path": "DESIGN.md", "name": "The design"}, {"path": "drawings", "name": "Drawings"}]}
```

```bash
hs-project check FOLDER   # every problem at once, nothing kept
hs-project keep FOLDER    # or: POST /v1/builds/keep {"folder": "/whole/path"}
```

`state` is `reviewed` (needs a row in `reviews`), `design` or `unfinished`. A price says whether it is `shop`, `used` (both with `link` and
`seen_on`) or `estimate`; a test that passed or failed says how: `simulated`, `calculated`, `read` or `by hand`. Models may be STEP, STL, GLB or a KiCad
board. Only files named in `project.json` are copied. The same `slug` again makes a new version. HS shows what the folder says and tests none of it.

## 7. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `404` on `/v1/modules/catalog` or `/v1/compose/agent-loop` | Restart API with latest `main` |
| `module_picker_fallback` with Qwen configured | Check `qwen_configured` in `/health`; `HARDWARE_SPLICER_QWEN_COMPOSE=1` |
| `hs_design_quality` ValueError on build_dir | Set `HARDWARE_SPLICER_ALLOW_ARBITRARY_OUT_DIR=1` or use path under output root |
| DRC 0 but `cosmetic_preview` | Expected — review before fab; not a bug |

## 8. Next

- Alien one-shot: `bash scripts/deploy_alien_quickstart.sh`
- Browser legibility: Design Studio → **AI phrase compose** or canvas compile
- Demo script: [`DEMO_DESIGN_STUDIO_DRC_LOOP.md`](archive/demos/DEMO_DESIGN_STUDIO_DRC_LOOP.md)
- Internal bar: `make verify-product-internal`
