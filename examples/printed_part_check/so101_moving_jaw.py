"""Run hs_printed_part_check on SO-101's moving jaw, a published outside part (TheRobotStudio/SO-ARM100, Apache-2.0).

Downloads Moving_Jaw_SO101.step at a pinned commit into .cache/, then checks it the way SO-101 is built: printed Z up
(as its STL stands), held on the gripper servo's horn and idler seats, the STS3215's 12 V stall (2.94 N.m) on its
gripping face 40.2 mm from the pivot. LeRobot limits this servo to 50% torque; the check is linear, so that halves every
stress and doubles every factor of safety. Usage: PYTHONPATH=src python examples/printed_part_check/so101_moving_jaw.py
(needs FieldCraft, PrusaSlicer and HS's CAD interpreter; about 30 minutes).
"""
import json
import sys
import urllib.request
from pathlib import Path

from hardware_splicer import engineering_toolbelt as tb

SHA = "141aea7bcac2744d92998e30268c413202a56f96"
URL = f"https://raw.githubusercontent.com/TheRobotStudio/SO-ARM100/{SHA}/STEP/SO101/Follower_Specific/Moving_Jaw_SO101.step"
STALL_NM, LEVER_M = 2.94, 0.0402

here = Path(".cache/hardware-splicer/so101")
here.mkdir(parents=True, exist_ok=True)
step = here / "Moving_Jaw_SO101.step"
if not step.is_file():
    urllib.request.urlretrieve(URL, step)
args = {
    "step": str(step), "prepare": True, "fill_holes_below_mm": 1.0, "up": "+z",  # as SO-101's STL stands
    "axis_mm": [0, 0, 0], "moment_axis": [0, 0, 1], "clamp_axis": [0, 0, 1], "clamp_centre_mm": [0, 0, 0],
    "clamp_at": [[0, 7, -18.9], [0, 7, 17.5]], "clamp_radius_mm": 10.0,
    "load_at": [[-8.3, -40.2, 0.0]], "force_n": [STALL_NM / LEVER_M, 0, 0],
    "mesh_study_mm": [2.5, 2.1, 1.8], "profiles": ["default", "so101"],
}
env = tb.call("hs_printed_part_check", args, progress=lambda e: print(e, file=sys.stderr, flush=True))
print(json.dumps({"summary": env["summary"], "problems": env["problems"],
                  "profiles": [{k: p.get(k) for k in ("profile", "factor_of_safety", "part_g", "hours")} for p in env["result"].get("profiles", [])]},
                 indent=1))
