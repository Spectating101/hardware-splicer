"""HS moves the parts of a model to where they fit, and leaves alone what is the designer's."""
from __future__ import annotations

import json

from hardware_splicer import model_settle as ms

BOX = {"name": "case", "part": "project_box", "at": [0, 0, 5], "params": {"size": [120, 90, 55], "wall": 2.5}}
SIZES = {"case": (120, 90, 55, 0), "button": (16, 16, 30, -20), "clock": (38, 20, 10, 0), "beeper": (12, 12, 10, 0), "shelf": (300, 200, 20, 0)}
ROOM = {"case.inside": [0, 0, 7.5], "case.lid": [0, 0, 60]}


def world(spec):
    """A stand-in for the CAD: boxes only; two faults for things through each other, one for a thing that touches neither floor nor lid."""
    boxes = {}
    for t in spec["parts"]:
        w, d, h, low = SIZES[t["name"]]
        x, y, z = t.get("at") or [0, 0, 0]
        boxes[t["name"]] = [x - w / 2, y - d / 2, z + low, x + w / 2, y + d / 2, z + low + h]
    holes = {tuple(h[1:3]) for t in spec["parts"] for h in (t.get("params") or {}).get("holes") or []}
    clash, loose = [], []
    for name, b in boxes.items():
        if name in ("case", "shelf"):
            continue
        through_lid = b[2] < 60 < b[5]
        if through_lid and ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2) not in holes or b[2] < 7.4:
            clash.append((name, "case", b, boxes["case"]))
        elif not through_lid and b[2] > 7.6 and b[2] != 60:
            loose.append(name)
        clash += [(name, o, b, q) for o, q in boxes.items() if o not in ("case", "shelf") and o > name and ms._meet(b, q)]
    return {"faults": len(clash) + len(loose), "volume": float(len(clash)), "clash": clash, "loose": loose, "boxes": boxes, "points": ROOM}


def _settle(*parts):
    spec = {"parts": [BOX, *parts]}
    return ms.settle(spec, world, world(spec))


def test_a_button_goes_through_the_lid_and_boards_stand_on_the_floor_beside_each_other():
    best, moved = _settle({"name": "button", "part": "push_button", "at": [35, 0, 72], "params": {"hole": 12.0}}, {"name": "clock", "part": "circuit_module", "at": [10, -20, 14]},
                          {"name": "beeper", "part": "buzzer", "at": [15, -22, 40]})
    assert world(best)["faults"] == 0
    case, button = best["parts"][:2]
    assert button["at"] == [35, 0, 60] and case["params"]["holes"] == [["lid", 35, 0, 12.0]]
    assert any("lid of case" in m for m in moved) and any("floor of case" in m for m in moved)


def test_what_the_designer_drew_turned_or_hung_on_a_point_stays_where_it_is():
    for held in ({"name": "clock", "made": [{"box": [38, 20, 10]}], "at": [0, 0, 30]}, {"name": "clock", "part": "circuit_module", "at": [0, 0, 30], "on": "case.inside"}):
        best, moved = _settle(held)
        assert best["parts"][1] == held and not moved


def test_a_round_that_does_not_help_is_not_kept():
    spec = {"parts": [BOX, {"name": "clock", "part": "circuit_module", "at": [0, 0, 30]}]}
    start = world(spec)
    best, moved = ms.settle(spec, lambda q: {**world(q), "faults": 9}, start)
    assert best == spec and moved == []
    assert ms.settle(spec, lambda q: (_ for _ in ()).throw(RuntimeError("CAD fell over")), start) == (spec, [])


def test_the_fit_checks_words_become_faults_by_thing():
    fit = {"parts": [{"part": "assembly/clock_stand-in/board", "bbox_mm": [0, 0, 0, 1, 1, 1]}], "fit": {"loose_parts": ["assembly/foot-2/plastic"], "pairs": [
        {"kind": "overlap", "a": "assembly/clock_stand-in/board", "b": "assembly/case/lid", "overlap_mm3": 3.0}, {"kind": "tight", "a": "x/y", "b": "x/z"}]}}
    m = ms.measured({"parts": [{"name": "clock", "count": 1, "box_mm": [0, 0, 0, 1, 1, 1]}], "points": {}}, fit)
    assert (m["faults"], m["volume"], m["loose"], m["clash"][0][:2]) == (2, 3.0, ["foot"], ("clock", "case")) and json.dumps(m["boxes"])


def test_a_button_that_stands_on_the_lid_is_set_in_it_though_nothing_counts_it_as_a_fault():
    """A medicine alarm passed with its button and lamp standing on top of the box; only the picture showed it (24 Dec 2026)."""
    button = {"name": "button", "part": "push_button", "at": [35, 0, 80], "params": {"hole": 12.0}}  # its terminals touch the lid
    assert world({"parts": [BOX, button]})["faults"] == 0 and ms.panels_off({"parts": [BOX, button]}, world({"parts": [BOX, button]})) == ["button"]
    best, moved = _settle(button)
    assert best["parts"][1]["at"] == [35, 0, 60] and best["parts"][0]["params"]["holes"] == [["lid", 35, 0, 12.0]] and moved


def test_a_model_older_than_its_list_is_found_out(tmp_path):
    cad = tmp_path / "cad"
    cad.mkdir()
    spec = cad / "assembly.spec.json"
    spec.write_text(json.dumps({"parts": [BOX]}))
    assert [m["name"] for m in ms.out_of_date(tmp_path)] == ["assembly"]  # there is no model yet
    (cad / "assembly.step").write_text("x")
    (cad / "assembly.parts.json").write_text(json.dumps({"parts": []}))
    ms.stamp(spec, cad / "assembly.parts.json")
    assert ms.out_of_date(tmp_path) == []
    spec.write_text(json.dumps({"parts": [{**BOX, "at": [0, 0, 9]}]}, indent=3))
    assert ms.out_of_date(tmp_path)[0]["spec"]["parts"][0]["at"] == [0, 0, 9]
