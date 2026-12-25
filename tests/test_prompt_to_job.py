"""Tests for Prompt-to-Job Agent Orchestrator, hs_tool access inside machine_agent_loop, and bench agent API."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import (bench_api, buildability_gate, circuit_acceptance, engineering_toolbelt as tb, machine_agent_loop as al,
                              machine_loop as ml, prompt_to_job as ptj)

# A generated suite proves itself on a reference design: it draws the CAD and runs the circuit. The verify job has both tools.
needs_suite_tools = pytest.mark.skipif(
    circuit_acceptance.ngspice_path() is None
    or subprocess.run([buildability_gate._cad_python(), "-c", "import cadquery"], capture_output=True).returncode != 0,
    reason="ngspice or the CAD interpreter is not installed")


def test_scope_prompt_extracts_domains_constraints_and_salvage_donors():
    scope = ptj.scope_prompt(
        "Design a 5 V 1.5 A battery-backed RP2040 clamshell handheld with 3 hours runtime, 35 C thermal margin, "
        "160 x 94 x 24 mm 3D-printed shell under 420 g, and budget US$120."
    )
    assert set(["power_battery", "thermal", "clamshell_hinge", "mcad_enclosure", "mcu_rp2040"]).issubset(set(scope["domains"]))
    assert scope["constraints"]["budget_usd"]["value"] == 120.0
    assert scope["constraints"]["rail_v"]["value"] == 5.0
    assert scope["constraints"]["min_runtime_h"]["value"] == 3.0
    assert scope["constraints"]["max_mass_g"]["value"] == 420.0
    assert scope["constraints"]["ambient_c"]["value"] == 35.0
    assert scope["salvage_needs"]


@needs_suite_tools
def test_scaffold_job_generates_mutation_verified_acceptance_suite(tmp_path: Path):
    res = ptj.scaffold_job(
        "Design a compact 5 V 1 A USB-C LiPo battery sensor node with 3 hours runtime, 35 C thermal limit, "
        "and 100 x 60 x 25 mm 3D-printed case under 250 g and budget US$45.",
        tmp_path / "sensor-node",
        verify_mutants=True,
    )
    assert res["ok"] is True
    mc = res["mutation_check"]
    assert mc["reference_passed"] is True
    assert mc["caught"] == mc["total"] and mc["total"] >= 5
    for fname in ("job_spec.json", "brief.md", "acceptance.py"):
        assert (tmp_path / "sensor-node" / fname).is_file()


@needs_suite_tools
def test_machine_agent_loop_supports_direct_hs_tool_calls(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(al, "REPO", tmp_path)
    res = ptj.scaffold_job(
        "Design a 5 V 1 A USB-C LiPo sensor node with 2 hours runtime and 3D-printed case under US$50.",
        tmp_path / "job",
        verify_mutants=False,
    )
    job = Path(res["job_dir"])

    script = r'''
import json, pathlib, re, sys
prompt = sys.stdin.read()
m = re.match(r"Turn (\d+)", prompt)
turn = int(m.group(1)) if m else 1
if turn == 1:
    req = {"calls": [
        {"tool": "hs_tool", "name": "hs_bom_check", "args": {
            "budget_usd": 50,
            "lines": [
                {"item": "MCU board", "qty": 1, "unit_usd": 10.0, "source": "https://jlcpcb.com/parts", "origin": "new"},
                {"item": "Power bank, whole", "qty": 1, "unit_usd": 0.0, "source": "donor:old power bank", "origin": "salvaged"},
            ],
        }},
        {"tool": "hs_tool", "name": "hs_buildability_gate", "args": {}},
    ]}
    pathlib.Path("requests/001.json").write_text(json.dumps(req))
elif turn == 2:
    r = json.loads(pathlib.Path("results/001.json").read_text())
    assert r[0]["result"]["ok"] is True and r[0]["result"]["result"]["total_usd"] == 10.0
    assert r[1]["result"]["ok"] is True
    mj = {
        "project": "sensor-node",
        "bom": [
            {"item": "MCU", "maker": "RPi", "part_number": "RP2040-ZERO", "qty": 1, "unit_usd": 8.0, "unit_price_ntd": 256, "origin": "new", "mass_g": 15.0, "source": "https://www.lcsc.com/product-detail/C2040.html"},
            {"item": "Power bank, whole, 5000 mAh on its label", "maker": "Salvage", "part_number": "POWER-BANK", "qty": 1, "unit_usd": 0.0, "unit_price_ntd": 0, "origin": "salvaged", "donor": "power-bank", "provides": "battery_pack", "requires": {"v_out": 5, "i_out_a": 1.0}, "mass_g": 45.0, "source": "donor:power-bank"},
        ],
        "power_budget": {"usable_energy_wh": 14.0, "boost_efficiency": 0.92, "sustained_load_w": 5.0},
        "enclosure": {"closed_dimensions_mm": {"w": 90, "d": 55, "h": 22}, "min_wall_thickness_mm": 1.8, "total_mass_g": 120.0},
        "model": {"acts_on_nothing": "it only measures the air"},
    }
    pathlib.Path("design/machine.json").write_text(json.dumps(mj))
    pathlib.Path("design/assembly.md").write_text("# Assembly\n1. Plug the power bank in.\n")
    pathlib.Path("design/test_procedure.md").write_text("# Test\n1. Measure 5V.\n2. [FT-POWERBANK-LOOK] flat, no burn mark.\n3. [FT-POWERBANK-5V] board charges and gives 5 V.\n")
    pathlib.Path("design/mechanical").mkdir(parents=True, exist_ok=True)
    import os, subprocess
    cad_py = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON") or "/home/phyrexian/.local/share/hardware-splicer/tools/cad-venv/bin/python"
    if pathlib.Path(cad_py).is_file():
        code = (
            "import cadquery as cq\n"
            "assy = cq.Assembly(name='sensor_node')\n"
            "assy.add(cq.Workplane('XY').box(60, 40, 20).faces('>Z').shell(-2), name='case', color=cq.Color(0.9, 0.9, 0.9))\n"
            "assy.add(cq.Workplane('XY').box(20, 12, 2).faces('>Z').workplane().hole(3).translate((15, 0, -7)), name='mcu_board', color=cq.Color(0, 0.3, 0.2))\n"
            "assy.add(cq.Workplane('XY').circle(9).extrude(12).faces('>Z').workplane().hole(4, 2).translate((-10, 0, -8)), name='power_bank', color=cq.Color(0.1, 0.3, 0.7))\n"
            "assy.save('design/mechanical/box_assembly.step')\n"
        )
        subprocess.run([cad_py, "-c", code], check=False)
    pathlib.Path("design/electrical").mkdir(parents=True, exist_ok=True)
    pathlib.Path("design/electrical/power_path.cir").write_text(
        "* power\n.model SW_R SW(Vt=2.0 Ron=0.01 Roff=1Meg)\n"
        "V1 in 0 DC 5.05\nS1 in sw in 0 SW_R\nL1 sw out 1u IC=1\nC1 out 0 220u IC=5.0\nR1 out 0 5\n"
        ".tran 0.2m 10m UIC\n.measure tran vout_min MIN V(out) FROM=1m TO=10m\n.measure tran vout_max MAX V(out) FROM=1m TO=10m\n.end\n"
    )
'''
    designer = ml.command_designer([sys.executable, "-c", script])
    out = al.run_agent_loop(job, designer, turns=4, submissions=2)
    assert out["ok"] is True and out["tool_requests"] == 1 and out["submissions"] == 1, out.get("result")


@needs_suite_tools
def test_toolbelt_exposes_buildability_gate_clamshell_hinge_and_prompt_to_job(tmp_path: Path):
    for name in ("hs_buildability_gate", "hs_clamshell_hinge", "hs_prompt_to_job"):
        assert name in tb.TOOLS
    res = tb.call("hs_prompt_to_job", {
        "prompt": "Build a 5 V 1 A battery sensor enclosure under US$40",
        "out_dir": str(tmp_path / "tb_job"),
    })
    assert res["ok"] is True and res["result"]["mutation_check"]["ok"] is True


@needs_suite_tools
def test_bench_api_agent_audit_and_scaffold_endpoints():
    app = FastAPI()
    app.include_router(bench_api.create_bench_router())
    client = TestClient(app)

    r_audit = client.post("/v1/bench/agent/audit-job", json={"job": "fielddeck-fold"})
    assert r_audit.status_code == 200
    body = r_audit.json()
    assert body["ok"] is True and body["bom_coverage"]["ok"] is True

    r_scaf = client.post("/v1/bench/agent/scaffold", json={
        "prompt": "Design a 5 V 1 A battery-backed environmental sensor node with 35 C thermal margin and 3D-printed case under US$40.",
        "name": "api-test-sensor",
    })
    assert r_scaf.status_code == 200
    scaf = r_scaf.json()
    assert scaf["ok"] is True and scaf["mutation_check"]["ok"] is True


def test_claude_api_judge_packs_design_and_logs_cost(tmp_path: Path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "design").mkdir(parents=True)
    (ws / "brief.md").write_text("# Job: Demo\nNeed 5 V rail.\n", encoding="utf-8")
    (ws / "design" / "machine.json").write_text('{"bom": []}', encoding="utf-8")

    seen: dict = {}
    monkeypatch.setattr(al, "_resolve_claude_api_key", lambda: "test-key")
    monkeypatch.setattr(al, "_record_claude_api_spend", lambda usd, model, what: seen.update(usd=usd, model=model, what=what))

    class _FakeProc:
        returncode = 0
        stdout = json.dumps({"result": "Blocking: 1\n- BOM is empty.", "total_cost_usd": 0.042})
        stderr = ""

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        seen["prompt"] = kw.get("input", "")
        return _FakeProc()

    monkeypatch.setattr(al.subprocess, "run", fake_run)
    judge = al.claude_api_judge(model="sonnet", max_budget_usd=0.25, purpose="unit-test")
    reply = judge(ws, "Check BOM completeness.")
    assert reply.startswith("Blocking: 1")
    assert "0.0420" in reply
    assert seen["usd"] == 0.042 and seen["model"] == "sonnet"
    assert "### FILE: design/machine.json" in seen["prompt"]
    assert "--max-budget-usd" in seen["cmd"] and "0.25" in seen["cmd"]


def test_a_generated_suite_still_reads_a_pcb_request_as_one():
    # The suite is written from a non-raw template: a single backslash there turned \b into a backspace, so a
    # prompt asking for a PCB never required one.
    import re
    from hardware_splicer import prompt_to_job as p
    src = p._render_acceptance_py({"domains": ["ecad_pcb"], "constraints": {}, "prompt": "a KiCad PCB carrier board"})
    assert "\x08" not in src
    compile(src, "acceptance.py", "exec")
    line = next(l for l in src.splitlines() if "explicit_pcb_req = " in l)
    pattern = eval(line.split("re.search(", 1)[1].split(", SPEC", 1)[0])
    assert re.search(pattern, "design a KiCad PCB carrier board", re.I)
    assert not re.search(pattern, "a battery-powered enclosure with a hinge", re.I)


@needs_suite_tools
def test_a_generated_suite_reports_salvage_build_time_without_charging_it_to_a_parts_budget(tmp_path: Path):
    # A generated job's budget is for parts on the builder's own project: there is no client quote to charge hours
    # to, so the hours salvage adds are reported (as the station jobs do), and only client-quoted jobs gate on them.
    res = ptj.scaffold_job(
        "Design a compact 5 V 1 A USB-C LiPo battery sensor node with 3 hours runtime, 35 C thermal limit, "
        "and 100 x 60 x 25 mm 3D-printed case under 250 g and budget US$45.",
        tmp_path / "node", verify_mutants=False)
    job = tmp_path / "node"
    spec = json.loads((job / "job_spec.json").read_text())
    design = job / "design"
    ptj._write_reference_candidate(design, spec)
    rc, out = ptj._run_acc(job / "acceptance.py", design)
    assert rc == 0 and out["ok"], out.get("failures")
    labour = out["report"]["salvage_labour"]
    assert labour["salvaged_lines"] >= 1 and labour["hours"] == 2 * labour["donor_units"] + 0.5 * labour["salvaged_lines"]
    assert "Salvage build time" in (job / "brief.md").read_text()


def test_mutation_trials_use_one_seed_and_independent_copies(tmp_path, monkeypatch):
    job = tmp_path / "job"
    job.mkdir()
    (job / "acceptance.py").write_text("# fixture")
    spec = {"domains": [], "constraints": {}}
    writes = []
    seen = []
    trial_paths = set()
    trial_inodes = set()

    def write_reference(directory, job_spec):
        writes.append(directory)
        directory.mkdir()
        (directory / "machine.json").write_text(json.dumps({"bom": [
            {"source": "https://example.org", "origin": "new"},
            {"source": "donor:fixture", "origin": "salvaged", "item": "Donor USB controller"},
        ]}))
        (directory / "assembly.md").write_text("pristine")

    def check(acc, directory):
        resolved = directory.resolve()
        identity = (directory.stat().st_dev, directory.stat().st_ino)
        assert resolved not in trial_paths, "Two acceptance trials share a directory"
        assert identity not in trial_inodes, "Two acceptance trials share a directory inode"
        assert resolved != writes[0].resolve(), "Acceptance must not run in the seed"
        trial_paths.add(resolved)
        trial_inodes.add(identity)
        seen.append(directory.name)
        if directory.name == "empty_design":
            assert not (directory / "machine.json").exists()
        else:
            assert (directory / "assembly.md").read_text() == "pristine"
            (directory / "assembly.md").write_text("checker modified this copy")
            data = json.loads((directory / "machine.json").read_text())
            if directory.name == "unsourced_bom_price":
                assert data["bom"][0]["source"] == "local shop"
            elif directory.name in ("price_from_a_front_page", "price_from_a_made_up_link", "estimate_with_a_link"):
                assert data["bom"][0]["source"] != "https://example.org"
            else:
                assert data["bom"][0]["source"] == "https://example.org"
            if directory.name == "no_salvage_or_rationale":
                assert data["bom"][1]["origin"] == "new"
            else:
                assert data["bom"][1]["origin"] == "salvaged"
        if directory.name == "ref":
            return 0, {"ok": True, "failures": []}
        return 1, {"ok": False, "failures": ["fixture fault"]}

    monkeypatch.setattr(ptj, "_write_reference_candidate", write_reference)
    monkeypatch.setattr(ptj, "_run_acc", check)
    result = ptj.verify_suite_catches_faults(job, spec)
    assert len(writes) == 1
    assert result["ok"] and result["caught"] == result["total"] == 7
    assert seen == ["ref", "empty_design", "unsourced_bom_price", "price_from_a_front_page", "price_from_a_made_up_link", "estimate_with_a_link",
                    "no_salvage_or_rationale", "missing_salvage_geometry"]


# Written by ChatGPT (gpt-6-luna) on 18 Dec 2026 as an outside test request; kept verbatim.
SAMPLER_PROMPT = (
    "I help a small rice farm near Tainan check irrigation water at several field ditches, and I want a portable "
    "sampler that fills three labeled 250 mL bottles in sequence without someone holding a hose. Please make it run "
    "from a 12 V battery for at least 6 hours, stay below 15 W while operating, fit in a 250 × 200 × 180 mm case, and "
    "weigh less than 2,000 g including the battery. It will be used outdoors at about 36 C. My budget is NT$3,500; I "
    "have an old 12 V bilge pump, but it may be too large."
)


def test_a_client_prompt_is_read_with_thousands_separators_and_without_mistaking_nt_dollars():
    c = ptj.scope_prompt(SAMPLER_PROMPT)["constraints"]
    assert c["max_mass_g"]["value"] == 2000.0  # was 0: "2,000 g" matched as "000 g"
    assert c["budget_ntd"]["value"] == 3500.0 and "budget_usd" not in c  # "NT$3,500" was also read as US$3,500
    assert c["max_load_w"]["value"] == 15.0 and c["load_a"] == {"value": 1.25, "source": "derived"}
    assert c["max_dims_mm"]["value"] == [250.0, 200.0, 180.0] and c["min_runtime_h"]["value"] == 6.0
    heavy = ptj.scope_prompt("A 24 V cart under 3.5 kg, at most 1,200 W, budget US$1,250.")["constraints"]
    assert heavy["max_mass_g"]["value"] == 3500.0 and heavy["max_load_w"]["value"] == 1200.0
    assert heavy["budget_usd"]["value"] == 1250.0


def test_named_size_or_mass_is_checked_whatever_the_thing_is_called():
    s = ptj.scope_prompt("A tea drying cabinet on 12 V DC, within 400 × 350 × 500 mm and under 8,000 g.")
    assert "mcad_enclosure" in s["domains"] and s["constraints"]["max_mass_g"]["value"] == 8000.0


@needs_suite_tools
def test_a_generated_suite_holds_the_design_to_the_clients_power_ceiling(tmp_path: Path):
    job = tmp_path / "sampler"
    assert ptj.scaffold_job(SAMPLER_PROMPT, job, verify_mutants=False)["ok"] is True
    spec = json.loads((job / "job_spec.json").read_text())
    design = job / "design"
    ptj._write_reference_candidate(design, spec)
    rc, out = ptj._run_acc(job / "acceptance.py", design)
    assert rc == 0 and out["ok"], out.get("failures")
    mj = json.loads((design / "machine.json").read_text())
    for declared in (20.0, 0):
        mj["power_budget"]["sustained_load_w"] = declared
        (design / "machine.json").write_text(json.dumps(mj))
        rc, out = ptj._run_acc(job / "acceptance.py", design)
        assert rc != 0 and any("15 W limit" in f for f in out["failures"]), (declared, out["failures"])


def test_a_client_cap_wins_over_other_figures_in_the_prompt():
    # Cases from Gemini's review of a294e4a3 (18 Dec 2026).
    def c(text):
        return ptj.scope_prompt(text)["constraints"]
    assert c("A 12 V box using no more than 60 w.")["max_load_w"]["value"] == 60.0
    donor = c("Reuse a 750 W PSU but draw max 60 W at 12 V.")
    assert donor["load_w"]["value"] == 60.0 and donor["max_load_w"]["value"] == 60.0
    assert c("Holds a 500 g tea load, weighs under 2 kg total.")["max_mass_g"]["value"] == 2000.0
    for text in ("Budget NT$ 8,000 for a 12 V fan.", "Budget NT $8,000 for a 12 V fan."):
        got = c(text)
        assert got["budget_ntd"]["value"] == 8000.0 and "budget_usd" not in got
    assert c("Runs off a 24 V DC adapter limited to 1.5 A.")["max_load_w"]["value"] == 36.0


@needs_suite_tools
def test_a_generated_suite_refuses_a_free_part_from_a_donor_hs_does_not_know(tmp_path: Path):
    job = tmp_path / "node"
    assert ptj.scaffold_job(SAMPLER_PROMPT, job, verify_mutants=False)["ok"] is True
    spec = json.loads((job / "job_spec.json").read_text())
    design = job / "design"
    ptj._write_reference_candidate(design, spec)
    assert ptj._run_acc(job / "acceptance.py", design)[1]["ok"]
    mj = json.loads((design / "machine.json").read_text())
    mj["bom"].append({"item": "Pump", "maker": "salvaged", "part_number": "FREE-PUMP", "qty": 1, "unit_price_ntd": 0,
                      "origin": "salvaged", "source": "donor:my uncle's garage"})
    (design / "machine.json").write_text(json.dumps(mj))
    rc, out = ptj._run_acc(job / "acceptance.py", design)
    assert rc != 0 and any("unknown or disallowed salvage donor" in f for f in out["failures"]), out["failures"]
    mj["bom"][-1].update(donor="aquarium-fountain-pump", provides="pump", requires={"v_nom": 12, "i_draw_a": 0.5},
                         source="donor:aquarium-fountain-pump")
    (design / "machine.json").write_text(json.dumps(mj))
    rc, out = ptj._run_acc(job / "acceptance.py", design)
    assert any("FT-AQPUMP" in f for f in out["failures"]), out["failures"]   # its first tests are not in the procedure
    mj["bom"][-1]["unit_price_ntd"] = -500
    (design / "machine.json").write_text(json.dumps(mj))
    assert any("negative price" in f for f in ptj._run_acc(job / "acceptance.py", design)[1]["failures"])


def test_a_generated_suite_names_the_enclosure_fields_it_reads(tmp_path: Path):
    # 18 Dec 2026: a held-out designer, told only "min wall 0.0 mm < 1.5 mm", wrote the wall under 15 guessed keys.
    job = tmp_path / "dryer"
    assert ptj.scaffold_job("A tea drying cabinet, 12 V, no more than 60 W, inside 500 x 400 x 350 mm, under 8,000 g, "
                            "budget NT$8,000.", job, verify_mutants=False)["ok"] is True
    brief = (job / "brief.md").read_text()
    assert all(k in brief for k in ("closed_dimensions_mm", "min_wall_thickness_mm", "total_mass_g"))
    design = tmp_path / "bare-design"
    design.mkdir()
    (design / "machine.json").write_text(json.dumps({"enclosure": {"min_wall": 3}}))
    _, out = ptj._run_acc(job / "acceptance.py", design)
    named = [f for f in out["failures"] if f.startswith("enclosure.")]
    assert {f.split(":")[0] for f in named} == {"enclosure.closed_dimensions_mm", "enclosure.min_wall_thickness_mm",
                                                "enclosure.total_mass_g"}, out["failures"]


def test_a_generated_suite_names_the_field_a_shop_link_goes_in(tmp_path: Path):
    # 18 Dec 2026: a held-out designer put every shop link in `url` and `source_url` and was told only
    # "missing source URL" for four rounds; the check reads `source`.
    job = tmp_path / "sampler"
    assert ptj.scaffold_job("A field water sampler, 12 V, no more than 15 W, under 4,000 g, budget NT$6,000.", job,
                            verify_mutants=False)["ok"] is True
    assert "in `source` the product's own page" in (job / "brief.md").read_text()
    design = tmp_path / "bare-design"
    design.mkdir()
    (design / "machine.json").write_text(json.dumps({"bom": [
        {"maker": "QR", "part_number": "QR30E-12V", "qty": 1, "unit_price_ntd": 200, "origin": "bought",
         "url": "https://example.com/pump"},
        {"maker": "AirTAC", "part_number": "2V025-08", "qty": 3, "unit_price_ntd": 200, "origin": "bought",
         "source": "https://example.com/valve"}]}))
    _, out = ptj._run_acc(job / "acceptance.py", design)
    assert any("QR30E-12V" in f and "`source`" in f for f in out["failures"]), out["failures"]


def test_client_ceilings_are_read_by_unit_case_and_the_tightest_one_counts():
    # Gemini's review of the held-out parsing, 18 Dec 2026.
    def caps(text):
        c = ptj.scope_prompt(text)["constraints"]
        return {k: c[k]["value"] for k in ("max_load_w", "load_a", "max_mass_g", "budget_usd") if k in c}
    assert caps("Used at most 5 a day, 12 V supply limited to 1 A")["max_load_w"] == 12.0  # "5 a" is not 5 A
    assert caps("Reuse a laptop brick rated up to 65 W; system must draw no more than 15 W")["max_load_w"] == 15.0
    assert caps("Shelf holds up to 5 kg; device under 800 g")["max_mass_g"] == 800.0
    assert caps("Heater controller, 24 V, no more than 1.5 kW")["max_load_w"] == 1500.0
    assert caps("24 V board limited to 500 mA")["max_load_w"] == 12.0
    assert "max_mass_g" not in caps("5G modem power board, 12 V")
    for text in ("12 V pump controller, <= 15 W", "15 W max, 12 V", "12 V, max: 15 W",
                 "Enclosure max 120 w x 80 d x 40 h mm, 12 V load no more than 15 W"):
        assert caps(text)["max_load_w"] == 15.0, text
    assert "budget_usd" not in caps("Prices in US$, under 100")  # a bare comma once crashed float("")


def test_a_stated_power_ceiling_is_enforced_on_any_machine_and_needs_a_sustained_figure(tmp_path: Path):
    job = tmp_path / "extractor"
    scope = ptj.scope_prompt("A fume extractor enclosure with a quiet fan, no more than 15 W, under 800 g.")
    assert "power_battery" not in scope["domains"] and scope["constraints"]["max_load_w"]["value"] == 15.0
    assert ptj.scaffold_job("A fume extractor enclosure with a quiet fan, no more than 15 W, under 800 g.", job,
                            verify_mutants=False)["ok"] is True
    assert "**Power limit:**" in (job / "brief.md").read_text()

    def power_failures(budget):
        design = tmp_path / f"d{len(list(tmp_path.iterdir()))}"
        design.mkdir()
        (design / "machine.json").write_text(json.dumps({"power_budget": budget}))
        _, out = ptj._run_acc(job / "acceptance.py", design)
        return [f for f in out["failures"] if f.startswith("power: power_budget")]
    assert power_failures({"peak_load_w": 10})  # a peak alone does not stand in for the sustained draw
    assert power_failures({"sustained_load_w": -5, "peak_load_w": 10})
    assert power_failures({"sustained_load_w": 12, "peak_load_w": 20})
    assert power_failures({"sustained_load_w": "nan"})
    assert not power_failures({"sustained_load_w": 12, "peak_load_w": 14})


def test_outer_dimensions_written_with_by_are_read():
    # 18 Dec 2026: two held-out requests wrote "400 by 300 by 250 mm"; the size limit fell back to a 165 x 95 x 35 mm
    # default that no honest design could meet.
    dims = lambda t: ptj.scope_prompt(t)["constraints"]["max_dims_mm"]  # noqa: E731
    assert dims("keep the housing under 400 by 300 by 250 mm") == {"value": [400.0, 300.0, 250.0], "source": "prompt"}
    assert dims("fit inside a 220 by 220 by 180 mm corner")["value"] == [220.0, 220.0, 180.0]
    assert dims("a 300mm x 200mm x 100mm box")["value"] == [300.0, 200.0, 100.0]


TOFU_BATH = ("We run a tiny tofu shop in Taoyuan and need a warm-water soaking bath for 12 L of dried soybeans. For 6 "
             "hours each morning, it must hold 48 C within plus or minus 1.5 C while slowly topping off fresh water at "
             "about 0.4 L/min and draining off spent water so the tub never overflows. It has to plug into a 110 V wall "
             "outlet on a 10 A shared circuit, fit inside a 420 by 320 by 260 mm wet shelf, and weigh under 6 kg empty. "
             "The shop gets steamy and hits 38 C. Budget is strictly NT$1,800. If the tub runs low, it must cut the "
             "heater within 3 seconds and sound an alarm. We only have a dead electric kettle and a busted mini-fridge.")


def test_a_mains_machine_is_limited_by_its_circuit_not_read_as_a_battery_rail():
    from hardware_splicer.prompt_to_job import scope_prompt
    c = scope_prompt(TOFU_BATH)["constraints"]
    assert c["mains_v"]["value"] == 110.0
    assert c["max_load_w"]["value"] == 1100.0  # 10 A circuit x 110 V, not 10 A x a 5 V default rail
    assert c.get("rail_v", {}).get("value") != 110.0  # mains is never the controller's rail
    assert c.get("load_a", {}).get("value") != 10.0
    assert "min_runtime_h" not in c and c["run_h"]["value"] == 6.0  # six hours of work on mains, not a battery


def test_a_setpoint_is_not_read_as_the_rooms_temperature():
    from hardware_splicer.prompt_to_job import scope_prompt
    assert scope_prompt(TOFU_BATH)["constraints"]["ambient_c"]["value"] == 38.0
    assert scope_prompt("Keep the bath at 30 C; the room is 25 C.")["constraints"]["ambient_c"]["value"] == 25.0
    assert scope_prompt("Used outdoors at about 36 C, it runs a 12 V pump.")["constraints"]["ambient_c"]["value"] == 36.0


def test_a_heated_water_job_is_offered_appliance_donors():
    from hardware_splicer.prompt_to_job import scope_prompt
    scope = scope_prompt(TOFU_BATH)
    assert {"heater_element", "level_switch", "solenoid_valve"} <= set(scope["salvage_needs"])
    assert "hot-water-dispenser-kettle" in [d.get("device") for d in scope["salvage_donors"]]


def test_a_battery_job_still_reads_hours_as_runtime():
    from hardware_splicer.prompt_to_job import scope_prompt
    c = scope_prompt("A portable 12 V battery sprayer that runs 3 hours, under 2 kg.")["constraints"]
    assert c["min_runtime_h"]["value"] == 3.0 and "mains_v" not in c


def test_a_mains_brief_says_the_limit_is_at_the_wall(tmp_path: Path):
    from hardware_splicer.prompt_to_job import scaffold_job
    scaffold_job(TOFU_BATH, tmp_path / "job", verify_mutants=False)
    brief = (tmp_path / "job" / "brief.md").read_text(encoding="utf-8")
    assert "110 V AC wall outlet" in brief and "1100 W" in brief
    assert "Battery Runtime" not in brief


def test_a_generated_suite_survives_a_donor_with_no_price_seen(tmp_path: Path):
    """The appliance donors carry price_seen None; the spec is embedded as a Python literal, not JSON text."""
    import subprocess
    import sys
    from hardware_splicer.prompt_to_job import scaffold_job
    scaffold_job(TOFU_BATH, tmp_path / "job", verify_mutants=False)
    suite = (tmp_path / "job" / "acceptance.py").read_text(encoding="utf-8")
    assert "'price_seen': None" in suite
    run = subprocess.run([sys.executable, str(tmp_path / "job" / "acceptance.py"), str(tmp_path / "nothing")],
                         capture_output=True, text=True, timeout=120)
    assert "NameError" not in run.stderr and '"ok": false' in run.stdout


CHILI_DOSER = (
    "Hi, we run a small chili-salt seasoning workshop in Nantou and need a benchtop doser that slides a dosing cup under "
    "our hopper, opens a gate to fill pouches, and returns home. Each pouch needs 250 g of coarse chili-salt mix within "
    "±3 g. It must plug into a standard 110 V wall outlet (shared circuit, keep draw under 8 A), fit inside "
    "55 × 35 × 45 cm, weigh under 12 kg, and stay within NT$ 8,500. We have a scrapped car wiper motor and an old "
    "flatbed scanner on the shelf if any parts can be reused, though we know we will still need new switches and a "
    "load cell.")


def test_an_amp_limit_on_mains_with_no_rail_caps_the_wall_draw():
    from hardware_splicer.prompt_to_job import scope_prompt
    c = scope_prompt(CHILI_DOSER)["constraints"]
    assert c["max_load_w"]["value"] == 880.0  # 8 A x 110 V
    assert "load_a" not in c  # not a low-voltage rail's current
    # A named rail keeps the amp limit on that rail.
    c = scope_prompt("A 12 V adapter limited to 1.5 A; it plugs into a 110 V wall outlet.")["constraints"]
    assert c["max_load_w"]["value"] == 18.0


def test_dimensions_in_centimetres_are_read_in_millimetres():
    from hardware_splicer.prompt_to_job import scope_prompt
    assert scope_prompt(CHILI_DOSER)["constraints"]["max_dims_mm"]["value"] == [550.0, 450.0, 350.0]
    assert scope_prompt(TOFU_BATH)["constraints"]["max_dims_mm"]["value"] == [420.0, 320.0, 260.0]


def test_devices_the_client_has_are_offered_first():
    from hardware_splicer.prompt_to_job import scope_prompt
    scope = scope_prompt(CHILI_DOSER)
    donors = [d.get("device") for d in scope["salvage_donors"]]
    assert donors[:2] == ["flatbed-scanner", "car-wiper-window-motor"]
    assert all(d.get("owned") for d in scope["salvage_donors"][:2])
    # Filling pouches with salt is not a water valve.
    assert "solenoid_valve" not in scope["salvage_needs"] and "washing-machine-top-load" not in donors
    # A device only compared against is not owned.
    compared = scope_prompt("A box about the size of a microwave oven that holds a 12 V fan.")["salvage_donors"]
    assert not any(d.get("owned") for d in compared)


@needs_suite_tools
def test_a_mains_job_with_no_battery_scaffolds_a_reference_that_passes(tmp_path: Path):
    from hardware_splicer.prompt_to_job import scaffold_job
    r = scaffold_job(CHILI_DOSER, tmp_path / "job")
    assert r["mutation_check"]["reference_passed"], r["mutation_check"]["reference_failures"]
    assert r["ok"]


SOLAR_FEEDER = (
    "I want a motor-driven feeder that runs 4 times a day for 25 seconds each time. It needs to survive 4 cloudy "
    "days in a row on its battery and a small solar panel."
)


def test_sunless_days_set_the_battery_runtime_and_feed_seconds_do_not():
    from hardware_splicer.prompt_to_job import scope_prompt
    c = scope_prompt(SOLAR_FEEDER)["constraints"]
    assert c["min_runtime_h"] == {"value": 96.0, "source": "prompt (sunless days x 24 h)"}
    for text in ("Battery must last 3 days without sun.", "It has to ride out 2 days of rain on the battery."):
        assert scope_prompt(text)["constraints"]["min_runtime_h"]["value"] in (72.0, 48.0)
    # an hours figure still reads as before when no sunless days are named
    assert scope_prompt("A handheld battery lamp for 6 hours.")["constraints"]["min_runtime_h"]["value"] == 6.0


def test_the_plain_result_says_what_happened_and_what_a_pass_does_not_cover():
    scaffold = {"ok": True, "job_dir": "/j", "function_checks": {
        "class": "heated_mass", "cannot": [], "not_checked": [{"quote": "log each door opening", "why": "not simulated"}]}}
    passed = ptj.plain_result({"ok": True, "scaffold": scaffold, "loop": {
        "ok": True, "summary": "passes after 6 turn(s)", "review": {"blocking": 2}}})
    assert "PASS: passes after 6 turn(s)" in passed and '"log each door opening" (not simulated)' in passed
    assert "does not mean the parts fit" in passed and "2 blocking claim(s)" in passed and "not part of the verdict" in passed
    failed = ptj.plain_result({"ok": False, "scaffold": scaffold, "loop": {
        "ok": False, "summary": "not passing after 10 turn(s)", "result": {"failures": ["hold: 71.2 C, wanted 65"]}}})
    assert "NOT PASSING" in failed and "hold: 71.2 C, wanted 65" in failed and "does not mean" not in failed
    stopped = ptj.plain_result({"ok": False, "stage": "request_cannot_be_met", "cannot": ["hold 25 C in a 26 C room"],
                                "scaffold": scaffold})
    assert "STOPPED before any design" in stopped and "hold 25 C in a 26 C room" in stopped
    assert "add --second-reader" in ptj.plain_result({"ok": True, "job_dir": "/j", "function_checks": None})


def test_hs_request_is_an_installed_command_and_its_help_states_the_limits(capsys):
    import tomllib
    scripts = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["hs-request"] == "hardware_splicer.prompt_to_job:main"
    with pytest.raises(SystemExit):
        ptj.main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "Nothing was built" in out and "your own sign-ins" in out


BENCH = ("A test box that takes 12 V from an old laptop or router adapter, so there is no mains wiring inside. "
         "A second mode puts a load on an old charger or battery I plug in.")


def test_a_battery_the_machine_tests_is_not_the_one_it_runs_from():
    c = ptj.scope_prompt(BENCH)["constraints"]
    assert "min_runtime_h" not in c and "mains_v" not in c and c["rail_v"]["value"] == 12.0


@pytest.mark.parametrize("text", [
    "A battery lamp for the shed.", "A portable tester that runs from a 12 V adapter or its battery.", "A handheld meter powered by an 18650, charged from a 5 V adapter.",
    "A router box that runs from a 12 V adapter, with a battery for power cuts."])
def test_a_machine_with_a_battery_of_its_own_is_still_held_to_a_runtime(text):
    assert ptj.scope_prompt(text)["constraints"]["min_runtime_h"] == {"value": 2.0, "source": "default"}


XIAOMI = ("A small box that runs a Xiaomi 11 Lite 5G without its battery, from a 12 V adapter, so I can test phones on my bench: 4.0 V up to 3 A at the battery connector, "
          "the right resistors on the small pins, a fuse, a switch and a light that shows it is on.")


def test_a_box_that_stands_in_for_a_battery_is_asked_what_fits_its_adapter():
    scope = ptj.scope_prompt(XIAOMI)
    assert "min_runtime_h" not in scope["constraints"] and scope["constraints"]["supply"]["value"] == "adapter"
    brief = ptj._render_brief(scope, "Box")
    assert "Battery Runtime" not in brief and "The adapter carries it" in brief
    assert "supply" not in ptj.scope_prompt("A portable tester that runs from a 12 V adapter or its battery.")["constraints"]
    assert "supply" not in ptj.scope_prompt("A battery lamp for the shed.")["constraints"]


@needs_suite_tools
@pytest.mark.parametrize("text", [XIAOMI, "A battery lamp for the shed, 5 V."])
def test_the_suite_refuses_power_that_nothing_in_the_list_gives(tmp_path, text):
    out = ptj.scaffold_job(text, tmp_path / "job")
    assert out["ok"], out
    assert next(m for m in out["mutation_check"]["mutants"] if m["fault"] == "power_from_nowhere")["caught"]


def test_mains_is_read_where_it_is_the_supply():
    assert ptj.scope_prompt("A pump timer that runs on mains.")["constraints"]["mains_v"]["value"] == 110.0


def test_an_old_job_loses_only_what_hs_had_assumed(tmp_path):
    spec = ptj.scope_prompt(BENCH)
    spec["constraints"].update(mains_v={"value": 110.0, "source": "default (Taiwan mains)"}, min_runtime_h={"value": 2.0, "source": "default"})
    for kept in (False, True):
        if kept:
            spec["constraints"]["min_runtime_h"] = {"value": 3.0, "source": "second reading"}
        (tmp_path / "job_spec.json").write_text(json.dumps(spec))
        (tmp_path / "acceptance.py").write_text("")
        assert ptj.refresh_suite(tmp_path)
        assert ("min_runtime_h" in json.loads((tmp_path / "job_spec.json").read_text())["constraints"]) == kept
