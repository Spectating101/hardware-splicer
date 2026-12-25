"""The 3D stage moves a part by the engine's law, copied into JavaScript (apps/splice-ui/src/stage/law.js). What the engine itself says stands in ``law.engine.json``;
this keeps that file current, and the interface's own test holds its copy against it. Write it anew: ``PYTHONPATH=src python tests/test_stage_law.py``."""
import json
from pathlib import Path

from hardware_splicer import bench_run, splice_joins, splice_record

FILE = Path(__file__).resolve().parents[1] / "apps/splice-ui/src/stage/law.engine.json"
PRINTER, ROUTER = "old printer", "old router"


def _run(modules: list[str], needs: list[str]) -> dict:
    record = {"devices": [{"name": PRINTER, "map": "inkjet-printer", "modules": [{"module": m, "state": "used", "by": "person", "says": "x", "from": "you"} for m in modules]},
                          {"name": ROUTER, "map": "wifi-router", "modules": []}], "made": [{"name": "Driver", "says": "x"}], "taken": [],
              "joins": [{"a": f"Mains adapter of {ROUTER}" if n == "carriage_axis/1" else "Driver", "b": "x", "need": f"{PRINTER}/{n}", "state": "not_known", "says": "x"} for n in needs]}
    runs = splice_joins.look(splice_record.checked(record), [{"name": PRINTER}, {"name": ROUTER}], ["inkjet-printer", "wifi-router"])["runs"]
    return next(r for r in runs if r["module"] == "carriage_axis")


def engine() -> dict:
    runs = [_run(["carriage_axis"], ["carriage_axis/1"]), _run(["carriage_axis"], ["carriage_axis/1", "carriage_axis/0"]), _run(["carriage_axis", "carriage_encoder"], ["carriage_axis/1", "carriage_axis/0", "carriage_encoder/0"])]
    law = runs[0]["law"]
    asked = [(v, held) for v in (0, 0.4, 0.5, 0.6, 3, 5, 12, -12, 23.9, 24, 24.5, 42, -42) for held in (False, True)]
    return {"law": law, "at": [{"volts": v, "held": held, **bench_run.at(law, v, held)} for v, held in asked], "runs": [{"state": r["state"], "volts": sum(r["figures"]["v"]) / 2, "law": r["law"], "loops": r["loops"], "tracks": r["tracks"]} for r in runs]}


def test_the_law_the_stage_is_held_against_is_the_engines_own():
    now = json.loads(json.dumps(engine()))
    assert [r["state"] for r in now["runs"]] == ["one_way", "blind", "counted"]
    assert json.loads(FILE.read_text(encoding="utf-8")) == now, "the engine's law has changed: write law.engine.json anew (see the top of this file) and run the interface's tests"


if __name__ == "__main__":
    FILE.write_text(json.dumps(engine(), indent=1) + "\n", encoding="utf-8")
