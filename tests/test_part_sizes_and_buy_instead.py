"""A fit is as good as the sizes drawn, and nobody designs a thing without having looked whether it can be bought."""
from __future__ import annotations

import json
import time

from hardware_splicer import builds, buy_instead, not_finished as nf, part_sizes, price_evidence as pe, work_judge

URL = "https://shop.example/heatsink"
SINK = {"part_number": "HSK-1", "item": "aluminium heatsink for TO-220", "qty": 2, "unit_price_ntd": 1, "source": URL, "size_mm": [20, 15, 10], "size_page_says": "15*10*20MM"}
SAID = {URL: {"state": "product", "name": "TO-220 散熱片 15*10*20MM / 25*23*16MM", "ntd": [1.0, 1.0]}}  # two sizes in one name: the line has to say which
CLEAR = {"what": "Fit", "state": "clear", "says": "no two of the 4 solids in the model run into each other", "faults": []}


def _drawn(*sides, count=1, name="heatsinks"):
    return {"parts": [{"name": name, "bom": "HSK-1", "count": count, "box_mm": [0, 0, 0, *(3 * s for s in sides)], "each_mm": [0, 0, 0, *sides]}]}


def _held(line=SINK, sidecar=None, said=None):
    return part_sizes.held([line], sidecar or _drawn(10, 15, 20), {}, SAID if said is None else said)


def test_a_size_is_known_only_where_hs_finds_the_words_on_the_page():
    assert _held()["known"] and not _held()["assumed"]
    assert _held(said={})["assumed"]  # the designer's word for what a page says is no page
    assert _held(said={"https://elsewhere.example/": SAID[URL]})["assumed"]
    assert _held({**SINK, "size_mm": [20, 15, 8]})["assumed"]  # a figure the quoted words do not hold
    assert _held({k: v for k, v in SINK.items() if k != "size_mm"})["assumed"]
    assert part_sizes.held([SINK], {}, {}, SAID) is None


def test_a_part_drawn_smaller_than_it_is_sold_is_a_fault_and_one_tick_needs_all_sizes():
    got = _held(sidecar=_drawn(11, 15, 4, count=2))  # what two live heatsinks were drawn at; their common box is larger
    assert len(got["smaller"]) == 1 and "20 x 15 x 10 mm" in got["smaller"][0]
    row = part_sizes.on(CLEAR, got)
    assert row["state"] == "faults" and row["faults"] == got["smaller"]
    assert part_sizes.on(CLEAR, _held())["state"] == "clear"
    row = part_sizes.on(CLEAR, _held(said={}))
    assert row["state"] == "not_known" and row["says"] == "clear in the model; the size of 1 part is assumed" and row["assumed"] == ["aluminium heatsink for TO-220"]
    assert part_sizes.on(CLEAR, None)["state"] == "not_known"
    clash = {**CLEAR, "state": "faults", "faults": ["a runs into b"]}
    assert part_sizes.on(clash, _held())["faults"] == clash["faults"] and part_sizes.on(clash, _held())["state"] == "faults"


def test_a_kept_answer_of_the_fit_check_is_held_to_the_sizes_of_today(tmp_path):
    cad = tmp_path / "design/cad"
    cad.mkdir(parents=True)
    (cad / "assembly.step").write_text("x")
    (cad / "assembly.parts.json").write_text(json.dumps(_drawn(10, 15, 20)))
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": [SINK]}))
    assert work_judge._sized(tmp_path, [CLEAR])[0]["state"] == "not_known"
    (tmp_path / pe.CHECKS).write_text(json.dumps(SAID))
    assert work_judge._sized(tmp_path, [CLEAR])[0]["state"] == "clear"


SUPPLY = {"item": "adjustable bench supply 30 V 5 A", "source": "https://shop.example/supply", "unit_price_ntd": 900, "does": "all", "lacks": ""}
SEEN = {SUPPLY["source"]: {"state": "product", "name": "adjustable bench supply 30 V 5 A", "ntd": [900.0, 900.0]}}


def _look(*found, checks=None, searched=("bench supply",)):
    return buy_instead.look({"buy_instead": {"searched": list(searched), "found": list(found)}}, {}, checks or {})


def test_a_finished_product_counts_once_hs_saw_its_page_and_price():
    assert buy_instead.look({}, {}, {})["state"] == "not_asked" and buy_instead.point(buy_instead.look({}, {}, {}), None)["blocks"]
    assert _look(SUPPLY)["state"] == "unseen" and buy_instead.point(_look(SUPPLY), None)["blocks"]
    got = _look(SUPPLY, checks=SEEN)
    assert got["state"] == "answered" and got["found"][0]["link"] == SUPPLY["source"] and got["found"][0]["ntd"] == 900
    point = buy_instead.point(got, 733)
    assert not point["blocks"] and "NT$900" in point["says"] and "NT$733" in point["says"]
    assert _look({**SUPPLY, "unit_price_ntd": 200}, checks=SEEN)["state"] == "unseen"  # another price than the page asks
    assert _look({**SUPPLY, "does": "surely"}, checks=SEEN)["state"] == "unseen"
    assert buy_instead.point(_look({**SUPPLY, "does": "part", "lacks": "no plug for the phone"}, checks=SEEN), None) is None
    assert "no more than building" not in point["next"]
    tie = buy_instead.point(_look(SUPPLY, checks={SUPPLY["source"]: {**SEEN[SUPPLY["source"]], "delivery_ntd": 60.0}}), 960)
    assert "NT$960 with delivery" in tie["says"] and "no more than building" in tie["next"]  # a tie goes to buying
    rough = buy_instead.look({"buy_instead": {"need": "feed it", "answer": "build", "build_ntd": 1000, "found": [SUPPLY]}}, {}, SEEN)
    assert rough["need"] == "feed it" and "about NT$1,000" in buy_instead.point(rough, None)["says"]
    assert buy_instead.look({"buy_instead": {"build_ntd": "cheap", "found": [SUPPLY]}}, {}, SEEN)["build_ntd"] is None
    none = buy_instead.point(_look(), None)
    assert not none["blocks"] and "bench supply" in none["says"]
    for odd in ("yes", [], {"found": "none"}, {"found": ["a"], "searched": 3}):
        assert buy_instead.look({"buy_instead": odd}, {}, {})["state"] == "not_asked"


def test_the_question_stands_open_where_it_was_asked_and_not_on_older_designs(tmp_path):
    (tmp_path / "design").mkdir()
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": []}))
    state = {"id": "0123456789ab", "kind": "build", "state": "done", "stage": "finished", "job_dir": str(tmp_path), "result": None, "request": {}}
    assert not [p for p in nf.open_points(state) if p["kind"] == "instead"]
    assert [p["blocks"] for p in nf.open_points({**state, "asked_instead": True}) if p["kind"] == "instead"] == [True]


def test_a_sketch_is_called_one_and_the_designs_own_model_goes_first(tmp_path):
    cad = tmp_path / "design/cad"
    cad.mkdir(parents=True)
    for name, more in (("assembly", {}), ("assembly_final", {"made_by": "design/cad/build_model.py"})):
        (cad / f"{name}.step").write_text("COLOUR_RGB")
        (cad / f"{name}.parts.json").write_text(json.dumps({"parts": [{"name": "box"}], **more}))
    said = lambda: {f["path"].split("/")[-1]: f.get("drawn") for f in builds.files(tmp_path) if f["shows"]}  # noqa: E731
    assert said() == {"assembly.step": "sketch", "assembly_final.step": "no_script"} and builds.best_model(tmp_path) == "design/cad/assembly.step"
    (cad / "build_model.py").write_text("print()")
    assert said()["assembly_final.step"] == "own" and builds.best_model(tmp_path) == "design/cad/assembly_final.step"
    (cad / "assembly_final.parts.json").write_text(json.dumps({"parts": [{"name": "box"}], "made_by": "../outside.py"}))
    (tmp_path / "outside.py").write_text("")
    assert said()["assembly_final.step"] == "no_script"
    (cad / "assembly.parts.json").unlink()
    assert said()["assembly.step"] is None


def test_a_new_project_is_told_to_look_for_a_finished_product_first(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    state = builds.start({"goal": "A box that runs an old phone without its battery", "have": [], "work": "session"})
    assert state["asked_instead"] and state["started_at"] <= time.time()
    with open(f"{state['job_dir']}/brief.md", encoding="utf-8") as fh:
        assert "`does` is `all`, `part` or `none`" in fh.read()
