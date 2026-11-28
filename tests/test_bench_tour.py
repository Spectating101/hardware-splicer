"""The board tour may only name parts and nets the board has, and every check it quotes must point at a real record."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from hardware_splicer.board_geometry import read_board

RUN = Path(__file__).resolve().parents[1] / "projects" / "hs-bus-a"
TOUR = RUN / "tour.json"

pytestmark = pytest.mark.skipif(not TOUR.exists(), reason="no tour written yet")


def _tour():
    return json.loads(TOUR.read_text())


def _resolve(record: dict, path: str):
    node = record
    for key in path.split("."):
        if isinstance(node, list):
            node = node[int(key)]
        else:
            node = node[key]
    return node


def test_tour_names_only_real_parts_and_nets():
    board = read_board(RUN / "kicad" / "hs_bus_a.kicad_pcb")
    refs = {p["ref"] for p in board["parts"]}
    nets = {t["net"].lstrip("/") for t in board["tracks"] if t["net"]} | {"GND"}
    for item in _tour()["stops"] + _tour()["story"]:
        assert set(item.get("refs", [])) <= refs, (item["title"], set(item["refs"]) - refs)
        assert set(item.get("nets", [])) <= nets, (item["title"], set(item.get("nets", [])) - nets)


def test_every_quoted_check_points_at_a_real_record():
    record = json.loads((RUN / "verification.json").read_text())
    headings = set(re.findall(r"^#+ (.+)$", (RUN / "README.md").read_text(), re.M))
    for stop in _tour()["stops"]:
        for check in stop.get("checked", []):
            source = check["source"]
            if source.startswith("verification.json:"):
                _resolve(record, source.split(":", 1)[1])  # raises if the field does not exist
            else:
                assert source.startswith("README.md:") and source.split(":", 1)[1] in headings, source


def test_flows_are_known_kinds():
    assert {s["flow"] for s in _tour()["stops"]} <= {"data", "power", "usb", "none"}
