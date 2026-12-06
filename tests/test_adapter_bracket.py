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
    # The bed size was left out, so 220 x 220 mm is assumed and the check that leans on it cannot pass.
    assert checks["bed_fit"]["status"] == "unknown" and checks["bed_fit"]["on_the_numbers_given"] == "pass"
    assert checks["bed_fit"]["assumed_dependencies"] == ["bed_mm"]
    assert checks["bed_fit"]["detail"].startswith("depends on assumed bed_mm; on the numbers given: ")
    assert checks["hole_web"]["assumed_dependencies"] == []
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
    by_id = _check_map(unknown)
    leaning = {cid for cid, c in by_id.items() if "side_a.holes" in c["depends_on"]}
    assert leaning >= {"hole_edge_distance", "hole_web", "pattern_collision", "bed_fit"}
    assert all(by_id[cid]["status"] == "unknown" and by_id[cid]["on_the_numbers_given"] == "pass" for cid in leaning)
    assert by_id["min_thickness"]["status"] == "pass"  # it does not depend on the hole pattern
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
    assert res["apertures"] == [{"side": "side_a", "face": "plate", "diameter_mm": 76.0,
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




def test_assumed_allowable_does_not_give_a_pass() -> None:
    res = design(_fan_to_shelf_spec(load_n=1.0, lever_mm=10.0, bed_mm=[220.0, 220.0],
                                    allowable_mpa={"value": 20.0, "basis": "assumed"}))
    bending = _check_map(res)["bending_stress"]
    assert bending["status"] == "unknown" and bending["on_the_numbers_given"] == "pass"
    assert bending["assumed_dependencies"] == ["allowable_mpa"]
    assert "allowable_mpa" in res["assumed_inputs"] and res["verdict"] == "unknown"


def test_keepout_on_an_angle_bracket_is_unknown() -> None:
    angle = {"form": "angle", "side_a": {"holes": [[0, 0], [40, 0]], "screw": "M4"},
             "side_b": {"holes": [[0, 0], [30, 0]], "screw": "M3"}}
    res = design({**angle, "side_a": {**angle["side_a"], "keepout": [60.0, 60.0]}})
    assert _check_map(res)["pattern_collision"]["status"] == "unknown" and res["verdict"] == "unknown"


UPRIGHT_FAN = {"form": "angle", "side_a": {"holes": [[0, 0], [60, 0]], "screw": "M4"},
               "side_b": {"holes": [[0, 0], [71.5, 0], [71.5, 71.5], [0, 71.5]], "screw": "M4", "aperture_mm": 76.0},
               "thickness_mm": 4.0, "bed_mm": [220.0, 220.0]}


def test_an_upright_fan_dock_has_its_opening_on_the_upright_leg() -> None:
    res = design(UPRIGHT_FAN)
    checks = _check_map(res)
    assert checks["aperture_rim"]["status"] == "pass" and checks["hole_edge_distance"]["status"] == "pass"
    (aperture,) = res["apertures"]
    assert aperture["side"] == "side_b" and aperture["face"] == "upright_leg"
    xs, zs = zip(*res["holes"]["side_b"]["positions_mm"])
    assert aperture["centre_mm"] == pytest.approx([sum(xs) / 4, sum(zs) / 4], abs=1e-3)
    t = res["outline_mm"]["thickness_mm"]
    assert aperture["centre_mm"][1] - 38.0 >= 2 * t + 4.5 - 1e-6  # the opening clears the corner fillet by its rim
    assert res["outline_mm"]["upright_leg_mm"] >= aperture["centre_mm"][1] + 38.0 + 4.5 - 0.01
    too_big = _check_map(design({**UPRIGHT_FAN, "side_b": {**UPRIGHT_FAN["side_b"], "aperture_mm": 96.0}}))
    assert too_big["aperture_rim"]["status"] == "fail" and "side_b[" in too_big["aperture_rim"]["detail"]


def test_an_aperture_on_the_base_leg_alone_grows_that_leg() -> None:
    res = design({"form": "angle", "side_a": {"holes": [[-25, 0], [25, 0]], "screw": "M3", "aperture_mm": 30.0},
                  "side_b": {"holes": [[0, 0], [20, 0]], "screw": "M3"}, "thickness_mm": 3.0})
    (aperture,) = res["apertures"]
    assert aperture["face"] == "base_leg" and _check_map(res)["aperture_rim"]["status"] == "pass"
    assert res["outline_mm"]["base_leg_mm"] >= aperture["centre_mm"][1] + 15.0 + 3.4 - 0.01


def test_angle_bending_section_loses_the_leg_with_more_cut_out_of_it() -> None:
    load = {"load_n": 2.0, "lever_mm": 30.0, "allowable_mpa": 50.0}
    ring = _check_map(design({**UPRIGHT_FAN, **load}))["bending_stress"]
    assert ring["status"] == "unknown" and "cannot say" in ring["detail"]  # a fan frame is a ring, not a beam
    small = {**UPRIGHT_FAN, **load, "side_b": {"holes": [[-30, 0], [30, 0]], "screw": "M3", "aperture_mm": 20.0}}
    res = design(small)
    net = res["outline_mm"]["width_mm"] - max(2 * 4.5, 2 * 3.4 + 20.0)
    assert _stress(res) == pytest.approx(6 * 2.0 * 30.0 / (net * 16.0), abs=0.01)


def test_built_upright_fan_dock_has_the_volume_of_its_profile_less_holes_and_opening(tmp_path: Path) -> None:
    import math

    python = _native_cad()
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps({**UPRIGHT_FAN, "printed_hole_allowance_mm": 0}), encoding="utf-8")
    run = subprocess.run([python, "-m", "hardware_splicer.adapter_bracket", "--spec", str(spec_path), "--out", str(tmp_path)],
                         capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT / "src")), timeout=300,
                         check=True)
    res = json.loads(run.stdout)
    o = res["outline_mm"]
    t = o["thickness_mm"]
    profile = o["base_leg_mm"] * t + (o["upright_leg_mm"] - t) * t + (t * t - math.pi * t * t / 4)  # two legs and the fillet
    circles = math.pi / 4 * (2 * 4.5 ** 2 + 4 * 4.5 ** 2 + 76.0 ** 2)
    assert res["cad"]["volume_mm3"] == pytest.approx(profile * o["width_mm"] - circles * t, rel=0.003)



PLAIN = {"form": "plate", "side_a": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"},
         "side_b": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"}, "offset_mm": [0.0, 40.0], "thickness_mm": 4.0,
         "bed_mm": [220.0, 220.0], "load_n": 5.0, "lever_mm": 20.0, "allowable_mpa": 20.0}


def _stress(result: dict[str, Any]) -> float:
    return float(_check_map(result)["bending_stress"]["detail"].split("root bending stress ")[1].split(" MPa")[0])


def test_any_assumed_input_keeps_the_verdict_unknown_whichever_check_it_feeds() -> None:
    assert design(PLAIN)["verdict"] == "pass"
    for name, value in (("material", {"value": "PLA", "basis": "assumed"}), ("form", {"value": "plate", "basis": "assumed"}),
                        ("offset_mm", {"value": [0.0, 40.0], "basis": "assumed"})):
        res = design({**PLAIN, name: value})
        assert res["assumed_inputs"] == [name] and res["verdict"] == "unknown", name
    aperture = design(_fan_with_opening({"value": 76.0, "basis": "assumed"}, bed_mm=[220.0, 220.0]))
    assert "side_a.aperture_mm" in aperture["assumed_inputs"] and aperture["verdict"] == "unknown"


def test_a_basis_stated_for_a_whole_pattern_is_not_lost_to_its_points() -> None:
    measured_points = [{"value": [0.0, 0.0], "basis": "measured"}, {"value": [30.0, 0.0], "basis": "measured"}]
    res = design({**PLAIN, "side_a": {"holes": {"value": measured_points, "basis": "assumed"}, "screw": "M3"}})
    assert res["inputs"]["side_a.holes"]["basis"] == "assumed" and res["verdict"] == "unknown"
    bed = {"value": [{"value": 220.0, "basis": "measured"}, {"value": 220.0, "basis": "measured"}], "basis": "assumed"}
    assert design({**PLAIN, "bed_mm": bed})["assumed_inputs"] == ["bed_mm"]


def test_bending_section_loses_every_hole_and_aperture_and_states_the_load_direction() -> None:
    res = design(PLAIN)
    width = res["outline_mm"]["width_mm"]  # side B is offset along y, so the section runs across the width
    assert _stress(res) == pytest.approx(6 * 5.0 * 20.0 / ((width - 4 * 3.4) * 16.0), abs=0.01)
    detail = _check_map(res)["bending_stress"]["detail"]
    assert "square to the face" in detail and "no stress concentration" in detail
    opened = design({**PLAIN, "side_a": {"holes": [[-22.0, 0.0], [22.0, 0.0]], "screw": "M3", "aperture_mm": 20.0}})
    net = opened["outline_mm"]["width_mm"] - 4 * 3.4 - 20.0
    assert _stress(opened) == pytest.approx(6 * 5.0 * 20.0 / (net * 16.0), abs=0.01)
    # Four M5 holes in a row with nothing else: the section through the row is what carries the load.
    row = design({"form": "plate", "side_a": {"holes": [[0, 0], [0, 12], [0, 24], [0, 36]], "screw": "M5"},
                  "side_b": {"holes": [[0, 0]], "screw": "M3"}, "offset_mm": [30.0, 0.0], "bed_mm": [220.0, 220.0],
                  "load_n": 10.0, "lever_mm": 40.0, "allowable_mpa": 50.0})
    assert _stress(row) == pytest.approx(6 * 10 * 40 / ((row["outline_mm"]["height_mm"] - 4 * 5.5 - 3.4) * 16.0), abs=0.01)
    diagonal = design({**PLAIN, "offset_mm": [40.0, 39.9]})
    flipped = design({**PLAIN, "offset_mm": [39.9, 40.0]})
    assert _stress(diagonal) == pytest.approx(_stress(flipped), rel=0.02)  # no jump when the offset turns


def test_bending_is_unknown_when_the_simple_section_cannot_be_used() -> None:
    ring = _check_map(design(_fan_with_opening(load_n=2.0, lever_mm=40.0, allowable_mpa=50.0, bed_mm=[220.0, 220.0])))
    assert ring["bending_stress"]["status"] == "unknown" and "cannot say" in ring["bending_stress"]["detail"]
    no_lever = design({**PLAIN, "load_n": 1000.0, "lever_mm": 0.0})
    assert _check_map(no_lever)["bending_stress"]["status"] == "unknown" and no_lever["verdict"] == "unknown"
    assert "shear and bearing" in _check_map(no_lever)["bending_stress"]["detail"]


@pytest.mark.parametrize("change", [
    {"thickness_mm": 1e-200}, {"thickness_mm": 10**400}, {"thickness_mm": 1e307}, {"load_n": 1e100},
    {"side_a": {"holes": [[0.0, 0.0], [1e307, 0.0]], "screw": "M3"}}, {"offset_mm": [1e307, 0.0]},
    {"side_a": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3", "aperture_mm": 1e-9}},
    {"form": "angle"},  # PLAIN carries offset_mm, which an angle bracket has no use for
])
def test_extreme_or_meaningless_numbers_are_refused_with_a_value_error(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        design({**PLAIN, **change})


def test_default_offset_keeps_side_b_out_of_an_aperture() -> None:
    res = design({"form": "plate", "side_a": {"holes": [[0.0, -30.0], [0.0, 30.0]], "screw": "M3", "aperture_mm": 48.0},
                  "side_b": {"holes": [[0.0, 0.0], [0.0, 20.0]], "screw": "M3"}})
    assert _check_map(res)["aperture_rim"]["status"] == "pass" and res["inputs"]["offset_mm"]["value"][0] >= 31.0
    both = design({"form": "plate", "side_a": {"holes": [[0, 0], [71.5, 0], [71.5, 71.5], [0, 71.5]], "screw": "M4",
                                               "aperture_mm": 76.0},
                   "side_b": {"holes": [[0, 0], [71.5, 0], [71.5, 71.5], [0, 71.5]], "screw": "M4", "aperture_mm": 76.0}})
    assert _check_map(both)["aperture_rim"]["status"] == "pass" and _check_map(both)["pattern_collision"]["status"] == "pass"


def test_angle_side_a_first_row_clears_a_side_b_screw_head() -> None:
    res = design({"form": "angle", "side_a": {"holes": [[0, 0], [20, 0]], "screw": "M2"},
                  "side_b": {"holes": [[0, 0], [20, 0]], "screw": "M5"}, "thickness_mm": 3.0})
    first_row_edge = min(y for _, y in res["holes"]["side_a"]["positions_mm"]) - 4.0 / 2
    assert first_row_edge >= 3.0 + 5.0 - 1e-6  # past the upright leg plus an M5 head 5 mm tall
    assert "Washers, nuts and tool access are not checked" in _check_map(res)["pattern_collision"]["detail"]


def test_every_rule_of_thumb_says_so() -> None:
    passing = _check_map(design(PLAIN))
    for name in ("hole_edge_distance", "hole_web", "min_thickness"):
        assert "rule of thumb" in passing[name]["detail"], name
    assert "no washer" in passing["pattern_collision"]["detail"]
    assert "rule of thumb" in _check_map(design(_fan_with_opening(96.0)))["aperture_rim"]["detail"]
    assert "rule of thumb" in _check_map(design({**PLAIN, "thickness_mm": 1.5}))["min_thickness"]["detail"]


def _native_cad() -> str:
    python = native_python()
    if subprocess.run([python, "-c", "import cadquery"], capture_output=True).returncode:
        pytest.skip("native CAD interpreter lacks cadquery")
    return python


def test_built_solid_has_the_volume_of_the_plate_less_its_holes_and_aperture(tmp_path: Path) -> None:
    import math

    python = _native_cad()
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(_fan_with_opening(printed_hole_allowance_mm=0)), encoding="utf-8")
    run = subprocess.run([python, "-m", "hardware_splicer.adapter_bracket", "--spec", str(spec_path), "--out", str(tmp_path)],
                         capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT / "src")), timeout=300,
                         check=True)
    res = json.loads(run.stdout)
    o = res["outline_mm"]
    circles = 4 * 4.5 ** 2 + 2 * 3.4 ** 2 + 76.0 ** 2
    expected = (o["width_mm"] * o["height_mm"] - math.pi / 4 * circles) * o["thickness_mm"]
    assert res["cad"]["volume_mm3"] == pytest.approx(expected, rel=0.002)
    box = res["cad"]["bounding_box_mm"]
    assert (box["x"], box["y"], box["z"]) == pytest.approx((o["width_mm"], o["height_mm"], o["thickness_mm"]), abs=0.1)


def test_toolbelt_keeps_an_unknown_bracket_open_and_a_failed_rerun_leaves_no_old_solid(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb

    _native_cad()
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))
    pid = tb.call("hs_project_open", {"objective": "fan dock"})["result"]["project_id"]
    env = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": _fan_with_opening({"value": 76.0, "basis": "assumed"})})
    res = env["result"]
    assert res["verdict"] == "unknown" and "printed or loaded" in env["claim_boundary"]
    assert not env["ok"] and any("side_a.aperture_mm" in p for p in env["problems"])
    assert "artifacts/cad/adapter_bracket/bracket.step" in res["files_in_project"]
    assert "artifacts/cad/adapter_bracket/bracket.stl" in res["files_in_project"]  # what hs_print_check slices
    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert "adapter_bracket" in {row["check"] for row in status["open"]}
    assert "adapter_bracket" not in {row["check"] for row in status["software_checked"]}

    failed = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": _fan_to_shelf_spec(thickness_mm=1.5)})
    assert not failed["ok"] and any(p.startswith("min_thickness") for p in failed["problems"])
    assert not any(name.endswith((".step", ".stl")) for name in failed["result"]["files_in_project"])

    passed = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": PLAIN})
    assert passed["ok"] and passed["result"]["verdict"] == "pass"
    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert "adapter_bracket" in {row["check"] for row in status["software_checked"]}




def test_toolbelt_takes_a_side_from_recorded_readings_and_refuses_a_bad_spec_in_plain_words(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb

    _native_cad()
    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))
    pid = tb.call("hs_project_open", {"objective": "upright fan dock"})["result"]["project_id"]
    spec = {"form": "angle", "side_a": {"holes": [[0, 0], [60, 0]], "screw": "M4"},
            "side_b": {"from_part": "fan", "screw": "M4", "aperture_mm": 76.0}, "bed_mm": [220, 220]}
    missing = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": spec})
    assert not missing["ok"] and "no hole pattern is recorded for part 'fan'" in missing["problems"][0]
    assert "Traceback" not in missing["summary"] + " ".join(missing["problems"])

    pitch = {"key": "fan_mount_hole_pitch_mm", "value": 71.5, "unit": "mm"}
    tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [{**pitch, "basis": "assumed"}]})
    assumed = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": spec})["result"]
    assert assumed["inputs"]["side_b.holes"]["basis"] == "assumed" and "side_b.holes" in assumed["assumed_inputs"]
    assert assumed["verdict"] == "unknown" and assumed["apertures"][0]["face"] == "upright_leg"

    tb.call("hs_record_readings", {"project_id": pid, "part_id": "fan", "readings": [
        {**pitch, "instrument": "caliper", "tolerance": 0.2}]})
    measured = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": spec})["result"]
    assert measured["inputs"]["side_b.holes"]["basis"] == "measured" and measured["assumed_inputs"] == []
    assert measured["built"] is True
    assert measured["inputs"]["side_b.holes"]["value"] == [[0.0, 0.0], [71.5, 0.0], [71.5, 71.5], [0.0, 71.5]]
    assert "bracket.step" in measured["files"]

    both = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": {
        **spec, "side_b": {**spec["side_b"], "holes": [[0, 0]]}}})
    assert not both["ok"] and "holes or from_part, not both" in both["problems"][0]
    bad = tb.call("hs_adapter_bracket", {"project_id": pid, "spec": {**spec, "offset_mm": [10, 0]}})
    assert not bad["ok"] and "offset_mm applies to the plate form only" in bad["problems"][0]
    assert "Traceback" not in bad["summary"] + " ".join(bad["problems"])


def test_tool_schema_says_what_a_first_time_caller_needs() -> None:
    from hardware_splicer import engineering_toolbelt as tb

    bracket = tb.TOOLS["hs_adapter_bracket"].schema["properties"]
    text = bracket["spec"]["description"]
    for phrase in ("diameter", "centroid", "bend line", "from_part", "[width, height]", "{value, basis}"):
        assert phrase in text, phrase
    assert "required" in bracket["project_id"]["description"] and "optional" not in bracket["project_id"]["description"]
    assert "optional" in tb.TOOLS["hs_measurements_needed"].schema["properties"]["project_id"]["description"]
    assert "<port_id>.<key>" in tb.TOOLS["hs_measurements_needed"].schema["properties"]["needs"]["description"]


def test_the_native_interpreter_is_found_through_tools_env_when_the_variable_is_not_set(tmp_path, monkeypatch) -> None:
    from hardware_splicer import engineering_toolbelt as tb
    from hardware_splicer import outside_tools_setup as ots

    python = _native_cad()
    monkeypatch.delenv("HARDWARE_SPLICER_DIGITAL_PYTHON", raising=False)
    monkeypatch.setattr(ots, "read_env_file", lambda root=None: {"HARDWARE_SPLICER_DIGITAL_PYTHON": python})
    assert tb._native_python() == python
    monkeypatch.delenv("HARDWARE_SPLICER_DIGITAL_PYTHON", raising=False)
    monkeypatch.setattr(ots, "read_env_file", lambda root=None: {})
    with pytest.raises(RuntimeError, match="tools.env"):
        tb._native_python()
