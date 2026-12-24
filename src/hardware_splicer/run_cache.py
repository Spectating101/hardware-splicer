"""What HS's slow steps gave, kept by what went into them: a run is done again only when something it depends on has changed.

A key is made of the bytes of every file a step reads, the figures it is given and the HS source that does it, never of a time
or a file name, so an old answer cannot stand for a new design. Only answers are kept: a step that failed to run, or ran out of
time, is tried again. Off unless ``HARDWARE_SPLICER_RUN_CACHE`` names a folder (``hs-job`` sets it), and a file that cannot be
read is a miss.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import threading
import zlib
from pathlib import Path
from typing import Any, Callable, Iterable

ENV = "HARDWARE_SPLICER_RUN_CACHE"
MAX_BYTES = 2 * 1024**3
_HERE = Path(__file__).resolve().parent
_lock = threading.Lock()
used = {"kept": 0, "done": 0}  # in this process: answers taken from the cache, and steps really done


def default_folder() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or ""
    return (Path(base) if os.path.isabs(base) else Path.home() / ".cache") / "hardware-splicer" / "runs"


def folder() -> Path | None:
    named = os.environ.get(ENV, "").strip()
    return Path(named).expanduser() if named else None


def of_files(files: Iterable[Path], base: Path | None = None) -> list[list[str]]:
    """Name (within ``base``) and hash of each file that is there."""
    out = []
    for p in sorted(set(map(Path, files))):
        if p.is_file():
            out.append([p.relative_to(base).as_posix() if base else p.name, hashlib.sha256(p.read_bytes()).hexdigest()])
    return out


def key(step: str, modules: Iterable[str], *what: Any) -> str:
    """``modules``: the HS source files that do the step; a change to one of them makes every answer it gave an old one."""
    said = json.dumps([step, of_files([_HERE / m for m in modules]), what], sort_keys=True, default=lambda v: sorted(v) if isinstance(v, (set, frozenset)) else str(v))
    return hashlib.sha256(said.encode()).hexdigest()


def _path(k: str, suffix: str) -> Path | None:
    root = folder()
    return root / k[:2] / (k + suffix) if root else None


def _count(which: str) -> None:
    with _lock:
        used[which] += 1


def get_bytes(k: str, suffix: str = ".z") -> bytes | None:
    path = _path(k, suffix)
    if path is None:
        return None
    try:
        data = zlib.decompress(path.read_bytes())
        os.utime(path)
    except (OSError, zlib.error):
        return None
    _count("kept")
    return data


def put_bytes(k: str, data: bytes, suffix: str = ".z") -> None:
    path = _path(k, suffix)
    if path is None:
        return
    with contextlib.suppress(OSError):  # a full disk costs the next run its time, never this one its answer
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".new-")
        with os.fdopen(fd, "wb") as fh:
            fh.write(zlib.compress(data, 3))
        os.replace(tmp, path)


def through(k: str, work: Callable[[], Any], good: Callable[[Any], bool] = lambda got: True) -> Any:
    """The kept answer, or ``work()``'s, which is kept when it is ``good``."""
    data = get_bytes(k)
    if data is not None:
        with contextlib.suppress(ValueError):
            return json.loads(data)
    got = work()
    _count("done")
    if good(got):
        put_bytes(k, json.dumps(got, separators=(",", ":"), default=str).encode())
    return got


def trim(limit: int = MAX_BYTES) -> int:
    """Remove what was used longest ago until the folder is under ``limit``; returns the bytes removed."""
    root = folder()
    if root is None or not root.is_dir():
        return 0
    rows = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in root.glob("??/*") if p.is_file()), key=lambda r: r[0])
    over = gone = sum(size for _, size, _ in rows) - limit
    for _, size, p in rows:
        if over <= 0:
            break
        with contextlib.suppress(OSError):
            p.unlink()
            over -= size
    return max(0, gone - over) if gone > 0 else 0
