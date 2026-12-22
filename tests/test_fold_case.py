import copy
import json

import pytest

from hardware_splicer import clamshell_hinge, engineering_toolbelt as tb, fold_case as fc

PHONE = {"w": 152, "h": 72, "t": 8.2, "mass_g": 175, "camera": {"x": 108, "y": 8, "w": 34, "h": 24, "t": 1.8}, "keys": [[84, 112], [116, 130]]}
SPEC = {"left": {"name": "second phone", **PHONE}, "right": {"name": "main phone", **PHONE}}


def spec(side="right", **change):
    s = copy.deepcopy(SPEC)
    s[side].update(change)
    return s


def test_the_phones_set_the_size():
    got = fc.design(SPEC)
    assert got["ok"], got["problems"]
    length, depth, thick = got["closed_mm"]
    assert length == pytest.approx(152 + 2 * (1.6 + 0.25), abs=0.1)
    assert depth - 72 < 8 and thick - 2 * 8.2 < 6, "a slim shell, not a box"
    assert got["between_screens_mm"] < 14
    bigger = fc.design(spec(w=162, h=76, t=9.0))
    assert bigger["ok"], bigger["problems"]
    assert bigger["closed_mm"][0] - length == pytest.approx(10, abs=0.1)
    assert bigger["closed_mm"][1] - depth == pytest.approx(4, abs=0.1)
    assert bigger["closed_mm"][2] - thick == pytest.approx(0.8, abs=0.1)
    assert bigger["between_screens_mm"] == got["between_screens_mm"]


def test_the_hinge_is_two_discreet_links_or_one_visible_spine():
    links, spine = fc.design(SPEC), fc.design({**SPEC, "hinge": "spine"})
    assert links["ok"] and spine["ok"]
    assert links["closed_mm"] == spine["closed_mm"] and links["between_screens_mm"] == spine["between_screens_mm"]
    assert len(links["dims"]["links"]) == 2 and links["dims"]["link"] == 10 and links["dims"]["links"][0] < 3
    assert len(spine["dims"]["links"]) == 1 and spine["dims"]["link"] > 0.9 * spine["closed_mm"][0]


def test_what_only_a_print_can_show_stays_unknown():
    state = {c["id"]: c["status"] for c in fc.design(SPEC)["checks"]}
    assert state["stays_open"] == state["back_stays_in"] == "unknown"


@pytest.mark.parametrize("bad,why", [
    (spec(w=72, h=152), "right.w"),
    (spec(w=95, h=100), "w is the long side"),
    ({"left": SPEC["left"]}, "right: "),
    (spec(t="thin"), "right.t"),
    (spec(keys=[[140, 170]]), "keys"),
    ({**SPEC, "skin": 0.4}, "spec.skin"),
    ({**SPEC, "hinge": "ribbon"}, "spec.hinge"),
])
def test_a_bad_spec_is_refused_in_words(bad, why):
    with pytest.raises(fc.CaseError, match=why):
        fc.design(bad)


def test_a_camera_off_the_phone_is_named():
    got = fc.design(spec(camera={"x": 130, "y": 8, "w": 34, "h": 24, "t": 1.8}))
    assert not got["ok"] and "right.camera" in got["problems"][0]


@pytest.mark.requires_shapely
def test_the_fold_swings_clear_from_shut_to_flat():
    rep = clamshell_hinge.check(fc.design(SPEC)["hinge"])
    assert rep["ok"], rep["problems"]
    assert rep["kind"] == "two_axis" and rep["angles_deg"] == [0, 180] and rep["max_overlap_mm2"] == 0
    assert rep["min_gap_when_open_mm"] == pytest.approx(fc.PLAY, abs=0.02)
    assert min(rep["wall_round_rod_mm"].values()) >= fc.WALL - 0.02 + 0.05  # the hole's play is on top of the wall


@pytest.mark.requires_shapely
@pytest.mark.parametrize("fault,why", [
    ("square edge", "the halves overlap"),
    ("shallow channel", "a link and the right half overlap"),
    ("proud left edge", "the halves overlap"),
])
def test_a_planted_collision_is_caught(fault, why):
    hinge = fc.design(SPEC)["hinge"]
    bar, beside = hinge["sections"]
    if fault == "square edge":  # the edge that rolls, left square
        beside["right"] = [[0.1, 0], [78, 0], [78, -10], [0.1, -10]]
    elif fault == "shallow channel":
        bar["right"] = [[x, max(y, -3.5) if x < 6 and y > -9 else y] for x, y in bar["right"]]
    else:
        beside["left"] = [[x + 0.6, y] for x, y in beside["left"]]
    rep = clamshell_hinge.check(hinge)
    assert not rep["ok"] and any(why in p for p in rep["problems"]), rep["problems"]


@pytest.mark.requires_shapely
def test_a_hinge_that_holds_no_rod_is_not_a_hinge():
    hinge = fc.design(SPEC)["hinge"]
    apart = {**hinge, "sections": [{"name": "two slabs far from the rods", "left": [[-90, 0], [-20, 0], [-20, -10], [-90, -10]], "right": [[20, 0], [90, 0], [90, -10], [20, -10]]}]}
    rep = clamshell_hinge.check(apart)
    assert not rep["ok"] and sum("goes round the" in p for p in rep["problems"]) == 4
    with pytest.raises(clamshell_hinge.HingeSpecError, match="two_axis"):
        clamshell_hinge.check({"kind": "two_axis", "sections": []})


@pytest.mark.requires_shapely
def test_a_generated_suite_judges_the_two_axis_hinge(tmp_path):
    from hardware_splicer import prompt_to_job as pj

    scope = pj.scope_prompt("Make a foldable phone out of my two old phones that opens to 180 degrees")
    (tmp_path / "acceptance.py").write_text(pj._render_acceptance_py(scope))
    good = fc.design(SPEC)["hinge"]
    bad = copy.deepcopy(good)
    bad["sections"][1]["right"] = [[0.1, 0], [78, 0], [78, -10], [0.1, -10]]
    said = []
    for name, hinge in (("good", good), ("bad", bad), ("short", {**good, "open_deg": [0, 90]})):
        design = tmp_path / name
        design.mkdir()
        (design / "machine.json").write_text(json.dumps({"hinge": {"spec": hinge}}))
        said.append([f for f in pj._run_acc(tmp_path / "acceptance.py", design)[1]["failures"] if f.startswith("hinge")])
    assert not said[0], said[0]
    assert "overlap" in said[1][0] and "max open angle" in said[2][0]


def test_agents_can_reach_it_and_a_foldable_phone_is_steered_to_it(monkeypatch, tmp_path):
    from hardware_splicer import machine_agent_loop, prompt_to_job

    assert "hs_fold_case" in machine_agent_loop.ALLOWED_HS_TOOLS
    scope = prompt_to_job.scope_prompt("Make a foldable phone out of my two old phones")
    assert "clamshell_hinge" in scope["domains"] and "hs_fold_case" in scope["recommended_tools"]
    assert "For a foldable phone" in prompt_to_job._render_brief(scope, "fold")
    monkeypatch.setattr(tb, "_output_dir", lambda project, sub: tmp_path)
    with pytest.raises(ValueError, match="right: .*glass_edge"):
        tb._fold_case({"spec": {"left": SPEC["left"]}}, None)


def _native(module, *argv):
    try:
        return tb._native_tool(module, [str(a) for a in argv])
    except (RuntimeError, OSError) as exc:
        if isinstance(exc, OSError) or "No module named" in str(exc) or "no interpreter with cadquery" in str(exc):
            pytest.skip("CAD tools missing")
        raise


@pytest.fixture(scope="module", params=["links", "spine"])
def made(tmp_path_factory, request):
    out = tmp_path_factory.mktemp("fold")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tb, "_output_dir", lambda project, sub: out)
        patch.setattr(tb, "_files_under", lambda folder, project: [])
        try:
            env = tb._fold_case({"spec": {**SPEC, "hinge": request.param}}, None)
        except (RuntimeError, OSError) as exc:
            if isinstance(exc, OSError) or "No module named" in str(exc) or "no interpreter with cadquery" in str(exc):
                pytest.skip("CAD tools missing")
            raise
    assert env["ok"], env["problems"]
    return out, env["result"]


def test_every_printed_part_is_one_solid(made):
    out, res = made
    assert res["ok"], res["problems"]
    for name in ("frame_left", "frame_right", "back_left", "back_right", "hinge_link" if res["hinge_kind"] == "links" else "hinge_spine"):
        assert (out / f"{name}.stl").stat().st_size and (out / f"{name}.step").is_file()


@pytest.mark.parametrize("pose", ["fold_assembly", "fold_open", "fold_flat"])  # 0, 128 and 180 degrees
def test_nothing_overlaps_or_floats(made, pose):
    out, res = made
    if res["hinge_kind"] == "spine" and pose != "fold_open":
        pytest.skip("the spine turns as the links do; one pose shows its ends and screws clear")
    fit = _native("step_fit", out / f"{pose}.step", "--density", "*=1.27")
    assert fit["summary"]["overlaps"] == 0 and fit["summary"]["loose"] == 0, fit["fit"]["pairs"]
    if pose == "fold_assembly":
        assert sorted(fit["summary"]["size_mm"]) == pytest.approx(sorted(res["closed_mm"]), abs=0.15)
        printed = sum(p["mass_g"] for p in fit["parts"] if p["part"].split("/")[-1].startswith(("frame_", "back_", "hinge_1", "hinge_2")))
        assert res["mass_g"]["printed"] == pytest.approx(printed, rel=0.12)


@pytest.mark.requires_shapely
def test_the_section_the_sweep_uses_is_the_one_in_the_solid(made):
    """The hinge check is only as good as its outlines: cut the drawn frame and compare."""
    from shapely.geometry import Polygon

    out, res = made
    got = fc.design({**SPEC, "hinge": res["hinge_kind"]})
    d = got["dims"]
    code = ("import cadquery as cq, json, sys\n"
            "s = cq.importers.importStep(sys.argv[1])\n"
            "cut = lambda x: cq.Workplane('YZ').rect(400, 400).extrude(0.01).translate((x, 0, 0)).intersect(s)\n"
            "print(json.dumps([[[v.toTuple()[1:] for v in o.tessellate(0.02)[0]] for o in cut(float(x)).solids().vals()] for x in sys.argv[2:]]))\n")
    import subprocess

    xs = [d["links"][0] + d["link"] / 2, d["L"] / 2]
    run = subprocess.run([tb._native_python(), "-c", code, str(out / "frame_right.step"), *map(str, xs)], capture_output=True, text=True, check=True)
    for section, solids in list(zip(got["hinge"]["sections"], json.loads(run.stdout)))[:1 if res["hinge_kind"] == "spine" else 2]:
        outline = Polygon(section["right"]).buffer(0.03)
        points = [(-y + fc.PLAY / 2, z) for solid in solids for y, z in solid]
        near = [p for p in points if p[0] < d["led"]]
        assert near and all(outline.covers(_point(p)) for p in points), section["name"]
        assert min(p[0] for p in near) == pytest.approx(fc.PLAY / 2, abs=0.05)


def _point(p):
    from shapely.geometry import Point

    return Point(p)
