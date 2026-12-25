"""The flying-picture light for the running view: its model with the figures the scene shows, each with where it is from, and the picture it throws.
PYTHONPATH=src python examples/inside_models/flying_light/live.py PROJECT_FOLDER NAMES.png OUT_live.glb   (the project folder holds sizes.json, spec/light.glb and the controller's program)"""
import json
import re
import sys
from pathlib import Path

from hardware_splicer import design_sizes

project, names, out = map(Path, sys.argv[1:4])
doc = design_sizes.read(project)
is_ = design_sizes.figures(doc["sizes"])
top = int(re.search(r"\bV_MAX = (\d+)", (project / "firmware/flying_light/core.h").read_text())[1])  # a constant of the program, which the scene's copy of its planner has to share
SIZES = "sizes.json, HS's reckoning"
figures = {
    "mirror_m": {"is": round(is_["axle.z"] / 1000, 4), "from": SIZES + " (axle.z)"},
    "drawn": {"is": {"pan": is_["drawn.pan"], "slope": is_["drawn.slope"]}, "from": SIZES + ": how the model stands"},
    "moves": {"is": {m["name"]: m["parts"] for m in doc["moves"]}, "from": SIZES + ": which parts move"},
    "speed": {"is": top, "from": "the controller's program (V_MAX)"},
    # who stands in the room: name nobody, place and height are only for the look
    "guests": {"is": [[1.2, 1.9, 1.74, 0, .1], [1.7, 1.5, 1.6, 1, 0], [-.3, -1.9, 1.78, 0, -.1], [.3, -2.25, 1.63, 1, .1], [-3.7, .9, 1.64, 1, 0], [-4.1, 1.7, 1.76, 0, 0]], "from": "made up, only for the look"},
}
tip = json.loads((project / "made/last.json").read_text())["tip"]
figures["weight_kg"] = {"is": round(tip["mass_kg"]), "from": "HS's tipping sum, made/last.json"}
figures["tip_n"] = {"is": round(tip["weakest_push"]["push_to_tip_n"]), "from": "HS's tipping sum, made/last.json"}

raw = (project / "spec/light.glb").read_bytes()
size = int.from_bytes(raw[12:16], "little")
glb, data = json.loads(raw[20:20 + size]), bytearray(raw[20 + size + 8:])
data += b"\0" * (-len(data) % 4)
picture = names.read_bytes()
glb["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(picture)})
data += picture + b"\0" * (-len(picture) % 4)
glb["buffers"][0]["byteLength"] = len(data)
glb["asset"].setdefault("extras", {}).update(stage="flying-light", figures=figures, picture=len(glb["bufferViews"]) - 1)
text = json.dumps(glb, separators=(",", ":"), ensure_ascii=False).encode()
text += b" " * (-len(text) % 4)
out.write_bytes(raw[:8] + (28 + len(text) + len(data)).to_bytes(4, "little") + len(text).to_bytes(4, "little") + b"JSON" + text + len(data).to_bytes(4, "little") + b"BIN\0" + data)
print(out.name, round(out.stat().st_size / 1e6, 1), "MB", {k: v["is"] for k, v in figures.items() if k not in ("moves", "guests")})
