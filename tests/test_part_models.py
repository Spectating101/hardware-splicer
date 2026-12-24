"""Real parts and the machine made of them: figures and words without CAD, solids where CadQuery is installed. No network: KiCad's shapes are taken away."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import machine_model as mm
from hardware_splicer import part_models as pm

# drawn wholly by HS, so they can be made with no network
DRAWN = [k for k in pm.KINDS if k not in {"stepper_28byj48", "gearmotor_tt", "arduino_uno", "arduino_nano", "arduino_pro_micro", "esp32_devkit", "circuit_module", "relay_module"}]


@pytest.fixture(autouse=True)
def no_network(monkeypatch, tmp_path):
    monkeypatch.setattr(pm, "_kicad", lambda rel: None)
    monkeypatch.setenv("HARDWARE_SPLICER_PART_MODELS", str(tmp_path / "none"))
    monkeypatch.setattr(pm.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("no network in tests")))


def test_every_kind_says_what_it_is_how_it_lies_and_where_its_figures_come_from():
    for row in pm.catalogue():
        assert row["is"] and row["placed"] and row["group"], row["part"]
        f = row["figures"]
        assert "http" in f or "estimated" in f or "as given" in f or "stand-in" in f or "KiCad" in f or ".json" in f or "cq_warehouse" in f, row["part"]
        json.dumps(row)


@pytest.mark.parametrize("text, part", [
    ("12 V DC brushless submersible water pump (240 L/h)", "submersible_pump"), ("SPDT roller-lever microswitch, wired NC", "limit_switch"), ("NEMA 17 stepper 17HS3401", "stepper"),
    ("GT2 20T toothed idler pulley with bearing (5 mm bore, 6 mm belt)", "gt2_idler"), ("SSR-25DA solid state relay", "solid_state_relay"), ("22 mm emergency stop", "emergency_stop"),
    ("Kamoer peristaltic pump", "peristaltic_pump"), ("brushed motor driver DRV8871", "circuit_module"), ("Vented ABS project enclosure", "project_box"), ("A letter to my aunt", None)])
def test_a_parts_list_line_finds_its_kind(text, part):
    assert pm.match(text) == part


def test_the_licensed_files_are_named_with_licence_credit_and_hash_and_are_not_in_the_repository():
    for key, row in pm._files().items():
        assert row["url"].startswith("https://") and len(row["sha256"]) == 64 and row["licence"] in row["credit"], key
    assert not list(pm.DATA.parent.glob("part-models/*"))


def test_a_licensed_part_that_cannot_be_fetched_is_refused_and_one_that_differs_is_not_used(monkeypatch, tmp_path):
    assert pm.licensed_file("28byj48") is None

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"ISO-10303-21; something else"
    monkeypatch.setattr(pm.urllib.request, "urlopen", lambda *a, **k: Answer())
    assert pm.licensed_file("28byj48") is None and not list(tmp_path.rglob("*.step"))


@pytest.mark.parametrize("name, params, words", [
    ("flux_capacitor", {}, "no part called"), ("fan", {"size": 81}, "size must be one of"), ("stepper", {"lenght": 40}, "no size called lenght"), ("stepper", {"length": -4}, "must be above 0"),
    ("stepper", {"length": "long"}, "must be a number"), ("project_box", {"size": [10, 10]}, "must be 3 numbers")])
def test_a_bad_request_is_answered_in_words(name, params, words):
    with pytest.raises(pm.PartError, match=words):
        pm.make(name, params)


@pytest.mark.requires_cadquery
@pytest.mark.parametrize("name", DRAWN)
def test_each_drawn_part_is_sound_named_coloured_and_no_block(name):
    from hardware_splicer import assembly_quality as aq

    p, about = pm.make(name)
    assert p.bodies and len({n for n, *_ in p.bodies}) == len(p.bodies)
    for n, solid, colour, _ in p.bodies:
        assert solid.isValid() and solid.Volume() > 0 and colour is not None, n
        assert len(solid.Solids()) == 1, n
    if name not in {"rod", "cable", "washer", "foot"}:  # those really are that plain
        assert len(p.bodies) > 2 or any(aq._plain(s) is None for _, s, _, _ in p.bodies)
    assert about["size_mm"] and about["stand_in"] and about["stand_in_because"], "with no part number nothing can be called exact"


@pytest.mark.requires_cadquery
def test_a_stand_in_says_so_in_its_name_and_a_part_drawn_from_its_sheet_does_not(tmp_path):
    exact = pm.write("limit_switch", str(tmp_path / "a.step"), part_number="SS-5GL")
    assert not exact["stand_in"] and "stand-in" not in exact["name"]
    other = pm.write("submersible_pump", str(tmp_path / "b.step"), part_number="JT-160A-12V", name="pump")
    assert other["name"] == "pump_stand-in" and "HS has no drawing of JT-160A-12V" in other["stand_in_because"]
    assert b"pump_stand-in" in (tmp_path / "b.step").read_bytes()
    with pytest.raises(pm.PartError, match="did not come out|leaves metal"):
        pm.make("gt2_pulley", {"bore": 12})


@pytest.mark.requires_cadquery
def test_sizes_come_from_the_sheets_they_name():
    size = lambda name, **q: pm.make(name, q)[1]["size_mm"]  # noqa: E731
    assert size("stepper")[0] == 42.3
    assert pm.make("power_brick", part_number="GST40A12-P1J")[1]["sizes"]["size"] == [93, 54, 36] and size("power_brick", model="GST40A12")[1:] == [50, 31.5]
    assert size("solid_state_relay") == [62, 45, 22.5] and size("bearing") == [22, 22, 7]


SPEC = {"name": "t", "acts_on": ["tub"], "moves": ["pump"], "one_pose": {"pump": "its impeller turns inside it"}, "parts": [
    {"name": "tub", "part": "tank", "params": {"litres": 5, "level": 0.6}, "context": True},
    {"name": "pump", "part": "submersible_pump", "bom": "JT-160A", "at": [0, 0, 2.5]},
    {"name": "hose", "part": "tube", "params": {"od": 10, "id": 8.1, "points": [[-16.5, 0, 51], [-16.5, 0, 120.0]]}},
    {"name": "shelf", "made": [{"box": [60, 40, 4]}, {"holes": [[20, 0], [-20, 0]], "d": 4, "head": 8}], "material": "#cc3311", "at": [300, 0, 0]},
    {"name": "stud", "part": "standoff", "params": {"length": 10}, "at": [300, 0, 4]}]}


@pytest.mark.requires_cadquery
@pytest.mark.requires_trimesh
def test_a_machine_from_a_list_keeps_names_and_colours_and_nothing_clashes(tmp_path):
    from hardware_splicer import step_fit as sf

    got = mm.build(json.loads(json.dumps(SPEC)), tmp_path / "assembly.step", tmp_path)
    assert got["stand_ins"] and any("pump" in q for q in got["stand_ins"]) and not got["problems"]
    rows = list(sf._coloured(tmp_path / "assembly.step"))
    assert {n.split("/")[1] for n, *_ in rows} == {"tub_stand-in", "pump_stand-in", "hose_stand-in", "shelf", "stud_stand-in"} and all(c for *_, c in rows)
    shelf = next(c for n, _, c in rows if "shelf" in n)
    assert [round(v * 255) for v in shelf] == [0xCC, 0x33, 0x11]
    fit = sf.analyse(tmp_path / "assembly.step")
    assert fit["summary"]["overlaps"] == 0, [q for q in fit["fit"]["pairs"] if q["kind"] == "overlap"]
    beside = json.loads((tmp_path / "assembly.parts.json").read_text())
    assert beside["acts_on"] == ["tub"] and next(p for p in beside["parts"] if p["name"] == "pump")["bom"] == "JT-160A" and "not evidence" in beside["claim_boundary"]


@pytest.mark.requires_cadquery
def test_points_groups_and_turns_put_things_where_they_belong(tmp_path):
    spec = {"name": "t", "groups": {"arm": {"at": [100, 0, 0], "turn": [["z", 90]]}}, "parts": [
        {"name": "motor", "part": "stepper", "in": "arm"}, {"name": "pulley", "part": "gt2_pulley", "on": "motor.face", "at": [0, 0, 4], "in": "arm"},
        {"name": "block", "made": [{"box": [10, 20, 30]}], "round": 0, "at": [10, 0, 0], "in": "arm"}, {"name": "lying", "part": "rod", "params": {"length": 50}, "turn": [["y", 90]], "at": [0, 0, 80]}]}
    got = mm.build(spec, tmp_path / "assembly.step", tmp_path)
    box = {p["name"]: p["box_mm"] for p in got["parts"]}
    assert box["block"] == [90, 5, 0, 110, 15, 30] and box["lying"][0] == 0 and box["lying"][3] == 50
    assert box["pulley"][2] == 4 and got["points"]["motor.face"] == [100, 0, 0]


@pytest.mark.requires_cadquery
@pytest.mark.parametrize("thing, words", [
    ({"name": "a"}, "exactly one of part"), ({"name": "a", "part": "warp"}, "no part called warp"), ({"name": "a", "made": [{"box": [1, 2]}]}, "must be 3 numbers"),
    ({"name": "a", "step": "../../secret.step"}, "no file"), ({"name": "a", "part": "rod", "on": "b.top"}, "no point b.top"), ({"name": "a", "part": "rod", "turn": [["w", 3]]}, "turn is a list"),
    ({"name": "a", "made": [{"box": [5, 5, 5]}, {"box": [5, 5, 5], "at": [90, 0, 0]}]}, "separate pieces"), ({"name": "a", "made": [{"box": [5, 5, 5]}], "material": "sparkly"}, "no colour called")])
def test_a_bad_list_is_refused_in_words(tmp_path, thing, words):
    with pytest.raises(pm.PartError, match=words):
        mm.build({"parts": [thing]}, tmp_path / "assembly.step", tmp_path)


@pytest.mark.requires_cadquery
@pytest.mark.requires_trimesh
def test_a_browser_model_shows_what_is_clear_and_what_is_metal(tmp_path):
    import trimesh

    from hardware_splicer import step_fit as sf

    pm.write("bottle", str(tmp_path / "b.step"))
    sf.write_glb(str(tmp_path / "b.step"), str(tmp_path / "b.glb"))
    looks = {g.visual.material.name: g.visual.material for g in trimesh.load(tmp_path / "b.glb", force="scene").geometry.values()}
    assert {"hs-part-clear", "hs-part-water", "hs-part-plastic"} == set(looks) and looks["hs-part-clear"].alphaMode == "BLEND"
    assert sf._surface("m/motor/shaft_steel") == "metal" and sf._surface("m/x/screw12") == "metal" and sf._surface("m/x/case_plastic") == "plastic" and sf._surface("m/x/lens") == "glass"


@pytest.mark.requires_cadquery
def test_what_is_reported_of_a_part_is_what_is_drawn():
    _, brick = pm.make("power_brick", {}, "GST40A12-P1J")
    assert brick["sizes"]["size"] == [125, 50, 31.5] and brick["size_mm"][0] >= 125
    assert pm.make("stepper", {"size": 23}, "nema17")[1]["stand_in"] and not pm.make("stepper", {}, "nema17")[1]["stand_in"]
    assert pm.make("nut", {"d": 6.0})[1]["size_mm"][2] == pytest.approx(5.2, abs=0.05)
    with pytest.raises(pm.PartError):
        pm.make("gt2_belt", {"distance": 6.0, "teeth": 40, "teeth_far": 12})


def test_every_mistake_in_a_model_spec_is_said_at_once():
    """A web designer has one try a turn: told of one wrong name at a time, it needs a turn for each (24 Dec 2026)."""
    from hardware_splicer import machine_model as mm

    wrong = mm.look_over({"parts": [{"name": "rail", "part": "balcony rail thing"}, {"name": "fan", "part": "fan", "params": {"wingspan": 5}}, {"name": "box", "part": "project_box", "at": [0, 0]},
                                    {"name": "lid", "made": [{"box": [10, 10, 2]}], "material": "sparkly", "on": "case.top"}, {"name": "motor", "part": "stepper", "at": [0, 0, 5]}]})
    assert len(wrong) == 5 and [w.split(":")[0] for w in wrong] == ["rail", "fan", "box", "lid", "lid"]
    assert "`made` shapes" in wrong[0] and "no thing called case" in wrong[4]
