"""The door between an agent behind the walls and HS outside: a few fixed questions, each about this project only. ``hs-ask`` on the bench is its handle.

    hs-ask check            HS tests what is on the desk now, with its own copy of the tests
    hs-ask judged           what it last found
    hs-ask look-over        every bought part against its shop page, and a fresh reader over the whole design
    hs-ask map "NAME"       have a device HS does not know looked up
    hs-ask form             the form of splice.json

Nothing an agent sends here changes the project, its tests or its standing.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import parse_qs, urlsplit

FORM = {"schema": "hs.splice_record.v2", "devices": [{"name": "Xiaomi 11 Lite 5G", "map": "id of HS's map or null", "row": "number of its line in the parts list (its part_number, such as MCU-1; never how many lines down it stands), where the device is bought or used whole", "bodies": ["names in the 3D model, * for anything"],
        "modules": [{"module": "id in the map", "state": "used | stays | out | replaced | open", "says": "one sentence", "from": "Step 1", "line": "number of its line, where the parts list has one", "bodies": []}]}], "made": [{"name": "what is sawn, drilled, cast or soldered by hand", "says": "", "of": ["numbers of the lines it is made of"], "bodies": []}],
        "taken": [{"name": "", "map": "", "module": "", "device": ""}], "joins": [{"a": "number of a line, or the name of a device", "b": "", "state": "fits | refused | missing | not_known", "says": "", "missing": "", "from": "", "kind": "radio, where two whole devices only talk by air; else power, signal, data, light or motion", "short": "what is passed on, with its figures: 5 V, up to 1 A"}],
        "links": {"body in the model": "number of its line in the parts list, or - for what is drawn and in no list"}, "steps": [{"step": "start of its title", "parts": ["numbers of the lines it puts in"]}],
        "about": [{"says": "start of an open point or a failed test", "on": ["numbers of the lines it is about"]}]}


def answer(session: Any, method: str, path: str, body: bytes) -> tuple[int, Any]:
    from . import work_judge

    u = urlsplit(path)
    asked, given = u.path.strip("/"), {k: v[0] for k, v in parse_qs(u.query).items()}
    if asked == "form":
        return 200, FORM
    if asked == "judged":
        return 200, session.about()["judged"] or {"says": "HS has not looked at it yet."}
    if asked == "check":
        session.look(whole=True)
        return 200, work_judge.look(session)
    if asked == "look-over":
        session.look(whole=True)
        return 200, work_judge.look_over(session, wait_s=min(float(given.get("wait") or 240), 280))
    if asked == "map":
        from . import map_maker

        name = str(given.get("name") or "").strip()
        if not 2 <= len(name) <= 120:
            return 422, {"error": "name the device as it stands on it"}
        return 200, map_maker.start(name, None, wait_s=min(float(given.get("wait") or 240), 280))
    return 404, {"error": "ask for check, judged, look-over, map or form"}


def main(argv: list[str] | None = None) -> int:
    from urllib.parse import quote

    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    query = f"?name={quote(' '.join(args[1:]))}" if args[0] == "map" else ""
    try:
        with urllib.request.urlopen(f"{os.environ.get('HS_DOOR') or 'http://hs.door'}/{quote(args[0])}{query}", timeout=1800) as got:
            print(json.dumps(json.load(got), ensure_ascii=False, indent=1))
        return 0
    except urllib.error.HTTPError as exc:
        print(exc.read().decode("utf-8", "replace"))
    except OSError as exc:
        print(f"HS did not answer: {exc}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
