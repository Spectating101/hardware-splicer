"""One photograph of a thing in, a 3D shape of it out: what the photograph shows in its own colours, the rest a guess in grey (``photo_skin``).

The shape is made by TripoSG on a graphics card (``data/photo_shape/make.py``), which this machine need not have: HS hands the job to the owner's own
Google Colab account through ``colab-job``, with a cap, and the machine is given back afterwards. ``HARDWARE_SPLICER_SHAPE_JOB`` names another program that
takes the same words (run, show, cancel). It is a shape to look at and to plan with. Six devices were tried on 26 December 2026: all six could be
recognised from the front; the one with a published size came out 5 % too wide and 8 % too thin. Nothing may be cut or printed to fit from it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.photo_shape.v1"
JOB = Path(__file__).resolve().parent / "data" / "photo_shape" / "make.py"
NEEDS = ("trimesh", "pymeshlab", "jaxtyping", "typeguard", "einops", "omegaconf", "peft", "timm", "kornia")
MINUTES, UNITS, POLL_S, QUEUE_S = 25, 1.1, 6.0, 1800.0
OVER = {"succeeded", "failed", "timed_out", "cancelled", "error", "lost"}
BOUNDARY = "Guessed by a model from one photograph. What the photograph does not show is made up, and no size of it may be built to."


def program() -> str | None:
    named = os.environ.get("HARDWARE_SPLICER_SHAPE_JOB", "").strip()
    if named:
        return shutil.which(named)
    return shutil.which("colab-job")


def maker() -> dict[str, Any]:
    """Who makes shapes here: {ready, why, goes_to}."""
    ready = program() is not None
    return {"ready": ready, "goes_to": "a Google computer on your own Colab account", "why": None if ready else "Making a shape needs a graphics card, and HS knows none here."}


def _ask(*words: str, timeout: float = 130) -> dict[str, Any]:
    run = subprocess.run([str(program()), *words], capture_output=True, text=True, timeout=timeout, check=False)
    try:
        return json.loads(run.stdout)
    except ValueError as exc:
        raise RuntimeError(f"The shape could not be made: {(run.stderr or run.stdout).strip()[-300:] or 'no answer from the graphics card'}") from exc


def make(photo: bytes, to: Path, doing: Callable[[str], None], stopped: Callable[[], bool]) -> dict[str, Any]:
    """Make the shape and put ``shape.glb`` into ``to``; RuntimeError, in plain words, where there is none. What was seen of it stands in the answer."""
    from . import photo_skin

    if program() is None:
        raise RuntimeError(maker()["why"])
    with tempfile.TemporaryDirectory(prefix="hs-shape-") as tmp:
        picture = Path(tmp) / "photo.jpg"
        picture.write_bytes(photo)
        doing("asks for a graphics card")
        since = time.time()
        while True:
            got = _ask("run", str(JOB), "--gpu", "T4", "--file", str(picture), *(w for n in NEEDS for w in ("--pip", n)), "--units", str(UNITS), "--minutes", str(MINUTES), "--note", "HS: a 3D shape from one photograph")
            if got.get("ok") or "already going" not in str(got.get("error")) or time.time() - since > QUEUE_S:
                break
            doing("waits until your other work on the graphics cards is through")
            for _ in range(10):  # looked at once a minute, stopped at once
                if stopped():
                    raise RuntimeError("It was stopped.")
                time.sleep(POLL_S)
        if not got.get("ok") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", str(got.get("id"))):
            raise RuntimeError(f"There is no graphics card to be had now: {str(got.get('error') or 'refused')[:200]}")
        job, end = str(got["id"]), time.time() + MINUTES * 60 + 600
        try:
            while True:
                if stopped() or time.time() > end:
                    raise RuntimeError("It was stopped.")
                got = _ask("show", job)
                if got.get("state") in OVER:
                    break
                steps = re.findall(r"^HS: (.+)$", str(got.get("log_tail") or ""), re.M)
                doing(steps[-1][:80] if steps else "waits for a graphics card")
                time.sleep(POLL_S)
        except BaseException:
            _ask("cancel", job)
            raise
        log = str(got.get("log_tail") or "")
        if no := re.search(r"HS-NO: (.+)", log):
            raise RuntimeError(f"There is no shape: {no[1].strip()[:160]}. Take it alone, whole, on a plain ground.")
        files = {Path(p).name: Path(p) for p in got.get("outputs") or []}
        if "llocation refused" in f"{got.get('error')} {log}":
            raise RuntimeError("Google has no graphics card free for you just now. Nothing was made and next to nothing was used. Try again later.")
        if got.get("state") != "succeeded" or not {"shape.glb", "mask.png"} <= files.keys():
            raise RuntimeError(f"The shape was not finished ({got.get('state')}). {str(got.get('error') or '')[:200]}".strip())
        doing("lays the photograph on the shape")
        glb, seen = photo_skin.dressed(files["shape.glb"], picture, files["mask.png"])
    to.mkdir(parents=True, exist_ok=True)
    part = to / "shape.part"
    part.write_bytes(glb)
    part.replace(to / "shape.glb")
    return {"schema": SCHEMA, "made_by": "TripoSG", "units": got.get("units_used"), **seen, "sides": photo_skin.sides(to / "shape.glb"), "claim_boundary": BOUNDARY}
