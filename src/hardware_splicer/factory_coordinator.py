"""Multi-station salvage factory coordinator linking Stations 1, 2, and 3.

Coordinates discrete power-bay, dock-interlock, watchdog, thermal, overcurrent, and E-stop state across
simulated stations (Seed Home Lab, Multi-Tool Fabricator, Electronics Reflow & Automated Test Bench) and
exposes the 5-station factory manifest with strict status boundaries (Stations 4-5 marked ``planned``).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import bench_jobs
from .state_paths import repo_root

FACTORY_STATIONS: tuple[dict[str, Any], ...] = (
    {
        "station": 1,
        "slug": "seed-homelab",
        "title": "Seed Home Lab",
        "role": "power_compute_safety_spine",
        "planned_status": None,
    },
    {
        "station": 2,
        "slug": "salvage-fabricator",
        "title": "Salvaged Multi-Tool Fabricator",
        "role": "multi_tool_fabrication",
        "planned_status": None,
    },
    {
        "station": 3,
        "slug": "electronics-test-bench",
        "title": "Electronics Reflow & Automated Test Bench",
        "role": "reflow_and_automated_test",
        "planned_status": None,
    },
    {
        "station": 4,
        "slug": "vision-assembly-cell",
        "title": "Salvaged Vision Arm & Modular Assembly Cell",
        "role": "vision_pick_and_modular_assembly",
        "planned_status": "planned",
    },
    {
        "station": 5,
        "slug": "heavy-fab-rig",
        "title": "Heavy Structural CNC & Environmental Stress Rig",
        "role": "structural_cnc_and_stress_test",
        "planned_status": "planned",
    },
)

CLAIM_BOUNDARY = (
    "Stations 1-3 have recorded simavr/ngspice checks in software; physical builds are not assembled yet, "
    "and Stations 4-5 are planned contracts rather than simulated designs."
)


def _load_machine(root: Path, slug: str) -> dict[str, Any]:
    path = root / "projects" / "make-it-work" / slug / "design" / "machine.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _bay_fuse_limit_a(root: Path, s1: dict[str, Any], instance_name: str) -> float:
    """Infer a Station 1 bay's fuse limit from its SPICE netlist / BOM."""
    cir_path = root / "projects" / "make-it-work" / "seed-homelab" / "design" / "electrical" / "homelab.cir"
    if cir_path.is_file():
        for line in cir_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0].upper() == instance_name.upper() and parts[-1].upper().startswith("FUSE_"):
                tag = parts[-1].upper().removeprefix("FUSE_").rstrip("A")
                if tag.isdigit():
                    return float(tag)
    for line in s1.get("bom") or []:
        models = line.get("model") or []
        if any(str(m).upper() == "FUSE_3A" for m in ([models] if isinstance(models, str) else models)):
            return 3.0
    return 0.0


def _check_bay_dock(
    repo: Path,
    s1: dict[str, Any],
    s1_models: set[str],
    slug: str,
    expected_bay: int,
    expected_v: float,
    psu_model: str,
    fuse_ref: str,
) -> dict[str, Any]:
    m = _load_machine(repo, slug)
    checks: list[str] = []
    failures: list[str] = []
    if not m:
        return {"ok": False, "checks": checks, "failures": [f"missing machine.json for {slug}"]}

    dock = m.get("dock") or {}
    if dock.get("upstream_station") != "seed-homelab":
        failures.append(f"{slug}: unexpected upstream_station {dock.get('upstream_station')!r}")
    else:
        checks.append(f"{slug} targets upstream Station 1 (seed-homelab)")

    if dock.get("upstream_bay") != expected_bay:
        failures.append(f"{slug}: must dock on Bay {expected_bay} (got {dock.get('upstream_bay')!r})")
    else:
        checks.append(f"{slug} docks on Station 1 Bay {expected_bay}")

    supply_v = float(dock.get("supply_v") or 0.0)
    if supply_v != expected_v or psu_model not in s1_models:
        failures.append(f"{slug}: {expected_v:g} V dock mismatch (supply_v={supply_v}, {psu_model} present={psu_model in s1_models})")
    else:
        checks.append(f"{slug} {expected_v:.1f} V rail matches Station 1 {psu_model} on Bay {expected_bay}")

    fuse_a = _bay_fuse_limit_a(repo, s1, fuse_ref)
    max_cur_a = float(dock.get("max_current_a") or 0.0)
    if max_cur_a <= 0.0 or fuse_a <= 0.0 or max_cur_a > fuse_a:
        failures.append(f"{slug}: dock current {max_cur_a} A exceeds Station 1 Bay {expected_bay} fuse {fuse_a} A")
    else:
        checks.append(f"{slug} max draw {max_cur_a:.1f} A fits inside Bay {expected_bay} {fuse_a:.1f} A fuse")

    if dock.get("interlock_signal") != "safe_ok" or "safe_ok" not in (s1.get("controller") or {}):
        failures.append(f"{slug}: missing shared hardwired safe_ok interlock")
    else:
        checks.append(f"{slug} shares hardwired safe_ok interlock with Station 1")

    return {"ok": not failures, "checks": checks, "failures": failures}


def validate_dock_link(root: Path | None = None) -> dict[str, Any]:
    """Check electrical and safety-interlock compatibility for Station 2 (Bay 3) and Station 3 (Bay 2)."""
    repo = (root or repo_root()).resolve()
    s1 = _load_machine(repo, "seed-homelab")
    if not s1:
        return {"ok": False, "checks": [], "failures": ["missing machine.json for seed-homelab"], "links": {}}

    s1_models = {
        str(m).upper()
        for item in (s1.get("bom") or [])
        for m in ([item["model"]] if isinstance(item.get("model"), str) else (item.get("model") or []))
    }
    bay3 = _check_bay_dock(repo, s1, s1_models, "salvage-fabricator", 3, 24.0, "PSU_24V_10A", "XFUSE_B3")
    bay2 = _check_bay_dock(repo, s1, s1_models, "electronics-test-bench", 2, 12.0, "PSU_12V_50A", "XFUSE_B2")
    checks = bay3["checks"] + bay2["checks"]
    failures = bay3["failures"] + bay2["failures"]
    return {
        "ok": not failures,
        "checks": checks,
        "failures": failures,
        "links": {"bay3_fabricator": bay3, "bay2_testbench": bay2},
    }


@dataclass
class Station1State:
    bays: list[bool] = field(default_factory=lambda: [False, False, False])
    safe_ok: bool = True
    alarm: bool = False
    watchdog_fault: bool = False


@dataclass
class Station2State:
    mode: str = "PRINT"
    homed: bool = False
    mot_on: bool = False
    heater_on: bool = False
    spindle_on: bool = False
    fan_on: bool = False
    safe_ok: bool = True
    fault: str | None = None


@dataclass
class Station3State:
    mode: str = "TEST"
    heater_on: bool = False
    dut_on: bool = False
    load_on: bool = False
    cool_on: bool = False
    safe_ok: bool = True
    last_grade: str | None = None
    fault: str | None = None


class FactoryCoordinator:
    """Discrete-step coordinator tying Station 1 (power/compute), Station 2 (fabricator), and Station 3 (reflow/test)."""

    def __init__(self, root: Path | None = None):
        self.root = (root or repo_root()).resolve()
        self.s1 = Station1State()
        self.s2 = Station2State()
        self.s3 = Station3State()
        self.events: list[str] = []
        self.handoffs: list[str] = []

    def _propagate_safety(self) -> None:
        self.s2.safe_ok = self.s1.safe_ok and self.s1.bays[2]
        self.s3.safe_ok = self.s1.safe_ok and self.s1.bays[1]
        if not self.s1.safe_ok:
            self.s1.bays = [False, False, False]
            self.s1.alarm = True
            self.s2.mot_on = False
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.fan_on = False
            self.s2.fault = "upstream_estop"
            self.s3.heater_on = False
            self.s3.dut_on = False
            self.s3.load_on = False
            self.s3.cool_on = False
            self.s3.fault = "upstream_estop"
            self.events.append("cascade: Station 1 safe_ok dropped -> all bays, Station 2, and Station 3 halted")

    def run_recipe(self, recipe_name: str, *, inject_fault: str | None = None) -> dict[str, Any]:
        dock = validate_dock_link(self.root)
        if not dock["ok"]:
            return {
                "ok": False,
                "recipe": recipe_name,
                "failures": dock["failures"],
                "events": self.events,
                "handoffs": self.handoffs,
            }

        valid_recipes = ("print_bracket", "mill_pcb_blank", "build_and_test_pcb", "grade_salvage_part")
        if recipe_name not in valid_recipes:
            return {
                "ok": False,
                "recipe": recipe_name,
                "failures": [f"unknown recipe {recipe_name!r}"],
                "events": self.events,
                "handoffs": self.handoffs,
            }

        # Step 1: Energize Bay 1 (AI Linux host)
        self.s1.bays[0] = True
        if recipe_name in ("print_bracket", "mill_pcb_blank", "build_and_test_pcb"):
            self.s1.bays[2] = True
            self._propagate_safety()
            self.s2.mode = "PRINT" if recipe_name == "print_bracket" else "CNC"
            self.s2.homed = True
            self.s2.heater_on = self.s2.mode == "PRINT"
            self.s2.spindle_on = self.s2.mode == "CNC"
            self.s2.mot_on = True
            self.s2.fan_on = True
            self.events.append(f"station1+2: Bay 1 & Bay 3 active, Station 2 started {recipe_name} in {self.s2.mode} mode")
        else:
            self.s1.bays[1] = True
            self._propagate_safety()
            self.s3.mode = "TEST"
            self.s3.heater_on = False
            self.s3.dut_on = True
            self.s3.load_on = True
            self.s3.cool_on = True
            self.events.append("station1+3: Bay 1 & Bay 2 active, Station 3 energized salvage DUT under load")

        # Optional cross-station fault injections
        if inject_fault == "station1_estop":
            self.s1.safe_ok = False
            self._propagate_safety()
            self.s1.safe_ok = True
            self.s2.safe_ok = True
            self.s3.safe_ok = True
            self.events.append("estop: released without RESET -> all station outputs remain latched OFF")
        elif inject_fault == "station2_thermal_runaway":
            self.s2.fault = "thermal_runaway"
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.mot_on = False
            self.s2.fan_on = True
            self.s1.bays[2] = False
            self.s1.alarm = True
            self.s2.safe_ok = False
            self.events.append("cascade: Station 2 thermal_runaway -> cut Bay 3 while keeping Bay 1 compute alive")
        elif inject_fault == "station3_dut_short":
            self.s3.fault = "dut_overcurrent"
            self.s3.dut_on = False
            self.s3.load_on = False
            self.s3.heater_on = False
            self.s3.last_grade = "FAIL_OVERCURRENT"
            self.s1.bays[1] = False
            self.s1.alarm = True
            self.s3.safe_ok = False
            self.events.append("cascade: Station 3 DUT overcurrent -> cut Bay 2 while keeping Bay 1 compute alive")
        elif inject_fault == "host_watchdog_timeout":
            self.s1.watchdog_fault = True
            self.s1.bays[1] = False
            self.s1.bays[2] = False
            self.s1.alarm = True
            self.s2.fault = "watchdog_timeout"
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.mot_on = False
            self.s2.fan_on = True
            self.s2.safe_ok = False
            self.s3.fault = "watchdog_timeout"
            self.s3.heater_on = False
            self.s3.dut_on = False
            self.s3.load_on = False
            self.s3.cool_on = True
            self.s3.safe_ok = False
            self.events.append("cascade: host watchdog expired -> shed Bay 2/3 & halted Stations 2/3 while Bay 1 stayed ON")
        elif inject_fault is not None:
            return {
                "ok": False,
                "recipe": recipe_name,
                "failures": [f"unknown fault injection {inject_fault!r}"],
                "events": self.events,
                "handoffs": self.handoffs,
            }
        else:
            # Clean completion path across the active pipeline
            if recipe_name == "print_bracket":
                self.s2.heater_on = False
                self.s2.mot_on = False
                self.s1.bays[2] = False
                self.handoffs.append("Manual step (Station 4 planned): flex bed and remove printed bracket once cooled")
            elif recipe_name == "mill_pcb_blank":
                self.s2.spindle_on = False
                self.s2.mot_on = False
                self.s1.bays[2] = False
                self.handoffs.append("Manual step (Station 4 planned): vacuum FR4 dust and transfer milled PCB to Station 3")
            elif recipe_name == "build_and_test_pcb":
                # Station 2 finish -> handoff to Station 3 toaster reflow + pogo grading
                self.s2.spindle_on = False
                self.s2.mot_on = False
                self.s1.bays[2] = False
                self.handoffs.append(
                    "Manual step (Station 4 planned): transfer milled PCB from Station 2 to Station 3 stencil/pogo fixture"
                )
                self.s1.bays[1] = True
                self._propagate_safety()
                self.s3.mode = "REFLOW"
                self.s3.heater_on = False  # soak finished & cooled < 60 C
                self.s3.cool_on = False
                self.s3.mode = "TEST"
                self.s3.dut_on = True
                self.s3.load_on = True
                self.s3.last_grade = "PASS"
                self.s3.dut_on = False
                self.s3.load_on = False
                self.s1.bays[1] = False
                self.events.append("station3: reflow ramp/soak complete, GRADE -> PASS, Bay 2 powered down")
            else:
                self.s3.last_grade = "PASS"
                self.s3.dut_on = False
                self.s3.load_on = False
                self.s3.cool_on = False
                self.s1.bays[1] = False
                self.handoffs.append("Manual step (Station 4 planned): bin graded salvage donor module into tested stock")
            self.events.append(f"complete: {recipe_name} finished safely")

        return {
            "ok": True,
            "recipe": recipe_name,
            "inject_fault": inject_fault,
            "station1": {
                "bay1_compute": self.s1.bays[0],
                "bay2_dut": self.s1.bays[1],
                "bay3_dock_24v": self.s1.bays[2],
                "safe_ok": self.s1.safe_ok,
                "alarm": self.s1.alarm,
                "watchdog_fault": self.s1.watchdog_fault,
            },
            "station2": {
                "mode": self.s2.mode,
                "homed": self.s2.homed,
                "mot_on": self.s2.mot_on,
                "heater_on": self.s2.heater_on,
                "spindle_on": self.s2.spindle_on,
                "fan_on": self.s2.fan_on,
                "safe_ok": self.s2.safe_ok,
                "fault": self.s2.fault,
            },
            "station3": {
                "mode": self.s3.mode,
                "heater_on": self.s3.heater_on,
                "dut_on": self.s3.dut_on,
                "load_on": self.s3.load_on,
                "cool_on": self.s3.cool_on,
                "safe_ok": self.s3.safe_ok,
                "last_grade": self.s3.last_grade,
                "fault": self.s3.fault,
            },
            "events": list(self.events),
            "handoffs": list(self.handoffs),
        }


def factory_summary(root: Path | None = None) -> dict[str, Any]:
    """Summarize live software acceptance of Stations 1-3, dock links, and planned Stations 4-5."""
    repo = (root or repo_root()).resolve()
    try:
        tracked = {j["name"]: j for j in bench_jobs.jobs(repo).get("jobs", [])}
    except Exception:
        tracked = {}

    stations: list[dict[str, Any]] = []
    for entry in FACTORY_STATIONS:
        slug = entry["slug"]
        if entry["planned_status"] is not None:
            stations.append({
                "station": entry["station"],
                "slug": slug,
                "title": entry["title"],
                "role": entry["role"],
                "status": entry["planned_status"],
                "ok": False,
                "quote_ntd": None,
            })
        else:
            rec = tracked.get(slug) or {}
            stations.append({
                "station": entry["station"],
                "slug": slug,
                "title": entry["title"],
                "role": entry["role"],
                "status": "simulated_pass" if rec.get("ok") else "pending",
                "ok": bool(rec.get("ok")),
                "quote_ntd": rec.get("quote_ntd"),
            })

    return {
        "stations": stations,
        "dock": validate_dock_link(repo),
        "simulated_stations": sum(1 for s in stations if s["ok"]),
        "total_stations": len(stations),
        "claim_boundary": CLAIM_BOUNDARY,
    }
