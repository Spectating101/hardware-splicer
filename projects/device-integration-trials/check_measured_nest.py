"""Exercise the digital study engine with a new PCB fixture and a text-only edit."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from hardware_splicer.digital_engine import DigitalStudyEngine


def run(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        workspace = Path(scratch)
        with DigitalStudyEngine(project_root=workspace / "projects", job_db=workspace / "jobs.db") as engine:
            initial = engine.from_prompt("Make a PCB inspection nest for a 68 x 42 mm board with four "
                                         "3 mm holes on a centered 56 x 30 mm pattern and 7 mm underside clearance.")
            project = initial["project"]["project_id"]
            revised = engine.from_prompt("Change the underside clearance to 10 mm.", project_id=project, base_revision=1)
            if not revised["ok"]:
                raise ValueError(revised["job"]["error"])
            audit = engine.audit(project, 2, native=True)
            if not audit["ok"]:
                raise ValueError(audit)
            before = initial["study"]["summary"]["metrics"]
            after = revised["study"]["summary"]["metrics"]
            if (before["underside_clearance_mm"] != 7 or after["underside_clearance_mm"] != 10
                    or after["seated_overlap_mm3"] != 0 or after["carrier_volume_mm3"] <= before["carrier_volume_mm3"]):
                raise ValueError("The revised geometry did not meet the new requirement")
            engine.export(project, workspace / "initial.zip", 1)
            engine.export(project, workspace / "revised.zip", 2)
            with ZipFile(workspace / "initial.zip") as first, ZipFile(workspace / "revised.zip") as last:
                if (first.read("exports/dock.stl") != last.read("exports/dock.stl")
                        or first.read("exports/carrier.stl") == last.read("exports/carrier.stl")):
                    raise ValueError("Expected the same dock and a changed carrier")
                (destination / "inspection-fixture.png").write_bytes(last.read("exports/device_render.png"))
            (destination / "inspection-fixture.zip").write_bytes((workspace / "revised.zip").read_bytes())
            print(json.dumps({"before": before, "after": after, "native_audit": audit["native_verification"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    run(parser.parse_args().destination)
