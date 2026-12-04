"""Tests for the as-printed solid map and the as-printed stress judgement (no slicer or FieldCraft needed)."""
from __future__ import annotations

import pytest

from hardware_splicer import print_layout as pl
from hardware_splicer.integrations import fieldcraft


def _gcode(layers):
    """layers: list of [(type, [(x, y), ...]), ...] per layer at 0.2 mm."""
    out = []
    for i, feats in enumerate(layers):
        out += [";LAYER_CHANGE", f";Z:{0.2 * (i + 1):.1f}"]
        for kind, pts in feats:
            out += [f";TYPE:{kind}", f"G1 X{pts[0][0]} Y{pts[0][1]}"]
            out += [f"G1 X{x} Y{y} E0.5" for x, y in pts[1:]]
    return "\n".join(out)


SQUARE = [(100, 100), (110, 100), (110, 110), (100, 110), (100, 100)]


def test_the_map_marks_solid_extrusions_and_leaves_sparse_infill_and_support_layers_out():
    layers = [
        [("External perimeter", SQUARE), ("Solid infill", [(101, 105), (109, 105)])],
        [("Support material", [(120, 120), (121, 121)])],  # a support-only layer between the part's own
        [("External perimeter", SQUARE), ("Internal infill", [(101, 105), (109, 105)])],
    ]
    bounds = {"min": [-5, -5, 0], "max": [5, 5, 0.4]}  # the part's turned bounds, centred on the origin
    lay = pl.read_layout(_gcode(layers), "+z", bounds)
    assert lay.solid.shape[0] == 2 and lay.layer_tops == [0.2, 0.6]  # the support layer is dropped
    assert lay.offset == (105.0, 105.0, 0.0)
    # the outline is solid on both layers; the middle is solid infill below, sparse above
    assert lay.solid_at([(-5, 0, 0.1), (-5, 0, 0.35)]) == [True, True]
    assert lay.solid_at([(0, 0, 0.1), (0, 0, 0.35), (0, 2, 0.1)]) == [True, False, False]


def test_the_map_follows_the_turned_frame():
    lay = pl.read_layout(_gcode([[("External perimeter", SQUARE)]]), "+y", {"min": [-5, -5, 0], "max": [5, 5, 0.2]})
    # +y up turns (x, y, z) into (x, -z, y): a point at design z = 5 is turned to print y = -5, the square's edge
    assert lay.solid_at([(0, 0.1, 5)]) == [True]
    assert lay.solid_at([(0, 0.1, 0)]) == [False]


def test_element_solid_fraction_samples_five_points():
    lay = pl.read_layout(_gcode([[("External perimeter", SQUARE)]]), "+z", {"min": [-5, -5, 0], "max": [5, 5, 0.2]})
    coords = {1: (-5, -5, 0.0), 2: (-5, 5, 0.0), 3: (-5, 0, 0.2), 4: (-4.6, 0, 0.1),  # hugging the x = -5 wall
              5: (0, 0, 0.0), 6: (1, 0, 0.0), 7: (0, 1, 0.0), 8: (0, 0, 0.2)}  # in the middle
    frac = pl.element_solid_fraction(lay, {1: [1, 2, 3, 4], 2: [5, 6, 7, 8]}, coords)
    assert frac[1] == 1.0 and frac[2] == 0.0


def test_core_properties_follow_gibson_ashby_bending_scaling():
    core = pl.core_properties(2300, 51, 0.15)
    assert core["young"] == pytest.approx(2300 * 0.0225)
    assert core["strength_mpa"] == pytest.approx(0.3 * 0.15 ** 1.5 * 51)
    with pytest.raises(ValueError):
        pl.core_properties(2300, 51, 0)


def test_deck_elements_read_wrapped_lines(tmp_path):
    deck = tmp_path / "m.inp"
    deck.write_text("*NODE\n1, 0, 0, 0\n*ELEMENT, TYPE=C3D10, ELSET=all\n7, 1, 2, 3, 4, 5, 6, 7, 8,\n9, 10\n"
                    "8, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20\n*NSET, NSET=x\n1\n", encoding="utf-8")
    assert fieldcraft.read_deck_elements(deck) == {7: list(range(1, 11)), 8: list(range(11, 21))}


def test_link_check_as_printed_slices_the_part_and_passes_the_layout_and_core(monkeypatch, tmp_path):
    from hardware_splicer import engineering_toolbelt as tb

    sliced = {}

    def layout_for(stl, up, *, fill_density, overrides=None, keep=None):
        sliced.update(stl=stl, up=up, fill=fill_density, overrides=overrides)
        return "LAYOUT", {"grams": 20.0, "support_g": 1.0, "seconds": 3600, "settings": {}}

    seen = {}

    def stall_check(step, **kw):
        seen.update(kw)
        return {"max_von_mises_mpa": 9.0, "factor_of_safety": 1.4, "converged": True, "reading": "ok",
                "equilibrium_error_pct": 0.0, "stopped": None, "mesh_series": [{"mesh_size_mm": 2.5}, {"mesh_size_mm": 1.8}],
                "clamp_faces": [1], "load_faces": [2], "governs": "layer bond", "by_print_up": None,
                "print_up": "z", "best_print_up": None,
                "as_printed": {"print_up": "+z", "core": kw["core"], "core_peaks_mpa": [0.5, 0.65], "core_fos": 1.37,
                               "core_fos_if_stretch_dominated": 3.92, "core_converged": False}}

    monkeypatch.setattr(pl, "layout_for", layout_for)
    monkeypatch.setattr(fieldcraft, "stall_check", stall_check)
    env = tb.call("hs_fem_link_check", {"step": str(tmp_path / "jaw.step"), "axis_mm": [0, 0, 0], "clamp_faces": [1],
                                        "load_faces": [2], "effort_nm": 1.0,
                                        "as_printed": {"up": "+z", "overrides": {"perimeters": 4}}})
    assert sliced == {"stl": tmp_path / "jaw.stl", "up": "+z", "fill": "15%", "overrides": {"perimeters": 4}}
    assert seen["layout"] == "LAYOUT" and seen["print_up"] == "z"
    assert seen["core"]["relative_density"] == 0.15 and seen["core"]["young"] == pytest.approx(51.75)
    assert env["summary"].startswith("as printed +z up at 15% infill: peak von Mises 9.0 MPa")
    assert env["problems"][0] == "factor of safety 1.4 is below the required 2 (layer bond)"
    assert env["problems"][1] == "the sparse core may crush: its peak 0.65 MPa gives 1.37 (bending-dominated) to 3.92 (stretch-dominated)"
    assert env["problems"][2] == "the core's peak moved with the mesh (0.5, 0.65 MPa)"
    assert env["result"]["as_printed"]["slice"]["fill_density"] == "15%"


def test_load_scale_scales_the_stall_load_and_is_named(monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb

    seen = {}

    def stall_check(step, **kw):
        seen.update(kw)
        return {"max_von_mises_mpa": 4.0, "factor_of_safety": 5.0, "converged": True, "reading": "ok",
                "equilibrium_error_pct": 0.0, "stopped": None, "mesh_series": [{"mesh_size_mm": 2.5}],
                "clamp_faces": [1], "load_faces": [2], "governs": "von Mises", "by_print_up": None,
                "print_up": None, "best_print_up": None}

    monkeypatch.setattr(fieldcraft, "stall_check", stall_check)
    env = tb.call("hs_fem_link_check", {"step": "j.step", "axis_mm": [0, 0, 0], "clamp_faces": [1], "load_faces": [2],
                                        "force_n": [0, 0, 30.0], "load_scale": 0.5})
    assert seen["force_n"] == [0, 0, 15.0] and env["summary"].startswith("at 50% of the servo's stall: ")
    bad = tb.call("hs_fem_link_check", {"step": "j.step", "axis_mm": [0, 0, 0], "clamp_faces": [1], "load_faces": [2],
                                        "effort_nm": 1.0, "load_scale": 1.5})
    assert not bad["ok"] and bad["problems"] == ["load_scale must be in (0, 1]"]


def test_committed_as_printed_record_holds_together():
    import json
    from pathlib import Path

    rec = json.loads((Path(__file__).resolve().parents[1] / "projects/hs-arm-a/fea/as_printed.json").read_text(encoding="utf-8"))
    rows = {(r["revision"], r["part"], r["settings"], r["load"]): r for r in rec["rows"]}
    for r in rec["rows"]:
        assert r["factor_of_safety"] > 0 and r["core_fos_range"][0] <= r["core_fos_range"][1]
    # linear: half the load doubles the factor of safety
    for rev in ("A", "B"):
        full, half = rows[(rev, "gripper_jaw", "default", "stall")], rows[(rev, "gripper_jaw", "default", "50% of stall (gripper torque limit)")]
        assert abs(half["factor_of_safety"] - 2 * full["factor_of_safety"]) <= 0.02
    # rev A's recipe: Prusa's default everywhere but the turntable (SO-101's), gripper limited to 50%
    recipe = {p: rows[("A", p, "so101" if p == "turntable" else "default",
                       "50% of stall (gripper torque limit)" if p == "gripper_jaw" else "stall")]["factor_of_safety"]
              for p in ("gripper_jaw", "gripper_base", "wrist", "forearm", "upper_arm", "base_housing", "turntable")}
    assert min(recipe.values()) >= 2, recipe
    assert rec["shoulder_torque"]["A"]["shoulder_stall_share"]["default_15pct_all"] <= rec["shoulder_torque"]["A"]["limit"]
    # the cited SO-101 figures are the tool's converged run: holds at its own settings and LeRobot's limit, not at 15%
    tool = rec["validation"]["tool_run"]["profiles"]
    assert tool["so101"]["factor_of_safety"] * 2 >= 4 > tool["default"]["factor_of_safety"] * 2
    peaks = tool["so101"]["peak_von_mises_mpa_by_mesh"]
    assert abs(peaks[-1] - peaks[-2]) / peaks[-1] < 0.1
