"""Edit a KiCad board in a running KiCad through kicad-mcp-pro, on a copy, then recheck it with HS's own checks.

kicad-mcp-pro (AGPL-3.0, https://github.com/oaslananka/kicad-mcp-pro) is run as a separate program: an MCP server that
talks to a running KiCad over KiCad's IPC API. What HS adds is the part HS could not do before: change a board *inside a
live KiCad* (the editor's own undo stack, zone refill and board state) instead of rewriting the file. It does that
headless: KiCad's PCB editor runs on a virtual display (Xvfb), so no window ever appears, and the whole session runs in a
bwrap sandbox with no network and no write access outside its own work folder.

HS never trusts the edit. The edit lands on a copy of the project; the result carries HS's own recheck of the copy
(``kicad-cli`` DRC before and after, the structural diff, and the item kinds the diff does not read). The result is
evidence: it approves nothing (docs/INTEGRATION_STACK.md).

    PYTHONPATH=src python -m hardware_splicer.integrations.kicad_mcp_pro BOARD.kicad_pcb --call pcb_add_text '{"text": "REV A", ...}'
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

PYTHON_ENV = "HARDWARE_SPLICER_KICAD_MCP_PYTHON"
DISPLAY = ":77"
SESSION_TIMEOUT_S = 240
BOUNDARY = (
    "An edit made in a live KiCad through kicad-mcp-pro (AGPL-3.0, run as a separate sandboxed program), applied to a copy of "
    "the project. HS rechecks the copy with kicad-cli DRC and its structural diff; none of this approves the change, and "
    "the original board is untouched. Only the tools you list are called."
)


class KiCadMcpError(RuntimeError):
    """The live-edit session could not run or failed."""


class KiCadMcpUnavailable(KiCadMcpError):
    """kicad-mcp-pro, KiCad's PCB editor, Xvfb or the sandbox is not installed."""


def kicad_mcp_python() -> Path | None:
    """The interpreter of kicad-mcp-pro's own environment: HARDWARE_SPLICER_KICAD_MCP_PYTHON, tools.env, then the tools folder."""
    from .. import outside_tools_setup as ots

    given = os.environ.get(PYTHON_ENV)
    if given is None:
        given = ots.read_env_file().get(PYTHON_ENV)
    if given is None:
        given = str(ots.tools_dir() / "kicad-mcp-venv/bin/python")
    path = Path(given).expanduser() if given.strip() else None
    return path if path and path.is_file() else None


def missing_programs() -> list[str]:
    """What the session needs and cannot find: the server's environment, KiCad's PCB editor, a virtual display, the sandbox."""
    need = []
    if kicad_mcp_python() is None:
        need.append("kicad-mcp-pro (hs-tools install kicad-mcp-pro)")
    for program in ("pcbnew", "Xvfb", "kicad-cli", "bwrap"):
        if shutil.which(program) is None:
            need.append(program)
    return need


# The client that runs inside the sandbox, with the interpreter of kicad-mcp-pro's environment: it waits for KiCad's IPC
# server, starts the MCP server over stdio and calls the listed tools in order. Written beside the work, never imported.
_RUNNER = r'''
import asyncio, json, sys, time

spec = json.load(open(sys.argv[1]))
from kipy import KiCad
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

for _ in range(60):
    try:
        KiCad(timeout_ms=3000).get_board()
        break
    except Exception:
        time.sleep(1)
else:
    json.dump({"ok": False, "error": "KiCad's PCB editor never answered on its IPC socket", "calls": []}, open(spec["result"], "w"))
    sys.exit(0)

async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "kicad_mcp.server"], env=spec["server_env"], cwd=spec["work"])
    out = []
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            for call in spec["calls"]:
                t0 = time.time()
                if call["tool"] not in names:
                    out.append({"tool": call["tool"], "ok": False, "error": "this server does not offer that tool in the live profile"})
                    continue
                try:
                    res = await s.call_tool(call["tool"], call.get("args") or {})
                    text = "".join(getattr(c, "text", "") for c in res.content)
                    bad = bool(getattr(res, "is_error", getattr(res, "isError", False)))
                    out.append({"tool": call["tool"], "ok": not bad, "seconds": round(time.time() - t0, 2), "text": text[: spec["max_chars"]]})
                except Exception as exc:
                    out.append({"tool": call["tool"], "ok": False, "error": repr(exc)[:300]})
    return out

try:
    json.dump({"ok": True, "calls": asyncio.run(main())}, open(spec["result"], "w"))
except BaseException as exc:
    json.dump({"ok": False, "error": repr(exc)[:400], "calls": []}, open(spec["result"], "w"))
'''

_SESSION_SH = r"""#!/bin/bash
# Inside the sandbox: a virtual display, KiCad's PCB editor with its API server on, then the client.
set -u
W="$1"; BOARD="$2"; PY="$3"
export TMPDIR=/tmp HOME="$W/home" DISPLAY=__DISPLAY__ XDG_CONFIG_HOME="$W/home/.config" XDG_CACHE_HOME="$W/home/.cache" XDG_DATA_HOME="$W/home/.local/share"
mkdir -p "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME/kicad/9.0" /tmp/kicad /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix
echo '{"api": {"enable_server": true, "interpreter_path": ""}, "system": {"first_run_shown": true}}' > "$XDG_CONFIG_HOME/kicad/9.0/kicad_common.json"
for t in fp-lib-table sym-lib-table; do cp -n "/usr/share/kicad/template/$t" "$XDG_CONFIG_HOME/kicad/9.0/$t" 2>/dev/null; done  # else KiCad asks first
Xvfb "$DISPLAY" -screen 0 1280x800x24 >/dev/null 2>&1 &
XV=$!
sleep 1
pcbnew "$BOARD" >"$W/pcbnew.log" 2>&1 &
PB=$!
"$PY" "$W/runner.py" "$W/spec.json"
kill "$PB" "$XV" 2>/dev/null
wait 2>/dev/null
exit 0
""".replace("__DISPLAY__", DISPLAY)


def _sandbox(work: Path, argv: list[str]) -> list[str]:
    """The command inside bwrap: the filesystem read-only except the work folder, no network, its own process space."""
    return ["bwrap", "--unshare-net", "--unshare-pid", "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--bind", str(work), str(work), *argv]


def _copy_project(board: Path, dest: Path) -> Path:
    """The board's project folder (its own files only, no sub-folders) into ``dest``; returns the copied board."""
    dest.mkdir(parents=True, exist_ok=True)
    for item in board.parent.iterdir():
        if item.is_file() and not item.name.startswith("~") and not item.name.endswith(".lck"):
            shutil.copy2(item, dest / item.name)
    return dest / board.name


def _top_level_kinds(board: Path) -> dict[str, int]:
    """How many items of each top-level kind a board holds (footprints, segments, gr_text ...), by HS's own reader."""
    from ..kicad_diff import parse_kicad_sexp

    counts: dict[str, int] = {}
    for node in parse_kicad_sexp(board.read_text(encoding="utf-8"))[1:]:
        if isinstance(node, list) and node and isinstance(node[0], str):
            counts[node[0]] = counts.get(node[0], 0) + 1
    return counts


def drc_summary(board: Path, work: Path, label: str) -> dict[str, Any]:
    """HS's own recheck: kicad-cli DRC with schematic parity, counted by rule."""
    report = work / f"drc_{label}.json"
    done = subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "-o", str(report), str(board)],
                          capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    if not report.is_file():
        return {"ok": False, "error": (done.stderr or done.stdout).strip()[-200:]}
    data = json.loads(report.read_text(encoding="utf-8"))
    by_rule: dict[str, int] = {}
    for v in data.get("violations", []):
        by_rule[v.get("type", "?")] = by_rule.get(v.get("type", "?"), 0) + 1
    return {"ok": True, "violations": sum(by_rule.values()), "by_rule": by_rule, "unconnected": len(data.get("unconnected_items", [])),
            "parity": len(data.get("schematic_parity", [])), "kicad_version": data.get("kicad_version")}


def _run_session(work: Path, board: Path, calls: list[dict[str, Any]], *, profile: str, timeout_s: int, max_chars: int) -> dict[str, Any]:
    """Run the live session in the sandbox and read the client's result file."""
    python = kicad_mcp_python()
    spec = {
        "work": str(work), "result": str(work / "result.json"), "calls": calls, "max_chars": max_chars,
        "server_env": {
            "PATH": "/usr/bin:/bin", "HOME": str(work / "home"), "LANG": "C.UTF-8", "TMPDIR": "/tmp", "DISPLAY": DISPLAY,
            "XDG_CONFIG_HOME": str(work / "home/.config"), "XDG_CACHE_HOME": str(work / "home/.cache"),
            "XDG_DATA_HOME": str(work / "home/.local/share"), "KICAD_MCP_PROJECT_DIR": str(board.parent), "KICAD_MCP_PROFILE": profile,
            "KICAD_MCP_OPERATING_MODE": "write", "KICAD_MCP_WORKSPACE_ROOT": str(work),
            "KICAD_MCP_KICAD_SOCKET_PATH": "ipc:///tmp/kicad/api.sock", "KICAD_MCP_TELEMETRY_ENABLED": "0",
        },
    }
    (work / "home").mkdir(exist_ok=True)
    (work / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    (work / "runner.py").write_text(_RUNNER, encoding="utf-8")
    (work / "session.sh").write_text(_SESSION_SH, encoding="utf-8")
    cmd = _sandbox(work, ["/bin/bash", str(work / "session.sh"), str(work), str(board), str(python)])
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, stdin=subprocess.DEVNULL,
                       env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    except subprocess.TimeoutExpired as exc:
        raise KiCadMcpError(f"the live session did not finish in {timeout_s} s") from exc
    result = work / "result.json"
    if not result.is_file():
        raise KiCadMcpError("the live session wrote no result")
    return json.loads(result.read_text(encoding="utf-8"))


def live_edit(board: Path | str, calls: list[dict[str, Any]], *, work_dir: Path | str | None = None, profile: str = "full",
              save: bool = True, timeout_s: int = SESSION_TIMEOUT_S, max_chars: int = 4000) -> dict[str, Any]:
    """Call ``calls`` ([{tool, args}]) on a live KiCad holding a copy of ``board``; return what happened and HS's recheck.

    The board's project folder is copied into ``work_dir`` (a temporary folder when not given); ``pcb_save`` is appended unless
    ``save`` is False or a call already saves. The original is never written."""
    board = Path(board).resolve()
    if board.suffix != ".kicad_pcb" or not board.is_file():
        raise KiCadMcpError(f"{board} is not a .kicad_pcb file")
    need = missing_programs()
    if need:
        raise KiCadMcpUnavailable("needs " + ", ".join(need))
    if not calls:
        raise KiCadMcpError("no calls to make")
    work = Path(work_dir).resolve() if work_dir else Path(tempfile.mkdtemp(prefix="hs-kicad-live-"))
    work.mkdir(parents=True, exist_ok=True)
    copy = _copy_project(board, work / "project")
    calls = [{"tool": str(c["tool"]), "args": dict(c.get("args") or {})} for c in calls]
    if save and not any(c["tool"] == "pcb_save" for c in calls):
        calls.append({"tool": "pcb_save", "args": {}})
    before_kinds = _top_level_kinds(copy)
    before_drc = drc_summary(copy, work, "before")
    t0 = time.time()
    session = _run_session(work, copy, calls, profile=profile, timeout_s=timeout_s, max_chars=max_chars)
    seconds = round(time.time() - t0, 1)
    after_drc = drc_summary(copy, work, "after")
    from ..kicad_diff import diff_kicad_files

    diff = diff_kicad_files("pcb", board, copy)
    after_kinds = _top_level_kinds(copy)
    kinds = {k: [before_kinds.get(k, 0), after_kinds.get(k, 0)] for k in sorted(set(before_kinds) | set(after_kinds))
             if before_kinds.get(k, 0) != after_kinds.get(k, 0)}
    return {
        "tool": "kicad-mcp-pro", "session_ok": bool(session.get("ok")), "session_error": session.get("error"), "seconds": seconds,
        "calls": session.get("calls", []), "edited_board": str(copy), "work_dir": str(work),
        "drc_before": before_drc, "drc_after": after_drc,
        "diff": {"summary": diff.get("summary"), "changes": diff.get("changes", [])[:20]},
        "item_kinds_changed": kinds,
        "not_in_diff": "HS's structural diff does not read dimensions, images, groups or the text and shapes inside a footprint; one added or removed at the top level shows only in item_kinds_changed",
        "approved": False,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("board")
    ap.add_argument("--call", nargs=2, action="append", metavar=("TOOL", "ARGS_JSON"), default=[])
    ap.add_argument("--work-dir")
    ap.add_argument("--profile", default="full")
    args = ap.parse_args(argv)
    calls = [{"tool": t, "args": json.loads(a)} for t, a in args.call]
    try:
        out = live_edit(args.board, calls, work_dir=args.work_dir, profile=args.profile)
    except KiCadMcpError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(out, indent=1))
    return 0 if out["session_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
