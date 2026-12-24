"""A designer for ``machine_agent_loop`` that answers with whole files in one message.

A model behind a web page has a small number of calls an hour and no file tools. Working through a bridge it spends dozens of
calls on opening and saving files. Here one turn is one call: the workspace's files are attached, and the reply holds every file
to write, each between FILE and END FILE lines. Only design/, requests/ and notes.md can be written.
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

MAX_FILES, MAX_BYTES = 10, 290_000
DONE = "ALL FILES SENT"
NO_FENCE = {".ino", ".h", ".c", ".cpp", ".cir", ".json", ".py", ".csv", ".st"}
HOW = f"""You cannot open or save files here. The workspace's files are attached (a name such as design__machine.json is
design/machine.json; other_files.txt holds the smaller ones). Do the whole turn in this one reply:
write every file you add or change, complete, in this form and nothing else around it:

FILE: design/firmware/x/x.ino
```
the whole file
```
END FILE

Then one line per thing you decided or are unsure of, and as the very last line: {DONE}
Do not shorten a file with "..." or "unchanged": a file you do not send stays as it is, a file you send replaces the old one.
Allowed paths: design/..., requests/NNN.json, notes.md. Inside machine.json a path starts within design/ ("firmware/x/x.ino"). Use plain code blocks in the reply itself, no canvas and no separate documents.
Because turns are few, send a complete design from the first turn, and in requests/NNN.json ask for everything you want to know at once.
Your first reply already asks for hs_machine_model with the whole machine in it (PARTS_3D.md has the parts), and for suite after it: calls run in the order you give them."""
_BLOCK = re.compile(r"^[ \t>*#`]*FILE:[ \t]*`?([^\n`]+?)`?[ \t*]*\n(.*?)^[ \t>*#`]*END FILE", re.S | re.M)


def parse(reply: str) -> tuple[dict[str, str], list[str]]:
    """(path -> text, what was refused) from a reply."""
    if "&lt;" in reply or "&gt;" in reply:
        reply = html.unescape(reply)
    files, refused = {}, []
    for path, body in _BLOCK.findall(reply):
        path, parts = path.strip(), Path(path.strip()).parts
        if Path(path).is_absolute() or ".." in parts or not (path == "notes.md" or len(parts) > 1 and parts[0] in ("design", "requests")):
            refused.append(f"{path}: outside what a designer may write")
            continue
        lines = body.strip("\n").split("\n")
        if lines and re.fullmatch(r"\s*`{3,}[\w.+-]*\s*", lines[0]):
            lines = lines[1:]
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and re.fullmatch(r"\s*`{3,}\s*", lines[-1]):
            lines.pop()
        if Path(path).suffix.lower() in NO_FENCE:  # a fence left inside breaks the file and is never part of one
            lines = [line for line in lines if not re.fullmatch(r"\s*`{3,}[\w.+-]*\s*", line)]
        if path == "design/machine.json":  # files are sent as design/..., but machine.json names them from inside design/
            lines = [re.sub(r'("sketch"\s*:\s*")(?:\./)?design/', r"\1", line) for line in lines]
        files[path] = "\n".join(lines) + "\n"
    return files, refused


def attachments(ws: Path, folder: Path) -> list[Path]:
    """The workspace as at most ten text files: the brief and the design's own large files each alone, the rest together."""
    def wanted(p: Path) -> bool:
        rel = p.relative_to(ws)
        if not p.is_file() or p.is_symlink() or p.name.endswith(".parts.json") or p.stat().st_size > MAX_BYTES:
            return False
        return p.suffix.lower() in (".md", ".json", ".ino", ".h", ".c", ".cpp", ".cir", ".txt", ".csv", ".py", ".st") and rel.parts[0] != "requests"
    results = sorted((ws / "results").glob("*.json"))
    files = [p for p in sorted(ws.rglob("*")) if wanted(p) and (p.parent != ws / "results" or p in results[-2:])]
    first = [p for p in files if p.name in ("brief.md", "acceptance.py", "HS_TOOLS.md", "PARTS_3D.md") and p.parent == ws or p in results[-1:]]
    rest = sorted((p for p in files if p not in first), key=lambda p: -p.stat().st_size)
    alone, small, out = [*first, *rest[:MAX_FILES - 1 - len(first)]], rest[MAX_FILES - 1 - len(first):], []
    for p in alone:
        to = folder / (str(p.relative_to(ws)).replace("/", "__") + ("" if p.suffix in (".md", ".json", ".txt", ".csv") else ".txt"))
        shutil.copy2(p, to)
        out.append(to)
    if small:
        text = "".join(f"\n--- {p.relative_to(ws)} (whole file) ---\n{p.read_text(encoding='utf-8', errors='replace')}\n--- end ---\n" for p in small)
        (folder / "other_files.txt").write_text(text, encoding="utf-8")
        out.append(folder / "other_files.txt")
    return out


def bundled(files: list[Path], folder: Path) -> list[Path]:
    """The same files as few plain text ones. On 2026-12-23 Gemini's page refused .md and .json uploads one after another (a red
    mark on each, the send button grey) while it took .txt, and the same message was sent five times to no effect."""
    out: list[Path] = []
    text = ""
    for i, p in enumerate(files):
        text += f"\n=== attached file: {p.name} ===\n{p.read_text(encoding='utf-8', errors='replace')}\n=== end of {p.name} ===\n"
        after = files[i + 1].stat().st_size if i + 1 < len(files) else 0
        if i + 1 == len(files) or len(text.encode()) + after > MAX_BYTES - 4096:
            out.append(folder / f"all_files_{len(out) + 1}.txt")
            out[-1].write_text(text, encoding="utf-8")
            text = ""
    return out


def argon_ask(model: str, account: str, timeout_s: int = 1150) -> Callable[[str, list[Path]], str]:
    refused_here = [False]  # once this page has refused the files, the next turns pack them from the start

    def ask(prompt: str, files: list[Path]) -> str:
        from . import salvage_judge

        home = os.environ.get("HARDWARE_SPLICER_ARGON_HOME") or os.environ.get("HOME") or str(Path.home())
        path = os.environ.get("HARDWARE_SPLICER_ARGON") or str(Path(home) / ".local/share/argon/argon.py")
        cmd = [salvage_judge.argon_python(os.environ), path, "--model", model, "--thinking", "high", "--account", account, "--timeout", str(timeout_s), "-q"]
        packed = False
        bare = prompt

        def pack() -> None:
            nonlocal files, packed, prompt
            files, packed = bundled(files, files[0].parent), True
            prompt = "All the workspace's files are in all_files_1.txt" + (" and the ones after it" if len(files) > 1 else "") + ", each under its own name.\n\n" + bare

        if refused_here[0] and files:
            pack()
        while True:
            run = subprocess.run([*cmd, *(x for p in files for x in ("--attach", str(p)))], input=prompt, capture_output=True, text=True, timeout=timeout_s + 3000, env={**os.environ, "HOME": home})
            if run.returncode == 0:
                return run.stdout
            if "never accepted it" in run.stderr and files and not packed:
                refused_here[0] = True
                pack()
                continue
            raise RuntimeError(f"argon exited {run.returncode}: {salvage_judge.argon_reason(run.stderr)}")  # the hour's calls used up is said here too; the relay waits or changes accounts
    return ask


def web_designer(model: str = "neon", account: str = "b", ask: Callable[[str, list[Path]], str] | None = None) -> Callable[[Path, str], dict[str, Any]]:
    """One turn, one call. The turn fails, with what was missing, if the reply was cut off or held no file."""
    asked = ask or argon_ask(model, account)

    def design(ws: Path, prompt: str) -> dict[str, Any]:
        began = time.time()
        with tempfile.TemporaryDirectory(prefix="hs_web_designer_") as tmp:
            try:
                reply = asked(HOW + "\n\nWhat this turn is for:\n\n" + prompt, attachments(ws, Path(tmp)))
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                return {"ok": False, "seconds": int(time.time() - began), "said": "", "error": str(exc)[:400]}
        files, refused = parse(reply)
        for path, text in files.items():
            to = ws / path
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(text, encoding="utf-8")
        said = _BLOCK.sub("", reply).strip()[-3000:]
        whole = DONE in reply
        error = None if files and whole else "the reply was cut off before its end" if files else "the reply held no file"
        return {"ok": bool(files), "seconds": int(time.time() - began), "said": f"wrote {', '.join(files) or 'nothing'}. " + ("; ".join(refused) + ". " if refused else "") + said, "error": error if not files else None,
                **({"cut_off": True} if files and not whole else {})}
    return design
