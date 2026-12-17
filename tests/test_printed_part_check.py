"""hs_printed_part_check with the solver and the slicer stood in for."""
from __future__ import annotations

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import prusaslicer as ps


def _row(share, on_part, contact=100.0):
    return {"ok": True, "support_share": share, "support_g": share * 40, "support_on_part_g": on_part, "grams": 40.0,
            "seconds": 3600, "bed_contact_mm2": contact, "height_mm": 30.0}


def _setup(monkeypatch, tmp_path, as_printed_fos):
    step = tmp_path / "jaw.step"
    step.write_text("ISO-10303-21;", encoding="utf-8")
    calls = []

    def stall_case(args, step_path, on_progress=None):
        calls.append(args)
        spec = args.get("as_printed")
        if not spec:
            return ({"factor_of_safety": 3.7, "by_print_up": {
                "x": {"factor_of_safety": 1.6, "tension_across_layers_mpa": 10.6, "tension_converged": True},
                "y": {"factor_of_safety": 3.7, "tension_across_layers_mpa": 4.5, "tension_converged": True},
                "z": {"factor_of_safety": 2.21, "tension_across_layers_mpa": 7.7, "tension_converged": True}}}, [], "solid ok")
        fos = as_printed_fos[spec["fill_density"] + str(spec["overrides"].get("perimeters", 2))]
        return ({"factor_of_safety": fos, "governs": "layer bond", "converged": True,
                 "as_printed": {"core_fos": 1.5, "core_fos_if_stretch_dominated": 3.0,
                                "slice": {"grams": 20 + fos, "support_g": 2.0, "seconds": 7200}}},
                [] if fos >= 2 else [f"factor of safety {fos} is below the required 2 (layer bond)"], f"as printed {fos}")

    monkeypatch.setattr(tb, "_stall_case", stall_case)
    monkeypatch.setattr(ps, "step_to_stl", lambda step, out, **kw: out)
    monkeypatch.setattr(ps, "slice_directions", lambda stl, directions=ps.DIRECTIONS, **kw: {"directions": {
        "+x": _row(0.10, 0.0), "-x": _row(0.11, 0.0), "+y": _row(0.28, 11.0), "-y": _row(0.28, 11.0),
        "+z": _row(0.17, 0.3), "-z": _row(0.19, 0.3)}})
    return step, calls


def test_recommends_the_lightest_profile_that_holds_as_printed(monkeypatch, tmp_path):
    step, calls = _setup(monkeypatch, tmp_path, {"15%2": 0.71, "15%4": 1.9, "30%4": 2.2})
    env = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "clamp_at": [[0, 0, 1]],
                                            "load_at": [[0, 0, 2]], "force_n": [1, 0, 0]})
    r = env["result"]
    assert r["direction"]["choice"]["up"] == "+z"  # x fails solid, y lays 28% support
    assert [p["profile"] for p in r["profiles"]] == ["default", "4_perimeters", "so101"]
    assert all(c["as_printed"]["up"] == "+z" for c in calls[1:])
    assert r["recommended"]["profile"] == "so101" and not env["ok"]  # the core flag below keeps it from a clean pass
    assert env["summary"].startswith("print +z up with so101 (SO-101's own print file")
    assert "factor of safety 2.2 as printed (solid 2.21)" in env["summary"]
    assert env["problems"] == ["so101: the sparse core may crush, 1.5 to 3.0"]


def test_says_so_when_no_profile_holds(monkeypatch, tmp_path):
    step, _ = _setup(monkeypatch, tmp_path, {"15%2": 0.71, "15%4": 1.2, "30%4": 1.6})
    env = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "force_n": [1, 0, 0],
                                            "profiles": ["default", "so101"]})
    assert not env["ok"] and env["result"]["recommended"] is None
    assert env["summary"] == "no print profile holds at 2 printed +z up (solid 2.21); best so101 at 1.6"
    bad = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "profiles": ["nope"]})
    assert not bad["ok"] and bad["problems"][0].startswith("unknown print profile nope")


def test_an_outside_part_is_healed_and_its_small_holes_filled_first(monkeypatch, tmp_path):
    from hardware_splicer import cad_prepare

    step, calls = _setup(monkeypatch, tmp_path, {"15%2": 2.4, "15%4": 2.6, "30%4": 3.0})
    seen = {}

    def prepare_step(path, out_dir, *, fill_holes_below_mm=0.0, timeout_s=600):
        seen.update(path=path, fill=fill_holes_below_mm)
        return {"step": tmp_path / "jaw_prepared.step", "stl": tmp_path / "jaw_prepared.stl",
                "before": {"faces": 189}, "after": {"faces": 169, "small_cylinder_faces_removed": 19, "valid": True, "solids": 1}}

    monkeypatch.setattr(cad_prepare, "prepare_step", prepare_step)
    env = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "force_n": [1, 0, 0],
                                            "fill_holes_below_mm": 1.0, "profiles": ["default"]})
    assert seen == {"path": step, "fill": 1.0}
    assert env["result"]["prepared"]["after"]["small_cylinder_faces_removed"] == 19
    assert env["result"]["step"] == str(step)  # the part asked about, not the prepared copy
    assert env["summary"].endswith("; 19 small hole faces filled before meshing (their local stress raisers are not checked)")


def test_prepare_step_fills_a_small_hole_for_real(tmp_path):
    import subprocess

    import pytest

    from hardware_splicer import cad_prepare
    from hardware_splicer.integrations.mesh2cad import cad_python

    py = cad_python()
    if py is None:
        pytest.skip("no CAD interpreter")
    src = tmp_path / "plate.step"
    subprocess.run([str(py), "-c", "import cadquery as cq, sys; cq.exporters.export(cq.Workplane().box(20, 20, 4)"
                    ".faces('>Z').workplane().hole(1.5), sys.argv[1])", str(src)], check=True)
    out = cad_prepare.prepare_step(src, tmp_path / "out", fill_holes_below_mm=1.0)
    assert out["after"]["small_cylinder_faces_removed"] >= 1
    assert out["after"]["volume_cm3"] == pytest.approx(1.6, abs=0.01)  # 20 x 20 x 4 mm, the hole filled
    assert out["after"]["volume_cm3"] > out["before"]["volume_cm3"]
    assert out["stl"].is_file() and out["step"].is_file()


def test_a_given_build_direction_is_checked_as_given(monkeypatch, tmp_path):
    step, calls = _setup(monkeypatch, tmp_path, {"15%2": 2.4, "15%4": 2.6, "30%4": 3.0})
    env = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "force_n": [1, 0, 0], "up": "-x",
                                            "profiles": ["default"]})
    assert all(c["as_printed"]["up"] == "-x" for c in calls[1:]) and "up" not in calls[0]
    assert env["result"]["direction"]["note"].startswith("print -x up as given: factor of safety 1.6 solid")


def test_prepare_step_reports_a_sliver_face_for_real(tmp_path):
    import subprocess

    import pytest

    from hardware_splicer import cad_prepare
    from hardware_splicer.integrations.mesh2cad import cad_python

    py = cad_python()
    if py is None:
        pytest.skip("no CAD interpreter")
    src = tmp_path / "ledge.step"
    # a 42 mm wall and a 41.8 mm wall behind it: a 0.1 mm ledge on each side, the round-3 carriage's defect
    subprocess.run([str(py), "-c", "import cadquery as cq, sys; a = cq.Workplane().box(10, 42, 30, centered=(False, True, False));"
                    " b = cq.Workplane().box(10, 41.8, 30, centered=(False, True, False)).translate((10, 0, 0));"
                    " cq.exporters.export(a.union(b), sys.argv[1])", str(src)], check=True)
    out = cad_prepare.prepare_step(src, tmp_path / "out")
    widths = sorted(s["width_mm"] for s in out["after"]["slivers"])
    assert len(widths) == 2 and widths[0] == pytest.approx(0.1, abs=0.01)
    plain = tmp_path / "plain.step"
    subprocess.run([str(py), "-c", "import cadquery as cq, sys; cq.exporters.export(cq.Workplane().box(20, 20, 4)"
                    ".faces('>Z').workplane().hole(1.5), sys.argv[1])", str(plain)], check=True)
    assert cad_prepare.prepare_step(plain, tmp_path / "out2")["after"]["slivers"] == []


def test_a_mesh_that_runs_out_of_memory_names_the_sliver(monkeypatch, tmp_path):
    from hardware_splicer import cad_prepare

    step, _ = _setup(monkeypatch, tmp_path, {"15%2": 2.4, "15%4": 2.6, "30%4": 3.0})
    monkeypatch.setattr(cad_prepare, "prepare_step", lambda path, out_dir, **kw: {
        "step": tmp_path / "p.step", "stl": tmp_path / "p.stl", "before": {"faces": 97},
        "after": {"faces": 89, "valid": True, "solids": 1, "small_cylinder_faces_removed": 0,
                  "slivers": [{"width_mm": 0.1, "near_mm": [[36, 20.9, 32], [36, 21, 62]]}]}})
    monkeypatch.setattr(tb, "_stall_case", lambda args, step_path, on_progress=None: (
        None, ["solve.static failed: limit reached"], "solve.static failed: limit reached"))
    env = tb.call("hs_printed_part_check", {"step": str(step), "axis_mm": [0, 0, 0], "force_n": [1, 0, 0], "prepare": True})
    assert not env["ok"]
    assert "1 face(s) under 0.3 mm wide (narrowest 0.1 mm" in env["summary"]
    assert any("sliver" in p for p in env["problems"])
