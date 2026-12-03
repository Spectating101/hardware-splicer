"""Tests for the FieldCraft CLI MCP integration (run without fieldcraft-cli installed)."""
from __future__ import annotations

import sys

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import fieldcraft


def test_probe_chunks_covers_ranges_exactly():
    assert fieldcraft.probe_chunks(0) == []
    assert fieldcraft.probe_chunks(1) == [(1, 1)]
    assert fieldcraft.probe_chunks(9999) == [(1, 9999)]
    assert fieldcraft.probe_chunks(10000) == [(1, 9999), (10000, 10000)]

    chunks = fieldcraft.probe_chunks(25000, size=9999)
    assert chunks == [(1, 9999), (10000, 19998), (19999, 25000)]
    covered = [node for first, last in chunks for node in range(first, last + 1)]
    assert covered == list(range(1, 25001))
    assert all(last - first + 1 <= 10000 for first, last in chunks)

    with pytest.raises(ValueError):
        fieldcraft.probe_chunks(10, size=0)
    with pytest.raises(ValueError):
        fieldcraft.probe_chunks(10, size=10001)


def test_fieldcraft_cli_honours_env_and_returns_none_for_missing(tmp_path, monkeypatch):
    fake = tmp_path / "fieldcraft-cli"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake))
    assert fieldcraft.fieldcraft_cli() == fake

    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    assert fieldcraft.fieldcraft_cli() is None


def test_link_stall_check_raises_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    step = tmp_path / "link.step"
    step.write_text("ISO-10303-21;\n", encoding="utf-8")
    with pytest.raises(fieldcraft.FieldCraftUnavailable):
        fieldcraft.link_stall_check(
            step,
            [0],
            [1],
            [0.0, 0.0, 0.0],
            1.5,
            material=tb.DEFAULT_PLA_MATERIAL,
        )


def test_hs_fem_link_check_returns_ok_false_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    env = tb.call(
        "hs_fem_link_check",
        {
            "step": str(tmp_path / "link.step"),
            "clamp_faces": [0],
            "load_faces": [1],
            "axis_mm": [0.0, 0.0, 0.0],
            "effort_nm": 1.5,
        },
    )
    assert not env["ok"]
    assert env["problems"]
    assert "100% infill" in (env["claim_boundary"] or "")


def test_fieldcraft_session_against_fake_mcp_server(tmp_path, monkeypatch):
    fake_cli = tmp_path / "fake-fieldcraft-cli"
    fake_cli.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "for raw in sys.stdin:\n"
        "    raw = raw.strip()\n"
        "    if not raw:\n"
        "        continue\n"
        "    req = json.loads(raw)\n"
        "    method = req.get('method')\n"
        "    req_id = req.get('id')\n"
        "    if method == 'initialize':\n"
        "        resp = {'jsonrpc': '2.0', 'id': req_id, 'result': {'protocolVersion': '2024-11-05', 'capabilities': {}}}\n"
        "        sys.stdout.write(json.dumps(resp) + '\\n')\n"
        "        sys.stdout.flush()\n"
        "    elif method == 'notifications/initialized':\n"
        "        continue\n"
        "    elif method == 'tools/call':\n"
        "        args = (req.get('params') or {}).get('arguments') or {}\n"
        "        cmd = args.get('command')\n"
        "        if cmd == 'fail.cmd':\n"
        "            result = {'isError': True, 'content': [{'type': 'text', 'text': 'simulated failure'}]}\n"
        "        else:\n"
        "            payload = {'ok': True, 'out': {'command': cmd, 'params': args.get('params')}}\n"
        "            result = {'isError': False, 'content': [{'type': 'text', 'text': json.dumps(payload)}]}\n"
        "        sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req_id, 'result': result}) + '\\n')\n"
        "        sys.stdout.flush()\n",
        encoding="utf-8",
    )
    fake_cli.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake_cli))

    with fieldcraft.FieldCraftSession(tmp_path) as fc:
        out = fc.execute("geometry.bodies", {"all": True})
        assert out == {"command": "geometry.bodies", "params": {"all": True}}
        with pytest.raises(fieldcraft.FieldCraftError, match="simulated failure"):
            fc.execute("fail.cmd", {})


def test_point_triangle_distance_regions():
    a, b, c = (0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0)
    assert fieldcraft.point_triangle_distance((0.5, 0.5, 3.0), a, b, c) == pytest.approx(3.0)  # above the face
    assert fieldcraft.point_triangle_distance((-1.0, -1.0, 0.0), a, b, c) == pytest.approx(2 ** 0.5)  # past vertex a
    assert fieldcraft.point_triangle_distance((1.0, -2.0, 0.0), a, b, c) == pytest.approx(2.0)  # beside edge ab
    assert fieldcraft.point_triangle_distance((2.0, 2.0, 0.0), a, b, c) == pytest.approx(2 ** 0.5)  # beside edge bc


def _square(z):
    return [((0.0, 0.0, z), (1.0, 0.0, z), (1.0, 1.0, z)), ((0.0, 0.0, z), (1.0, 1.0, z), (0.0, 1.0, z))]


def test_pick_faces_names_the_face_and_refuses_far_or_edge_points():
    tris = {3: _square(0.0), 7: _square(5.0), 9: [((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 5.0))]}
    picks = fieldcraft.pick_faces(tris, [[0.5, 0.5, 0.0], [0.5, 0.5, 5.1]], tolerance_mm=0.5)
    assert [p["face"] for p in picks] == [3, 7]
    assert picks[1]["distance_mm"] == pytest.approx(0.1, abs=1e-6)
    with pytest.raises(fieldcraft.FieldCraftError, match="no face within"):
        fieldcraft.pick_faces(tris, [[0.6, 0.5, 2.5]], tolerance_mm=0.5)
    with pytest.raises(fieldcraft.FieldCraftError, match="on the edge between faces"):
        fieldcraft.pick_faces(tris, [[0.0, 0.5, 0.0]])


def test_read_binary_stl_round_trip(tmp_path):
    import struct

    tri = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    data = b"\0" * 80 + struct.pack("<I", 1) + struct.pack("<12fH", 0, 0, 1, *tri[0], *tri[1], *tri[2], 0)
    path = tmp_path / "f.stl"
    path.write_bytes(data)
    assert fieldcraft.read_binary_stl(path) == [tri]


def test_read_deck_nodes_and_disc_filter(tmp_path):
    deck = tmp_path / "m.inp"
    deck.write_text(
        "*HEADING\n** Nodes\n*NODE\n1, 0.0, 0.0, 0.0\n2, 5.0, 1.0, 0.0\n3, 0.0, 9.0, 12.0\n4, 3.0, 0.0, 4.0\n"
        "*ELEMENT, TYPE=C3D10\n1, 1, 2, 3, 4\n*NSET, NSET=clamp_faces\n1, 2, 3\n4\n*NSET, NSET=other\n2\n"
        "*OUTPUT, FIELD, OP=NEW\n*NODE OUTPUT\nU\n",
        encoding="utf-8",
    )
    coords, sets = fieldcraft.read_deck_nodes(deck, ["clamp_faces"])
    assert coords[2] == (5.0, 1.0, 0.0) and len(coords) == 4
    assert sets == {"clamp_faces": [1, 2, 3, 4]}
    # Axis along y through the origin: radial distance ignores y.
    held = fieldcraft.nodes_within_radius(coords, sets["clamp_faces"], (0.0, 0.0, 0.0), (0.0, 2.0, 0.0), 5.0)
    assert held == [1, 2, 4]


def test_judge_convergence():
    assert fieldcraft.judge_convergence([{"max_von_mises_mpa": 8.4}])["converged"] is False
    settled = fieldcraft.judge_convergence([{"max_von_mises_mpa": v} for v in (5.95, 8.41, 8.19)])
    assert settled["converged"] is True and settled["change_pct"] == pytest.approx(2.62, abs=0.01)
    moved = fieldcraft.judge_convergence([{"max_von_mises_mpa": v} for v in (20.0, 30.0)])
    assert moved["converged"] is False
    rising = fieldcraft.judge_convergence([{"max_von_mises_mpa": v} for v in (20.0, 23.0, 25.5)])
    assert rising["converged"] is False and "rises at every refinement" in rising["reading"]


def _fake_result(**over):
    res = {
        "max_von_mises_mpa": 8.41, "factor_of_safety": 6.06, "converged": True, "change_pct": 2.6,
        "reading": "the peak moved 2.6% between the two finest meshes", "equilibrium_error_pct": 0.0,
        "stopped": None, "material_source": "test", "mesh_series": [{"mesh_size_mm": 2.5}, {"mesh_size_mm": 1.8}],
        "clamp_faces": [14, 15], "load_faces": [31],
        "governs": "von Mises against in-plane yield (no layer-bond figure)", "by_print_up": None, "print_up": None,
        "best_print_up": None,
    }
    res.update(over)
    return res


def test_hs_fem_link_check_flags_low_factor_unconverged_and_runs_a_study(monkeypatch):
    seen = {}

    def fake(step, **kw):
        seen.update(kw)
        return _fake_result(factor_of_safety=1.19, max_von_mises_mpa=42.8)

    monkeypatch.setattr(fieldcraft, "stall_check", fake)
    env = tb.call("hs_fem_link_check", {"step": "x.step", "axis_mm": [0, 0, 0], "clamp_faces": [1], "load_faces": [2], "effort_nm": 1.5})
    assert seen["mesh_study_mm"] == list(fieldcraft.DEFAULT_MESH_STUDY_MM)
    assert not env["ok"] and any("below the required 2" in p for p in env["problems"])

    monkeypatch.setattr(fieldcraft, "stall_check", lambda step, **kw: (seen.update(kw), _fake_result(converged=False, reading="only one mesh ran"))[1])
    env = tb.call("hs_fem_link_check", {"step": "x.step", "axis_mm": [0, 0, 0], "clamp_faces": [1], "load_faces": [2], "effort_nm": 1.5, "mesh_size_mm": 2.5})
    assert seen["mesh_study_mm"] == [2.5]
    assert env["problems"] == ["not converged: only one mesh ran"]

    monkeypatch.setattr(fieldcraft, "stall_check", lambda step, **kw: _fake_result())
    env = tb.call("hs_fem_link_check", {"step": "x.step", "axis_mm": [0, 0, 0], "clamp_at": [[1, 2, 3]], "load_at": [[4, 5, 6]],
                                        "force_n": [0, 0, 30], "clamp_radius_mm": 9.75})
    assert env["ok"] and env["problems"] == []
    assert env["summary"].endswith("held on face 14, 15 within 9.75 mm of the axis, loaded on face 31")


def test_stall_check_refuses_two_loads_or_missing_faces(tmp_path, monkeypatch):
    fake = tmp_path / "fieldcraft-cli"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake))
    step = tmp_path / "p.step"
    step.write_text("ISO-10303-21;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one load"):
        fieldcraft.stall_check(step, axis_mm=[0, 0, 0], material=tb.DEFAULT_PLA_MATERIAL, clamp_faces=[1], load_faces=[2],
                               effort_nm=1.0, force_n=[0, 0, 1])
    with pytest.raises(ValueError, match="clamp and load faces"):
        fieldcraft.stall_check(step, axis_mm=[0, 0, 0], material=tb.DEFAULT_PLA_MATERIAL, clamp_faces=[1], effort_nm=1.0)


def _runs(vm, tension):
    """Fake mesh runs: von Mises peaks and (x, y, z) peak tensions, coarsest first."""
    return [{"max_von_mises_mpa": v, "max_tension_mpa": dict(zip("xyz", t))} for v, t in zip(vm, tension)]


def test_update_tension_keeps_the_largest_tensile_normal_stress_per_axis():
    tension = {a: {"mpa": 0.0, "node": None} for a in "xyz"}
    fieldcraft._update_tension({"nodes": [
        {"node": 1, "stress": [3.0, -9.0, 1.0, 0.5, 0.0, 0.0]},
        {"node": 2, "stress": [2.0, 4.0, -7.0, 0.0, 0.0, 0.0]},
    ]}, tension)
    # compression never counts against the layer bond
    assert tension == {"x": {"mpa": 3.0, "node": 1}, "y": {"mpa": 4.0, "node": 2}, "z": {"mpa": 1.0, "node": 1}}


def test_judge_layers_takes_the_weaker_of_yield_and_layer_bond_per_build_direction():
    runs = _runs([14.0, 14.3, 14.2], [(10.0, 4.8, 7.3), (10.6, 4.9, 7.4), (10.7, 4.9, 7.4)])
    got = fieldcraft.judge_layers(runs, yield_mpa=51, layer_mpa=17, print_up=None)
    assert got["von_mises_fos"] == pytest.approx(3.57, abs=0.01)
    rows = got["by_print_up"]
    assert rows["x"]["factor_of_safety"] == pytest.approx(1.59, abs=0.01) and rows["x"]["governs"] == "layer bond"
    assert rows["y"]["factor_of_safety"] == pytest.approx(3.47, abs=0.01)
    assert got["best_print_up"] == "y" and got["worst_print_up"] == "x"
    assert got["factor_of_safety"] == rows["y"]["factor_of_safety"] and "the best settled direction" in got["governs"]
    assert rows["y"]["tension_converged"] is True
    chosen = fieldcraft.judge_layers(runs, yield_mpa=51, layer_mpa=17, print_up="x")
    assert chosen["factor_of_safety"] == rows["x"]["factor_of_safety"] and "printed with x up" in chosen["governs"]
    # no layer figure for the material: von Mises alone, as before
    plain = fieldcraft.judge_layers(runs, yield_mpa=51, layer_mpa=None, print_up=None)
    assert plain["by_print_up"] is None and plain["factor_of_safety"] == plain["von_mises_fos"]


def test_stall_check_refuses_a_bad_print_direction_or_clamp_axis(tmp_path, monkeypatch):
    fake = tmp_path / "fieldcraft-cli"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake))
    step = tmp_path / "p.step"
    step.write_text("ISO-10303-21;\n", encoding="utf-8")
    base = dict(axis_mm=[0, 0, 0], material=tb.DEFAULT_PLA_MATERIAL, clamp_faces=[1], load_faces=[2], effort_nm=1.0)
    with pytest.raises(ValueError, match="print_up"):
        fieldcraft.stall_check(step, print_up="up", **base)
    with pytest.raises(ValueError, match="clamp_axis"):
        fieldcraft.stall_check(step, clamp_axis=[0, 0, 0], **base)


def _layered(fos=3.47, best="y", x=1.59, tension_converged=True):
    rows = {a: {"factor_of_safety": f, "layer_fos": f, "governs": "layer bond", "tension_converged": tension_converged,
                "tension_reading": "the peak rises at every refinement"} for a, f in (("x", x), ("y", fos), ("z", 2.29))}
    return _fake_result(factor_of_safety=fos, by_print_up=rows, best_print_up=best,
                        governs=f"layer bond, printed with {best} up (the best direction)")


def test_hs_fem_link_check_flags_a_part_that_holds_only_one_way_up(monkeypatch):
    seen = {}
    monkeypatch.setattr(fieldcraft, "stall_check", lambda step, **kw: (seen.update(kw), _layered())[1])
    args = {"step": "x.step", "axis_mm": [0, 0, 0], "clamp_faces": [1], "load_faces": [2], "effort_nm": 1.5}
    env = tb.call("hs_fem_link_check", args)
    assert env["problems"] == ["holds only if printed the right way: with x up the layers give 1.59; print with y up (3.47) and give print_up"]
    assert seen["material"]["layer_mpa"] == 17 and "interlayer adhesion 17" in seen["material"]["source"]
    monkeypatch.setattr(fieldcraft, "stall_check", lambda step, **kw: (seen.update(kw), {**_layered(), "print_up": "y"})[1])
    env = tb.call("hs_fem_link_check", {**args, "print_up": "y", "clamp_axis": [1, 0, 0]})
    assert env["ok"] and seen["print_up"] == "y" and seen["clamp_axis"] == [1, 0, 0]
    monkeypatch.setattr(fieldcraft, "stall_check", lambda step, **kw: {**_layered(tension_converged=False), "print_up": "y"})
    env = tb.call("hs_fem_link_check", {**args, "print_up": "y"})
    assert env["problems"] == ["tension across the layers (y up) not converged: the peak rises at every refinement"]


def test_hs_fem_build_cases_runs_each_case_from_the_build_folder_with_progress(tmp_path, monkeypatch):
    import json
    (tmp_path / "fea").mkdir()
    cases = {"design": "arm_x", "skipped": [], "cases": [
        {"part": "jaw", "case": "grip", "step": "print/jaw.step", "axis_mm": [1, 2, 3], "force_n": [0, 0, 30.0],
         "clamp_at": [[1, 2, 3]], "load_at": [[4, 5, 6]], "clamp_radius_mm": 10.0, "why": "test", "servo": "S"},
        {"part": "link", "case": "stall", "step": "print/link.step", "axis_mm": [0, 0, 0], "effort_nm": 2.9,
         "clamp_at": [[0, 0, 1]], "load_at": [[0, 0, 2]], "mesh_study_mm": [3.0, 2.4]},
    ]}
    (tmp_path / "fea" / "load_cases.json").write_text(json.dumps(cases), encoding="utf-8")
    calls = []

    def fake(step, *, on_progress=None, **kw):
        calls.append((step, kw))
        if on_progress:  # only a job runner listens
            on_progress({"event": "mesh_done", "index": 1, "of": 1, "mesh_size_mm": 2.5, "peak_mpa": 1.0, "nodes": 10})
        return _fake_result(factor_of_safety=1.5 if step.name == "jaw.step" else 6.0)

    monkeypatch.setattr(fieldcraft, "stall_check", fake)
    events = []
    env = tb.call("hs_fem_build_cases", {"cases": str(tmp_path / "fea" / "load_cases.json")}, progress=events.append)
    assert [c[0] for c in calls] == [tmp_path / "print" / "jaw.step", tmp_path / "print" / "link.step"]
    assert "servo" not in calls[0][1] and calls[0][1]["force_n"] == [0, 0, 30.0] and calls[0][1]["clamp_radius_mm"] == 10.0
    assert calls[1][1]["mesh_study_mm"] == [3.0, 2.4]
    assert [r["factor_of_safety"] for r in env["result"]["cases"]] == [1.5, 6.0]
    assert env["summary"].startswith("2 load cases from arm_x: weakest jaw (grip) at factor of safety 1.5; 1 flagged")
    assert env["problems"] == ["jaw · grip: factor of safety 1.5 is below the required 2 (von Mises against in-plane yield (no layer-bond figure))"]
    assert [e["event"] for e in events] == ["case_start", "mesh_done", "case_done", "case_start", "mesh_done", "case_done"]
    assert events[1]["case"] == "jaw · grip" and events[1]["case_index"] == 1 and events[1]["cases"] == 2
    only = tb.call("hs_fem_build_cases", {"cases": str(tmp_path / "fea" / "load_cases.json"), "parts": ["link"], "mesh_study_mm": [2.0]})
    assert [r["part"] for r in only["result"]["cases"]] == ["link"] and calls[-1][1]["mesh_study_mm"] == [2.0]
    none = tb.call("hs_fem_build_cases", {"cases": str(tmp_path / "fea" / "load_cases.json"), "parts": ["nope"]})
    assert not none["ok"] and none["problems"] == ["no load case matches nope"]


def test_nodes_near_the_clamp_rim_are_those_by_the_held_discs_edge_in_each_held_plane():
    # disc of radius 10 about the y axis through the origin, held in the planes y = 0 and y = 20
    coords = {1: (0.0, 0.0, 0.0), 2: (5.0, 0.0, 0.0), 3: (10.5, 0.0, 0.0), 4: (0.0, 20.0, 9.0), 5: (14.0, 0.0, 0.0),
              6: (10.0, 10.0, 0.0), 7: (0.0, 20.0, 3.0)}
    held = [1, 2, 7]
    near = fieldcraft.nodes_near_clamp_rim(coords, held + [4], (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), 10.0, 2.0)
    # 3 and 4 sit by the rim in a held plane; 6 is at the rim's radius but 10 mm along the axis; 5 is 4 mm out
    assert near == {3, 4}


def test_a_disc_clamp_is_judged_beyond_its_rim_and_a_face_clamp_on_every_node():
    edge = {"away_max_von_mises_mpa": 4.5, "away_peak_xyz_mm": [27.0, -21.0, 106.0], "away_max_tension_mpa": {"x": 4.4, "y": 1.4, "z": 2.0}}
    runs = [{"max_von_mises_mpa": 7.0, "peak_xyz_mm": [1.6, 23.4, 80.3], "max_tension_mpa": {"x": 6, "y": 3, "z": 4}, "clamp_edge": edge}]
    disc, judged = fieldcraft.judged_series(runs)
    assert disc and judged[0]["max_von_mises_mpa"] == 4.5 and judged[0]["max_tension_mpa"]["x"] == 4.4
    assert runs[0]["max_von_mises_mpa"] == 7.0  # the raw run is kept as it was
    plain = [{k: v for k, v in runs[0].items() if k != "clamp_edge"}]
    assert fieldcraft.judged_series(plain) == (False, plain)


def test_the_recommended_direction_is_the_best_whose_layer_tension_settled():
    # y has the highest factor but its tension jumps between meshes; z settled, so z is recommended
    runs = _runs([7.74, 7.71, 7.70], [(6.11, 1.73, 3.71), (6.03, 2.62, 3.67), (6.04, 1.78, 3.78)])
    got = fieldcraft.judge_layers(runs, yield_mpa=51, layer_mpa=17, print_up=None)
    assert got["by_print_up"]["y"]["factor_of_safety"] > got["by_print_up"]["z"]["factor_of_safety"]
    assert got["by_print_up"]["y"]["tension_converged"] is False
    assert got["best_print_up"] == "z" and got["factor_of_safety"] == got["by_print_up"]["z"]["factor_of_safety"]
