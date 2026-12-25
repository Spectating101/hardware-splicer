# Agent quickstart: HS over HTTP and MCP

**Designing a machine or gadget? Start at [`AGENT_WORKSHOP.md`](AGENT_WORKSHOP.md)** (`hs-job`): from a sentence to a tested, reviewed design.

This page is for asking HS single questions: what is in an old device and whether two devices can be joined, one circuit, one board from
known modules. Needs Python 3.11+, KiCad's command line on PATH for the board, and this repository.

Until 24 December 2026 this page sent agents to `hs_compose_drc_agent` and `hs_splice_build`. Tried one by one on that day they gave a board
of other parts than the ones asked for, or none. They are no longer in the tool lists; called by name they say what to use.

---

## 1. Start the API

```bash
cd Hardware-Splicer
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

hs-serve --no-ui
```

Verify:

```bash
curl -s http://127.0.0.1:8787/health | jq '{ok, version}'
```

---

## 2. HTTP

### Curl 1 — Module catalog

```bash
curl -s http://127.0.0.1:8787/v1/modules/catalog \
  | jq '{count, sample: .modules[0] | {id, label, pins: (.pins | length)}}'
```

### Curl 2 — Join one device to another

```bash
curl -s -X POST http://127.0.0.1:8787/v1/splice-maps/ask \
  -H 'Content-Type: application/json' \
  -d '{"device": "laptop", "from_device": "phone", "want": "power supply"}' \
  | jq '{headline, feeds: [.feeds[] | {for, by, offers: [.giver_offers[] | {from, verdict, missing, why}]}]}'
```

`device` gets `want` out of `from_device`. Read the verdict, then the sentence beside it:

| Verdict | Means |
|---------|-------|
| `fits` | all the giver can give lies in what the receiver works with, and there is enough current |
| `depends` | the voltage does no harm; the current, or which make it is, is not known |
| `may not run when low` | right when full, too low when empty |
| `not known` | the map has no figure; it says what to measure |
| `does not fit` | too low, or too little as it stands; `missing` names the converter that helps |
| `too weak` | too little current or power; no converter helps |
| `does not fit: can destroy it` | it can go above what the receiver stands; `missing` names the converter or level shifter |

### Curl 3 — A board from known modules (deterministic, no LLM)

Every board needs its power module in the list. Ids come from curl 1.

```bash
curl -s -X POST http://127.0.0.1:8787/v1/compose/agent-loop \
  -H 'Content-Type: application/json' \
  -d '{
    "phrase": "ESP32 DHT22 logger quickstart",
    "module_ids": ["usb-power-5v", "esp32-devkit", "dht22"],
    "allow_llm_first": false,
    "finalize_package": true,
    "project_name": "agent_quickstart"
  }' | jq '{
    resolved: .agent_loop.resolved,
    drc_errors: .agent_loop.final_kicad_drc_errors,
    copper: .agent_loop.copper_tier,
    package: (.project_package != null),
    out_dir
  }'
```

The same body goes to `POST /v1/jobs/compose-agent-loop` for a compile you poll: `GET /v1/jobs/{job_id}`, then `/result`.

---

## 3. MCP

Start MCP (separate terminal):

```bash
PYTHONPATH=src python3 -m hardware_splicer.mcp_server
```

Or configure in Cursor/Claude per [`MCP.md`](reference/MCP.md).

### MCP 1 — `hs_splice_map`

```json
{"ask": "What can I take out of a dead laptop?"}
```

```json
{"device": "wifi-router", "from_device": "cordless drill", "want": "power supply"}
```

A device without a map is refused and named; other devices come after that, never instead of it.

### MCP 2 — `hs_junk_lookup`

```json
{"needs": ["cooling_blower"]}
```

### MCP 3 — `hs_plan_circuit`

One circuit of a kind you name: `battery_power`, `power_rail`, `level_shift`, `analog_conditioning`, `sensor_interface` or `relay_switch`.

```json
{
  "planner": "level_shift",
  "intent": {
    "goal": "level shift an ESP32 to a 5V ultrasonic sensor",
    "signal_requirements": [{"type": "digital", "controller_voltage_v": 3.3, "peripheral_voltage_v": 5.0, "channels": 2}],
    "allowed_modules": ["usb-power-5v", "esp32-devkit", "hc-sr04", "level-shifter-4ch"]
  }
}
```

### MCP 4 — the whole design

`hs_job_new` with the request in a sentence and what the person has; then `hs_job_tools` for the how-to pages. See [`AGENT_WORKSHOP.md`](AGENT_WORKSHOP.md).

---

## 4. Python (optional)

```python
from hardware_splicer import splice_ask

answer = splice_ask.join("laptop", "phone-android-cracked", "power supply")
print(splice_ask.plain(answer))
```

---

## 5. Recommended agent flow

```text
hs_junk_lookup                  which old device gives the function
  → hs_splice_map               what is inside, what it needs, how it joins the rest
  → hs_job_new                  the whole design, from a sentence
  → hs_job_check, hs_job_run    held to the request
  → hs_job_before_buying        read: true, before money is spent
```

**Do not claim fab-ready** from DRC alone. `power_on_authorized` is true only when every critical gate was closed by a reading somebody took on that
very board; simulated readings and photos of other boards rehearse a gate and close none. Vision drafts are **not** evidence.

---

## 6. Put a finished design into the app

A design made outside HS's own designers can sit in "My projects" beside the builds. Put `project.json` at the top of its folder:

```json
{"schema": "hs.project.v1", "slug": "desk-lamp", "title": "Desk lamp from a scanner", "summary": "A lamp that lights a desk.",
 "standing": {"state": "design", "says": "Designed, not built", "why": "Nobody has reviewed it."},
 "goal": "Make me a desk lamp from my old scanner.", "have": [{"name": "old scanner", "note": "glass cracked"}],
 "pictures": [{"path": "pictures/lamp.png", "caption": "The lamp, lit", "kind": "picture"}],
 "models": [{"path": "cad/lamp.step", "name": "The lamp"}],
 "parts": [{"number": "BAR-1", "name": "Light bar", "qty": 1, "from": "salvage", "donor": "old scanner"},
           {"number": "PSU-1", "name": "12 V adapter", "qty": 1, "from": "buy", "unit_ntd": 120, "price": "estimate"}],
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
board. The same `slug` again makes a new version. HS shows what the folder says and tests none of it.

A line's `number` never changes and means one line; `splice.json` beside `project.json` names the lines by it (`links` from a body of the model to its line,
`joins`, `steps`, `about`). Where the folder is a whole job of HS (`design/machine.json`, `acceptance.py`), leave `parts` out: the page, the sum with its
delivery and HS's tests then read the one list in `machine.json`, with its `part_number`. The files named in `project.json` are copied, and of a job also its
whole `design` with `design/stage.glb` (the model that is shown coming together), its tests, rules, shop answers, readings and simulated run.

## 7. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `404` on `/v1/splice-maps/ask` | Start `hs-serve`; `scripts/hardware_splicer.py serve` is the older engine alone |
| A tool says it is no longer offered | Call the one it names |
| "no power connection yet" | Put the power module in the list, such as `usb-power-5v` |
| DRC 0 but `cosmetic_preview` | Expected — review before fab; not a bug |
