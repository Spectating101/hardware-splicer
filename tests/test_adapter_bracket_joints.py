"""Adapter bracket joint extensions: multi-pattern plates, hole allowance, spacers, collars, paper templates, and CAD."""
from __future__ import annotations

import json
import math
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from hardware_splicer.adapter_bracket import DESIGN_CHOICES, design, main, template_svg
from hardware_splicer.digital_project import native_python

ROOT = Path(__file__).resolve().parents[1]

RAIL_HOLES = [[3.875, 0.0], [314.125, 0.0], [4.125, 112.25], [310.875, 112.25]]
FAN_120_HOLES = [[0.0, 0.0], [105.0, 0.0], [105.0, 105.0], [0.0, 105.0]]
FAN_92_HOLES = [[0.0, 0.0], [82.5, 0.0], [82.5, 82.5], [0.0, 82.5]]
FAN_40_HOLES = [[0.0, 0.0], [32.0, 0.0], [32.0, 32.0], [0.0, 32.0]]


def _check_map(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in result["checks"]}


def _native_cad() -> str:
    python = native_python()
    if subprocess.run([python, "-c", "import cadquery"], capture_output=True).returncode:
        pytest.skip("native CAD interpreter lacks cadquery")
    return python


def _four_pattern_plate_spec(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "form": "plate",
        "sides": [
            {"name": "rail", "holes": RAIL_HOLES, "screw": "M2"},
            {"name": "fan_1", "holes": FAN_120_HOLES, "screw": "M4", "aperture_mm": 116.0, "at_mm": [-111.0, 0.0]},
            {"name": "fan_2", "holes": FAN_120_HOLES, "screw": "M4", "aperture_mm": 116.0, "at_mm": [10.0, 0.0]},
            {"name": "fan_3", "holes": FAN_92_HOLES, "screw": "M4", "aperture_mm": 88.0, "at_mm": [117.0, 0.0]},
        ],
        "thickness_mm": 4.0,
        "bed_mm": [350.0, 350.0],
    }
    spec.update(overrides)
    return spec


def _spacer_spec(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "form": "spacer",
        "side_a": {"holes": FAN_40_HOLES, "screw": "M3", "aperture_mm": 37.0},
        "thickness_mm": 15.0,
        "bed_mm": [220.0, 220.0],
    }
    spec.update(overrides)
    return spec


def _collar_spec(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "form": "plate",
        "side_a": {"holes": FAN_120_HOLES, "screw": "M4"},
        "side_b": {
            "holes": [],
            "aperture_mm": 96.0,
            "collar": {"outer_mm": 103.1, "taper_mm": 100.1, "length_mm": 30.0, "wall_mm": 2.0},
        },
        "offset_mm": [0.0, 0.0],
        "thickness_mm": 4.0,
        "bed_mm": [220.0, 220.0],
    }
    spec.update(overrides)
    return spec


# ---------------------------------------------------------------------------
# 1. Multi-pattern plates (sides)
# ---------------------------------------------------------------------------


def test_four_pattern_plate_accepts_replay_case_and_checks_bed_fit() -> None:
    small_bed = design(_four_pattern_plate_spec(bed_mm=[220.0, 220.0]))
    assert list(small_bed["holes"].keys()) == ["rail", "fan_1", "fan_2", "fan_3"]
    assert len(small_bed["apertures"]) == 3
    checks_small = _check_map(small_bed)
    assert checks_small["hole_edge_distance"]["status"] == "pass"
    assert checks_small["hole_web"]["status"] == "pass"
    assert checks_small["pattern_collision"]["status"] == "pass"
    assert checks_small["aperture_rim"]["status"] == "pass"
    assert checks_small["bed_fit"]["status"] == "fail"
    assert small_bed["verdict"] == "fail"

    big_bed = design(_four_pattern_plate_spec(bed_mm=[350.0, 350.0]))
    checks_big = _check_map(big_bed)
    assert checks_big["bed_fit"]["status"] == "pass"
    assert big_bed["verdict"] == "unknown"  # no load declared
    assert "rail.holes" in big_bed["inputs"]
    assert "fan_1.at_mm" in big_bed["inputs"]


def test_four_pattern_plate_fan_screw_near_rail_hole_fails_and_names_both_sides() -> None:
    spec = _four_pattern_plate_spec()
    # Rail hole 0 sits at (-154.375, -56.125) relative to rail centroid; place fan_1 so fan_1[0] lands 1 mm away.
    spec["sides"] = [
        spec["sides"][0],
        {**spec["sides"][1], "at_mm": [-100.875, -3.625]},
        spec["sides"][2],
        spec["sides"][3],
    ]
    res = design(spec)
    checks = _check_map(res)
    failed_pair_checks = [
        checks[cid] for cid in ("pattern_collision", "hole_web") if checks[cid]["status"] == "fail"
    ]
    assert failed_pair_checks
    assert any("rail" in c["detail"] and "fan_1" in c["detail"] for c in failed_pair_checks)
    assert res["verdict"] == "fail"


def test_sides_validation_rules_and_assumed_at_mm() -> None:
    # Duplicate names refused.
    with pytest.raises(ValueError):
        design({
            "form": "plate",
            "sides": [
                {"name": "fan", "holes": FAN_40_HOLES, "screw": "M3"},
                {"name": "fan", "holes": FAN_40_HOLES, "screw": "M3", "at_mm": [60.0, 0.0]},
            ],
        })

    # Invalid name characters refused.
    with pytest.raises(ValueError):
        design({
            "form": "plate",
            "sides": [
                {"name": "Fan-1", "holes": FAN_40_HOLES, "screw": "M3"},
                {"name": "fan_2", "holes": FAN_40_HOLES, "screw": "M3", "at_mm": [60.0, 0.0]},
            ],
        })

    # Giving both sides and side_a is refused.
    with pytest.raises(ValueError):
        design({**_four_pattern_plate_spec(), "side_a": {"holes": FAN_40_HOLES, "screw": "M3"}})

    # sides on an angle bracket is refused.
    with pytest.raises(ValueError):
        design({**_four_pattern_plate_spec(), "form": "angle"})

    # A later side without at_mm is refused.
    with pytest.raises(ValueError):
        design({
            "form": "plate",
            "sides": [
                {"name": "a", "holes": FAN_40_HOLES, "screw": "M3"},
                {"name": "b", "holes": FAN_40_HOLES, "screw": "M3"},
            ],
        })

    # Default names side_1..side_n when name is omitted, and assumed at_mm keeps verdict unknown.
    assumed = design({
        "form": "plate",
        "sides": [
            {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"},
            {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3", "at_mm": {"value": [0.0, 40.0], "basis": "assumed"}},
        ],
        "thickness_mm": 4.0,
        "bed_mm": [220.0, 220.0],
        "load_n": 5.0,
        "lever_mm": 20.0,
        "allowable_mpa": 20.0,
    })
    assert list(assumed["holes"].keys()) == ["side_1", "side_2"]
    assert "side_2.at_mm" in assumed["assumed_inputs"]
    assert "side_1.at_mm" not in assumed["assumed_inputs"]
    assert assumed["verdict"] == "unknown"


# ---------------------------------------------------------------------------
# 2. Printed-hole allowance
# ---------------------------------------------------------------------------


def test_printed_hole_allowance_default_zero_bounds_and_assumed() -> None:
    assert "printed_hole_allowance_mm" in DESIGN_CHOICES
    base = {
        "form": "plate",
        "side_a": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"},
        "side_b": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M4"},
        "offset_mm": [0.0, 40.0],
        "thickness_mm": 4.0,
        "bed_mm": [220.0, 220.0],
        "load_n": 5.0,
        "lever_mm": 20.0,
        "allowable_mpa": 20.0,
    }
    default_res = design(base)
    assert default_res["holes"]["side_a"]["clearance_mm"] == 3.4
    assert default_res["holes"]["side_a"]["drawn_mm"] == 3.6
    assert default_res["holes"]["side_b"]["clearance_mm"] == 4.5
    assert default_res["holes"]["side_b"]["drawn_mm"] == 4.7
    assert default_res["inputs"]["printed_hole_allowance_mm"] == {"value": 0.2, "basis": "default"}
    assert "printed_hole_allowance_mm" not in default_res["assumed_inputs"]
    assert default_res["verdict"] == "pass"

    zero_res = design({**base, "printed_hole_allowance_mm": 0})
    assert zero_res["holes"]["side_a"]["drawn_mm"] == 3.4
    assert zero_res["holes"]["side_b"]["drawn_mm"] == 4.5

    for bad in (1.5, -0.1):
        with pytest.raises(ValueError):
            design({**base, "printed_hole_allowance_mm": bad})

    assumed_res = design({**base, "printed_hole_allowance_mm": {"value": 0.2, "basis": "assumed"}})
    assert "printed_hole_allowance_mm" in assumed_res["assumed_inputs"]
    assert assumed_res["verdict"] == "unknown"

    joined = " ".join(default_res["not_checked"]).lower()
    assert "printed hole size" in joined and "shrinkage" in joined


# ---------------------------------------------------------------------------
# 3. Spacer
# ---------------------------------------------------------------------------


def test_spacer_form_checks_matching_side_b_thickness_limit_and_compression() -> None:
    res = design(_spacer_spec())
    assert res["form"] == "spacer"
    assert list(res["holes"].keys()) == ["side_a"]
    assert res["holes"]["side_a"]["face"] == "spacer"
    checks = _check_map(res)
    assert "pattern_collision" not in checks
    assert checks["hole_edge_distance"]["status"] == "pass"
    assert checks["hole_web"]["status"] == "pass"
    assert checks["bed_fit"]["status"] == "pass"
    assert checks["min_thickness"]["status"] == "pass"
    assert checks["bending_stress"]["status"] == "unknown"
    assert "no load was declared" in checks["bending_stress"]["detail"]

    # Matching side_b (shifted origin and reordered points) is accepted.
    shifted_b = [[16.0, 16.0], [-16.0, 16.0], [-16.0, -16.0], [16.0, -16.0]]
    matched = design(_spacer_spec(side_b={"holes": shifted_b, "screw": "M3"}))
    assert matched["form"] == "spacer"
    assert list(matched["holes"].keys()) == ["side_a"]

    # Differing side_b pattern or screw is refused.
    with pytest.raises(ValueError, match="spacer shares one pattern"):
        design(_spacer_spec(side_b={"holes": [[0.0, 0.0], [35.0, 0.0], [35.0, 35.0], [0.0, 35.0]], "screw": "M3"}))
    with pytest.raises(ValueError, match="spacer shares one pattern"):
        design(_spacer_spec(side_b={"holes": FAN_40_HOLES, "screw": "M4"}))

    # Thickness > 60 mm is refused.
    with pytest.raises(ValueError):
        design(_spacer_spec(thickness_mm=61.0))

    # With a load declared, bending_stress stays unknown and states compression is not evaluated.
    loaded = design(_spacer_spec(load_n=25.0, lever_mm=10.0, allowable_mpa=20.0))
    bending = _check_map(loaded)["bending_stress"]
    assert bending["status"] == "unknown"
    assert "compression" in bending["detail"].lower()


# ---------------------------------------------------------------------------
# 4. Collar
# ---------------------------------------------------------------------------


def test_collar_adapter_wall_clearance_validation_and_assumed() -> None:
    res = design(_collar_spec())
    assert len(res["collars"]) == 1
    col = res["collars"][0]
    assert col["side"] == "side_b"
    assert col["outer_mm"] == 103.1
    assert col["taper_mm"] == 100.1
    assert col["length_mm"] == 30.0
    assert col["wall_mm"] == 2.0
    checks = _check_map(res)
    assert checks["collar_wall"]["status"] == "pass"
    assert checks["collar_clearance"]["status"] == "pass"
    assert checks["aperture_rim"]["status"] == "pass"
    assert res["verdict"] == "unknown"  # no load declared

    # Default wall_mm (2.5 mm) is a design choice (not assumed) and checks against 2.5 mm.
    default_wall_ok = design({
        **_collar_spec(),
        "side_b": {
            "holes": [],
            "aperture_mm": 95.0,
            "collar": {"outer_mm": 103.1, "taper_mm": 100.1, "length_mm": 30.0},
        },
    })
    assert default_wall_ok["inputs"]["side_b.collar.wall_mm"] == {"value": 2.5, "basis": "default"}
    assert "side_b.collar.wall_mm" not in default_wall_ok["assumed_inputs"]
    assert _check_map(default_wall_ok)["collar_wall"]["status"] == "pass"

    # Aperture too large for collar wall fails collar_wall.
    thin_wall = design({
        **_collar_spec(),
        "side_b": {
            "holes": [],
            "aperture_mm": 99.0,
            "collar": {"outer_mm": 103.1, "taper_mm": 100.1, "length_mm": 30.0},
        },
    })
    assert _check_map(thin_wall)["collar_wall"]["status"] == "fail"
    assert thin_wall["verdict"] == "fail"

    # Screw head inside collar footprint fails collar_clearance (80 mm fan holes at r ~ 50.56 mm vs collar r = 51.55 mm).
    tight_screws = design({
        **_collar_spec(),
        "side_a": {"holes": [[0.0, 0.0], [71.5, 0.0], [71.5, 71.5], [0.0, 71.5]], "screw": "M4"},
    })
    assert _check_map(tight_screws)["collar_clearance"]["status"] == "fail"
    assert tight_screws["verdict"] == "fail"

    # Side with neither holes nor collar is refused.
    with pytest.raises(ValueError):
        design({**_collar_spec(), "side_b": {"holes": []}})

    # Collar without aperture_mm is refused.
    with pytest.raises(ValueError):
        design({
            **_collar_spec(),
            "side_b": {"holes": [], "collar": {"outer_mm": 103.1, "taper_mm": 100.1, "length_mm": 30.0}},
        })

    # Assumed collar outer_mm keeps verdict unknown and is listed in assumed_inputs.
    assumed_col = design({
        **_collar_spec(),
        "side_b": {
            "holes": [],
            "aperture_mm": 96.0,
            "collar": {
                "outer_mm": {"value": 103.1, "basis": "assumed"},
                "taper_mm": 100.1,
                "length_mm": 30.0,
                "wall_mm": 2.0,
            },
        },
        "load_n": 1.0,
        "lever_mm": 10.0,
        "allowable_mpa": 50.0,
    })
    assert "side_b.collar.outer_mm" in assumed_col["assumed_inputs"]
    assert _check_map(assumed_col)["collar_wall"]["status"] == "unknown"
    assert assumed_col["verdict"] == "unknown"

    joined = " ".join(res["not_checked"]).lower()
    assert "duct" in joined and "collar" in joined


# ---------------------------------------------------------------------------
# 5. Paper template SVG
# ---------------------------------------------------------------------------


def _assert_valid_template(res: dict[str, Any]) -> None:
    svg = template_svg(res)
    root = ET.fromstring(svg)
    w_attr = root.attrib["width"]
    h_attr = root.attrib["height"]
    assert w_attr.endswith("mm") and h_attr.endswith("mm")
    vb = [float(v) for v in root.attrib["viewBox"].split()]
    assert len(vb) == 4
    assert float(w_attr[:-2]) == pytest.approx(vb[2], abs=1e-6)
    assert float(h_attr[:-2]) == pytest.approx(vb[3], abs=1e-6)

    ns = "{http://www.w3.org/2000/svg}"
    all_circles = root.findall(f".//{ns}circle")
    hole_circles = [c for c in all_circles if c.attrib.get("data-kind") == "hole"]
    expected_radii = sorted(
        round(float(side["drawn_mm"]) / 2.0, 4)
        for side in res["holes"].values()
        for _ in side["positions_mm"]
    )
    actual_radii = sorted(round(float(c.attrib["r"]), 4) for c in hole_circles)
    assert actual_radii == expected_radii

    all_text = " ".join(el.text or "" for el in root.findall(f".//{ns}text"))
    assert "this bar must measure 100.0 mm: if it does not, the printer scaled the page" in all_text
    for side_name in res["holes"]:
        assert side_name in all_text
    if res["form"] in ("plate", "spacer") and len(expected_radii) >= 2:
        assert "centre-to-centre" in all_text


def test_template_svg_for_plate_spacer_and_angle_and_cli_output(tmp_path: Path) -> None:
    plate_res = design(_four_pattern_plate_spec())
    spacer_res = design(_spacer_spec(side_a={"holes": FAN_40_HOLES, "screw": "M3", "aperture_mm": 34.0}))
    angle_res = design({
        "form": "angle",
        "side_a": {"holes": [[0.0, 0.0], [40.0, 0.0]], "screw": "M4"},
        "side_b": {"holes": [[0.0, 0.0], [30.0, 0.0]], "screw": "M3"},
        "thickness_mm": 4.0,
        "bed_mm": [220.0, 220.0],
    })
    collar_res = design(_collar_spec())

    for res in (plate_res, spacer_res, angle_res, collar_res):
        _assert_valid_template(res)

    # main() writes template.svg and lists it for a non-failing design.
    ok_dir = tmp_path / "ok"
    spec_ok = tmp_path / "ok_spec.json"
    spec_ok.write_text(json.dumps(_collar_spec()), encoding="utf-8")
    assert main(["--spec", str(spec_ok), "--out", str(ok_dir)]) == 0
    written_ok = json.loads((ok_dir / "design.json").read_text(encoding="utf-8"))
    assert "template.svg" in written_ok["files"]
    assert (ok_dir / "template.svg").is_file()
    ET.fromstring((ok_dir / "template.svg").read_text(encoding="utf-8"))

    # A failing design writes no template.svg (and removes any stale one).
    spec_fail = tmp_path / "fail_spec.json"
    spec_fail.write_text(json.dumps(_collar_spec(thickness_mm=1.5)), encoding="utf-8")
    assert main(["--spec", str(spec_fail), "--out", str(ok_dir)]) == 0
    written_fail = json.loads((ok_dir / "design.json").read_text(encoding="utf-8"))
    assert written_fail["verdict"] == "fail"
    assert "template.svg" not in written_fail["files"]
    assert not (ok_dir / "template.svg").exists()


# ---------------------------------------------------------------------------
# 6. CAD builds (skips without cadquery)
# ---------------------------------------------------------------------------


def _run_cli_cad(python: str, spec: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    spec_path = out_dir / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    run = subprocess.run(
        [python, "-m", "hardware_splicer.adapter_bracket", "--spec", str(spec_path), "--out", str(out_dir)],
        capture_output=True,
        text=True,
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        timeout=300,
        check=True,
    )
    return json.loads(run.stdout)


def test_cad_four_pattern_plate_spacer_and_collar_volumes(tmp_path: Path) -> None:
    python = _native_cad()

    # 1. Four-pattern plate on a 350 mm bed.
    plate_res = _run_cli_cad(python, _four_pattern_plate_spec(bed_mm=[350.0, 350.0]), tmp_path / "four_plate")
    o = plate_res["outline_mm"]
    circles_plate = 4 * 2.6**2 + 12 * 4.7**2 + 2 * 116.0**2 + 88.0**2
    expected_plate = (o["width_mm"] * o["height_mm"] - math.pi / 4.0 * circles_plate) * o["thickness_mm"]
    assert plate_res["cad"]["volume_mm3"] == pytest.approx(expected_plate, rel=0.005)

    # 2. Spacer (40 mm fan pattern, M3, 34 mm aperture passing rim, 15 mm height).
    spacer_spec = _spacer_spec(side_a={"holes": FAN_40_HOLES, "screw": "M3", "aperture_mm": 34.0})
    spacer_res = _run_cli_cad(python, spacer_spec, tmp_path / "spacer")
    os_ = spacer_res["outline_mm"]
    circles_spacer = 4 * 3.6**2 + 34.0**2
    expected_spacer = (os_["width_mm"] * os_["height_mm"] - math.pi / 4.0 * circles_spacer) * os_["thickness_mm"]
    assert spacer_res["cad"]["volume_mm3"] == pytest.approx(expected_spacer, rel=0.005)

    # 3. Collar adapter (120 mm fan + tapered collar frustum shell).
    collar_res = _run_cli_cad(python, _collar_spec(), tmp_path / "collar")
    oc = collar_res["outline_mm"]
    t = oc["thickness_mm"]
    plate_part = (oc["width_mm"] * oc["height_mm"] - math.pi / 4.0 * (4 * 4.7**2 + 96.0**2)) * t
    r0, r1, r_bore, length = 103.1 / 2.0, 100.1 / 2.0, 96.0 / 2.0, 30.0
    frustum_shell = (math.pi * length / 3.0) * (r0**2 + r0 * r1 + r1**2) - math.pi * r_bore**2 * length
    assert collar_res["cad"]["volume_mm3"] == pytest.approx(plate_part + frustum_shell, rel=0.005)


RAILS = [[3.875, 0.0], [314.125, 0.0], [4.125, 112.25], [310.875, 112.25]]


def _square(pitch: float) -> list[list[float]]:
    return [[0.0, 0.0], [pitch, 0.0], [pitch, pitch], [0.0, pitch]]


def _three_fans(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {"form": "plate", "thickness_mm": 3.0, "bed_mm": [350.0, 350.0], "sides": [
        {"name": "rails", "holes": RAILS, "screw": "M2"},
        {"name": "fan_rear", "holes": _square(105), "screw": "M4", "aperture_mm": 116, "at_mm": [-105.5, 0.0]},
        {"name": "fan_mid", "holes": _square(82.5), "screw": "M4", "aperture_mm": 88, "at_mm": [0.5, 0.0]},
        {"name": "fan_front", "holes": _square(105), "screw": "M4", "aperture_mm": 116, "at_mm": [106.5, 0.0]}]}
    spec.update(overrides)
    return spec


def test_falling_short_of_a_rule_of_thumb_is_unknown_with_the_plastic_left_and_the_solid_is_still_allowed() -> None:
    res = design(_three_fans())
    checks = {c["id"]: c for c in res["checks"]}
    assert checks["geometry_possible"]["status"] == "pass" and checks["geometry_possible"]["least_plastic_mm"] > 0.8
    for cid in ("hole_web", "pattern_collision", "aperture_rim"):
        assert checks[cid]["status"] == "unknown" and checks[cid]["below_rule_of_thumb"] is True, cid
        assert checks[cid]["detail"].startswith("falls short of a rule of thumb")
    assert res["verdict"] == "unknown" and res["buildable"] is True


def test_too_big_for_the_bed_fails_but_is_still_buildable() -> None:
    res = design(_three_fans(bed_mm=[220.0, 220.0]))
    bed = {c["id"]: c for c in res["checks"]}["bed_fit"]
    assert bed["status"] == "fail" and "split it" in bed["detail"]
    assert res["verdict"] == "fail" and res["buildable"] is True


def test_geometry_that_cannot_be_made_fails_and_is_not_buildable() -> None:
    overlap = _three_fans()
    overlap["sides"][1]["at_mm"] = [-155.0, 3.6]  # a fan screw lands on a rail screw
    res = design(overlap)
    checks = {c["id"]: c for c in res["checks"]}
    assert checks["geometry_possible"]["status"] == "fail" and "overlap" in checks["geometry_possible"]["detail"]
    assert res["verdict"] == "fail" and res["buildable"] is False
    assert not any(c.get("below_rule_of_thumb") for c in res["checks"])  # nothing is softened when the part is impossible
    thin_wall = design({"form": "spacer", "side_a": {"holes": _square(32), "screw": "M3", "aperture_mm": 40.5},
                        "thickness_mm": 15.0, "outline_mm": [41.0, 41.0], "bed_mm": [220.0, 220.0]})
    possible = {c["id"]: c for c in thin_wall["checks"]}["geometry_possible"]
    assert possible["status"] == "fail" and "0.8 mm a wall needs" in possible["detail"] and thin_wall["buildable"] is False


def test_a_screw_head_inside_a_declared_body_stays_a_failure() -> None:
    res = design({"form": "plate", "side_a": {"holes": _square(71.5), "screw": "M4", "keepout": [80.0, 80.0]},
                  "side_b": {"holes": [[0.0, 0.0], [0.0, 30.0]], "screw": "M3"}, "offset_mm": [0.0, 0.0],
                  "bed_mm": [220.0, 220.0]})
    clash = {c["id"]: c for c in res["checks"]}["pattern_collision"]
    assert clash["status"] == "fail" and clash["hard_fail"] is True and res["buildable"] is False


def test_a_fixed_outline_makes_the_spacer_the_size_of_the_fan_it_sits_between() -> None:
    spec = {"form": "spacer", "side_a": {"holes": _square(32), "screw": "M3", "aperture_mm": 37}, "thickness_mm": 15.0,
            "bed_mm": [220.0, 220.0]}
    grown = design(spec)
    assert grown["outline_mm"]["width_mm"] > 44.0
    fixed = design({**spec, "outline_mm": [40.0, 40.0]})
    assert (fixed["outline_mm"]["width_mm"], fixed["outline_mm"]["height_mm"]) == (40.0, 40.0)
    assert fixed["inputs"]["outline_mm"] == {"value": [40.0, 40.0], "basis": "given"}
    checks = {c["id"]: c for c in fixed["checks"]}
    assert checks["hole_edge_distance"]["status"] == "unknown" and checks["hole_edge_distance"]["below_rule_of_thumb"]
    assert checks["geometry_possible"]["status"] == "pass" and fixed["buildable"] is True
    assumed = design({**spec, "outline_mm": {"value": [40.0, 40.0], "basis": "assumed"}})
    assert "outline_mm" in assumed["assumed_inputs"] and assumed["verdict"] == "unknown"
    with pytest.raises(ValueError):
        design({**spec, "outline_mm": [40.0, 0.0]})


def test_cli_writes_the_solid_and_template_for_an_oversize_plate_and_none_for_an_impossible_one(tmp_path: Path) -> None:
    oversize = tmp_path / "oversize"
    spec_path = tmp_path / "a.json"
    spec_path.write_text(json.dumps(_three_fans(bed_mm=[220.0, 220.0])), encoding="utf-8")
    assert main(["--spec", str(spec_path), "--out", str(oversize)]) == 0
    assert (oversize / "template.svg").is_file()
    impossible = _three_fans()
    impossible["sides"][1]["at_mm"] = [-155.0, 3.6]
    spec_path.write_text(json.dumps(impossible), encoding="utf-8")
    out = tmp_path / "impossible"
    assert main(["--spec", str(spec_path), "--out", str(out)]) == 0
    assert not (out / "template.svg").exists() and not (out / "bracket.step").exists()
    assert "cannot be made" in json.loads((out / "design.json").read_text())["summary"]


def test_a_collar_that_overhangs_the_plate_or_buries_a_hole_cannot_be_made() -> None:
    res = design({"form": "plate", "outline_mm": [30, 30], "offset_mm": [0, 0],
                  "side_a": {"screw": "M3", "holes": [[-10, 0], [10, 0]]},
                  "side_b": {"holes": [], "aperture_mm": 10, "collar": {"outer_mm": 36, "length_mm": 15}}})
    possible = {c["id"]: c for c in res["checks"]}["geometry_possible"]
    assert possible["status"] == "fail" and "overhangs the plate edge" in possible["detail"]
    assert "would bury it" in possible["detail"] and res["buildable"] is False


def test_a_sliver_between_two_openings_cannot_be_made_and_openings_that_meet_are_one() -> None:
    side = {"screw": "M3", "holes": [[0, 20], [0, -20]], "aperture_mm": 20}
    sliver = design({"form": "plate", "offset_mm": [20.2, 0], "side_a": side, "side_b": side})
    possible = {c["id"]: c for c in sliver["checks"]}["geometry_possible"]
    assert possible["status"] == "fail" and "0.8 mm a wall needs" in possible["detail"] and sliver["buildable"] is False
    joined = design({"form": "plate", "offset_mm": [12, 0], "side_a": side, "side_b": side, "bed_mm": [220, 220]})
    assert {c["id"]: c for c in joined["checks"]}["geometry_possible"]["status"] == "pass"


def test_an_assumed_hole_allowance_holds_the_geometry_check_at_unknown() -> None:
    res = design({"form": "plate", "side_a": {"screw": "M3", "holes": [[0, 0], [20, 0]]},
                  "side_b": {"screw": "M3", "holes": [[0, 0], [20, 0]]}, "bed_mm": [220, 220],
                  "printed_hole_allowance_mm": {"value": 0.2, "basis": "assumed"}})
    possible = {c["id"]: c for c in res["checks"]}["geometry_possible"]
    assert possible["status"] == "unknown" and possible["assumed_dependencies"] == ["printed_hole_allowance_mm"]


def test_a_bracket_that_fails_its_stress_check_is_not_buildable(tmp_path: Path) -> None:
    from hardware_splicer.adapter_bracket import build

    res = design({"form": "plate", "thickness_mm": 3, "load_n": 500, "lever_mm": 100, "allowable_mpa": 10,
                  "bed_mm": [220, 220], "offset_mm": [0, 40], "side_a": {"screw": "M3", "holes": [[0, 0], [60, 0]]},
                  "side_b": {"screw": "M3", "holes": [[0, 0], [60, 0]]}})
    assert {c["id"]: c for c in res["checks"]}["bending_stress"]["status"] == "fail"
    assert res["verdict"] == "fail" and res["buildable"] is False
    with pytest.raises(ValueError, match="refusing to build"):
        build(res, tmp_path)

