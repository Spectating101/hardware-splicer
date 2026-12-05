"""Tests for the PrusaSlicer integration and hs_print_check (run without prusa-slicer installed, except the last)."""
from __future__ import annotations

import json
import os
import struct
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import prusaslicer as ps

BUNDLE = """
[printer:*common*]
bed_shape = 0x0,200x0,200x200,0x200
temperature = 200
[printer:Box 0.4 nozzle]
inherits = *common*
bed_shape = 0x0,250x0,250x210,0x210
printer_variant = 0.4
[print:*base*]
fill_density = 15%
perimeters = 2
[print:Fine]
inherits = *base*
layer_height = 0.1
[filament:*pla*]
temperature = 215
[filament:PLA box]
inherits = "*pla*"
compatible_printers_condition = printer_notes=~/.*BOX.*/
"""


def _stl(path: Path, tris) -> Path:
    buf = bytearray(b"\0" * 80) + struct.pack("<I", len(tris))
    for tri in tris:
        buf += struct.pack("<12fH", 0, 0, 0, *[c for v in tri for c in v], 0)
    path.write_bytes(bytes(buf))
    return path


def test_presets_resolve_through_their_inherits_chains_in_order():
    cfg = ps.slicer_config(BUNDLE, "Box 0.4 nozzle", "Fine", "PLA box", fill_density="100%")
    assert cfg["bed_shape"] == "0x0,250x0,250x210,0x210"  # the child's own value beats its parent's
    assert cfg["temperature"] == "215"  # the filament comes after the printer
    assert cfg["perimeters"] == "2" and cfg["layer_height"] == "0.1" and cfg["fill_density"] == "100%"
    assert cfg["binary_gcode"] == "0" and cfg["support_material"] == "1"
    assert "compatible_printers_condition" not in cfg and "printer_variant" not in cfg
    with pytest.raises(KeyError):
        ps.slicer_config(BUNDLE, "Nope", "Fine", "PLA box")


@pytest.mark.parametrize("up, moved", [("+x", (1, 0, 0)), ("-x", (-1, 0, 0)), ("+y", (0, 1, 0)),
                                       ("-y", (0, -1, 0)), ("+z", (0, 0, 1)), ("-z", (0, 0, -1))])
def test_turning_brings_the_named_direction_up_and_keeps_winding(tmp_path, up, moved):
    origin = (0.0, 0.0, 0.0)
    a, b = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    src = _stl(tmp_path / "t.stl", [(origin, a, b), (origin, moved, (0.5, 0.5, 0.5))])
    ps.write_turned_stl(src, up, tmp_path / "out.stl")
    tris = ps._read_stl(tmp_path / "out.stl")
    assert tris[1][1] == pytest.approx((0.0, 0.0, 1.0))  # the named direction now points up
    # a proper rotation: the first triangle's normal (0, 0, 1) turns like any vector and keeps its length
    n = [tris[0][1][i] - tris[0][0][i] for i in range(3)], [tris[0][2][i] - tris[0][0][i] for i in range(3)]
    cross = (n[0][1] * n[1][2] - n[0][2] * n[1][1], n[0][2] * n[1][0] - n[0][0] * n[1][2], n[0][0] * n[1][1] - n[0][1] * n[1][0])
    assert sum(c * c for c in cross) == pytest.approx(1.0)
    assert cross == pytest.approx(ps._TURN[up](0.0, 0.0, 1.0))


GCODE = """;LAYER_CHANGE
;Z:0.2
;TYPE:Skirt/Brim
G1 X1 Y1 E5
;TYPE:External perimeter
G1 X2 Y2 E2
G1 E-0.8
G1 E0.8
;TYPE:Support material
G1 X3 Y3 E1
;LAYER_CHANGE
;Z:0.4
;TYPE:Perimeter
G1 X4 Y4 E3
;TYPE:Support material interface
G1 X5 Y5 E1 ; interface
; filament used [g] = 10.00
; estimated printing time (normal mode) = 1h 2m 3s
; filament_diameter = 1.75
; first_layer_height = 0.2
; use_relative_e_distances = 1
"""


def test_gcode_reading_counts_only_moves_that_lay_filament():
    r = ps.read_gcode(GCODE)
    assert r["filament_mm_by_type"] == {"External perimeter": 2.0, "Perimeter": 3.0, "Skirt/Brim": 5.0,
                                        "Support material": 1.0, "Support material interface": 1.0}
    assert r["support_share"] == pytest.approx(2 / 12, abs=1e-4)  # the retract and its prime do not count
    assert r["support_g"] == pytest.approx(10 * 2 / 12, abs=0.01)
    assert r["seconds"] == 3723 and r["layers"] == 2 and r["height_mm"] == 0.4
    area = 3.14159265 * 1.75 ** 2 / 4
    assert r["bed_contact_mm2"] == pytest.approx(2 * area / 0.2, abs=0.1)  # the part's first layer, not skirt or support
    assert r["first_layer_support_mm2"] == pytest.approx(area / 0.2, abs=0.1)


def test_best_per_axis_takes_the_sign_with_least_support():
    rows = {"+x": {"ok": True, "support_share": 0.2, "support_g": 2, "grams": 10, "seconds": 9, "bed_contact_mm2": 50, "height_mm": 5},
            "-x": {"ok": True, "support_share": 0.1, "support_g": 1, "grams": 10, "seconds": 9, "bed_contact_mm2": 40, "height_mm": 5},
            "+y": {"ok": False, "error": "too tall"}}
    best = ps.best_per_axis(rows)
    assert set(best) == {"x"} and best["x"]["up"] == "-x"


def _sliced(stl, directions, **_kw):
    table = {"x": (0.10, 3.0), "y": (0.28, 12.0), "z": (0.17, 7.0)}
    out = {"directions": {}}
    for up in directions:
        share, g = table[up[1]]
        out["directions"][up] = {"ok": True, "support_share": share + (0.01 if up[0] == "-" else 0), "support_g": g,
                                 "grams": 40.0, "seconds": 3600, "bed_contact_mm2": 100.0, "height_mm": 40.0,
                                 "settings": {"fill_density": "100%"}}
    return out


def _strength(tmp_path, by):
    rec = {"material": {"layer_mpa": 17}, "revisions": {"B": {"rows": [
        {"part": "jaw", "by_print_up": by}]}}}
    path = tmp_path / "stall.json"
    path.write_text(json.dumps(rec), encoding="utf-8")
    return path


def test_print_check_picks_the_least_support_direction_that_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "slice_directions", _sliced)
    _stl(tmp_path / "jaw.stl", [((0, 0, 0), (1, 0, 0), (0, 1, 0))])
    strength = _strength(tmp_path, {"x": {"factor_of_safety": 1.6, "tension_across_layers_mpa": 10.6, "tension_converged": True},
                                    "y": {"factor_of_safety": 3.7, "tension_across_layers_mpa": 1.0, "tension_converged": True},
                                    "z": {"factor_of_safety": 2.21, "tension_across_layers_mpa": 7.7, "tension_converged": True}})
    events = []
    env = tb.call("hs_print_check", {"stl": str(tmp_path), "strength": str(strength), "revision": "B"}, progress=events.append)
    part = env["result"]["parts"][0]
    assert env["ok"] and part["holds"] == ["y", "z"]  # x fails at 1.6
    assert part["choice"]["up"] == "+z" and part["choice"]["factor_of_safety"] == 2.21
    assert "the strongest way, y up (3.7), takes 28% support" in part["note"]
    assert [e["event"] for e in events] == ["case_start", "case_done"]
    no_rev = tb.call("hs_print_check", {"stl": str(tmp_path), "strength": str(strength)})
    assert not no_rev["ok"] and "give revision" in no_rev["problems"][0]


def test_print_check_prefers_settled_figures_and_breaks_near_ties_by_strength(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "slice_directions", _sliced)
    _stl(tmp_path / "jaw.stl", [((0, 0, 0), (1, 0, 0), (0, 1, 0))])
    # x has least support but its layer figure (which governs) kept moving: the settled y and z come first
    strength = _strength(tmp_path, {"x": {"factor_of_safety": 9.0, "tension_across_layers_mpa": 1.9, "tension_converged": False},
                                    "y": {"factor_of_safety": 3.0, "tension_across_layers_mpa": 1.0, "tension_converged": True},
                                    "z": {"factor_of_safety": 4.0, "tension_across_layers_mpa": 1.0, "tension_converged": False}})
    part = tb.call("hs_print_check", {"stl": str(tmp_path / "jaw.stl"), "strength": str(strength), "revision": "B"})["result"]["parts"][0]
    # z's tension did not converge but von Mises sets its figure (17 / 1.0 > 4.0), so z counts as settled
    assert part["unsettled_axes"] == ["x"] and part["choice"]["up"] == "+z"
    assert part["passed_unsettled"] == ["x"] and "x up would take 10% support at 9.0, but that figure did not settle" in part["note"]


def test_print_check_breaks_near_ties_by_support_standing_on_the_part(tmp_path, monkeypatch):
    def sliced(stl, directions, **kw):
        out = _sliced(stl, directions, **kw)
        for up, row in out["directions"].items():  # x and z within 2 points of each other's support share
            row["support_share"] = {"x": 0.16, "y": 0.28, "z": 0.17}[up[1]]
        on_part = {"x": 3.0, "y": 0.4, "z": 0.2}  # z stands almost all of its support on the bed
        for up, row in out["directions"].items():
            row["support_on_part_g"] = on_part[up[1]]
        return out

    monkeypatch.setattr(ps, "slice_directions", sliced)
    _stl(tmp_path / "jaw.stl", [((0, 0, 0), (1, 0, 0), (0, 1, 0))])
    ok = {a: {"factor_of_safety": 3.0, "tension_across_layers_mpa": 1.0, "tension_converged": True} for a in "xyz"}
    part = tb.call("hs_print_check", {"stl": str(tmp_path / "jaw.stl"), "strength": str(_strength(tmp_path, ok)), "revision": "B"})["result"]["parts"][0]
    assert part["choice"]["up"] == "+z" and part["choice"]["on_part_share"] == 0.005  # y's 28% is not near the least
    assert part["note"].startswith("print +z up: factor of safety 3.0, 0.2 g of support on the part, 17% support")


def test_print_check_flags_a_part_with_no_direction_that_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "slice_directions", _sliced)
    _stl(tmp_path / "jaw.stl", [((0, 0, 0), (1, 0, 0), (0, 1, 0))])
    weak = {a: {"factor_of_safety": 1.2, "tension_across_layers_mpa": 1.0, "tension_converged": True} for a in "xyz"}
    env = tb.call("hs_print_check", {"stl": str(tmp_path / "jaw.stl"), "strength": str(_strength(tmp_path, weak)), "revision": "B"})
    assert not env["ok"] and env["problems"][0].startswith("jaw: no sliceable direction reaches factor of safety 2")


def test_print_check_refuses_a_missing_slicer_and_a_missing_stl(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_PRUSASLICER_CLI", "")
    _stl(tmp_path / "jaw.stl", [((0, 0, 0), (1, 0, 0), (0, 1, 0))])
    env = tb.call("hs_print_check", {"stl": str(tmp_path / "jaw.stl")})
    assert not env["ok"] and "HARDWARE_SPLICER_PRUSASLICER_CLI" in env["problems"][0]
    gone = tb.call("hs_print_check", {"stl": str(tmp_path / "nope")})
    assert not gone["ok"] and gone["problems"][0].startswith("no STL to slice")


def test_committed_print_plan_matches_its_strength_record():
    root = Path(__file__).resolve().parents[1]
    plan = json.loads((root / "projects/hs-arm-a/print_plan.json").read_text(encoding="utf-8"))
    stall = json.loads((root / plan["strength_record"]).read_text(encoding="utf-8"))
    for rev, block in plan["revisions"].items():
        lowest = {}
        for row in stall["revisions"][rev]["rows"]:
            for axis, v in row["by_print_up"].items():
                lowest[(row["part"], axis)] = min(lowest.get((row["part"], axis), 99), v["factor_of_safety"])
        assert not block["problems"]
        for part in block["parts"]:
            axis = part["print_up"][1]
            assert part["factor_of_safety"] == lowest[(part["part"], axis)] >= 2
            assert part["directions"][part["print_up"]]["support_g"] == part["support_g"]
        assert block["totals"]["support_g"] == pytest.approx(sum(p["support_g"] for p in block["parts"]), abs=0.05)


@pytest.mark.skipif(not ps.prusaslicer_cli() or not ps.vendor_bundle(), reason="prusa-slicer not installed")
def test_real_slicer_on_a_cube_needs_no_support(tmp_path):
    v = [(x, y, z) for x in (0, 20) for y in (0, 20) for z in (0, 20)]
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = [t for a, b, c, d in q for t in ((v[a], v[b], v[c]), (v[a], v[c], v[d]))]
    r = ps.slice_directions(_stl(tmp_path / "cube.stl", tris), ("+z",), fill_density="20%")
    row = r["directions"]["+z"]
    assert row["ok"], row.get("error")
    assert row["support_share"] == 0 and row["height_mm"] == pytest.approx(20, abs=0.01)
    assert row["bed_contact_mm2"] == pytest.approx(400, rel=0.15)
    assert row["settings"]["bed_shape"] == "0x0,250x0,250x210,0x210"
