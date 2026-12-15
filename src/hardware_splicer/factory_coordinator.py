"""Multi-station salvage factory coordinator linking Station 1 (Seed Home Lab) and Station 2 (Multi-Tool Fabricator).

Coordinates discrete power-bay, dock-interlock, watchdog, thermal, and E-stop state across simulated stations
and exposes the 5-station factory manifest with strict status boundaries (Stations 3-5 marked ``planned``).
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
        "planned_status": "planned",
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
    "Stations 1 and 2 have recorded simavr/ngspice checks in software; physical builds are not assembled yet, "
    "and Stations 3-5 are planned contracts rather than simulated designs."
)


def _load_machine(root: Path, slug: str) -> dict[str, Any]:
    path = root / "projects" / "make-it-work" / slug / "design" / "machine.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _bay3_fuse_limit_a(root: Path, s1: dict[str, Any]) -> float:
    """Infer Station 1 Bay 3 fuse current limit from its netlist / BOM."""
    cir_path = root / "projects" / "make-it-work" / "seed-homelab" / "design" / "electrical" / "homelab.cir"
    if cir_path.is_file():
        for line in cir_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0].upper() == "XFUSE_B3" and parts[-1].upper().startswith("FUSE_"):
                tag = parts[-1].upper().removeprefix("FUSE_").rstrip("A")
                if tag.isdigit():
                    return float(tag)
    for line in s1.get("bom") or []:
        models = line.get("model") or []
        if any(str(m).upper() == "FUSE_3A" for m in ([models] if isinstance(models, str) else models)):
            return 3.0
    return 0.0


def validate_dock_link(root: Path | None = None) -> dict[str, Any]:
    """Check electrical and safety-interlock compatibility between Station 1 Bay 3 and Station 2."""
    repo = (root or repo_root()).resolve()
    s1 = _load_machine(repo, "seed-homelab")
    s2 = _load_machine(repo, "salvage-fabricator")
    failures: list[str] = []
    checks: list[str] = []

    if not s1 or not s2:
        missing = [slug for slug, data in (("seed-homelab", s1), ("salvage-fabricator", s2)) if not data]
        return {"ok": False, "checks": checks, "failures": [f"missing machine.json for {', '.join(missing)}"]}

    dock = s2.get("dock") or {}
    if dock.get("upstream_station") != "seed-homelab":
        failures.append(f"unexpected upstream_station {dock.get('upstream_station')!r}")
    else:
        checks.append("Station 2 targets upstream Station 1 (seed-homelab)")

    if dock.get("upstream_bay") != 3:
        failures.append(f"Station 2 must dock on Bay 3 (got {dock.get('upstream_bay')!r})")
    else:
        checks.append("Station 2 docks on Station 1 Bay 3")

    supply_v = float(dock.get("supply_v") or 0.0)
    s1_models = {
        str(m).upper()
        for item in (s1.get("bom") or [])
        for m in ([item["model"]] if isinstance(item.get("model"), str) else (item.get("model") or []))
    }
    if supply_v != 24.0 or "PSU_24V_10A" not in s1_models:
        failures.append(f"24 V dock mismatch: dock supply_v={supply_v}, Station 1 24 V PSU present={'PSU_24V_10A' in s1_models}")
    else:
        checks.append("24.0 V rail matches Station 1 PSU_24V_10A on Bay 3")

    bay3_fuse_a = _bay3_fuse_limit_a(repo, s1)
    max_cur_a = float(dock.get("max_current_a") or 0.0)
    if max_cur_a <= 0.0 or bay3_fuse_a <= 0.0 or max_cur_a > bay3_fuse_a:
        failures.append(f"dock current {max_cur_a} A exceeds Station 1 Bay 3 fuse {bay3_fuse_a} A")
    else:
        checks.append(f"Dock max draw {max_cur_a:.1f} A fits inside Bay 3 {bay3_fuse_a:.1f} A fuse")

    if dock.get("interlock_signal") != "safe_ok" or "safe_ok" not in (s1.get("controller") or {}):
        failures.append("missing shared hardwired safe_ok interlock across Stations 1 and 2")
    else:
        checks.append("Shared hardwired safe_ok interlock mapped on both controllers")

    return {"ok": not failures, "checks": checks, "failures": failures}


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


class FactoryCoordinator:
    """Discrete-step coordinator tying Station 1 (compute/power spine) and Station 2 (multi-tool fabricator)."""

    def __init__(self, root: Path | None = None):
        self.root = (root or repo_root()).resolve()
        self.s1 = Station1State()
        self.s2 = Station2State()
        self.events: list[str] = []
        self.handoffs: list[str] = []

    def _propagate_safety(self) -> None:
        self.s2.safe_ok = self.s1.safe_ok and self.s1.bays[2]
        if not self.s1.safe_ok:
            self.s1.bays = [False, False, False]
            self.s1.alarm = True
            self.s2.mot_on = False
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.fan_on = False
            self.s2.fault = "upstream_estop"
            self.events.append("cascade: Station 1 safe_ok dropped -> all bays & Station 2 halted")

    def run_recipe(self, recipe_name: str, *, inject_fault: str | None = None) -> dict[str, Any]:
        dock = validate_dock_link(self.root)
        if not dock["ok"]:
            return {"ok": False, "recipe": recipe_name, "failures": dock["failures"], "events": self.events, "handoffs": self.handoffs}

        if recipe_name not in ("print_bracket", "mill_pcb_blank"):
            return {"ok": False, "recipe": recipe_name, "failures": [f"unknown recipe {recipe_name!r}"], "events": self.events, "handoffs": self.handoffs}

        # Step 1: Energize Bay 1 (AI Linux host) and Bay 3 (24 V Station 2 dock)
        self.s1.bays[0] = True
        self.s1.bays[2] = True
        self._propagate_safety()
        self.events.append("station1: Bay 1 (host) and Bay 3 (24 V Station 2 dock) energized")

        # Step 2: Select mutually exclusive toolhead mode and home
        self.s2.mode = "PRINT" if recipe_name == "print_bracket" else "CNC"
        self.s2.homed = True
        if self.s2.mode == "PRINT":
            self.s2.heater_on = True
            self.s2.spindle_on = False
            self.s2.mot_on = True
            self.s2.fan_on = True
        else:
            self.s2.spindle_on = True
            self.s2.heater_on = False
            self.s2.mot_on = True
            self.s2.fan_on = True
        self.events.append(f"station2: homed in {self.s2.mode} mode and started {recipe_name}")

        # Optional cross-station fault cascade verification
        if inject_fault == "station1_estop":
            self.s1.safe_ok = False
            self._propagate_safety()
            # Releasing E-stop physically must keep latches OFF without explicit RESET
            self.s1.safe_ok = True
            self.s2.safe_ok = True
            self.events.append("estop: released without RESET -> outputs remain latched OFF")
        elif inject_fault == "station2_thermal_runaway":
            self.s2.fault = "thermal_runaway"
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.mot_on = False
            self.s2.fan_on = True
            self.s1.bays[2] = False
            self.s1.alarm = True
            self.s2.safe_ok = False
            self.events.append("cascade: Station 2 thermal_runaway -> Station 1 cut Bay 3 while keeping Bay 1 compute alive")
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
            self.events.append("cascade: host watchdog expired -> Station 1 shed Bay 2/3 & Station 2 halted while Bay 1 stayed ON")
        elif inject_fault is not None:
            return {"ok": False, "recipe": recipe_name, "failures": [f"unknown fault injection {inject_fault!r}"],
                    "events": self.events, "handoffs": self.handoffs}
        else:
            # Clean completion -> cool down and record physical handoffs where Stations 3-5 are still planned
            self.s2.heater_on = False
            self.s2.spindle_on = False
            self.s2.mot_on = False
            self.s1.bays[2] = False
            if recipe_name == "print_bracket":
                self.handoffs.append("Manual step (Station 4 planned): flex bed and remove printed bracket after nozzle < 45 C")
            else:
                self.handoffs.append("Manual step (Station 3/4 planned): vacuum FR4 fiberglass dust, swap V-bit, and transfer milled PCB to reflow bench")
            self.events.append(f"complete: {recipe_name} cooled down and de-energized Bay 3 cleanly")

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
            "events": list(self.events),
            "handoffs": list(self.handoffs),
        }


def factory_summary(root: Path | None = None) -> dict[str, Any]:
    """Summarize live software acceptance of Stations 1-2, dock compatibility, and planned Stations 3-5."""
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
