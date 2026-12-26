"""Where a broken thing's photographs, words and answers lie: ``<state>/repairs/<id>/``, on this machine, readable by its owner's account only.

A picture is opened and written anew before it is kept, so nothing that came with it stays: no place, no time, no name of the phone, no file that only calls itself a picture. Pictures
leave this folder in one way, to the agent the person chose, when they press the button (``photo_look``). ``drop`` takes a repair away with its pictures. No log names a picture or a word.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from .state_paths import state_dir

SCHEMA = "hs.repair.v1"
WANTS = ("repair", "understand")
MOST_PICTURES, MOST_PICTURE_BYTES, MOST_PIXELS, SIDE = 12, 30_000_000, 120_000_000, 4000
MOST_FILES, MOST_FILE_BYTES = 6, 25_000_000
FILES = {".kicad_sch": "circuit", ".kicad_pcb": "board", ".net": "circuit", ".ino": "program", ".c": "program", ".cpp": "program", ".h": "program", ".py": "program", ".st": "program", ".txt": "text", ".md": "text", ".csv": "text"}
_ID = re.compile(r"r-\d{8}-\d{6}-[0-9a-f]{6}\Z")
_LOCKS: dict[str, threading.RLock] = {}
_GUARD = threading.Lock()


class Refused(ValueError):
    """What was given cannot be taken; the message says why, in plain words."""


def root() -> Path:
    return state_dir() / "repairs"


def folder(repair: str) -> Path:
    if not _ID.match(repair):
        raise FileNotFoundError(repair)
    at = root() / repair
    if not (at / "record.json").is_file():
        raise FileNotFoundError(repair)
    return at


def _private(at: Path) -> Path:
    at.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(at, 0o700)
    return at


def _write(at: Path, data: bytes) -> None:
    part = at.with_name(f".{at.name}.{secrets.token_hex(3)}")
    fd = os.open(part, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(part, at)


def _lock(repair: str) -> threading.RLock:
    with _GUARD:
        return _LOCKS.setdefault(f"{root()}/{repair}", threading.RLock())


def load(repair: str) -> dict[str, Any]:
    return json.loads((folder(repair) / "record.json").read_text(encoding="utf-8"))


@contextlib.contextmanager
def change(repair: str) -> Iterator[dict[str, Any]]:
    """The record, to be changed; written when the block ends without an error."""
    with _lock(repair):
        record = load(repair)
        yield record
        record["changed_at"] = time.time()
        if (root() / repair).is_dir():
            _write(root() / repair / "record.json", (json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode())


def new(want: str, words: str = "", name: str = "", kind: str = "", let: str | None = None) -> dict[str, Any]:
    """``let``: the one agent that may see it, "" where the person chose that nobody does, None where they were not asked."""
    if want not in WANTS:
        raise Refused(f"want is one of {', '.join(WANTS)}")
    now = time.time()
    repair = f"r-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{secrets.token_hex(3)}"
    _private(root())
    at = _private(root() / repair)
    _private(at / "pictures")
    record = {"schema": SCHEMA, "id": repair, "at": now, "changed_at": now, "want": want, "words": words.strip()[:6000], "name": " ".join(name.split())[:120], "kind": kind.strip() or None, "let": let, "pictures": [], "files": [], "look": None, "causes": None, "said": {}, "answers": [], "work": None}
    _write(at / "record.json", (json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode())
    return record


def every() -> list[dict[str, Any]]:
    out = []
    for at in sorted(root().glob("r-*"), reverse=True) if root().is_dir() else []:
        with contextlib.suppress(OSError, ValueError):
            out.append(load(at.name))
    return out


def drop(repair: str) -> None:
    """The repair with everything in it. There is no copy. Its folder first gets another name: work that is still going finds nothing under the old one, and cannot put anything back."""
    with _lock(repair):
        away = root() / f".gone-{repair}-{secrets.token_hex(3)}"
        folder(repair).rename(away)
    shutil.rmtree(away, ignore_errors=True)
    if away.exists():  # something was written into it at that very moment
        shutil.rmtree(away)


# ---------------------------------------------------------------------------------------------------------------- pictures

def _opened(data: bytes) -> Any:
    from PIL import Image, ImageOps

    if len(data) > MOST_PICTURE_BYTES:
        raise Refused("This picture is larger than 30 MB. Take it smaller, or send a part of it.")
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc", b"ftypmsf1"):
        raise Refused("This is a HEIC picture, which HS cannot open. On an iPhone, choose Settings, Camera, Formats, Most Compatible, or send it as JPEG.")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP", "MPO"):
                raise Refused("HS takes JPEG, PNG and WebP pictures.")
            if im.width * im.height > MOST_PIXELS:
                raise Refused("This picture has too many pixels for HS.")
            return ImageOps.exif_transpose(im).convert("RGB")
    except Refused:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever a broken file does to the reader, it is not a picture
        raise Refused("HS cannot open this as a picture.") from exc


def _jpeg(im: Any, quality: int = 92) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def _anew(data: bytes) -> tuple[Any, bytes]:
    """A picture as HS keeps it: opened and written anew."""
    im = _opened(data)
    im.thumbnail((SIDE, SIDE))
    return im, _jpeg(im)


def add_picture(repair: str, data: bytes) -> dict[str, Any]:
    im, clean = _anew(data)
    with change(repair) as record:
        if len(record["pictures"]) >= MOST_PICTURES:
            raise Refused(f"HS takes {MOST_PICTURES} pictures of one thing. Take one away first.")
        n = max((p["n"] for p in record["pictures"]), default=0) + 1
        _write(folder(repair) / "pictures" / f"{n}.jpg", clean)
        row = {"n": n, "w": im.width, "h": im.height, "at": time.time()}
        record["pictures"].append(row)
    return row


def drop_picture(repair: str, n: int) -> None:
    with change(repair) as record:
        if not any(p["n"] == n for p in record["pictures"]):
            raise FileNotFoundError(str(n))
        record["pictures"] = [p for p in record["pictures"] if p["n"] != n]
        (folder(repair) / "pictures" / f"{n}.jpg").unlink(missing_ok=True)
        for at in folder(repair).glob(f".job-{int(n)}-*"):  # the copy a job was given
            shutil.rmtree(at, ignore_errors=True)
        if (record.get("shape") or {}).get("picture") == n:  # the shape has the photograph on it
            record["shape"] = None
            (folder(repair) / "made" / "shape.glb").unlink(missing_ok=True)


TAKEN = "You took the photograph away, so no shape is made of it."


def holds(repair: str, rows: list[dict[str, Any]]) -> bool:
    """Whether these very pictures are still there. A number says it not: the next picture may get the number of one that went."""
    try:
        there = load(repair)["pictures"]
    except (OSError, ValueError):
        return False
    return all(row in there for row in rows)


@contextlib.contextmanager
def job_folder(repair: str, n: int) -> Iterator[Path]:
    """A place for the copy of picture ``n`` that a job is given: inside the thing's own folder, so that it goes with the picture, and with the thing."""
    with tempfile.TemporaryDirectory(dir=folder(repair), prefix=f".job-{int(n)}-", ignore_cleanup_errors=True) as at:
        yield Path(at)


def keep_shape(repair: str, row: dict[str, Any], glb: bytes, told: dict[str, Any]) -> None:
    """The shape made of the picture ``row``, unless that picture was taken away meanwhile."""
    with change(repair) as record:
        if row not in record["pictures"]:
            raise Refused(TAKEN)
        _write(_private(folder(repair) / "made") / "shape.glb", glb)
        record["shape"] = {**told, "picture": row["n"], "at": time.time(), "longest_mm": None}


def picture(repair: str, n: int) -> Path:
    at = folder(repair) / "pictures" / f"{int(n)}.jpg"
    if not at.is_file():
        raise FileNotFoundError(str(n))
    return at


def place(at: Any) -> list[float] | None:
    """[left, top, width, height] as shares of a picture, kept inside it; None where it is no place."""
    if not isinstance(at, (list, tuple)) or len(at) != 4 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in at):
        return None
    x, y, w, h = (float(v) for v in at)
    if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1.05 and y + h <= 1.05):
        return None
    return [round(v, 4) for v in (x, y, min(w, 1 - x), min(h, 1 - y))]


def cut(repair: str, n: int, at: list[float] | None = None, side: int = 0, margin: float = 0.25) -> bytes:
    """A picture, or one place of it with a little round it, as JPEG. A small place is made larger, so that print can be read."""
    from PIL import Image

    with Image.open(picture(repair, n)) as im:
        im = im.convert("RGB")
        if at:
            x, y, w, h = at
            mx, my = max(w * margin, 0.01), max(h * margin, 0.01)
            im = im.crop((int(max(0, x - mx) * im.width), int(max(0, y - my) * im.height), int(min(1, x + w + mx) * im.width), int(min(1, y + h + my) * im.height)))
        if side and max(im.size) > side:
            im.thumbnail((side, side))
        elif side and at and max(im.size) < side:
            by = min(side / max(im.size), 4.0)
            im = im.resize((max(1, round(im.width * by)), max(1, round(im.height * by))), Image.LANCZOS)
        return _jpeg(im, 88)


# ------------------------------------------------------------------------------------------------------------------- files

def is_file(name: str) -> bool:
    """Whether a file of this name is taken as a file; anything else has to be a picture."""
    return Path(name).suffix.lower() in FILES


def _readable(name: str, data: bytes) -> tuple[str, str]:
    """(its name as HS keeps it, its kind); Refused where HS does not take it."""
    end = Path(name).suffix
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name.removesuffix(end)).strip("._")[:60] or f"file-{hashlib.sha256(name.encode()).hexdigest()[:6]}"  # a name in no Latin letter gets one of its own, always the same
    clean = f"{stem}{end.lower()}"
    kind = FILES.get(end.lower())
    if not kind:
        raise Refused(f"HS takes these files here: {', '.join(FILES)}.")
    if len(data) > MOST_FILE_BYTES:
        raise Refused("This file is larger than 25 MB.")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refused("This file is not a text file, though its name says so.") from exc
    return clean, kind


def add_file(repair: str, name: str, data: bytes) -> dict[str, Any]:
    clean, kind = _readable(name, data)
    with change(repair) as record:
        if len([f for f in record["files"] if f["name"] != clean]) >= MOST_FILES:
            raise Refused(f"HS takes {MOST_FILES} files of one thing.")
        _write(_private(folder(repair) / "files") / clean, data)
        row = {"name": clean, "kind": kind, "bytes": len(data)}
        record["files"] = [*(f for f in record["files"] if f["name"] != clean), row]
    return row


def only_with(name: str, data: bytes) -> str | None:
    """The thing that holds this one file or picture and nothing else, neither words nor answers, whatever it is called. None where there is none; Refused where HS does not take the file."""
    is_picture = not is_file(name)
    if is_picture:
        data = _anew(data)[1]
    else:
        _readable(name, data)
    for r in every():
        rows, others = (r["pictures"], r["files"]) if is_picture else (r["files"], r["pictures"])
        if len(rows) != 1 or any((others, r["words"], r["said"], r["answers"])) or r["want"] != "understand" or not is_picture and rows[0]["bytes"] != len(data):
            continue
        at = root() / r["id"] / ("pictures" if is_picture else "files") / (f"{rows[0]['n']}.jpg" if is_picture else rows[0]["name"])
        with contextlib.suppress(OSError):
            if at.read_bytes() == data:
                return r["id"]
    return None


def files(repair: str) -> list[Path]:
    return [folder(repair) / "files" / f["name"] for f in load(repair)["files"]]


# -------------------------------------------------------------------------------------------------------- work in the back

_GOING: dict[str, tuple[float, Callable[[], None]]] = {}


def going(repair: str) -> bool:
    return f"{root()}/{repair}" in _GOING


def stop(repair: str) -> None:
    if row := _GOING.get(f"{root()}/{repair}"):
        row[1]()


def _me() -> str:
    """This process, so that another one, or a later one, can tell whether it still runs: its number, and when it began."""
    return f"{os.getpid()} {_since(os.getpid())}"


def _since(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return ""


def _runs(who: str) -> bool:
    pid, _, since = str(who or "").partition(" ")
    if not pid.isdigit():
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return _since(int(pid)) == since


ENDED = "HS was ended in the middle of it. Begin it again."


def broken_off() -> list[tuple[str, dict[str, Any]]]:
    """What an HS that was ended in the middle of its work left behind is put right: the record says so, and the copies its jobs were given go. [(repair, the job that nobody has given back yet)]."""
    for at in root().glob(".gone-*") if root().is_dir() else []:
        shutil.rmtree(at, ignore_errors=True)
    out = []
    for r in every():
        work = r.get("work") or {}
        if going(r["id"]) or not work.get("since") and not work.get("job") or work.get("since") and _runs(work.get("by")):
            continue
        with contextlib.suppress(FileNotFoundError), change(r["id"]) as record:
            if work.get("since"):
                record["work"] = {"since": None, "does": None, "failed": ENDED, **({"job": work["job"]} if work.get("job") else {})}
            for at in folder(r["id"]).glob(".job-*"):
                shutil.rmtree(at, ignore_errors=True)
            if work.get("job"):
                out.append((r["id"], work["job"]))
    return out


def note_job(repair: str, job: dict[str, Any] | None) -> None:
    """Which job on somebody else's machine works on it, written down before it is needed; None once that is given back."""
    with contextlib.suppress(FileNotFoundError), change(repair) as record:
        record["work"] = {k: v for k, v in {**(record.get("work") or {}), "job": job}.items() if v is not None or k != "job"}


def begin(repair: str, work: Callable[[Callable[[str], None], Callable[[], bool]], None], who: str | None = None) -> None:
    """Run ``work(doing, stopped)`` beside the page. ``who`` does it, where that is not the agent. What it is at, and why it ended, stands in the record under "work"."""
    key, over = f"{root()}/{repair}", threading.Event()
    with _GUARD:
        if key in _GOING:
            raise Refused("HS is still looking. Wait for it, or stop it.")
        _GOING[key] = (time.time(), over.set)

    def doing(what: str) -> None:
        with contextlib.suppress(FileNotFoundError), change(repair) as record:
            was = record.get("work") or {}
            record["work"] = {**was, "since": was.get("since") or time.time(), "does": what, "failed": None, "who": who}

    def run() -> None:
        failed = None
        try:
            work(doing, over.is_set)
        except FileNotFoundError:
            pass  # it was taken away meanwhile
        except (RuntimeError, ValueError) as exc:
            failed = "You stopped it." if over.is_set() else str(exc)[:600]
        except Exception as exc:  # noqa: BLE001 - told as a fault of HS, with the trace in a file that names no picture
            from . import own_fault

            failed = f"{own_fault.said('the pictures', exc, repair)}."
        finally:
            try:  # why it ended is written before it counts as ended: a page that asks in between would stop asking and never say it
                with contextlib.suppress(FileNotFoundError), change(repair) as record:
                    record["work"] = {"since": None, "does": None, "failed": failed}
            finally:
                _GOING.pop(key, None)

    with change(repair) as record:
        record["work"] = {"since": time.time(), "does": "begins", "failed": None, "who": who, "by": _me()}
    threading.Thread(target=run, daemon=True, name="hs-repair").start()
