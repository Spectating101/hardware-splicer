"""A web page as a part of a machine: does it work on a phone, away from the internet, with the machine at the other end?

    PYTHONPATH=src python -m hardware_splicer.web_part_check spec.json

A phone page is often the machine's panel: it holds the buttons, and a stop button that does nothing is a fault of the machine.
The page's files are read from a folder and opened in a headless browser under the address a small device would have, so the
browser treats it as it will on the day.

* **alone**: every request for something outside the machine is refused and named. A page that needs one fails in a hall without internet.
* **allowed there**: a page that a device serves as plain ``http`` is no secure context, and browsers then hide the microphone, USB,
  Bluetooth, serial, screen wake lock and more (MDN, "Features restricted to secure contexts"). What the page's scripts ask for is
  compared with how it is served (``served_as``: ``device`` for plain http from the machine, ``https``, or ``localhost``).
* **usable by hand**: controls below ``min_touch_px`` (44, WCAG 2.5.5) and pages that slide sideways are named, on every screen given.
* **works with the machine**: ``partner`` stands in for the machine on a WebSocket: what it says, and what it answers when the page
  says something. ``steps`` tap, hold and type like a person, and state what must be sent, or stand on the screen, within how long.
  ``{"partner": "away"}`` cuts the machine off, to see what the person is told.

Needs Node and Playwright with its Chromium (``HARDWARE_SPLICER_PLAYWRIGHT``: the folder holding ``playwright``). Without them the
steps are not tested, and the answer says so and is not a pass. A desktop browser stands in for the phone's; the phone itself is not tested.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import bounded_process
from .state_paths import checkout_root

SCHEMA = "hardware_splicer.web_part_check.v1"
RUNNER = Path(__file__).parent / "data" / "web_part_runner.cjs"
ORIGINS = {"device": "http://10.0.0.1", "https": "https://device.test", "localhost": "http://localhost:8123"}
# What a script asks for, and the feature MDN lists as open to secure contexts only.
SECURE_ONLY = {r"\bgetUserMedia\b": "microphone and camera", r"\bwakeLock\b": "screen wake lock", r"navigator\s*\??\.\s*usb\b": "WebUSB", r"navigator\s*\??\.\s*serial\b": "Web Serial",
               r"navigator\s*\??\.\s*bluetooth\b": "Web Bluetooth", r"navigator\s*\??\.\s*hid\b": "WebHID", r"\bserviceWorker\b": "service worker (working offline)", r"navigator\s*\??\.\s*clipboard\b": "clipboard",
               r"crypto\s*\??\.\s*subtle\b": "Web Crypto", r"navigator\s*\??\.\s*geolocation\b": "place", r"\bPresentationRequest\b": "Presentation (second screen)", r"\bDevice(?:Orientation|Motion)Event\b": "tilt and motion",
               r"navigator\s*\??\.\s*share\b": "share", r"\bNDEFReader\b": "NFC", r"\bshowOpenFilePicker\b|\bshowSaveFilePicker\b": "file system", r"\brequestMIDIAccess\b": "MIDI", r"\bNotification\s*\.\s*requestPermission\b": "notifications"}
MAX_BYTES = 12_000_000


def playwright_dir() -> Path | None:
    """The node_modules folder with Playwright in it, if there is one."""
    root = checkout_root()
    for cand in (os.environ.get("HARDWARE_SPLICER_PLAYWRIGHT"), root and root / ".cache" / "hs-playwright" / "node_modules", root and root / "node_modules"):
        if cand and (Path(cand) / "playwright" / "package.json").is_file():
            return Path(cand)
    return None


def _without_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/|(?<![:\"'])//[^\n]*", " ", text, flags=re.S)


def _files(folder: Path) -> dict[str, list[str]]:
    out, size = {}, 0
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or p.is_symlink() or any(part.startswith(".") for part in p.relative_to(folder).parts):
            continue
        size += p.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(f"the page's folder is over {MAX_BYTES // 1_000_000} MB: point at the page alone")
        kind = {".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json"}.get(p.suffix, mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        out["/" + p.relative_to(folder).as_posix()] = [kind + ("; charset=utf-8" if kind.startswith(("text/", "application/json")) else ""), base64.b64encode(p.read_bytes()).decode()]
    return out


def secure_only(folder: Path) -> dict[str, list[str]]:
    """Features the page's scripts ask for that a browser keeps for secure contexts, each with the files that ask."""
    found: dict[str, list[str]] = {}
    for p in sorted(folder.rglob("*")):
        if p.suffix in (".js", ".mjs", ".html", ".htm") and p.is_file() and not p.is_symlink():
            text = _without_comments(p.read_text(encoding="utf-8", errors="replace"))
            for pattern, name in SECURE_ONLY.items():
                if re.search(pattern, text):
                    found.setdefault(name, []).append(p.relative_to(folder).as_posix())
    return found


def _run(job: dict[str, Any], node_modules: Path, timeout_s: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="hs-webpart-") as tmp:
        path = Path(tmp) / "job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        got = bounded_process.run_bounded([shutil.which("node") or "node", str(RUNNER), str(path)], timeout_s=timeout_s, env={**os.environ, "NODE_PATH": str(node_modules)}, tail_bytes=400_000)
    line = next((x for x in reversed(got.stdout_tail.decode(errors="replace").splitlines()) if x.startswith("RESULT ")), None)
    if got.timed_out:
        raise RuntimeError(bounded_process.too_slow("opening the page", timeout_s))
    if got.returncode or line is None:
        raise RuntimeError((got.stderr_tail.decode(errors="replace").strip().splitlines() or ["the browser gave no answer"])[0][:300])
    return json.loads(line[7:])


def check(spec: dict[str, Any], *, base: Path | None = None) -> dict[str, Any]:
    """``spec``: {"app": folder, "start"?: "index.html", "served_as"?: "device", "screens"?: [[390, 844]], "min_touch_px"?: 44, "needs_secure"?: [feature the
    machine cannot do without], "partner"?: {"path": "/ws", "says": [{send, after_ms? | every_ms? | when?: pattern of what the page said, $1 in send}]},
    "steps"?: [{says?, tap?: selector, hold_ms?, type?: [selector, text], wait_ms?, partner?: "away" | "back", expect_sent?, not_sent?, expect_text?, within_ms?}],
    "settle_ms"?, "timeout_s"?, "picture"?: where to save a picture of the end}. Patterns are regular expressions, capitals ignored."""
    folder = Path(spec["app"])
    folder = (base / folder if base and not folder.is_absolute() else folder).resolve()
    start = str(spec.get("start", "index.html"))
    if not (folder / start).is_file():
        raise ValueError(f"no {start} in {folder.name}")
    served = spec.get("served_as", "device")
    if served not in ORIGINS:
        raise ValueError(f"served_as is one of {', '.join(ORIGINS)}")
    asked = secure_only(folder)
    problems, warnings = [], []
    unknown = [n for n in spec.get("needs_secure") or [] if n not in SECURE_ONLY.values()]
    if unknown:
        raise ValueError(f"needs_secure: {', '.join(unknown)} is not one of {', '.join(sorted(SECURE_ONLY.values()))}")
    if served == "device":
        for name, where in asked.items():
            text = f"{name} is asked for in {', '.join(where)}, and a browser keeps it from a page that a device serves as plain http"
            (problems if name in (spec.get("needs_secure") or []) else warnings).append(text)
    res: dict[str, Any] = {"schema": SCHEMA, "served_as": served, "secure_only_features": asked, "screens": [], "tested": False}
    boundary = "The page ran in a desktop browser set to a phone's size, against a stand-in for the machine. The phone, its radio and the real machine were not in it."
    modules = playwright_dir()
    if modules is None or shutil.which("node") is None:
        problems.append("not tested: opening the page needs Node and Playwright (set HARDWARE_SPLICER_PLAYWRIGHT to the folder that holds it)")
        return {**res, "ok": False, "problems": problems, "warnings": warnings, "claim_boundary": boundary}
    files = _files(folder)
    for n, screen in enumerate(spec.get("screens") or [[390, 844]]):
        job = {"files": files, "start": "/" + start, "origin": ORIGINS[served], "screen": screen, "partner": spec.get("partner"), "steps": spec.get("steps") or [], "min_touch_px": float(spec.get("min_touch_px", 44)),
               "settle_ms": spec.get("settle_ms", 500), "picture": str(spec["picture"]) if spec.get("picture") and n == 0 else None, "browser_args": spec.get("browser_args")}
        try:
            got = _run(job, modules, float(spec.get("timeout_s", 90)))
        except (RuntimeError, bounded_process.BoundedProcessError) as exc:
            problems.append(f"not tested at {screen[0]} x {screen[1]}: {exc}")
            continue
        res["tested"] = True
        at = f" (at {screen[0]} x {screen[1]})" if len(spec.get("screens") or []) > 1 else ""
        problems += [f"it asks for {u}, which is outside the machine{at}" for u in got["outside"]]
        problems += [f"error in the page: {e}{at}" for e in dict.fromkeys(got["errors"])]
        problems += [f"step failed: {s['step']}: {s['why']}{at}" for s in got["steps"] if not s["ok"]]
        problems += [f"the page slides sideways by {s['by_px']} px {s['where']}{at}" for s in got.get("sideways", [])[:1]]
        warnings += [f"smaller than a fingertip ({float(spec.get('min_touch_px', 44)):g} px): {s['what']} {s['where']}{at}" for s in got.get("small", [])]
        warnings += [f"a file is missing: {m}{at}" for m in got["missing"]]
        res["screens"].append({"size": screen, "secure_context": got["secure"], "steps": got["steps"], "sent": got["sent"][:60]})
    if not spec.get("steps"):
        warnings.append("no steps given: that it opens is all this shows")
    return {**res, "ok": res["tested"] and not problems, "problems": problems, "warnings": warnings, "claim_boundary": boundary}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    path = ap.parse_args(argv).spec
    res = check(json.loads(path.read_text(encoding="utf-8")), base=path.parent)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
