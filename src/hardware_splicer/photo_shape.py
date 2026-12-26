"""One photograph of a thing in, a 3D shape of it out: what the photograph shows in its own colours, the rest a guess in grey (``photo_skin``).

The shape is made by TripoSG on a graphics card (``data/photo_shape/make.py``), which this machine need not have: HS hands the job to the owner's own
Google Colab account through ``colab-job``, with a cap, and the machine is given back afterwards. ``HARDWARE_SPLICER_SHAPE_JOB`` names another program that
takes the same words (run, show, cancel). It is a shape to look at and to plan with. Six devices were tried on 26 December 2026: all six could be
recognised from the front; the one with a published size came out 5 % too wide and 8 % too thin. Nothing may be cut or printed to fit from it.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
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


def _forget(got: Any) -> None:
    """What a job brought back lies in the job tool's own folder, where nobody would take it away again."""
    for at in got.get("outputs") or [] if isinstance(got, dict) else []:
        with contextlib.suppress(OSError):
            Path(at).unlink()


def give_back(job: dict[str, Any]) -> None:
    """End a job that nobody waits for any more, and take away what it brought. ``job``: as ``make`` had it noted; without its number it is found by its note. RuntimeError where the tool does not answer."""
    if program() is None:
        raise RuntimeError(maker()["why"])
    rows = [] if job.get("id") else _ask("list")
    for number in [job["id"]] if job.get("id") else [str(r["id"]) for r in rows if isinstance(r, dict) and str(job["note"]) in str(r.get("note"))]:
        _ask("cancel", number)
        _forget(_ask("show", number))


def make(photo: bytes, at: Path, doing: Callable[[str], None], stopped: Callable[[], bool], noted: Callable[[dict[str, Any]], None] = lambda _: None) -> tuple[bytes, dict[str, Any]]:
    """(the shape as a GLB, what was seen of it); RuntimeError, in plain words, where there is none. ``at``: an empty folder for the copy that is sent, which the caller takes away. ``stopped`` is asked
    right before the photograph leaves, and as long as somebody works on it. ``noted``: which job it is, told before it is sent, so that it can be given back should HS be ended."""
    from . import photo_skin

    if program() is None:
        raise RuntimeError(maker()["why"])
    picture, note = at / "photo.jpg", f"HS: a 3D shape from one photograph, {secrets.token_hex(4)}"
    picture.write_bytes(photo)
    doing("asks for a graphics card")
    noted({"id": None, "note": note})
    since = time.time()
    while True:
        if stopped():
            raise RuntimeError("It was stopped.")
        got = _ask("run", str(JOB), "--gpu", "T4", "--file", str(picture), *(w for n in NEEDS for w in ("--pip", n)), "--units", str(UNITS), "--minutes", str(MINUTES), "--note", note)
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
    noted({"id": job, "note": note})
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
        _forget(_ask("cancel", job))
        raise
    try:
        log = str(got.get("log_tail") or "")
        if no := re.search(r"HS-NO: (.+)", log):
            raise RuntimeError(f"There is no shape: {no[1].strip()[:160]}. Take it alone, whole, on a plain ground.")
        files = {Path(p).name: Path(p) for p in got.get("outputs") or []}
        if "llocation refused" in f"{got.get('error')} {log}":
            raise RuntimeError("Google has no graphics card free for you just now. Nothing was made and next to nothing was used. Try again later.")
        if got.get("state") != "succeeded" or not {"shape.glb", "mask.png"} <= files.keys():
            raise RuntimeError(f"The shape was not finished ({got.get('state')}). {str(got.get('error') or '')[:200]}".strip())
        doing("lays the photograph on the shape")
        if stopped():
            raise RuntimeError("It was stopped.")
        glb, seen = photo_skin.dressed(files["shape.glb"], picture, files["mask.png"])
        (at / "shape.glb").write_bytes(glb)
        return glb, {"schema": SCHEMA, "made_by": "TripoSG", "units": got.get("units_used"), **seen, "sides": photo_skin.sides(at / "shape.glb"), "claim_boundary": BOUNDARY}
    finally:
        _forget(got)
