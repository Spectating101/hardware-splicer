"""What is said before the first join: short, from the maps and the run, and nothing before anything is joined."""
from __future__ import annotations

from hardware_splicer import splice_joins as sj

HAVE, BY = [{"name": "Inkjet printer"}, {"name": "Wi-Fi router"}], ["inkjet-printer", "wifi-router"]
NEED = "Inkjet printer/carriage_axis/1"


def _look(joins, made=()):
    return sj.look({"devices": [], "made": list(made), "links": {}, "about": [], "steps": [], "joins": joins,
                    "taken": [{"name": "Carriage", "device": "Inkjet printer", "module": "carriage_axis", "map": "inkjet-printer"}, {"name": "Adapter", "device": "Wi-Fi router", "module": "power_brick", "map": "wifi-router"}]}, HAVE, BY)


def test_nothing_is_said_before_anything_is_joined_and_then_what_can_hurt_comes_first():
    assert _look([])["before"] == []
    rows = _look([{"a": "Mains adapter of Wi-Fi router", "b": "Carriage", "need": NEED, "state": "fits"}])["before"]
    assert 4 <= len(rows) <= 8 and "plug out" in rows[0]["say"] and rows[0]["from"]
    said = " ".join(r["say"] for r in rows)
    assert "Count the wires" in said and "fuse or a current limit" in said and "label" in said


def test_a_brushed_motor_under_its_volts_turns_slowly_and_is_not_refused():
    """The printer's map asks for first runs at 5 to 6 V; the engine used to refuse exactly that."""
    five = {"name": "5 V supply", "figures": {"v": 5, "a_max": 2}}
    got = _look([{"a": "5 V supply", "b": "Carriage", "need": NEED, "state": "fits"}], [five])
    join = next(j for j in got["joins"] if j["need"] == NEED)
    assert join["state"] == "not_known" and "slowly" in join["says"] and "first test" in join["says"]
    assert next(r for r in got["runs"] if r["module"] == "carriage_axis")["state"] == "one_way"
