"""Form beside real products: the brick HS once passed, the phone-first case that replaced it, and products HS never saw.

First run on 20 held-out hand-held, desk and worn products (22 Dec 2026), before any limit was changed: 14 not flagged, 6 flagged (AYANEO Pocket DS
on mass, Sony DualSense on grip, ROG Raikiri Pro on mass, Fluke 87V in its holster on grip, Echo Dot on thickness, Apple Watch Ultra 2 on mass). One
change followed: a controller's grip limit now has the same allowance over real products as its size, which clears the DualSense, so for that rule the
set is no longer held out. Surface Duo 2 and AYN Thor, both unflagged, then went into the reference file. A second set, five things of the five kinds
of machine and desk device added later, gave 3 not flagged and 2 flagged at first run (Bambu P1S on mass, Dyson Airblade dB on size, mass and depth);
nothing was changed after it. Those flagged are the big ones of their kinds, and are asked for a reason.

Matching the 42 recorded requests, first run: 28 got a kind (24 sensible, 3 wrong, 1 right with a wrong one beside it) and 14 none (3 of those should
have had one). Patterns were then changed, so ``KINDS`` below is what the rules do now on requests they were fitted to, not a fresh measure."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from hardware_splicer import buildability_gate, engineering_toolbelt as tb, form_check as fc, machine_agent_loop as al, prompt_to_job as ptj

HELD_OUT = json.loads((Path(__file__).parent / "data" / "form_held_out.json").read_text(encoding="utf-8"))["products"]
FLAGGED = {"AYANEO Pocket DS": ["mass"], "Asus ROG Raikiri Pro": ["mass"], "Fluke 87V multimeter, with holster": ["grip"],
           "Amazon Echo Dot (5th generation)": ["thickness"], "Apple Watch Ultra 2": ["mass"], "Bambu Lab P1S": ["mass"],
           "Dyson Airblade dB": ["length", "thickness", "mass", "wall_depth"]}
KINDS = {"countertop_appliance": 15, "workshop_bench": 4, "lab_bench": 4, "outdoor_unit": 2, "wall_unit": 1, "desk_box": 1}
REQUEST = "Build me a 3DS-like machine or a foldable phone out of my two broken phones, in a 3D printed case."
PHONE = {"origin": "salvaged", "provides": "display", "size_mm": [152, 72, 8.2], "mass_g": 175, "qty": 1}
BOM = [{**PHONE, "item": "Top Android phone (host)", "owned": "own-1"}, {**PHONE, "item": "Bottom Android phone (touch)", "owned": "own-2"}]
# The rejected handheld: its closed size and mass, and its controls as clamshell_case placed them from spec.json, seen from above.
BRICK = [168.8, 143.3, 36.1]
BRICK_CONTROLS = {"cap_dpad": (20, 23, 22), "stick_stick": (48, 23, 18), "cap_select": (72, 23, 9), "cap_home": (86, 23, 10), "cap_start": (100, 23, 9),
                  "cap_btn_y": (124, 23, 10), "cap_btn_x": (136, 33, 10), "cap_btn_b": (136, 13, 10), "cap_btn_a": (148, 23, 10)}


def _part(name, lo, size, fill=1.0):
    return {"name": name, "lo": list(lo), "hi": [a + b for a, b in zip(lo, size)], "size_mm": sorted(size, reverse=True), "fill": fill}


def _model(size, parts, sharp=0.0):
    return {"step": "case_assembly.step", "lo": [0, 0, 0], "hi": list(size), "size_mm": sorted(size, reverse=True), "sharp_mm": sharp, "outline_mm": 4 * sum(size),
            "parts": [_part("shell", (0, 0, 0), size, 0.2), *parts]}


def _brick():
    phones = [_part(f"device_{n}", (14.4, 44.4, z), (152, 72, 10)) for n, z in (("lower", 7), ("upper", 23.5))]
    return _model(BRICK, [*phones, *(_part(n, (x - d / 2, y - d / 2, 15), (d, d, 5)) for n, (x, y, d) in BRICK_CONTROLS.items())], sharp=1021)


def _fold():
    return _model([155.7, 80.5, 21.6], [_part(f"device_{n}", (2, 2, z), (152, 72.5, 10)) for n, z in (("left", 0.5), ("right", 11))])


DUO = {"name": "Microsoft Surface Duo", "why": "It is two rigid screens on one hinge, which is what two whole phones are.",
       "features": {"hinge": {"ours": "two rods and links, 180 degrees", "same": False}, "seam_mm": {"ours": 16.2}, "finish": {"ours": "matt PETG", "same": False}}}
WHY = {"width": "The phones are narrower than a Surface Duo half, so the case is too.", "thickness": "Two whole phones are 16.4 mm before any case, and you asked to keep both of them working.",
       "mass": "The two phones are 360 g of it and both have to be inside.", "face": "The phones' own screens reach nearer their edges than the Duo's do.",
       "hinge": "A printed hinge that turns right round needs more depth than these phones leave.", "seam_mm": "Each phone keeps its own border and frame, so the gap is theirs plus the hinge.",
       "finish": "It is printed at home, where glass is not an option at all."}


def _note(kind="foldable_phone", benchmark="Microsoft Surface Duo"):
    lessons = "\n".join(f"- {x['id']}: follows" for x in fc.references()["kinds"][kind]["lessons"])
    return f"Follows the {benchmark}.\n{lessons}\n- book: 156 x 81 x 22 mm\n- slab with a clip: 152 x 72 x 30 mm\nChosen: the book, since the phones set the size."


def _design(tmp_path, monkeypatch, model, mass, bom=BOM, form=None, note=None):
    d = tmp_path / "design"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case_assembly.step").write_text("stood in for")
    monkeypatch.setattr(fc, "measure", lambda _step: model)
    (d / "form.md").write_text(note or _note())
    w, dd, h = model["size_mm"]
    return d, {"bom": bom, "enclosure": {"closed_dimensions_mm": {"w": w, "d": dd, "h": h}, "total_mass_g": mass}, **({"form": form} if form else {})}


def _out(rep):
    return [x["id"] for x in rep["lines"] if x["verdict"] == fc.OUT]


def test_every_reference_and_every_hand_figure_names_the_page_it_was_read_from():
    ref = fc.references()
    for kind, k in ref["kinds"].items():
        assert 4 <= len(k["products"]) <= 8, kind
        assert k["lessons"] and all(x["basis"] in ("measured", "described") and x["why"] for x in k["lessons"]), kind
        for shown in [x["shown_by"] for x in k["lessons"]] + [[s for c in d["choices"] for s in c["shown_by"]] for d in k["disagree"]]:
            assert len({s["product"] for s in shown}) >= 2 and all(s["source"].startswith("https://") and s["read"] for s in shown), (kind, shown)
        assert all(c["gives_up"] for d in k["disagree"] for c in d["choices"]), kind
        for p in k["products"]:
            assert p["source"].startswith("https://") and p["read"] and p["dims_mm"] == sorted(p["dims_mm"], reverse=True), p["name"]
    for g in ref["guidance"]:
        assert g["figures"] and all(f["source"].startswith("https://") and f["population"] and f["read"] for f in g["figures"]), g["id"]
    assert not {p["name"] for k in ref["kinds"].values() for p in k["products"]} & {p["name"] for p in HELD_OUT}


@pytest.mark.parametrize("kind", ["clamshell_console", "foldable_phone"])
def test_the_brick_hs_once_passed_is_stopped_whichever_kind_it_calls_itself(tmp_path, monkeypatch, kind):
    d, machine = _design(tmp_path, monkeypatch, _brick(), 662, form={"kind": kind})
    fails, rep = fc.check(d, machine, {"kinds": fc.kinds_for(REQUEST)})
    assert {"width", "thickness", "volume", "mass", "edges"} <= set(_out(rep)) and all(any(f.startswith(f"form.{x}:") for f in fails) for x in _out(rep))
    says = {x["id"]: x["says"] for x in rep["lines"]}
    assert "873 cm3 to hold 179 cm3" in says["volume"] and "4.9 times" in says["volume"]
    if kind == "clamshell_console":  # held at both ends; its home button may be in the middle
        assert "out of the thumb's reach" not in says["reach"] and "home (83 mm)" in says["reach"]


def test_the_phone_first_case_stands_out_for_its_thickness_and_nothing_else(tmp_path, monkeypatch):
    d, machine = _design(tmp_path, monkeypatch, _fold(), 436, bom=[{**b, "mass_g": 180} for b in BOM], form={"benchmark": DUO})
    fails, rep = fc.check(d, machine, {"kinds": ["foldable_phone"]})
    assert _out(rep) == ["thickness"] and len([f for f in fails if not f.startswith("form.benchmark")]) == 1
    beside = {x["id"].split(".")[1]: x["verdict"] for x in rep["benchmark"]["lines"]}
    assert beside == {"length": "matched", "width": "different", "thickness": "different", "mass": "different", "face": "different", "hinge": "different", "seam_mm": "different",
                      "finish": "different", "edge_radius_mm": "unknown", "corner_radius_mm": "unknown"}
    assert len(fails) == 7  # one question for each difference, the thickness asked once
    text = next(x["says"] for x in rep["lines"] if x["id"] == "thickness")
    assert "1.4 times as thick as the Samsung Galaxy Fold (15.5 mm)" in text and "16.4 mm of it" in text
    machine["form"]["reasons"] = WHY
    fails, rep = fc.check(d, machine, {"kinds": ["foldable_phone"]})
    assert fails == [] and "you asked to keep both" in rep["shown_to_person"][0]
    said = ptj.plain_result({"ok": True, "scaffold": {}, "loop": {"summary": "s", "result": {"report": {"form": rep}}}})
    assert "you asked to keep both" in said


@pytest.mark.parametrize("product", HELD_OUT, ids=lambda p: p["name"])
def test_real_products_left_out_of_the_reference_file(product):
    stands = dict(zip("wdh", product["stands_mm"])) if "stands_mm" in product else None
    rep = fc.compare(product["kind"], product["dims_mm"], mass_g=product["mass_g"], stands=stands)
    assert _out(rep) == FLAGGED.get(product["name"], [])


def test_words_do_not_fill_an_empty_box(tmp_path, monkeypatch):
    brick = _brick()
    battery = {"item": "Big battery", "origin": "new", "size_mm": [150, 100, 25], "mass_g": 900}
    feather = {"item": "Foam", "origin": "new", "size_mm": [152, 72, 8.2], "mass_g": 2}
    case = {"item": "Printed enclosure", "origin": "new", "size_mm": BRICK, "mass_g": 217}
    inside, left = fc.contents([*BOM, battery, feather, case], brick)
    assert [c["name"] for c in inside] == ["Top Android phone", "Bottom Android phone"]
    assert any("Big battery: no solid" in x for x in left) and any("Foam" in x and "not believable" in x for x in left)
    assert len(fc.contents([{**BOM[0], "qty": 5}], brick)[0]) == 2  # five claimed, two drawn
    nothing = fc.compare("foldable_phone", BRICK, inside=[], left_out=["phone: no size given"])
    assert "volume" in _out(nothing)
    d, machine = _design(tmp_path, monkeypatch, brick, 662)
    machine["enclosure"]["closed_dimensions_mm"] = {"w": 150, "d": 70, "h": 12}
    rep = fc.check(d, machine, {"kinds": ["foldable_phone"]})[1]
    assert "model" in _out(rep) and rep["size_mm"] == BRICK  # judged on the model, whatever is stated


def test_a_reason_is_a_sentence_of_its_own_and_another_kind_does_not_help(tmp_path, monkeypatch):
    same = "The client said that they do not mind how big it is."
    d, machine = _design(tmp_path, monkeypatch, _brick(), 662, form={"kind": "desk_box", "benchmark": DUO, "reasons": {"width": same, "mass": same, "thickness": "needed"}})
    fails, rep = fc.check(d, machine, {"kinds": ["foldable_phone"]})
    assert rep["kind"] == "foldable_phone" and "kind" in _out(rep) and not rep["shown_to_person"]
    assert all(any(f.startswith(f"form.{x}:") for f in fails) for x in _out(rep))


@pytest.mark.parametrize("name, why", [
    ("Samsung Galaxy Z Flip6", "not the kind the request asks for"), ("Samsung Galaxy Z Fold5", "nothing that goes inside this design bends"), ("Apple Newton", "not in HS's references")])
def test_a_product_that_cannot_hold_two_rigid_phones_is_refused_and_no_reason_helps(tmp_path, monkeypatch, name, why):
    d, machine = _design(tmp_path, monkeypatch, _fold(), 436, form={"benchmark": {**DUO, "name": name}, "reasons": {**WHY, "benchmark": "I have thought about it and I like this one the most."}},
                         note=_note(benchmark=name))
    fails, rep = fc.check(d, machine, {"kinds": ["foldable_phone"]})
    assert any(why in f and "the Microsoft Surface Duo fits" in f for f in fails) and rep["benchmark"]["lines"] == []
    flip = fc.cannot_hold(fc.find("Samsung Galaxy Z Flip6")[1], [{"name": "phone", "size_mm": [152, 72, 8.2], "display": True, "bends": False}] * 2)
    assert "folds across its short side" in flip


def test_form_md_answers_for_every_lesson(tmp_path):
    (tmp_path / "form.md").write_text(_note().replace("foldable_phone-2: follows", "foldable_phone-2: breaks it"))
    assert ["foldable_phone-2" in x for x in fc.form_note(tmp_path, "Microsoft Surface Duo", "foldable_phone")] == [True]
    (tmp_path / "form.md").write_text(_note().replace("foldable_phone-2: follows", "foldable_phone-2: breaks it, because the hinge is printed and only grips by friction"))
    assert fc.form_note(tmp_path, "Microsoft Surface Duo", "foldable_phone") == []


def test_size_is_read_from_what_the_client_is_asked_to_measure():
    rows = [("landscape width along hinge", 152), ("landscape height across screen", 72), ("body thickness excluding camera bump", 8.2), ("camera bump height", 1.8)]
    line = {"item": "Phone", "owned": "own-1", "mass_g": 175, "measure": [{"what": w, "unit": "mm", "assumed": v} for w, v in rows]}
    assert fc.contents([line], None)[0][0]["size_mm"] == [152, 72, 8.2]


def test_far_and_crowded_controls_are_named():
    rep = fc.compare("slab_console", [240, 100, 25], controls=[{"name": "fire", "x": 118, "y": 40, "size": 9}, {"name": "jump", "x": 118, "y": 48, "size": 9}, {"name": "l_trigger", "x": 120, "y": 99, "size": 12}])
    says = {x["id"]: x for x in rep["lines"]}
    assert says["reach"]["verdict"] == fc.OUT and "fire (118 mm in)" in says["reach"]["says"] and "trigger" not in says["reach"]["says"]
    assert says["control_spacing"]["verdict"] == fc.OUT and says["control_size"]["verdict"] == fc.UNKNOWN


def test_the_request_decides_the_kind_and_most_machines_have_none():
    assert fc.kinds_for(REQUEST) == ["foldable_phone", "clamshell_console"]
    assert fc.kinds_for("A bedside clock\n\nI already have: game controller (broken); a foldable phone.\n\nBudget US$20.") == ["speaker_display", "desk_box"]
    assert fc.kinds_for("A battery bench indexer that turns a 12-pocket tray, in a printed housing.") == ["workshop_bench"]
    assert fc.kinds_for("A skimmer for my pond.", [700, 500, 350]) == [] and fc.kinds_for("A bird scarer for my garden.", [250, 200, 150]) == ["outdoor_unit"]
    for text in ("A cooler vent for my van, in a printed housing.", "A pusher bar for the tailgate of our pickup, with an enclosure.", "A case for a relay board."):
        assert fc.spec_for(text, {"mcad_enclosure"}) is None, text
    assert fc.spec_for(REQUEST, {"mcu_rp2040"}) is None


def test_a_job_for_a_held_thing_puts_form_first_and_its_suite_holds_the_design_to_it(tmp_path, monkeypatch):
    res = ptj.scaffold_job(REQUEST + " Budget NT$2,000.", tmp_path / "job", verify_mutants=False)
    job = Path(res["job_dir"])
    brief = (job / "brief.md").read_text(encoding="utf-8")
    assert "design/form.md" in brief and "Microsoft Surface Duo" in brief and "Nintendo 3DS XL" in brief and "do not make it beautiful" in brief
    d = job / "design"
    for name in ("assembly.md", "test_procedure.md"):
        (d / name).write_text("x")
    (d / "machine.json").write_text(json.dumps({"bom": BOM, "enclosure": {"closed_dimensions_mm": dict(zip("wdh", BRICK)), "total_mass_g": 662}}))
    run = lambda *more: json.loads(subprocess.run([sys.executable, str(job / "acceptance.py"), str(d), *more], capture_output=True, text=True, timeout=120).stdout)  # noqa: E731
    failures = run()["failures"]
    assert any(f.startswith("form.volume: takes 873 cm3") for f in failures) and any("form.md is missing" in f for f in failures)
    assert not any(f.startswith("form") for f in run("--generic-only")["failures"])


@pytest.mark.parametrize("words,kinds", [
    ("Make me a fold-up handheld out of two old phones.", ["clamshell_console"]),  # the Build page's own example
    ("a folding handheld game console from two phones", ["clamshell_console"]),
    ("a dual screen handheld from phones", ["clamshell_console"]),
    ("a handheld game console that folds", ["clamshell_console"]),
    ("a handheld game console", ["slab_console"]),
    ("a folding bracket for a handheld drill", []),
])
def test_a_console_that_folds_is_not_set_beside_one_piece_ones(words, kinds):
    got = fc.kinds_for(words)
    assert got == kinds if kinds else "clamshell_console" not in got


def test_a_machine_of_no_known_kind_is_told_so_and_not_compared(tmp_path):
    job = Path(ptj.scaffold_job("A louver vent enclosure for my egg van, 12 V, no more than 60 W, under 8,000 g.", tmp_path / "job", verify_mutants=False)["job_dir"])
    brief = (job / "brief.md").read_text(encoding="utf-8")
    assert "form" not in json.loads((job / "job_spec.json").read_text(encoding="utf-8"))
    assert "HS has no products of this kind" in brief and "phone_" not in brief and "Surface Duo" not in brief


def test_the_recorded_requests_get_a_kind_that_makes_sense_or_none():
    got, count = {}, 0
    for path in sorted((Path(__file__).parents[1] / "docs/status/generated").glob("request-reading-batch*/requests.json")):
        rows = json.loads(path.read_text(encoding="utf-8"))
        for row in rows if isinstance(rows, list) else rows.get("requests") or rows.values():
            room = ptj.scope_prompt(row["request"])["constraints"].get("max_dims_mm") or {"source": "none"}
            for kind in fc.kinds_for(row["request"], None if room["source"].startswith(("default", "none")) else room["value"]):
                got[kind] = got.get(kind, 0) + 1
            count += 1
    assert count == 42 and got == KINDS
    assert not set(got) & {k for k, v in fc.references()["kinds"].items() if v["held"] in ("one hand", "two hands", "worn")}  # no phone was put on a machine


def test_a_countertop_machine_is_judged_on_worktops_and_lifting_not_on_thumbs():
    rep = fc.compare("countertop_appliance", [420, 700, 520], mass_g=30000, stands={"w": 420, "d": 700, "h": 520})
    ids = {x["id"]: x["verdict"] for x in rep["lines"]}
    assert ids["lift"] == ids["under_cupboard"] == ids["worktop_depth"] == fc.OUT and not {"grip", "reach", "volume"} & set(ids)
    brief = fc.brief_section("A benchtop tofu press for my shop.", limit_mm=[600, 450, 400])
    assert "Breville" in brief and "Surface Duo" not in brief and "`foldable_phone" not in brief and "below a wall cupboard" in brief


def test_the_tool_briefs_before_drawing_and_judges_a_rough_size():
    assert "hs_form_check" in al.ALLOWED_HS_TOOLS
    phones = [{"name": n, "size_mm": [152, 72, 8.2], "mass_g": 180, "display": True} for n in ("left phone", "right phone")]
    brief = tb.call("hs_form_check", {"request": REQUEST, "contents": phones})
    assert brief["ok"] and "come to 179 cm3" in brief["result"]["brief"]
    assert "Start from the **Microsoft Surface Duo**" in brief["result"]["brief"] and "Copying a protected design" in brief["result"]["brief"]
    rough = tb.call("hs_form_check", {"kind": "foldable_phone", "size_mm": BRICK, "mass_g": 662, "contents": phones, "benchmark": "Samsung Galaxy Z Fold5"})
    assert any(p.startswith("benchmark: ") for p in rough["problems"])
    assert not rough["ok"] and any("4.9 times" in p for p in rough["problems"]) and "cannot tell whether it is beautiful" in rough["claim_boundary"]


def test_sharp_outer_edges_are_measured_from_the_model(tmp_path):
    cad = buildability_gate._cad_python()
    if subprocess.run([cad, "-c", "import cadquery, trimesh"], capture_output=True).returncode != 0:
        pytest.skip("needs the CAD interpreter")
    code = ("import sys, cadquery as cq\nb = cq.Workplane('XY').box(100, 60, 20)\n"
            "for n, s in (('sharp', b), ('round', b.edges().fillet(3))):\n"
            "    a = cq.Assembly(); a.add(s, name='shell'); a.save(f'{sys.argv[1]}/{n}_assembly.step')\n")
    subprocess.run([cad, "-c", code, str(tmp_path)], check=True, capture_output=True, timeout=120)
    sharp, eased = fc.measure(tmp_path / "sharp_assembly.step"), fc.measure(tmp_path / "round_assembly.step")
    assert sharp["size_mm"] == [100, 60, 20] and sharp["sharp_mm"] == sharp["outline_mm"] == 720 and eased["sharp_mm"] == 0


def test_not_following_a_lesson_is_not_following_it(tmp_path):
    kind = next(k for k, v in fc.references()["kinds"].items() if v["lessons"])
    ids = [x["id"] for x in fc.references()["kinds"][kind]["lessons"]]

    def missing(words):
        (tmp_path / "design").mkdir(exist_ok=True)
        for p in (tmp_path / "form.md", tmp_path / "design/form.md"):
            p.write_text("\n".join(f"{i}: {words}" for i in ids))
        return [x for x in fc.form_note(tmp_path, "", kind) if "follows or breaks" in x]
    assert not missing("follows it") and len(missing("does not follow")) == len(ids)


def test_what_a_machine_stands_on_or_acts_on_is_not_its_size(tmp_path):
    """The brief asks for the balcony ledge in the model, and the form check then called a 270 mm fan 1000 mm big (24 Dec 2026)."""
    step = tmp_path / "assembly.step"
    step.with_suffix(".parts.json").write_text(json.dumps({"acts_on": ["rail"], "parts": [
        {"name": "ledge", "label": "ledge", "context": True, "bom": None}, {"name": "rail", "label": "rail", "context": False, "bom": None},
        {"name": "case", "label": "case", "context": False, "bom": None}, {"name": "fan", "label": "fan_stand-in", "context": True, "bom": "FAN-1"}]}))
    assert fc._surroundings(step) == {"ledge", "rail"}  # a part that is bought is part of the machine, whatever else is said of it
    assert fc._surroundings(tmp_path / "other.step") == set()
