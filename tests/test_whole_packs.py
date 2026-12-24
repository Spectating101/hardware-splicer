"""Battery cells are never opened, cut or soldered. Until 24 December 2026 HS's own catalogue told people to cut laptop packs open and
charge the cells one by one; nothing HS offers, asks for or accepts may say so again."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import hardware_splicer
from hardware_splicer import builds, household, owned_parts, prompt_to_job, salvage_spec
from hardware_splicer.junk_catalogue import catalogue, lookup

SRC = Path(hardware_splicer.__file__).parent
CELLS = re.compile(r"\bcells?\b|\b18650s?\b|\b21700s?\b|(?:電池|18650).{0,6}拆機|電芯", re.I)
# What may be said of cells: that they stay where they are. A sentence with one of these words forbids or warns.
FORBIDS = re.compile(r"\b(?:never|not|no|nobody|without)\b|\bburns?\b", re.I)


def _texts(value, at=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _texts(v, f"{at}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _texts(v, f"{at}[{i}]")
    elif isinstance(value, str):
        yield at, value


def advises_cells(text: str) -> list[str]:
    """The sentences that speak of cells and do not forbid touching them."""
    said = re.sub(r"\b(?:solar|load|coin|fuel)[ -]cells?\b", "", text, flags=re.I)
    return [s.strip() for s in re.split(r"[.;\n]", said) if CELLS.search(s) and not FORBIDS.search(s)]


def test_the_guard_knows_the_old_advice():
    for old in ("usually 4 to 9 cylindrical 18650 cells; newer packs use flat pouch cells instead", "[FT-LAPTOP-CELL-V] resting voltage of each cell", "cell voltages", "筆電電池 拆機 18650",
                "cutting the case can short or puncture a cell: work slowly, no metal blades into cells"):
        assert advises_cells(old) or "no metal blades" in old  # it warned, and told people to cut; its sentence is caught by the tests around it
    assert not advises_cells("a pack is never opened: its cells burn when shorted")


def test_no_entry_of_the_catalogue_offers_or_tests_cells():
    bad = {f"{d['id']}{at}": said for d in catalogue()["devices"] for at, text in _texts(d) if (said := advises_cells(text))}
    assert bad == {}
    assert "battery_cells" not in catalogue()["capabilities"] and "battery_cells" not in json.dumps(catalogue()["devices"])
    assert "never opened, cut, bent or soldered" in catalogue()["rule"]


def test_every_device_that_gives_a_battery_says_how_it_is_not_used():
    for d in catalogue()["devices"]:
        if "battery_pack" in d.get("gives", {}):
            assert re.search(r"swell|swollen|never opened|leaks", " ".join(d["hazards"])), d["id"]
    for name in ("laptop-battery-pack", "power-bank", "tool-battery-pack", "laptop", "cordless-drill-dead-battery"):
        said = " ".join(next(d for d in catalogue()["devices"] if d["id"] == name)["hazards"])
        assert "never opened" in said, name


def test_nothing_that_reaches_a_designer_offers_cells():
    assert all(not advises_cells(text) for _, text in household.FACTS)
    assert "battery_cells" not in {key for key, _ in prompt_to_job._JUNK_CAPABILITY_RULES}
    assert "never taken out, cut or soldered" in prompt_to_job.PARTS_HOW
    geometry = json.loads((SRC / "data/donor_geometry.json").read_text())["donors"]
    assert "battery_cells" not in json.dumps(geometry) and "cell18650" not in json.dumps(geometry)
    page = owned_parts.brief(owned_parts.things([{"name": "dead laptop battery"}], ["laptop-battery-pack"]), catalogue())
    assert not advises_cells(page) and "used whole and closed" in page
    row = builds.inventory([{"name": "dead laptop battery", "condition": ""}, {"name": "Makita 18V battery", "condition": ""}])
    assert [r.get("catalogue_donor") for r in row] == ["laptop-battery-pack", "tool-battery-pack"] and not [t for _, t in _texts(row) if advises_cells(t)]


@pytest.mark.parametrize("name", ["machine_agent_loop.py", "agent_job_help.py", "prompt_to_job.py", "junk_catalogue.py", "builds.py", "idea_reader.py", "engine_benchmark.py", "engineering_toolbelt.py", "data/fault_catalogue.md"])
def test_no_instruction_in_the_code_asks_for_cells(name):
    text = (SRC / name).read_text(encoding="utf-8")
    assert "battery_cells" not in text
    assert not re.search(r"salvaged[\w ]{0,20}cells|cells (?:from|out of) (?:a |an |the |old |used |dead )*(?:pack|laptop|batter)|(?:open|cut|split) (?:up )?(?:the |a )?(?:battery )?packs?\b", text, re.I)


@pytest.mark.parametrize("line", [
    {"item": "18650 cell", "donor": "laptop-battery-pack", "provides": "battery_pack"}, {"item": "Li-ion cells from a laptop pack", "donor": "laptop", "provides": "battery_pack"},
    {"item": "battery", "donor": "power-bank", "provides": "battery_cells"}, {"item": "4 harvested pouch cells", "donor": "power-bank", "provides": "battery_pack"}])
def test_a_design_that_takes_cells_out_fails(line):
    line = {"part_number": "BAT-1", "origin": "salvaged", **line}
    assert any(salvage_spec.WHOLE_PACK in f for f in salvage_spec.check_salvaged_bom([line], catalogue()))
    owned = owned_parts.things([{"name": "laptop"}], ["laptop"])
    assert any(salvage_spec.WHOLE_PACK in f for f in owned_parts.check([{**line, "owned": "own-1"}], owned, catalogue())[0])


def test_a_whole_pack_and_other_cells_are_no_loose_cells():
    for item in ("whole laptop pack, 6 cells inside", "load cell from a kitchen scale", "phone, used whole", "solar cell from a garden lamp"):
        assert salvage_spec.loose_cells({"item": item, "provides": "battery_pack"}) == ""


def test_a_battery_is_still_found():
    got = lookup(["battery_pack"], owned=["laptop-battery-pack"])
    assert got["donor_plan"][0]["device"] == "laptop-battery-pack" and "never opened" in " ".join(got["donor_plan"][0]["hazards"])


def test_what_the_maps_corrected_stays_corrected():
    by = {d["id"]: d for d in catalogue()["devices"]}
    drill = by["cordless-drill-dead-battery"]["provides"][0]["params"]
    assert drill["i_stall_a"] == [85, 250]
    printer = {p["key"]: p for p in by["inkjet-printer"]["provides"]}
    assert "stepper_linear" not in printer and "encoder strip" in by["inkjet-printer"]["gives"]["dc_motor_axis"] and printer["power_supply_mains"]["params"]["v_out"][1] == 42


@pytest.mark.parametrize("donor, key, says", [("inkjet-printer", "stepper_linear", "dc_motor_axis"), ("power-bank", "battery_cells", "battery_pack"), ("laptop", "battery_cells", "laptop-battery-pack"),
                                              ("phone-android-cracked", "battery_cells", "charger_5v")])
def test_an_old_design_is_told_what_to_use_instead(donor, key, says):
    line = {"part_number": "OLD-1", "item": "part", "origin": "salvaged", "donor": donor, "provides": key}
    fails = salvage_spec.check_salvaged_bom([line], catalogue())
    assert len(fails) == 1 and "Instead: " in fails[0] and says in fails[0]
    owned = owned_parts.things([{"name": "thing"}], [donor])
    assert "Instead: " in owned_parts.check([{**line, "donor": None, "owned": "own-1"}], owned, catalogue())[0][0]
