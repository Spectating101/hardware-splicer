"""Recover bare-board fixture dimensions from the retained, checked PCB layouts."""
import json
import re
from itertools import product
from zipfile import ZipFile

from .digital_cases import PCB_NEST


BOARD_NAMES = {"max9744": "MAX9744", "openlog": "OpenLog Artemis", "pygamer": "PyGamer",
               "feather-m4-express": "Feather M4 Express"}


def named_in_brief(key, brief):
    words = re.findall(r"[a-z]+|\d+", BOARD_NAMES[key].lower())
    return re.search(r"(?<![a-z0-9])" + r"[\s-]*".join(words) + r"(?![a-z0-9])", brief.lower()) is not None


def fixture_dimensions(key):
    archive = PCB_NEST.root / "inspection-nest-v0.2.zip"
    with ZipFile(archive) as source:
        profile = json.loads(source.read("boards.json"))[key]
        checked = json.loads(source.read("models/verification.json"))[key]
    if checked["board_sha256"] != profile["source"]["sha256"]:
        raise ValueError("Fixture layout and verification identify different source revisions.")
    holes = checked["reference_xy_and_drill_mm"]
    xs, ys, diameters = [sorted(set(axis)) for axis in zip(*holes)]
    xy = {(x, y) for x, y, _ in holes}
    if (len(holes) != 4 or len(xs) != 2 or len(ys) != 2 or len(diameters) != 1
            or xs[0] != -xs[1] or ys[0] != -ys[1] or xy != set(product(xs, ys))):
        return None, profile["source"]
    width, depth = profile["board_envelope_mm"]
    return {"board_width_mm": width, "board_depth_mm": depth, "hole_pitch_x_mm": xs[1] - xs[0],
            "hole_pitch_y_mm": ys[1] - ys[0], "hole_diameter_mm": diameters[0]}, profile["source"]
