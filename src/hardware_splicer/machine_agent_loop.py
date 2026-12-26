"""Drive a design to working with a designer that explores: it calls tools between turns, HS alone judges the result.

``machine_loop`` is a fixed cycle: the designer writes, HS runs the whole acceptance suite, the failures go back.
The designer there cannot try anything itself. Here it can: between turns it writes a request file, HS runs the tools
named in it and writes the answers back, and the designer takes another turn with them. It can run a few scenarios
of the suite, simulate scenarios of its own (sweeps, faults at awkward moments), save and restore variants of the
design, and ask a different model for a blind opinion. It decides what to try and in which order.

What decides is unchanged. A turn that asks for nothing is a submission: HS copies the design out, runs the full
acceptance suite in its own environment, and only a full pass ends the run. A partial run of the suite, a simulation
or a judge's opinion is information for the designer and never a pass (the designer saying "done" is not either).

The designer has file tools only (no shell, web or MCP: agy's runner denies them), so tools go through files:

    requests/NNN.json   {"calls": [{"tool": "...", ...}, ...]}   written by the designer, then it stops
    results/NNN.json    [{"tool": "...", "result": ...}, ...]    written by HS before the next turn

Each agy call starts a fresh session, so ``notes.md`` in the workspace is the designer's memory between turns.

A job folder holds ``brief.md`` and ``acceptance.py`` as for ``machine_loop``, and may add ``tools.py`` with
``simulate(design_dir: Path, scenarios: list[dict]) -> list[dict]`` and ``SIMULATE_HELP`` (how to write a scenario)
for the ``simulate`` tool, and ``inventory.json`` (what the client already has) for use-or-buy decisions. HS's
fault catalogue (defects found on earlier jobs) is copied in as ``faults.md``. The acceptance suite may honour
``HS_ONLY_SCENARIOS`` (a JSON list of scenario names) for partial runs; one that does not simply runs everything.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import bounded_process, build_draft, model_settle, price_clerk, run_cache, stoppable
from .acceptance_trace import suite_fingerprint
from .machine_loop import Designer, _has_symlink, _normalize_verdict, agy_designer, design_files, group_failures, load_agy_runner
from .state_paths import repo_root

REPO = repo_root()
FAULTS = Path(__file__).parent / "data" / "fault_catalogue.md"
DEFAULT_TURNS = 14
DEFAULT_SUBMISSIONS = 4
MAX_CALLS = 6
MAX_SCENARIOS = 24
Judge = Callable[[Path, str], str]

ALLOWED_HS_TOOLS = frozenset({
    "hs_junk_lookup",
    "hs_splice_map",
    "hs_assess_substitution",
    "hs_measurements_needed",
    "hs_bom_check",
    "hs_price_parts",
    "hs_worth",
    "hs_identify_part",
    "hs_energy_budget",
    "hs_battery_runtime",
    "hs_clamshell_hinge",
    "hs_clamshell_case",
    "hs_fold_case",
    "hs_fold_deck",
    "hs_step_fit",
    "hs_part_model",
    "hs_machine_model",
    "hs_assembly_quality",
    "hs_form_check",
    "hs_buildability_gate",
    "hs_lint_board_design",
    "hs_trace_current",
    "hs_screw_drive",
    "hs_steel_section",
    "hs_linear_axis",
    "hs_fet_switching_loss",
    "hs_check_propulsion",
    "hs_travel_check",
    "hs_web_part_check",
    "hs_tip_over",
    "hs_projected_light",
    "hs_shared_supply",
    "hs_delay_chain",
    # PCB, schematic, circuit, and distributor checks
    "hs_component_board",
    "hs_krt_route",
    "hs_route_copper",
    "hs_review_kicad_schematic",
    "hs_plan_circuit",
    "hs_circuit_acceptance",
    "hs_check_board_parts",
    "hs_check_design_brief",
    # CAD, mechanical, slicing, kinematics, and FEM
    "hs_adapter_bracket",
    "hs_arm_kinematics",
    "hs_motion_sweep",
    "hs_print_check",
    "hs_printed_part_check",
    "hs_fem_screen",
    "hs_fem_link_check",
    "hs_fem_build_cases",
    # Wiring and firmware verification
    "hs_part_signal",
    "hs_harness_check",
    "hs_circuit_explain",
    "hs_firmware_compile",
    "hs_firmware_sim",
    "hs_firmware_c3_check",
    # Research, build-vs-buy economics, and salvage checks
    "hs_prior_art_search",
    "hs_model_search",
    "hs_route_economics",
    "hs_what_can_i_build",
    "hs_bom_pricing_audit",
    "hs_salvage_fit",
    "hs_salvage_spec_check",
})

_CLOSED_ARGS = frozenset({("hs_bom_pricing_audit", "job"), ("hs_bom_pricing_audit", "design_board")})


def _leaves(value: Any, ws: Path) -> str | None:
    """The first path anywhere in a call's arguments, however deep, that leads out of the workspace."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return next((bad for bad in (_leaves(v, ws) for v in value) if bad is not None), None)
    if not isinstance(value, str) or "\n" in value or len(value) > 1024:
        return None
    if value.startswith(("/", "~")) or ".." in value.split("/"):
        target = (ws / Path(value).expanduser()).resolve()
        return None if target == ws or ws in target.parents else value
    return None


_WORKSPACE_PATH_ARGS = (
    "app",
    "model",
    "design_dir",
    "step",
    "pcb",
    "schematic",
    "board",
    "urdf",
    "stl",
    "strength",
    "cad_file",
    "cases",
    "sketch",
    "script",
    "specification_file",
    "geometry_path",
)

def tool_entry(name: str) -> list[str]:
    """One tool: what it does and every input it takes."""
    from . import engineering_toolbelt as tb, firmware_sim

    spec = tb.TOOLS[name]
    needed = [k for k in spec.schema.get("required") or [] if k != "project_id"]
    out = [f"## {name}", "", spec.description, ""]
    for key, prop in (spec.schema.get("properties") or {}).items():
        if key == "project_id" or (name, key) in _CLOSED_ARGS:
            continue
        kind = prop.get("type")
        kind = " or ".join(kind) if isinstance(kind, list) else kind or "any"
        choices = prop.get("enum") or (prop.get("items") or {}).get("enum")
        out.append(f"- `{key}` ({kind}{', required' if key in needed else ''})"
                   + (f": {prop['description']}" if prop.get("description") else "")
                   + (f" One of: {', '.join(map(str, choices))}." if choices else ""))
    if name == "hs_firmware_sim":
        out += ["", "Input formats, from the simulator's own documentation:", "", str(firmware_sim.__doc__).split("``expect`` rows", 1)[-1]
                .join(["``expect`` rows", ""])]
    return [*out, ""]


def tool_reference() -> str:
    """Every tool a designer may call, with its inputs as the tool declares them. Written into the workspace, because a
    designer may not read HS's code and a name alone leaves it guessing the arguments."""
    out = ["# HS tools you can call", "",
           'Call one with {"tool": "hs_tool", "name": "<tool>", "args": {...}} in requests/NNN.json. Paths are relative to '
           "this folder and must stay inside it. Tools that make files put them under design/ and list them in the result.", ""]
    for name in sorted(ALLOWED_HS_TOOLS):
        out += tool_entry(name)
    return "\n".join(out)


def parts_reference() -> str:
    """The parts ``hs_machine_model`` can show, with their sizes and how each is placed: read once here, not asked for in a turn of its own."""
    from . import engineering_toolbelt as tb

    said = tb.call("hs_part_model", {})
    lines = ["# Parts for hs_machine_model", "", "`part` is the name to give; every size has the default shown and can be set; `at` puts the part's origin, which is where \"placed\" says.", ""]
    listed = said.get("result")
    for p in (listed.get("parts") or []) if isinstance(listed, dict) else []:
        lines.append(f"- `{p['part']}`: {p.get('is') or ''}. Sizes {json.dumps(p.get('sizes') or {}, ensure_ascii=False)}. Placed: {p.get('placed') or 'centred on its base'}.")
    return "\n".join(lines) + "\n"


TOOLS = """How you work here
- brief.md is the client's request: its sentences are the requirement. acceptance.py is HS's check of it. Your design
  must pass it, but it is a minimum: it may not stage every situation the brief describes. Use the tools to test the
  brief's sentences the suite does not, and fix what you find.
- notes.md is your memory: each turn starts with no memory of the last. Read it first; before you stop, write in it
  what you tried, what you learned and what you plan next.
- faults.md lists defects found in earlier designs. Check yours against each that applies.
- If inventory.json is present it lists what the client already has. For each part of your design decide whether to
  use one of theirs or buy new: use theirs only if it does the job (ratings, size, interfaces) and costs less in all
  (testing it, adapting it, and labour only at a rate the brief gives) than a new one. Record each decision and its numbers in
  design/decisions.md.
- Write only inside design/, requests/ and notes.md.
- Read only files in this folder. A read of anything outside it (HS's own code that acceptance.py imports, a system
  path, a web address) is refused and ends your turn with nothing saved. brief.md says what each check needs from you.

Tools. To use them, write requests/NNN.json (NNN the next free number, starting 001) holding
{"calls": [...]} with at most 6 calls, update notes.md, and stop. HS runs them and writes results/NNN.json; you then
get another turn. Calls:
  {"tool": "suite"}                                  the whole acceptance suite on design/ as it is now
  {"tool": "suite", "only": ["scenario name", ...]}  only the named scenarios (faster)
  {"tool": "simulate", "scenarios": [...]}           your own scenarios (see TOOLS.md if present), up to 24
  {"tool": "simulate", "scenarios": [...], "design": "<snapshot>"}   the same on a saved variant
  {"tool": "snapshot", "name": "<name>"}             save design/ as a variant
  {"tool": "restore", "name": "<name>"}              put a saved variant back into design/
  {"tool": "snapshots"}                              list saved variants
  {"tool": "hs_tool", "name": "<tool>", "args": {...}} call an HS deterministic tool. HS_TOOLS.md in this folder
                                                     has every tool's inputs; read its entry before a first call. Common ones:
      - hs_assess_substitution: {"specification": {"parts": [...], "connections": [...], "replace_part_id": "...", "candidate": {...}, "enclosure"?: {...}, "scenarios"?: [...]}}. Declared only; keep missing values unknown; copy result.handoff to a JSON file for the Workbench's explicit import and reassessment. No project_id.
      - hs_measurements_needed: {"substitution_report": {...}} (or parts/needs); no project_id. Lists missing evidence, not a pass.
      - hs_junk_lookup:       {"needs": ["battery_pack"|"charger_5v"|"display"|"cooling_blower"|"speaker_mic"|"linux_host"|"wifi_compute"|"stepper_linear"|"dc_motor_axis"|"drive_motors"|"high_current_dc_12v"|"high_current_dc_24v"|"pump"|"camera"|"aluminum_frame"]}
      - hs_splice_map:        {"device": "laptop", "modules"?: ["display"]}  OR  {"device": "...", "without": ["battery"]}  OR  {"need": "a motor with a position sensor"}  OR
                              {"device": "...", "from_device": "...", "want": "screen"}: what a device's modules need, with evidence, and what nobody knows
      - hs_bom_check:         {"lines": [{"item","qty","unit_usd","source","origin":"new"|"used"|"salvaged"}], "budget_usd"?, "salvage_rejected_because"?}
      - hs_price_parts:       {"query": "part text", "limit"?: 5}  OR  {"lines": [{"part","qty"}], "boards"?: 1}  (LCSC: electronic parts)
                              {"query": "黑色 玻纖板 1.5mm", "shop": "ruten"|"pchome"}  real products of any kind in Taiwan, with
                              page and price. Copy source and price from an answer; never write a shop link from memory
      - hs_identify_part:     {"marking": "chip/part string", "limit"?: 5}
      - hs_energy_budget:     {"spec": {"battery": {...}, "loads": [...]}}
      - hs_delay_chain:       {"chains": [{"name": "beat to light", "stages": [{"name": "display", "ms": [70, 90], "basis": "measured"}], "limit": "sound_and_picture"}]}
      - hs_shared_supply:     {"source": {"v": 12, "a": 2}, "converters": [{"name": "5 V", "from": "source", "v": 5, "a": 2, "efficiency": 0.85}], "loads": [{"name": "motor", "on": "source", "a": 0.8, "peak_a": 1.5}]}
      - hs_projected_light:   {"projector": {"throw_ratio": 1.5, "pixels": [1920, 1080], "lumens": 3000}, "distance_m": 3, "turn_deg": 20, "room_lux": 10}
      - hs_tip_over:          {"masses": [{"name": "base", "kg": 20, "at": [0, 0, 40]}], "feet": {"round_mm": 500}, "height_mm": 1500, "use": "walked_past"}
      - hs_web_part_check:    {"app": "design/app", "partner": {"path": "/ws", "says": [{"when": "^stop", "send": "stopped"}]}, "steps": [{"tap": "#stop", "expect_sent": "^stop$", "within_ms": 300}]}
      - hs_travel_check:      {"model": "design/cad/assembly.step", "moves": [{"name": "tilt", "parts": ["mirror*"], "axis": [1, 0, 0], "through": [0, 0, 200], "from": -30, "to": 30}]}
      - hs_battery_runtime:   {"capacity_mah", "period_s", "phases": [...], "sleep_ua"}
      - hs_buildability_gate: {"design_dir"?: "design"}  (checks routed PCBs, DRC/ERC, MCU/CM5 boot, BOM coverage, STEP fit, SPICE fidelity)
      - hs_clamshell_hinge:   {"spec": {"lower":{"outline":...}, "upper":{"outline":...}, "axis":[x,y], "open_deg":[0,155], "cable":{...}}}
      - hs_step_fit:          {"step": "design/mechanical/assembly.step", "near_mm"?: 2.0}
      - hs_lint_board_design: {"design": {...}}
      - hs_trace_current:     {"pcb": "design/...kicad_pcb", "net_currents_a": {"V5": 2.0}}
      - hs_fet_switching_loss: {"fet": {...}, "driver": {...}, "vin_v", "current_a", "f_khz"}
      - PCB/circuit tools:    hs_component_board, hs_krt_route, hs_route_copper, hs_review_kicad_schematic, hs_circuit_explain, hs_plan_circuit,
                              hs_circuit_acceptance, hs_check_board_parts, hs_check_design_brief
      - CAD/mech/FEM/print:   hs_adapter_bracket, hs_arm_kinematics, hs_motion_sweep, hs_print_check,
                              hs_printed_part_check, hs_fem_screen, hs_fem_link_check, hs_fem_build_cases
      - hs_part_signal:       {"query": "HC-SR04"} or {"senses": "distance", "reads": "analog"}: what a sensor puts on its wire. Ask before you choose one
      - Wiring/firmware:      hs_harness_check, hs_firmware_compile, hs_firmware_sim, hs_firmware_c3_check
      - hs_part_model:        {} lists real parts to show; {"find": ["parts-list line", ...]} names the kind for each
      - hs_machine_model:     {"spec": {"parts": [{"name": "pump", "part": "submersible_pump", "bom": "JT-160A", "at": [0,0,0]}, ...], "acts_on": [...]}}
                              writes design/cad/assembly.step and checks it. Never type STEP text by hand. PARTS_3D.md lists
                              every part with its sizes and where its origin is, so you can ask for the model in your first turn
      - hs_model_search:      {"query": "fan duct | fan shroud"}, then {"take": "<id>", "use": "adapt"|"use unchanged"}. Look before you draw a
                              standard or common part; put the credit line it gives in design/decisions.md
      - Research/salvage:     hs_prior_art_search, hs_route_economics, hs_what_can_i_build,
                              hs_bom_pricing_audit (bom/design only), hs_salvage_fit, hs_salvage_spec_check
  {"tool": "dispute", "rule": "r3", "why": "..."}    HS's test of a rule can be wrong. When a rule fails and the design does what the
                                                     client asked, say why here, with the moment it goes wrong; a second reader
                                                     decides. Twice a run. Never bend a timing or the firmware to a wrong test
  {"tool": "ask_judge", "question": "..."}           a different model reads brief.md and design/ (not the suite,
                                                     not your notes) and answers; use it for a second opinion.
                                                     It starts 'Blocking: N': fix what blocks; polish only what
                                                     is cheap and stays in budget; at Blocking: 0, submit
When you believe design/ meets the whole brief, stop without writing a new request: that submits it. HS then runs
the full suite; only that decides. Submissions are limited, so test before you submit."""

FIRST_TURN = """You are designing a machine for a paying client. Read brief.md, then the rest of this message.
Write the whole design into design/ as the brief asks, using only the parts and interfaces it allows.

{tools}"""

NEXT_TURN = """Turn {turn}. {news}

{tools}"""


def ask_shops(job: Path, design: Path) -> None:
    """Open the shop links of a design whose suite reads what the shops say, and record it for the suite. A shop that does not
    answer is recorded as not checked; nothing here can stop a run."""
    from . import price_evidence

    try:
        if "price_evidence" not in (job / "acceptance.py").read_text(encoding="utf-8"):
            return
        machine = json.loads((design / "machine.json").read_text(encoding="utf-8"))
        price_evidence.refresh(job, machine.get("bom") or machine.get("bom_lines"))
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:  # the lines then stand as "not opened", and the prices are not called right
        from . import own_fault

        own_fault.write_down("what the shops ask", exc, job.name)


def run_suite(job: Path, design: Path, only: list[str] | None = None, timeout_s: int = 1800) -> dict:
    """The job's acceptance suite on ``design`` (all scenarios, or only the named ones)."""
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    env.pop("HS_ONLY_SCENARIOS", None)
    if only:
        env["HS_ONLY_SCENARIOS"] = json.dumps(only)
    # The suite is the heavy part of a run (it compiles and simulates the firmware many times). A command named here
    # runs it somewhere else: it is given the job and design folders and must print what acceptance.py prints and exit
    # with its code. The suite's own code decides the verdict either way; see scripts/colab_suite.py.
    elsewhere = shlex.split(os.environ.get("HARDWARE_SPLICER_SUITE_COMMAND") or "")
    if next(design.rglob("*.kicad_pcb"), None) is not None:
        elsewhere = []  # a board is judged by KiCad, which the machine named there does not have: it failed a good board
    quietly = ["nice", "-n", "15"] if shutil.which("nice") else []  # the simulations take every core: let the desktop go first
    argv = elsewhere + [str(job), str(design)] if elsewhere else [*quietly, sys.executable, str(job / "acceptance.py"), str(design)]
    try:
        proc = subprocess.run(argv, capture_output=True,
                              text=True, timeout=timeout_s, env=env, cwd=REPO, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "failures": [bounded_process.too_slow("the acceptance suite", timeout_s)]}
    try:
        data = json.loads(proc.stdout[proc.stdout.index("{"):])
    except (ValueError, json.JSONDecodeError):
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        if tail and re.search(r"^(?:subprocess\.)?Timeout(?:Expired|Error)\b|still running after \d+ s", tail[-1]):  # a suite older than its own word for this, or one sent elsewhere
            return {"ok": False, "failures": [bounded_process.too_slow("the acceptance suite")]}
        return {"ok": False, "failures": ["the acceptance suite crashed: " + " | ".join(tail)]}
    return _normalize_verdict(data, proc.returncode)


def _job_tools(job: Path):
    path = job / "tools.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"hs_job_tools_{abs(hash(str(job)))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _resolve_claude_api_key() -> str | None:
    """Read ANTHROPIC_API_KEY from env or CLAUDE_API_KEY from ~/.config/resource-keys/keys.env."""
    env_key = (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_API_KEY") or "").strip()
    if env_key:
        return env_key
    keyfile = Path.home() / ".config" / "resource-keys" / "keys.env"
    if keyfile.is_file():
        for line in keyfile.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("CLAUDE_API_KEY=") or s.startswith("ANTHROPIC_API_KEY="):
                val = s.split("=", 1)[1].strip().strip("\"'")
                if val:
                    return val
    return None


def _record_claude_api_spend(cost_usd: float, model: str, what: str) -> None:
    ledger = Path.home() / ".local" / "share" / "claude-api" / "spend.jsonl"
    try:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "usd": round(float(cost_usd), 6), "model": model, "what": what}
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def claude_api_judge(
    model: str = "sonnet",
    *,
    max_budget_usd: float = 0.35,
    timeout_s: int = 180,
    purpose: str = "Hardware Splicer adversarial design audit",
) -> Judge:
    """Budget-capped adversarial reviewer backed by Claude API (read-only, zero tools, logged to spend.jsonl)."""
    def judge(ws: Path, question: str) -> str:
        key = _resolve_claude_api_key()
        if not key:
            return "Not read: claude_api_judge has no ANTHROPIC_API_KEY or CLAUDE_API_KEY. No verdict."
        chunks: list[str] = []
        total_chars = 0
        max_chars = 36_000
        for p in sorted(ws.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".md", ".json", ".cir", ".ino", ".st", ".h", ".txt", ".py", ".csv"):
                continue
            rel = str(p.relative_to(ws))
            if rel.startswith(("requests/", "results/", "notes.md", "acceptance.py")):
                continue
            body = p.read_text(encoding="utf-8", errors="ignore")
            if len(body) > 9000:
                body = body[:9000] + "\n... [truncated]"
            block = f"\n### FILE: {rel}\n```\n{body}\n```\n"
            if total_chars + len(block) > max_chars:
                break
            chunks.append(block)
            total_chars += len(block)
        prompt = (
            "You are an independent adversarial hardware reviewer for Hardware Splicer. Read brief.md and the proposed "
            "design/ files below. Do not assume anything outside these files. Check for physical, electrical, thermal, "
            "donor-mismatch, BOM-vs-wiring omission, datasheet pinout/voltage, and SPICE-fidelity defects that a "
            "passing simulation suite could miss.\n"
            "Begin with one line: `Blocking: N` (N = number of defects that would prevent safe physical build/operation "
            "or falsify a stated claim), list each blocking defect citing exact file/part/line, then list non-blocking "
            "improvements under `Polish`.\n\n"
            f"Question:\n{question}\n"
            + "".join(chunks)
        )
        env = {**os.environ, "ANTHROPIC_API_KEY": key}
        proc = subprocess.run(
            [
                "claude", "-p", "--bare",
                "--model", model,
                "--max-budget-usd", f"{max_budget_usd:.2f}",
                "--output-format", "json",
                "--tools", "",
            ],
            input=prompt,
            text=True,
            capture_output=True,
            cwd="/tmp",
            env=env,
            timeout=timeout_s,
        )
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            err = (proc.stderr or proc.stdout or "").strip()[-800:]
            return f"claude_api_judge error (rc={proc.returncode}): {err}"
        cost = data.get("total_cost_usd")
        if cost is not None:
            _record_claude_api_spend(float(cost), model, purpose)
        text = str(data.get("result") or "").strip()
        cost_note = f"\n\n[claude-api:{model} · cost US${float(cost):.4f}]" if cost is not None else ""
        return (text + cost_note)[:8000]

    return judge


def agy_judge(model: str = "sonnet", account: str = "a", timeout_s: int = 900, effort: str = "high", most_chars: int = 6000) -> Judge:
    """A second opinion from a model reading only the brief and the design (read-only, through the agy runner).

    ``model`` is an agy short name (``sonnet``, ``neon``, ``hydrogen``...) or a full agy model id; agy's own table
    resolves it for the account. Pick a different model from the designer's, or the judge grades its own work.
    """
    holder: dict[str, Any] = {}

    def judge(ws: Path, question: str) -> str:
        if "runner" not in holder:
            holder["runner"] = load_agy_runner()
        module = holder["runner"]
        prompt = ("Answer read-only: do not create or edit files; shell commands are denied (never call run_command). "
                  "brief.md is a client's request and design/ a proposed design for it. Answer the question below "
                  "from what the files say, citing file and line; say plainly when something is wrong. Begin with "
                  "one line 'Blocking: N', N the number of defects that would stop the machine being built, "
                  "installed, commissioned or run safely as the brief requires, or that make a stated number "
                  "false; list those first, then anything else under 'Polish'.\n\nThe files "
                  "(listing tools may be unavailable, so read these by path):\n" +
                  "\n".join(f"- {p.relative_to(ws)}" for p in sorted(ws.rglob("*")) if p.is_file()) +
                  "\n\n" + question)
        model_id = module.resolve_model(model, effort, account) if hasattr(module, "resolve_model") else model
        r = module.run_agy(prompt, model_id, ws, "read-only", account, timeout_s)
        return str(r.get("text") or r.get("result") or r.get("error") or "")[:most_chars]
    return judge


BROWSER_JUDGE_MAX_CHARS = 95_000   # the Gemini web box does not take much more; a cut file misleads a judge
ATTACH_MAX_BYTES = 290_000         # and an attached file may be this big
JUDGE_ANSWER_CHARS = 24_000        # an answer that ends in a list of findings is of no use cut short
REVIEW_QUESTION = (
    "This design passed HS's simulated checks of what the brief's function section lists. Find what those checks miss. Work "
    "through it in this order and do not stop at the first findings:\n"
    "1. Be the person who builds it, with only their tools. Take the build steps one at a time: is everything needed at hand and "
    "still in reach, is each hole and opening made before it is used, does each screw, bond and fit hold with the sizes given, "
    "what is left open or loose? Put the cuts, holes and parts at their real positions and work the clearances out in figures.\n"
    "2. What does it assume of the used things they own that nobody has measured, and what happens when it is otherwise? Follow "
    "each fallback through the firmware and the wiring.\n"
    "3. Wiring against firmware: polarity, contact type, pin, direction, and what a power-up or a reconnection really takes.\n"
    "4. Every behaviour and wish in the brief: is it done, in the part that ships, and not only for the test?\n"
    "5. Every figure: work sums, ranges, lengths and quantities out again. Does each part number match its description, its "
    "rating and the page it links to?\n"
    "Search the files before saying something is missing.")


def _already_measured(design: Path, verdict: dict | None) -> str:
    """What the reader need not guess. Of eleven faults one found in a medicine alarm (24 Dec 2026) three were clashes worked out from coordinates whose origins it did
    not know, in a model where HS had measured none; each cost the designer part of a turn."""
    report = (verdict or {}).get("report") or {}
    rules = [r for r in ((report.get("function") or {}).get("rules") or []) if isinstance(r, dict)]
    said = []
    if any(design.rglob("*assembly*.step")):
        said.append("The 3D model was built and measured: no two bodies run through each other and each touches another. In design/cad/*.spec.json each part has an origin of its own (a button's is the "
                    "front of its panel, a box's its underside), so clashes cannot be worked out from `at` alone. HS did not check that a thing sits where it belongs: a button set in its panel, a board on its posts, feet "
                    "under the box. Report that, what the model leaves out, and what could not be put together in that order.")
    if passed := [str(r.get("says")) for r in rules if r.get("result") == "passed"]:
        said.append("The compiled firmware was run and did this: " + "; ".join(passed) + ".")
    if untried := [str(r.get("says")) for r in rules if r.get("result") != "passed"]:
        said.append("NOT tried, so look at it closely: " + "; ".join(untried) + ".")
    if (report.get("prices") or {}).get("ok"):
        said.append("Every shop link was opened and leads to a product of that kind at that price.")
    if report.get("parts_ntd"):
        said.append(f"HS added the parts up: NT${report['parts_ntd']:,}, without delivery. No need to add them again.")
    return "\n\nWhat HS has already measured itself:\n" + "\n".join(f"- {s}" for s in said) if said else ""


def _readable_files(ws: Path) -> list[Path]:
    """brief.md and the text files of design/ that somebody wrote; what HS computed from the 3D model is left out."""
    return [p for p in [ws / "brief.md", *sorted((ws / "design").rglob("*"))] if p.is_file() and not p.name.endswith(".parts.json")
            and p.suffix.lower() in (".md", ".json", ".ino", ".h", ".c", ".cpp", ".cir", ".txt", ".csv", ".st", ".py")]


def _attachments(ws: Path, folder: Path) -> list[Path] | None:
    """The same files as text files to attach, at most ten; None when one is too big to attach whole."""
    files = _readable_files(ws)
    files = [files[0], *sorted(files[1:], key=lambda p: -p.stat().st_size)]
    out = []
    for p in files[:9]:
        to = folder / (str(p.relative_to(ws)).replace("/", "__") + ("" if p.suffix in (".md", ".json", ".txt", ".csv") else ".txt"))
        shutil.copy2(p, to)
        out.append(to)
    if files[9:]:
        rest = folder / "other_files.txt"
        rest.write_text("".join(f"\n--- {p.relative_to(ws)} (whole file) ---\n{p.read_text(encoding='utf-8', errors='replace')}\n--- end ---" for p in files[9:]), encoding="utf-8")
        out.append(rest)
    return out if all(p.stat().st_size < ATTACH_MAX_BYTES for p in out) else None


def _whole_files(ws: Path) -> str:
    """brief.md and every text file of design/, each whole, for a judge that cannot open files."""
    parts = []
    for path in _readable_files(ws):
        if path.is_file():
            try:
                parts.append(f"\n--- {path.relative_to(ws)} (whole file) ---\n{path.read_text(encoding='utf-8')}\n--- end ---")
            except UnicodeDecodeError:
                continue
    return "".join(parts)


def browser_judge(model: str = "neon", account: str = "", thinking: str = "high", timeout_s: int = 1150,
                  ask: Callable[[str], str] | None = None) -> Judge:
    """A second opinion from Gemini in the owner's signed-in browser (argon.py, web quota, no CLI). The judge cannot
    open files here, so the brief and the design are sent whole in the prompt, or attached where they are too long for it;
    nothing is cut down (a judge shown half a file reports the other half missing). If neither fits, it says it did not read it."""
    def send(prompt: str, attach: list[Path] | None = None) -> str:
        from . import salvage_judge

        home = salvage_judge.argon_home()
        path = os.environ.get("HARDWARE_SPLICER_ARGON") or str(Path(home) / ".local/share/argon/argon.py")
        cmd = [salvage_judge.argon_python(os.environ), path, "--model", model, "--thinking", thinking,
               "--timeout", str(timeout_s), "-q"] + (["--account", account] if account else []) + [x for p in attach or [] for x in ("--attach", str(p))]
        proc = stoppable.run(cmd, input=prompt, timeout=timeout_s + 600,
                              env={**os.environ, "HOME": home})
        if proc.returncode != 0:
            raise RuntimeError(f"argon exited {proc.returncode}: {salvage_judge.argon_reason(proc.stderr or proc.stdout or '')}")
        return proc.stdout

    def judge(ws: Path, question: str) -> str:
        files = _whole_files(ws)
        where = "below" if len(files) + 2500 <= BROWSER_JUDGE_MAX_CHARS else "in the attachments (a name such as design__machine.json is design/machine.json)"
        prompt = (f"brief.md is a client's request and design/ a proposed design for it. Every file is given whole {where}. "
                  "Answer the question from what the files say, quoting file and line; say plainly when something is "
                  "wrong. Begin with one line 'Blocking: N', N the number of defects that would stop the machine being "
                  "built, installed, commissioned or run safely as the brief requires, or that make a stated number "
                  "false; number those first, then anything else under 'Polish'. Plain text, no LaTeX, no currency "
                  "signs.\n\n" + question)
        if where != "below" and ask is None:
            with tempfile.TemporaryDirectory(prefix="hs_judge_files_") as tmp:
                attach = _attachments(ws, Path(tmp))
                if attach is not None:
                    try:
                        return send(prompt, attach)[:JUDGE_ANSWER_CHARS]
                    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                        return f"Not read: the judge did not answer ({str(exc)[:200]}). No verdict."
        prompt += "\n" + files
        if len(prompt) > BROWSER_JUDGE_MAX_CHARS:
            return (f"Not read: the brief and design are {len(prompt)} characters, over the {BROWSER_JUDGE_MAX_CHARS} "
                    "this judge can take whole. No verdict.")
        try:
            return str((ask or send)(prompt))[:JUDGE_ANSWER_CHARS]
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            return f"Not read: the judge did not answer ({str(exc)[:200]}). No verdict."
    return judge


def blocking_count(text: str) -> int | None:
    """N from a judge's 'Blocking: N' line; None when the judge gave no verdict."""
    m = re.search(r"(?im)^\W*blocking\W*:\W*(\d+)", text or "")
    return int(m.group(1)) if m else None


class _Run:
    """One run: a workspace that lives for the whole run, saved variants outside it, and the job's tools."""

    def __init__(self, job: Path, extra_files: list[str], judge: Judge | None, ruler: Ruler | None = None):
        self.job, self.judge, self.ruler = job, judge, ruler
        self.disputes, self.failed_runs = 0, {}
        self.ws = Path(tempfile.mkdtemp(prefix="hs_agent_ws_"))
        self.variants = Path(tempfile.mkdtemp(prefix="hs_agent_variants_"))
        self.tools = _job_tools(job)
        self.verdict: dict | None = None  # the last whole suite run on the design as it was then
        self.judged = ""                  # and what the design was then
        shutil.copy2(job / "brief.md", self.ws / "brief.md")
        shutil.copy2(job / "acceptance.py", self.ws / "acceptance.py")
        if (job / "design").is_dir():
            shutil.copytree(job / "design", self.ws / "design")
        else:
            (self.ws / "design").mkdir()
        for name in ("requests", "results"):
            (self.ws / name).mkdir()
        (self.ws / "notes.md").write_text("# Notes (yours: read first, update before you stop)\n", encoding="utf-8")
        if (job / "design_notes.md").is_file():  # an earlier run on this job was cut short: its designer's notes go with its design
            shutil.copy2(job / "design_notes.md", self.ws / "notes.md")
        (self.ws / "HS_TOOLS.md").write_text(tool_reference(), encoding="utf-8")
        (self.ws / "PARTS_3D.md").write_text(parts_reference(), encoding="utf-8")
        if FAULTS.is_file():
            shutil.copy2(FAULTS, self.ws / "faults.md")
        if (job / "owned.json").is_file():  # acceptance.py reads it from the folder it sits in
            shutil.copy2(job / "owned.json", self.ws / "owned.json")
        if (job / "inventory.json").is_file():
            shutil.copy2(job / "inventory.json", self.ws / "inventory.json")
        if self.tools is not None and getattr(self.tools, "SIMULATE_HELP", ""):
            (self.ws / "TOOLS.md").write_text(self.tools.SIMULATE_HELP, encoding="utf-8")
        for rel in extra_files:
            src = REPO / rel
            if src.is_file():
                (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.ws / rel)

    def close(self) -> None:
        shutil.rmtree(self.ws, ignore_errors=True)
        shutil.rmtree(self.variants, ignore_errors=True)

    def pending(self) -> list[Path]:
        done = {p.stem for p in (self.ws / "results").glob("*.json")}
        return sorted(p for p in (self.ws / "requests").glob("*.json") if p.stem not in done)

    def _variant(self, name: str) -> Path | None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", name or ""):
            return None
        return self.variants / name

    def call(self, c: dict) -> Any:
        tool = c.get("tool")
        if tool in ALLOWED_HS_TOOLS:  # asked for by its own name, with its inputs beside it or in args: what is meant is clear
            inside = c.get("args") if isinstance(c.get("args"), dict) else {}
            c = {"tool": "hs_tool", "name": tool, "args": {**{k: v for k, v in c.items() if k not in ("tool", "args", "name")}, **inside}}
            tool = "hs_tool"
        if tool == "suite":
            only = c.get("only") or None
            if only is not None and not (isinstance(only, list) and all(isinstance(x, str) for x in only)):
                return {"error": "only must be a list of scenario names"}
            bought = " ".join(filter(None, [self.bring_up_to_date(), price_clerk.says(price_clerk.settle(self.job, self.ws / "design")).strip()])) if not only else ""
            if not only:
                ask_shops(self.job, self.ws / "design")
            r = run_suite(self.job, self.ws / "design", only)
            if not only:
                self.verdict, self.judged = r, _content(self.ws / "design")
            return {"ok": bool(r.get("ok")), "partial": bool(only), "failures": group_failures(r.get("failures", []), 30),
                    "report": r.get("report", {}), "note": "a partial run is information, not a pass" if only else bought.strip()}
        if tool == "simulate":
            if self.tools is None or not hasattr(self.tools, "simulate"):
                return {"error": "this job has no simulate tool; use suite"}
            scenarios = c.get("scenarios")
            if not isinstance(scenarios, list) or not scenarios or not all(isinstance(s, dict) for s in scenarios):
                return {"error": "scenarios must be a non-empty list of objects (see TOOLS.md)"}
            design = self.ws / "design"
            if c.get("design") not in (None, "", "current"):
                design = self._variant(str(c["design"]))
                if design is None or not design.is_dir():
                    return {"error": f"no saved variant {c['design']!r}"}
            return self.tools.simulate(design, scenarios[:MAX_SCENARIOS])
        if tool == "dispute":
            return self.dispute(str(c.get("rule") or c.get("what") or ""), str(c.get("why") or ""))
        if tool == "snapshot":
            dst = self._variant(str(c.get("name", "")))
            if dst is None:
                return {"error": "name: letters, digits, _ . - only, up to 40"}
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(self.ws / "design", dst)
            return {"saved": c["name"], "files": len(design_files(dst))}
        if tool == "restore":
            src = self._variant(str(c.get("name", "")))
            if src is None or not src.is_dir():
                return {"error": f"no saved variant {c.get('name')!r}"}
            shutil.rmtree(self.ws / "design")
            shutil.copytree(src, self.ws / "design")
            return {"restored": c["name"]}
        if tool == "snapshots":
            return sorted(p.name for p in self.variants.iterdir() if p.is_dir())
        if tool == "hs_tool":
            name = str(c.get("name") or "").strip()
            from . import sdk_tools

            if name in sdk_tools.WITHDRAWN:
                return {"error": f"tool {name!r} is not allowed. {sdk_tools.sent_on(name)['error']}"}
            if name not in ALLOWED_HS_TOOLS:
                return {"error": f"tool {name!r} is not allowed; permitted: {sorted(ALLOWED_HS_TOOLS)}"}
            raw_args = c.get("args") if isinstance(c.get("args"), dict) else {}
            args = dict(raw_args)
            if args.get("project_id"):
                return {"error": "This machine trial may not bind hs_tool calls to another project."}
            if name == "hs_bom_pricing_audit" and (args.get("job") or args.get("design_board")):
                return {"error": "This machine trial may not inspect another recorded job or board."}
            ws_resolved = self.ws.resolve()
            escaping = _leaves({k: v for k, v in args.items() if k not in _WORKSPACE_PATH_ARGS + ("design", "modules")
                                and not (name == "hs_web_part_check" and k in ("partner", "steps"))}, ws_resolved)      # what the page and its partner say, no files
            if escaping is not None:
                return {"error": f"path escapes workspace: {escaping}"}
            def _resolve_ws_path(key: str, raw: str) -> str | None:
                p = (self.ws / raw).resolve()
                try:
                    p.relative_to(ws_resolved)
                except ValueError:
                    return None
                return str(p)
            for k in _WORKSPACE_PATH_ARGS:
                if k in args and isinstance(args[k], str):
                    resolved = _resolve_ws_path(k, args[k])
                    if resolved is None:
                        return {"error": f"{k} path escapes workspace: {args[k]}"}
                    args[k] = resolved
            if isinstance(args.get("design"), str):
                resolved = _resolve_ws_path("design", args["design"])
                if resolved is None:
                    return {"error": f"design path escapes workspace: {args['design']}"}
                args["design"] = resolved
            if isinstance(args.get("modules"), list):
                resolved_mods = []
                for mod in args["modules"]:
                    if not isinstance(mod, str):
                        return {"error": "modules entries must be file paths"}
                    resolved = _resolve_ws_path("modules", mod)
                    if resolved is None:
                        return {"error": f"modules path escapes workspace: {mod}"}
                    resolved_mods.append(resolved)
                args["modules"] = resolved_mods
            if name == "hs_machine_model":
                args.setdefault("settle", True)
            if name == "hs_review_kicad_schematic" and "also" not in args:
                from . import claude_designer

                if claude_designer.ready():  # a fresh Claude reads the circuit as well: it named 32 of 41 known faults where the rules named 21
                    args["also"] = ["kicad_erc", "kicad_happy", "model_read"]
            if name == "hs_buildability_gate" and "design_dir" not in args:
                args["design_dir"] = str((self.ws / "design").resolve())
            from . import engineering_toolbelt as tb

            prev_ws = os.environ.get("HARDWARE_SPLICER_WORKSPACE")
            prev_out = os.environ.get("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT")
            os.environ["HARDWARE_SPLICER_WORKSPACE"] = str(ws_resolved)
            os.environ["HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT"] = "1"
            try:
                answer = tb.call(name, args)
                if name == "hs_price_parts" and answer.get("ok"):  # kept outside the workspace: the suite matches the design's prices with it
                    from . import price_evidence

                    price_evidence.remember(self.job, answer.get("result"))
                return answer
            finally:
                if prev_ws is None:
                    os.environ.pop("HARDWARE_SPLICER_WORKSPACE", None)
                else:
                    os.environ["HARDWARE_SPLICER_WORKSPACE"] = prev_ws
                if prev_out is None:
                    os.environ.pop("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT", None)
                else:
                    os.environ["HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT"] = prev_out
        if tool == "ask_judge":
            if self.judge is None:
                return {"error": "no judge in this run"}
            view = Path(tempfile.mkdtemp(prefix="hs_agent_judge_"))
            try:
                shutil.copy2(self.ws / "brief.md", view / "brief.md")
                shutil.copytree(self.ws / "design", view / "design")
                return {"answer": self.judge(view, str(c.get("question", ""))[:4000])}
            finally:
                shutil.rmtree(view, ignore_errors=True)
        return {"error": f"unknown tool {tool!r}"}

    def dispute(self, rule: str, why: str) -> dict:
        """A rule the designer calls wrong goes to a reader who made neither. Ruled wrong it is not tested, never passed, or replaced by the reader's own from the client's words."""
        from . import agent_job as aj, agent_job_rulings as rl

        if self.ruler is None:
            return {"error": "nobody is there to rule on a test in this run; the test stands"}
        if self.disputes >= DISPUTES:
            return {"error": f"{DISPUTES} disputes a run, and both are used: the test stands"}
        brief = (self.job / "brief.md").read_text(encoding="utf-8")
        try:
            _deliver(self.ws / "design", self.job)
            case = rl.dispute(self.job, rule, why)
            self.disputes += 1
            text, who = self.ruler((self.job / "disputes" / case["case"] / "case.md").read_text(encoding="utf-8") + ASSUMED_STANDS)
            if _NOT_THEIR_WORDS.search(str(rl.answer_json(text).get("because") or "")):
                raise ValueError("the reader only objected that HS wrote the line. The client saw those lines and could change them, so they count; that is no reason to drop a test")
            out = rl.ruling(self.job, case["case"], text, who, asked_by_hs=True)
        except (aj.JobError, RuntimeError, ValueError, OSError, KeyError) as exc:
            return {"error": f"the test stands: {str(exc)[:600]}"}
        finally:
            (self.job / "brief.md").write_text(brief, encoding="utf-8")  # the rulings write the workshop's shorter brief; this job has its own
        if out["ruling"] == "test_wrong":
            for at in (self.job, self.ws):
                with (at / "brief.md").open("a", encoding="utf-8") as fh:
                    fh.write(f"\n**A second reader ({out['by']}) found HS's test of {rule} wrong.** {out['because']} {out['effect'].split('. Run ')[0]}.\n")
        return out

    def stuck(self) -> str:
        """Say it when one rule fails run after run: on 24 Dec 2026 a designer cut a two-minute wait to 95 seconds to please a test that could not be met."""
        failed = {str(r.get("id")) for r in ((((self.verdict or {}).get("report") or {}).get("function") or {}).get("rules") or []) if isinstance(r, dict) and r.get("result") == "failed"}
        self.failed_runs = {r: self.failed_runs.get(r, 0) + 1 for r in failed}
        long = sorted(r for r, n in self.failed_runs.items() if n >= STUCK)
        if not long or self.ruler is None or self.disputes >= DISPUTES:
            return ""
        return (f"\n\n{', '.join(long)} failed in the last {STUCK} runs or more. Read the client's words again. If the design does what they say and the test asks for something else, do not bend the design or its "
                "timing to it: {\"tool\": \"dispute\", \"rule\": \"" + long[0] + "\", \"why\": \"...\"} sends it to a second reader.")

    def bring_up_to_date(self) -> str:
        """Build the 3D model again where its list was changed and the model was not: what is tested, read and pictured must be what the list says."""
        did = []
        for m in model_settle.out_of_date(self.ws / "design"):
            got = self.call({"tool": "hs_machine_model", **m})
            did.append(f"HS built {m['name']}.step again, because its list had changed: {got.get('summary') or got.get('error')}" + (f" ({'; '.join(moved)})" if (moved := (got.get("result") or {}).get("moved")) else ""))
        return " ".join(did)

    def answer(self, req: Path) -> list[dict]:
        try:
            calls = json.loads(req.read_text(encoding="utf-8")).get("calls", [])
            if not isinstance(calls, list):
                raise ValueError("calls is not a list")
        except (ValueError, AttributeError, json.JSONDecodeError) as e:
            out = [{"error": f"could not read {req.name}: {e}"}]
        else:
            out = []
            for c in calls[:MAX_CALLS]:
                try:
                    out.append({"tool": c.get("tool") if isinstance(c, dict) else None,
                                **({"name": c["name"]} if isinstance(c, dict) and c.get("tool") == "hs_tool" and c.get("name") else {}),
                                "result": self.call(c) if isinstance(c, dict) else {"error": "a call must be an object"}})
                except Exception as e:  # a broken tool call is reported to the designer, never fatal to the run
                    out.append({"tool": c.get("tool"), "result": {"error": f"{type(e).__name__}: {e}"[:600]}})
            if len(calls) > MAX_CALLS:
                out.append({"error": f"only the first {MAX_CALLS} calls were run"})
        (self.ws / "results" / req.name).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return out


def _content(design: Path) -> str:
    return hashlib.sha256(b"".join(p.relative_to(design).as_posix().encode() + p.read_bytes() for p in sorted(design.rglob("*")) if p.is_file() and not p.is_symlink())).hexdigest()


def _still_fails(verdict: dict | None) -> str:
    """The last whole run's failures in the message itself: a designer that only got the name of a results file left them standing for turns."""
    failures = [f for f in (verdict or {}).get("failures") or [] if not str(f).startswith("the acceptance suite exited")]
    return "\n\nWhat failed when the suite last ran on design/ (grouped); mend all of it in this turn:\n\n" + "\n".join(group_failures(failures)) if failures else ""


def _deliver(ws_design: Path, job: Path) -> None:
    if _has_symlink(ws_design):
        raise ValueError("designer created a symlink inside design/")
    staged = job / ".design_next"
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(ws_design, staged, symlinks=False)
    design = job / "design"
    prev = job / ".design_prev"
    if prev.exists():
        shutil.rmtree(prev)
    had_prev = False
    if design.exists():
        design.rename(prev)
        had_prev = True
    try:
        staged.rename(design)
    except BaseException:
        if had_prev and prev.exists() and not design.exists():
            prev.rename(design)
        raise
    if had_prev and prev.exists():
        shutil.rmtree(prev)


QUOTA = re.compile(r"quota (?:is )?(?:reached|exhausted|exceeded)|resets in \d", re.I)
NO_DESIGNER = re.compile(r"not eligible|verify your account|sign(?:ed)? ?in|log ?in|unauthori[sz]ed", re.I)
Ruler = Callable[[str], "tuple[str, str]"]  # the case of a disputed test -> (the reader's answer, who read it)
DISPUTES, STUCK = 2, 3
# The first ruling on a build (24 Dec 2026) called a test wrong because "the client never asked for it": by that every line HS assumed could be argued away.
ASSUMED_STANDS = """

## How to take the request

Lines under "What HS takes this to mean" were written by HS and shown to the client, who can change each one. They count as the client's words. That a test rests on
such a line is NOT a reason to call it wrong, and an answer that says so is not used. The question is only whether the test asks for what the line says, in a
situation where a machine that does what the line says would pass.
"""
_NOT_THEIR_WORDS = re.compile(r"never asked|did(?: not|n't) (?:ask|request|say|mention)|says nothing (?:about|of)|paraphras|not (?:in )?the client'?s (?:own |actual )?(?:words|request)|(?:HS|Splicer)'?s own (?:words|line|addition)", re.I)


def tests_mark(job: Path) -> str:
    """HS's code and this job's own test files, in one mark: a verdict given under another mark is an old one."""
    files = [*Path(__file__).parent.glob("*.py"), *(job / n for n in ("acceptance.py", "function_spec.json", "job_spec.json"))]
    return hashlib.sha256(json.dumps(run_cache.of_files(files)).encode()).hexdigest()[:16]


PASSED = "passed"     # the best version so far that passed the whole suite, kept in the job until the run ends
FAILED_IN_A_ROW = 5   # a designer that errors this many turns running is not there (three running has recovered)
SPARE_TURNS = 3       # a turn the designer's tool lost to an error did no design work, so up to this many are given back


def run_agent_loop(job: Path | str, designer: Designer, *, turns: int = DEFAULT_TURNS,
                   submissions: int = DEFAULT_SUBMISSIONS, extra_files: list[str] | None = None,
                   judge: Judge | None = None, on_turn: Callable[[dict], None] | None = None,
                   review: Judge | None = None, review_turns: int = 6, review_rounds: int = 4, review_submissions: int = 3, resume: bool = False, ruler: Ruler | None = None) -> dict:
    """Let the designer explore with tools for up to ``turns`` turns; stop when a submission passes the full suite.

    With ``review``, a design that passes the suite is read by that judge. If it reports blocking defects the designer gets
    them as claims to check, with ``review_turns`` more turns and ``review_submissions`` tries; a revised design that passes the
    whole suite again is read again, up to ``review_rounds`` readings in all. What is delivered passes the suite and has the
    fewest blocking claims of those read. (There was one try: on 2026-12-23 two designs went back to versions with 11 and 8
    known faults because the mended ones had a wrong path and a stray code fence.) The suite alone decides ``ok``: a judge can be wrong, so
    its claims are reported beside the verdict (``review``), never turned into one."""
    job = Path(job).resolve()
    log_path = job / "loop_log.jsonl"
    run = _Run(job, extra_files or [], judge, ruler)
    history: list[dict] = []
    last: dict | None = None
    submitted = 0
    news = ""
    stopped = ""
    failed_in_a_row = spare = 0
    passes = False  # a design taken up again may need no designer, only its second reader
    turn = 0
    reviewed: dict[str, Any] | None = None
    best: tuple[int, dict, Path] | None = None  # (blocking claims, the suite's result, a copy of the design)
    rounds = 0

    def log(row: dict) -> None:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        history.append(row)
        if on_turn:
            on_turn(row)

    def read_by_judge() -> tuple[int | None, str]:
        view = Path(tempfile.mkdtemp(prefix="hs_agent_review_"))
        try:
            shutil.copy2(job / "brief.md", view / "brief.md")
            shutil.copytree(job / "design", view / "design")
            text = review(view, REVIEW_QUESTION + _already_measured(job / "design", last))
        finally:
            shutil.rmtree(view, ignore_errors=True)
        return blocking_count(text), text

    def keep(blocking: int | None) -> None:
        nonlocal best
        copy = Path(tempfile.mkdtemp(prefix="hs_agent_passed_")) / "design"
        shutil.copytree(job / "design", copy)
        if best:
            shutil.rmtree(best[2].parent, ignore_errors=True)
        best = (blocking if blocking is not None else 10**6, last, copy)
        # and in the job, where a restart does not lose it: on 24 Dec 2026 two versions that passed were lost to one, and what was mended from then on was worse
        shutil.rmtree(job / PASSED, ignore_errors=True)
        shutil.copytree(copy, job / PASSED / "design")
        (job / PASSED / "record.json").write_text(json.dumps({"blocking": best[0], "verdict": last, "reviewed": reviewed, "rounds": rounds, "tests": tests_mark(job)}, ensure_ascii=False, default=str), encoding="utf-8")

    def take_up() -> None:
        """The best version of an earlier run that was cut short, if there was one."""
        nonlocal best, reviewed, rounds
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            had = json.loads((job / PASSED / "record.json").read_text(encoding="utf-8"))
            copy = Path(tempfile.mkdtemp(prefix="hs_agent_passed_")) / "design"
            shutil.copytree(job / PASSED / "design", copy)
            best, reviewed, rounds = (int(had["blocking"]), had["verdict"], copy), had["reviewed"], int(had["rounds"])
            # HS's tests may have learned something since: a version without a switch for its pump, which passed before HS looked for one, was put back over the mended one (24 Dec 2026)
            if had.get("tests") != tests_mark(job):
                again = run_suite(job, copy)
                best = (best[0], again, copy) if again.get("ok") else None

    def put_back() -> None:
        nonlocal last
        if best:
            shutil.rmtree(job / "design", ignore_errors=True)
            shutil.copytree(best[2], job / "design")
            last = best[1]

    try:
        if resume:
            take_up()
            if reviewed and best and best[0]:
                news = f"A version of it has passed HS's whole suite and is kept safe. A second model read that one; it can be wrong. Mend what is true of what it said:\n\n{reviewed.get('text_after') or reviewed.get('text')}"
        if resume and design_files(run.ws / "design"):  # taken up again: the designer hears where the design stands before it changes anything
            run.bring_up_to_date()
            price_clerk.settle(job, run.ws / "design")
            ask_shops(job, run.ws / "design")
            run.verdict = run_suite(job, run.ws / "design")
            if passes := bool(run.verdict.get("ok")):
                submitted, last = 1, run.verdict
                _deliver(run.ws / "design", job)
        while True:
            while not passes and turn < turns + spare:
                turn += 1
                prompt = FIRST_TURN.format(tools=TOOLS) if turn == 1 else NEXT_TURN.format(turn=turn, news=news, tools=TOOLS)
                files = design_files(run.ws / "design")
                if files:
                    prompt += "\n\nThe design's files now: " + ", ".join(files)
                if turn == 1 and run.verdict is not None:
                    prompt += "\n\nThis design was begun earlier and cut short; notes.md is from then. Go on with it." + (f"\n\n{news}" if news else "") + ("" if (run.verdict or {}).get("ok") else _still_fails(run.verdict))
                if extra_files:
                    prompt += "\n\nReference files in this workspace (read them; do not copy them into design/): " + \
                              ", ".join(extra_files)
                was = _content(run.ws / "design")
                said = designer(run.ws, prompt)
                row: dict[str, Any] = {"mode": "agent", "turn": turn, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                       "designer_ok": said.get("ok"), "designer_seconds": said.get("seconds"),
                                       "designer_error": said.get("error"), "designer_said": (said.get("said") or "")[:1200]}
                new = run.pending()
                if new and said.get("ok"):
                    started = time.time()
                    answered = {req.name: [a.get("name") or a.get("tool") for a in run.answer(req)] for req in new}
                    row.update(kind="tools", requests=answered, tool_seconds=int(time.time() - started))
                    news = ("HS answered " + ", ".join(f"requests/{n} in results/{n}" for n in answered) +
                            ". Read them (and notes.md), then continue." + _still_fails(run.verdict) + (run.stuck() if any("suite" in names for names in answered.values()) else "") +
                            ("\n\nYour last turn changed no file in design/. Change what fails now; asking again gives the same answers." if turn > 1 and _content(run.ws / "design") == was else ""))
                    if reviewed is None and run.verdict and run.verdict.get("ok") and run.judged == _content(run.ws / "design"):
                        # the whole suite just passed on the design as it stands: another turn to say "I hand it in" adds nothing.
                        # Not while it mends what a reader found: that passes at every step, and the rest of the mending would be cut off
                        submitted += 1
                        _deliver(run.ws / "design", job)
                        last = run.verdict
                        row.update(kind="submission", submission=submitted, ok=True, failures=0, grouped=[], report=last.get("report", {}), suite=suite_fingerprint(job / "acceptance.py"))
                elif not said.get("ok"):
                    row.update(kind="designer_failed")
                    news = ("Your last turn ended with an error (" + str(said.get("error") or "")[:300] +
                            "). Read notes.md and continue.")
                else:
                    submitted += 1
                    started = time.time()
                    bought = " ".join(filter(None, [run.bring_up_to_date(), price_clerk.says(price_clerk.settle(job, run.ws / "design")).strip()]))
                    _deliver(run.ws / "design", job)
                    ask_shops(job, job / "design")
                    last = run.verdict = run_suite(job, job / "design")
                    row.update(kind="submission", submission=submitted, ok=bool(last.get("ok")),
                               failures=len(last.get("failures", [])), grouped=group_failures(last.get("failures", []), 15),
                               report=last.get("report", {}), acceptance_seconds=int(time.time() - started),
                               suite=suite_fingerprint(job / "acceptance.py"))
                    news = ("You submitted design/. HS ran the full acceptance suite and it does not pass yet. What failed "
                            "(grouped):\n\n" + "\n".join(group_failures(last.get("failures", []))) +
                            (f"\n\n{bought.strip()}" if bought else "") + "\n\nWhat HS measured: " + json.dumps(last.get("report", {}), ensure_ascii=False) +
                            f"\n\nSubmissions left: {submissions - submitted}. Fix the design without weakening anything to "
                            "pass a check: every part must be one the client can buy and every number true.")
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                history.append(row)
                build_draft.keep(run.ws, job, run.verdict, turn)
                if on_turn:
                    on_turn(row)
                if row.get("kind") == "submission" and (row["ok"] or submitted >= submissions):
                    break
                if row.get("kind") != "designer_failed":
                    failed_in_a_row = 0
                    continue
                failed_in_a_row += 1
                spare = min(SPARE_TURNS, spare + 1)
                error = str(said.get("error") or "")
                if QUOTA.search(error):
                    stopped = "the designer's model quota ran out: " + error[:200]
                    break
                if NO_DESIGNER.search(error) or failed_in_a_row >= FAILED_IN_A_ROW:
                    stopped = "the designer did not run: " + " ".join(error.split())[:200]
                    break
            passes = False
            if not (last and last.get("ok")) and history and history[-1].get("kind") != "submission":
                # turns ran out mid-exploration: judge the latest design too, and let it replace a submitted one only if it passes
                run.bring_up_to_date()
                price_clerk.settle(job, run.ws / "design")
                ask_shops(job, run.ws / "design")
                final = run_suite(job, run.ws / "design")
                row = {"mode": "agent", "turn": len(history), "kind": "final_check", "ok": bool(final.get("ok")),
                       "failures": len(final.get("failures", [])), "grouped": group_failures(final.get("failures", []), 15),
                       "at": time.strftime("%Y-%m-%d %H:%M:%S"), "suite": suite_fingerprint(job / "acceptance.py")}
                if final.get("ok") or last is None and design_files(run.ws / "design") and not design_files(job / "design"):  # nothing was ever handed in: a person still gets the draft and what is wrong with it
                    _deliver(run.ws / "design", job)
                    last = final
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                history.append(row)
                if on_turn:
                    on_turn(row)
            passed = bool(last and last.get("ok"))
            if review is None or not passed and reviewed is None:
                break
            if not passed:  # the mended design never passed the suite: the best one that did stands
                reviewed.setdefault("revised_passes", False)
                put_back()
                break
            if stopped and reviewed is None:
                break
            blocking, text = read_by_judge()
            rounds += 1
            log({"mode": "agent", "turn": len(history), "kind": "review", "round": rounds, "blocking": blocking,
                 "at": time.strftime("%Y-%m-%d %H:%M:%S"), "judge_said": text})
            if reviewed is None:
                reviewed = {"blocking": blocking, "text": text, "revised": False, "counts": [blocking]}
            else:
                reviewed["revised_passes"] = True
                reviewed["counts"].append(blocking)
            if best is None or blocking is None or blocking <= best[0]:
                if rounds > 1:
                    reviewed.update(blocking_after=blocking, text_after=text)
                keep(blocking)
            else:  # more claims than an earlier one had: that one is still what is delivered
                reviewed.setdefault("blocking_after", reviewed["blocking"])
                reviewed.setdefault("text_after", reviewed["text"])
            if not blocking or stopped or rounds >= review_rounds:
                put_back()
                break
            reviewed["revised"] = True
            last = None
            turns, submissions = turn - spare + review_turns, submitted + review_submissions
            news = ("Your design passes HS's whole acceptance suite. A second model then read brief.md and design/ and "
                    f"reports {blocking} blocking defect(s) the suite does not test. It can be wrong. Check each claim "
                    "against your files: fix the ones that are true, and for each one that is false write in notes.md "
                    "why. A true claim about a missing part is fixed by adding the part, not by leaving it out to save money within the budget. "
                    "Do not weaken anything the suite checks; the revised design must pass the whole suite "
                    f"again, so ask for `suite` before you submit; a design is handed in only by a turn that asks for nothing. You have {review_turns} turns and {review_submissions} submissions for this.\n\nWhat it said:\n\n" + text)
        if (run.ws / "notes.md").is_file():
            shutil.copy2(run.ws / "notes.md", job / "design_notes.md")
        kept = job / "agent_run"                        # what the designer asked and what HS answered, for audit
        shutil.rmtree(kept, ignore_errors=True)
        for sub in ("requests", "results"):
            if (run.ws / sub).is_dir():
                shutil.copytree(run.ws / sub, kept / sub)
        build_draft.drop(job)
        shutil.rmtree(job / PASSED, ignore_errors=True)
    except BaseException:  # stopped by the person, or broken: what there is of the design is theirs all the same
        with contextlib.suppress(OSError, ValueError):
            put_back()  # one that passed goes before one that was being mended
            if not design_files(job / "design") and design_files(run.ws / "design"):
                _deliver(run.ws / "design", job)
            if (run.ws / "notes.md").is_file():
                shutil.copy2(run.ws / "notes.md", job / "design_notes.md")
        raise
    finally:
        run.close()
        if best:
            shutil.rmtree(best[2].parent, ignore_errors=True)
    ok = bool(last and last.get("ok"))
    tools_used = sum(len(r.get("requests", {})) for r in history)
    summary = (f"passes after {len(history)} turn(s), {submitted} submission(s), {tools_used} tool request(s)"
               if ok else f"not passing after {len(history)} turn(s) and {submitted} submission(s)")
    return {"ok": ok, "turns": len(history), "submissions": submitted, "tool_requests": tools_used, "result": last,
            "history": history, "stopped": stopped, "review": reviewed,
            "summary": summary + (f"; stopped early: {stopped}" if stopped else "")}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("job", help="job folder with brief.md and acceptance.py (and optionally tools.py, inventory.json)")
    ap.add_argument("--turns", type=int, default=DEFAULT_TURNS)
    ap.add_argument("--submissions", type=int, default=DEFAULT_SUBMISSIONS)
    ap.add_argument("--model", default="gemini-4-hydrogen-high")
    ap.add_argument("--account", default="a")
    ap.add_argument("--judge-model", default="", help="model for ask_judge (empty: no judge)")
    ap.add_argument("--judge-account", default="a",
                    help="agy account for the judge (default a; b's CLI offers only Gemini 4 Hydrogen since Dec 2026)")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per designer turn")
    ap.add_argument("--extra", action="append", default=[], help="repository file the designer must read")
    args = ap.parse_args(argv)
    designer = agy_designer(args.model, args.account, args.timeout)
    judge = agy_judge(args.judge_model, args.judge_account) if args.judge_model else None
    out = run_agent_loop(args.job, designer, turns=args.turns, submissions=args.submissions, extra_files=args.extra,
                         judge=judge, on_turn=lambda r: print(json.dumps(
                             {k: r.get(k) for k in ("turn", "kind", "requests", "ok", "failures", "designer_seconds")},
                             ensure_ascii=False), flush=True))
    print(out["summary"])
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
