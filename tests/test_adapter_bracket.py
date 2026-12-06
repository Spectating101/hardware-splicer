"""Adapter bracket generator: hole checks, keepout collision, basis handling, angle form, CLI, and CAD build."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hardware_splicer.adapter_bracket import SCHEMA, SCREWS, SOURCES, build, design, main
from hardware_splicer.digital_project import native_python

ROOT = Path(__file__).resolve().parents[1]


def _fan_to_shelf_spec(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "form": "plate",
        "side_a": {
            "holes": [[0.0, 0.0], [71.5, 0.0], [71.5, 71.5], [0.0, 71.5]],
            "screw": "M4",
            "keepout": [80.0, 80.0],
        },
        "side_b": {
            "holes": [[0.0, 0.0], [0.0, 30.0]],
            "screw": "M3",
        },
    }
    spec.update(overrides)
    return spec


def _check_map(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in result["checks"]}


def test_fan_to_shelf_plate_passes_geometry_checks_and_reports_clearances() -> None:
    res = design(_fan_to_shelf_spec())
    assert res["schema"] == SCHEMA
    assert res["form"] == "plate"
    checks = _check_map(res)

    assert checks["hole_edge_distance"]["status"] == "pass"
    assert checks["hole_web"]["status"] == "pass"
    assert checks["pattern_collision"]["status"] == "pass"
    assert checks["bed_fit"]["status"] == "pass"
    assert checks["min_thickness"]["status"] == "pass"
    assert checks["bending_stress"]["status"] == "unknown"

    assert res["holes"]["side_a"]["clearance_mm"] == 4.5
    assert res["holes"]["side_b"]["clearance_mm"] == 3.4
    assert len(res["holes"]["side_a"]["positions_mm"]) == 4
    assert len(res["holes"]["side_b"]["positions_mm"]) == 2
    assert res["outline_mm"]["thickness_mm"] == 4.0
    assert res["outline_mm"]["width_mm"] > 80.0
    assert res["outline_mm"]["height_mm"] == pytest.approx(89.5, abs=0.01)
    assert "iso_273" in SOURCES and "iso_273" in res["sources"]

    # Defaults are echoed. A defaulted design choice is not an assumption about the world; a defaulted bed is.
    for name in ("bed_mm", "material", "offset_mm", "thickness_mm"):
        assert res["inputs"][name]["basis"] == "default"
    assert res["assumed_inputs"] == ["bed_mm"]

    # Required not_checked disclosures are always present.
    joined = " ".join(res["not_checked"]).lower()
    assert "pull-out" in joined or "thread" in joined
    assert "layer-direction" in joined
    assert "vibration" in joined and "fatigue" in joined
    assert "thermal softening" in joined
    assert "printed" in joined and "loaded" in joined


def test_iso_273_medium_clearance_diameters_all_sizes() -> None:
    expected = {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5}
    for screw, dia in expected.items():
        assert SCREWS[screw]["clearance_mm"] == dia
        res = design(
            {
                "form": "plate",
                "side_a": {"holes": [[0.0, 0.0]], "screw": screw},
                "side_b": {"holes": [[0.0, 0.0]], "screw": "M3"},
            }
        )
        assert res["holes"]["side_a"]["clearance_mm"] == dia


def test_overlapping_patterns_fail_collision_check() -> None:
    # Direct hole overlap: side B holes land on side A's top two holes.
    direct = design(
        {
            "form": "plate",
            "side_a": {"holes": [[0.0, 0.0], [71.5, 0.0], [71.5, 71.5], [0.0, 71.5]], "screw": "M4"},
            "side_b": {"holes": [[0.0, 0.0], [71.5, 0.0]], "screw": "M3"},
            "offset_mm": [0.0, 35.75],
        }
    )
    assert _check_map(direct)["pattern_collision"]["status"] == "fail"
    assert direct["verdict"] == "fail"

    # Keepout overlap: holes do not touch, but side B's screw heads sit under the 80 mm fan keepout.
    under_keepout = design(_fan_to_shelf_spec(offset_mm=[0.0, 0.0]))
    checks = _check_map(under_keepout)
    assert checks["hole_web"]["status"] == "pass"
    assert checks["pattern_collision"]["status"] == "fail"
    assert "keepout" in checks["pattern_collision"]["detail"]
    assert under_keepout["verdict"] == "fail"


def test_assumed_hole_pitch_makes_verdict_unknown_not_pass() -> None:
    measured_spec = {
        "form": "plate",
        "side_a": {
            "holes": [
                [{"value": 0.0, "basis": "measured"}, {"value": 0.0, "basis": "measured"}],
                [{"value": 71.5, "basis": "measured"}, {"value": 0.0, "basis": "measured"}],
                [{"value": 71.5, "basis": "measured"}, {"value": 71.5, "basis": "measured"}],
                [{"value": 0.0, "basis": "measured"}, {"value": 71.5, "basis": "measured"}],
            ],
            "screw": "M4",
            "keepout": {"value": [80.0, 80.0], "basis": "datasheet"},
        },
        "side_b": {
            "holes": [[0.0, 0.0], [0.0, 30.0]],
            "screw": "M3",
        },
        "offset_mm": [50.0, 0.0],
        "thickness_mm": 4.0,
        "material": "PLA",
        "bed_mm": [220.0, 220.0],
        "load_n": {"value": 5.0, "basis": "measured"},
        "lever_mm": {"value": 50.0, "basis": "measured"},
        "allowable_mpa": {"value": 7.0, "basis": "datasheet"},
    }
    passing = design(measured_spec)
    assert passing["assumed_inputs"] == []
    assert passing["inputs"]["side_a.holes"]["basis"] == "measured"
    assert passing["inputs"]["side_a.keepout"]["basis"] == "datasheet"
    assert all(c["status"] == "pass" for c in passing["checks"])
    assert passing["verdict"] == "pass"

    assumed_spec = json.loads(json.dumps(measured_spec))
    assumed_spec["side_a"]["holes"][1][0]["basis"] = "assumed"
    unknown = design(assumed_spec)
    assert all(c["status"] == "pass" for c in unknown["checks"])
    assert "side_a.holes" in unknown["assumed_inputs"]
    assert unknown["inputs"]["side_a.holes"]["basis"] == "assumed"
    assert unknown["verdict"] == "unknown"


def test_thin_bracket_fails_thickness_check() -> None:
    res = design(_fan_to_shelf_spec(thickness_mm=1.5))
    checks = _check_map(res)
    assert checks["min_thickness"]["status"] == "fail"
    assert "2.4" in checks["min_thickness"]["detail"]
    assert res["verdict"] == "fail"


def test_oversized_bracket_fails_bed_fit() -> None:
    res = design(
        {
            "form": "plate",
            "side_a": {"holes": [[0.0, 0.0], [240.0, 0.0]], "screw": "M4"},
            "side_b": {"holes": [[0.0, 0.0], [0.0, 30.0]], "screw": "M3"},
            "bed_mm": [220.0, 220.0],
        }
    )
    checks = _check_map(res)
    assert checks["bed_fit"]["status"] == "fail"
    assert res["verdict"] == "fail"


def test_strength_check_without_load_and_with_load() -> None:
    no_load = design(
        _fan_to_shelf_spec(material="PLA", thickness_mm=4.0, offset_mm=[50.0, 0.0], bed_mm=[220.0, 220.0])
    )
    s_no_load = _check_map(no_load)["bending_stress"]
    assert s_no_load["status"] == "unknown"
    assert "no load was declared" in s_no_load["detail"]
    assert no_load["verdict"] == "unknown"

    # An excessive cantilever load fails against the allowable the caller supplied.
    overloaded = design(
        _fan_to_shelf_spec(
            material="PLA",
            allowable_mpa=7.0,
            thickness_mm=4.0,
            offset_mm=[50.0, 0.0],
            bed_mm=[220.0, 220.0],
            load_n=100.0,
            lever_mm=80.0,
        )
    )
    assert _check_map(overloaded)["bending_stress"]["status"] == "fail"
    assert overloaded["verdict"] == "fail"

    # No material carries a built-in strength figure: without allowable_mpa the check stays unknown.
    petg_loaded = design(
        _fan_to_shelf_spec(
            material="PETG",
            thickness_mm=4.0,
            offset_mm=[50.0, 0.0],
            bed_mm=[220.0, 220.0],
            load_n=5.0,
            lever_mm=50.0,
        )
    )
    s_petg = _check_map(petg_loaded)["bending_stress"]
    assert s_petg["status"] == "unknown"
    assert "strength figure for the print is needed" in s_petg["detail"]
    assert petg_loaded["verdict"] == "unknown"


@pytest.mark.parametrize(
    "bad_spec",
    [
        _fan_to_shelf_spec(form="channel"),
        _fan_to_shelf_spec(material="NYLON"),
        _fan_to_shelf_spec(side_a={"holes": [[0.0, 0.0]], "screw": "M6"}),
        _fan_to_shelf_spec(side_a={"holes": [], "screw": "M3"}),
        _fan_to_shelf_spec(side_a={"holes": [[float(i * 10), 0.0] for i in range(13)], "screw": "M3"}),
        _fan_to_shelf_spec(side_a={"holes": [[float("nan"), 0.0]], "screw": "M3"}),
        _fan_to_shelf_spec(side_b={"holes": [[float("inf"), 0.0]], "screw": "M3"}),
        _fan_to_shelf_spec(thickness_mm=0.0),
        _fan_to_shelf_spec(thickness_mm=float("nan")),
        _fan_to_shelf_spec(thickness_mm=True),
        _fan_to_shelf_spec(thickness_mm={"value": 4.0, "basis": "guessed"}),
        _fan_to_shelf_spec(load_n=-5.0),
    ],
)
def test_invalid_inputs_raise_value_error(bad_spec: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        design(bad_spec)


def test_angle_form_reports_two_legs_and_fillet() -> None:
    res = design(
        {
            "form": "angle",
            "side_a": {
                "holes": [[0.0, 0.0], [71.5, 0.0], [71.5, 71.5], [0.0, 71.5]],
                "screw": "M4",
            },
            "side_b": {
                "holes": [[0.0, 0.0], [30.0, 0.0]],
                "screw": "M3",
            },
            "thickness_mm": 4.0,
            "material": "PLA",
            "bed_mm": [220.0, 220.0],
            "load_n": 5.0,
            "lever_mm": 30.0,
            "allowable_mpa": 7.0,
        }
    )
    assert res["form"] == "angle"
    outline = res["outline_mm"]
    assert outline["base_leg_mm"] == pytest.approx(97.5, abs=0.01)
    assert outline["upright_leg_mm"] == pytest.approx(21.6, abs=0.01)
    assert outline["fillet_radius_mm"] == 4.0
    assert res["holes"]["side_a"]["face"] == "base_leg"
    assert res["holes"]["side_b"]["face"] == "upright_leg"

    checks = _check_map(res)
    assert checks["angle_fillet"]["status"] == "pass"
    assert "4 mm" in checks["angle_fillet"]["detail"]
    assert res["verdict"] == "pass"


def test_build_refuses_failed_design(tmp_path: Path) -> None:
    failed = design(_fan_to_shelf_spec(thickness_mm=1.5))
    assert failed["verdict"] == "fail"
    with pytest.raises(ValueError, match="refusing to build failed"):
        build(failed, tmp_path)


def test_cli_writes_design_json_and_prints_one_summary_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec_path = tmp_path / "spec.json"
    out_dir = tmp_path / "out"
    spec_path.write_text(json.dumps(_fan_to_shelf_spec()), encoding="utf-8")

    rc = main(["--spec", str(spec_path), "--out", str(out_dir)])
    assert rc == 0
    written = json.loads((out_dir / "design.json").read_text(encoding="utf-8"))
    assert written["schema"] == SCHEMA
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(lines) == 1
    printed = json.loads(lines[0])
    assert "plate" in printed["summary"] and "verdict" in printed["summary"]
    assert printed["problems"] == [] and "printed or loaded" in printed["claim_boundary"]
    assert written["summary"] == printed["summary"]


def test_cadquery_build_exports_step_and_stl(tmp_path: Path) -> None:
    python = native_python()
    if subprocess.run([python, "-c", "import cadquery"], capture_output=True).returncode:
        pytest.skip("native CAD interpreter lacks cadquery")

    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    for name, spec in (
        ("plate", _fan_to_shelf_spec()),
        (
            "angle",
            {
                "form": "angle",
                "side_a": {"holes": [[0.0, 0.0], [40.0, 0.0]], "screw": "M4"},
                "side_b": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"},
                "thickness_mm": 4.0,
            },
        ),
    ):
        case_dir = tmp_path / name
        case_dir.mkdir()
        spec_path = case_dir / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        run = subprocess.run(
            [
                python,
                "-m",
                "hardware_splicer.adapter_bracket",
                "--spec",
                str(spec_path),
                "--out",
                str(case_dir),
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=300,
            check=True,
        )
        assert len([line for line in run.stdout.splitlines() if line.strip()]) == 1
        assert (case_dir / "design.json").is_file()
        assert (case_dir / "bracket.step").stat().st_size > 0
        assert (case_dir / "bracket.stl").stat().st_size > 0


def _fan_with_opening(aperture_mm: Any = 76.0, **overrides: Any) -> dict[str, Any]:
    spec = _fan_to_shelf_spec(**overrides)
    spec["side_a"] = {**spec["side_a"], "aperture_mm": aperture_mm}
    return spec


def test_fan_aperture_is_cut_with_a_checked_rim() -> None:
    res = design(_fan_with_opening())
    rim = _check_map(res)["aperture_rim"]
    assert rim["status"] == "pass" and "side_a.aperture_mm" in rim["depends_on"]
    assert res["apertures"] == [{"side": "side_a", "diameter_mm": 76.0,
                                 "centre_mm": res["apertures"][0]["centre_mm"]}]
    # The opening sits on the fan pattern's centroid, which is the mean of the fan's hole positions.
    xs, ys = zip(*res["holes"]["side_a"]["positions_mm"])
    assert res["apertures"][0]["centre_mm"] == pytest.approx([sum(xs) / 4, sum(ys) / 4], abs=1e-3)
    assert "aperture_rim" not in _check_map(design(_fan_to_shelf_spec()))


def test_aperture_that_reaches_the_screw_holes_fails() -> None:
    res = design(_fan_with_opening(96.0))
    rim = _check_map(res)["aperture_rim"]
    assert rim["status"] == "fail" and "side_a[" in rim["detail"]
    assert res["verdict"] == "fail"


def test_plate_grows_to_leave_the_aperture_rim() -> None:
    small = {"form": "plate", "side_a": {"holes": [[0, 0], [10, 0]], "screw": "M3", "aperture_mm": 60.0},
             "side_b": {"holes": [[0, 0], [0, 10]], "screw": "M3"}, "offset_mm": [60.0, 0.0]}
    res = design(small)
    assert res["outline_mm"]["height_mm"] >= 60.0 + 2 * 3.4
    # The opening swallows side A's own holes here, which the rim check reports.
    assert _check_map(res)["aperture_rim"]["status"] == "fail"


def test_assumed_aperture_keeps_the_verdict_unknown() -> None:
    spec = _fan_with_opening({"value": 76.0, "basis": "assumed"}, load_n=1.0, lever_mm=10.0, allowable_mpa=7.0,
                             bed_mm=[220.0, 220.0])
    res = design(spec)
    assert all(c["status"] == "pass" for c in res["checks"])
    assert res["assumed_inputs"] == ["side_a.aperture_mm"] and res["verdict"] == "unknown"


def test_bending_uses_the_width_left_beside_the_aperture() -> None:
    base = dict(load_n=2.0, lever_mm=40.0, allowable_mpa=50.0, bed_mm=[220.0, 220.0])
    solid = _check_map(design(_fan_to_shelf_spec(**base)))["bending_stress"]["detail"]
    opened = _check_map(design(_fan_with_opening(**base)))["bending_stress"]["detail"]
    stress = lambda text: float(text.split("root bending stress ")[1].split(" MPa")[0])
    assert stress(opened) > 5 * stress(solid)


def test_assumed_allowable_does_not_give_a_pass() -> None:
    res = design(_fan_to_shelf_spec(load_n=1.0, lever_mm=10.0, bed_mm=[220.0, 220.0],
                                    allowable_mpa={"value": 20.0, "basis": "assumed"}))
    assert _check_map(res)["bending_stress"]["status"] == "pass"
    assert "allowable_mpa" in res["assumed_inputs"] and res["verdict"] == "unknown"


def test_aperture_is_refused_on_an_angle_bracket_and_keepout_there_is_unknown() -> None:
    angle = {"form": "angle", "side_a": {"holes": [[0, 0], [40, 0]], "screw": "M4"},
             "side_b": {"holes": [[0, 0], [30, 0]], "screw": "M3"}}
    with pytest.raises(ValueError, match="plate form only"):
        design({**angle, "side_a": {**angle["side_a"], "aperture_mm": 20.0}})
    res = design({**angle, "side_a": {**angle["side_a"], "keepout": [60.0, 60.0]}})
    assert _check_map(res)["pattern_collision"]["status"] == "unknown" and res["verdict"] == "unknown"


def test_toolbelt_writes_the_bracket_to_the_project_and_reports_what_to_measure(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb

    python = native_python()
    if subprocess.run([python, "-c", "import cadquery"], capture_output=True).returncode:
        pytest.skip("native CAD interpreter lacks cadquery")
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))
    pid = tb.call("hs_project_open", {"objective": "fan dock"})["result"]["project_id"]
    spec = _fan_with_opening({"value": 76.0, "basis": "assumed"})
    env = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": spec})
    assert env["ok"], env["problems"]
    res = env["result"]
    assert res["verdict"] == "unknown" and "printed or loaded" in env["claim_boundary"]
    assert any("side_a.aperture_mm" in item for item in res["open_items"])
    assert "artifacts/cad/adapter_bracket/bracket.step" in res["files_in_project"]
    assert "artifacts/cad/adapter_bracket/bracket.stl" in res["files_in_project"]  # what hs_print_check slices
    failed = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": _fan_to_shelf_spec(thickness_mm=1.5)})
    assert not failed["ok"] and any(p.startswith("min_thickness") for p in failed["problems"])
    assert "bracket.step" not in failed["result"]["files"]
