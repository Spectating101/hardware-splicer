"""For an agent HS did not start: how it works in a project that is open in the app, and lets the person follow it.

    python -m hardware_splicer.work_outside BUILD come --who "My agent"       answers with the folder to work in, and what was said so far
    python -m hardware_splicer.work_outside BUILD say "The lid is thinner"    do, did: a step that begins and ends (--id)
    python -m hardware_splicer.work_outside BUILD go                          done: HS looks at what lies there

Every answer has ``heard``: what the person wrote, and what HS found, since the last call. The agent has its own rights on the machine; HS's walls are not round it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

APP = "http://127.0.0.1:8799"
KINDS = ("come", "say", "do", "did", "go")


def tell(build: str, kind: str, says: str = "", who: str = "", about: dict[str, str] | None = None, step: str = "", ok: bool = True, after: int = 0) -> dict[str, Any]:
    app = (os.environ.get("HARDWARE_SPLICER_APP") or APP).rstrip("/")
    body = {"kind": kind, "says": says, "who": who or os.environ.get("HS_WHO") or "An agent from outside", "about": about, "id": step, "ok": ok, "after": after}
    if not build.isalnum():
        return {"error": "a project is named by the id in its address, twelve letters and digits"}
    ask = urllib.request.Request(f"{app}/v1/builds/{build}/session/outside", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(ask, timeout=60) as got:
            return json.load(got)
    except urllib.error.HTTPError as exc:
        try:
            return {"error": json.load(exc).get("detail")}
        except ValueError:
            return {"error": f"the app answered {exc.code}"}
    except OSError as exc:
        return {"error": f"HS's app does not answer at {app} ({exc}). Start it, or name it in HARDWARE_SPLICER_APP."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build")
    ap.add_argument("kind", choices=KINDS)
    ap.add_argument("says", nargs="?", default="")
    ap.add_argument("--who", default="")
    ap.add_argument("--part", default="", help="the part it is about, by its name")
    ap.add_argument("--id", default="")
    ap.add_argument("--failed", action="store_true")
    ap.add_argument("--after", type=int, default=0, help="the number n of the last answer: what was said since then")
    a = ap.parse_args(argv)
    got = tell(a.build, a.kind, a.says, a.who, {"kind": "part", "name": a.part} if a.part else None, a.id, not a.failed, a.after)
    print(json.dumps(got, ensure_ascii=False, indent=1))
    return 1 if got.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
