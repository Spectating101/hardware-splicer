"""One project that a person and an agent work on together, live. Whichever agent it is: HS owns the folder, the conversation, the events and the memory.

``<state>/work/<project>/desk`` is the project as both see it; the agent writes there and nowhere else (``work_wall``). ``own/`` beside it is HS's: ``events.jsonl`` (everything that
was said and done, in HS's words, which any later agent is given), ``session.json``, and ``seen/``, HS's own copy of the desk. The page shows ``seen`` and HS tests ``seen``: ordinary files only, a link that
leads out of the desk is not followed. The project itself is untouched until the person keeps what was made (``work_judge``).

An event: {"n", "at", "by": person | agent | hs, "who", "kind", "says", "about"?: {"kind": part | device | join | file | step, "name"}, ...}. Its kinds:
    person  the person wrote a sentence            say     the agent says something
    do      the agent begins something ("id"; "doing": learn look search write draw calculate simulate check buy other; "on": the file; "own": the agent's words for it)
    did     that is over ("id", "ok", "seconds")
    file    files on the desk changed ("files": [{"path", "is": new | changed | gone, "shows": picture | model | board | circuit | parts | joins | text}])
    change  the design changed ("about")           check   a check says something ("tool", "faults")
    told    the person changed something on the screen      state   working | resting | stopped | left ("state")
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from . import papers, splice_record, work_agents, work_brief, work_wall, work_web, work_words
from .project_store import _atomic_write_json
from .state_paths import state_dir

LOOK_S, ALLOWANCE_S, REST_S, STOP_S, HANDS_OFF_S = 1.0, 180.0, 900.0, 3.0, 25.0
MOST_FILES, MOST_BYTES, KEEP_FREE = 6000, 1024**3, 3 * 1024**3
SHOWS = {**dict.fromkeys(work_words.PICTURES, "picture"), **dict.fromkeys(work_words.MODELS, "model"), ".kicad_pcb": "board", ".kicad_sch": "circuit", ".md": "text"}
BOOKS = {"job_log.jsonl", "price_answers.json", "price_checks.json", "result.json", "rulings.json", "worth_pages.json"}  # HS's own books, written by its tools on the desk: no news to anybody
_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,80}\Z")


class NotNow(RuntimeError):
    """What was asked cannot be done now; the message says why, in plain words."""


def root() -> Path:
    return state_dir() / "work"


def key_of(state: dict[str, Any]) -> str:
    """A kept project is the same project in all its versions; a build is itself."""
    return f"p-{state['slug']}" if state.get("kept") and state.get("slug") else str(state["id"])


def _shows(rel: str) -> str:
    p = Path(rel)
    return {"project.json": "parts", "machine.json": "parts", "splice.json": "joins"}.get(p.name) or SHOWS.get(p.suffix.lower()) or "file"


class Copy:
    """HS's copy of the desk, brought up to date file by file."""

    def __init__(self, desk: Path, seen: Path):
        self.desk, self.seen = desk, seen
        self.known: dict[str, tuple[int, int]] = {}
        self.last: dict[str, tuple[int, int]] = {}
        for rel, mark in self._walk(seen) if seen.is_dir() else []:
            self.known[rel] = mark

    @staticmethod
    def _walk(top: Path) -> Iterator[tuple[str, tuple[int, int]]]:
        n = size = 0
        for at, folders, files in os.walk(top, followlinks=False):
            folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in ("__pycache__", "node_modules"))
            for name in sorted(files):
                if name.startswith("."):
                    continue
                p = Path(at) / name
                with contextlib.suppress(OSError):
                    s = p.lstat()
                    if not stat.S_ISREG(s.st_mode):
                        continue
                    n, size = n + 1, size + s.st_size
                    if n > MOST_FILES or size > MOST_BYTES:
                        return
                    yield p.relative_to(top).as_posix(), (s.st_mtime_ns, s.st_size)

    def _take(self, rel: str, mark: tuple[int, int]) -> bool:
        """Copy one file without following a link at any place of its path."""
        at = os.open(self.desk, os.O_RDONLY | os.O_DIRECTORY)
        try:
            *folders, name = rel.split("/")
            for f in folders:
                nxt = os.open(f, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)
                os.close(at)
                at = nxt
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=at)
        except OSError:
            return False
        finally:
            os.close(at)
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return False
            to = self.seen / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            part = to.with_name(f".{to.name}.part")
            with part.open("wb") as out:
                shutil.copyfileobj(fh, out, 1 << 20)
        os.utime(part, ns=(mark[0], mark[0]))
        os.replace(part, to)
        return True

    def look(self, whole: bool = False) -> list[dict[str, str]]:
        """What is new, changed or gone since the last look. A file still being written is left for the next one, unless ``whole``."""
        now = dict(self._walk(self.desk))
        rows = []
        for rel, mark in now.items():
            if self.known.get(rel) == mark or not whole and self.last.get(rel) != mark:
                continue
            if rel.endswith(".json") and not whole:
                try:
                    json.loads((self.desk / rel).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
            new = rel not in self.known
            if self._take(rel, mark):
                self.known[rel] = mark
                rows.append({"path": rel, "is": "new" if new else "changed", "shows": _shows(rel)})
        for rel in [r for r in self.known if r not in now]:
            del self.known[rel]
            (self.seen / rel).unlink(missing_ok=True)
            rows.append({"path": rel, "is": "gone", "shows": _shows(rel)})
        self.last = now
        return rows


class Session:
    def __init__(self, key: str):
        if not _KEY.match(key):
            raise ValueError("not a project's key")
        self.key, self.at = key, root() / key
        self.desk, self.own = self.at / "desk", self.at / "own"
        self.lock, self.news = threading.RLock(), threading.Condition()
        self.own.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.meta: dict[str, Any] = work_words._json(self.own / "session.json")
        self.events: list[dict[str, Any]] = []
        with contextlib.suppress(OSError):
            for line in (self.own / "events.jsonl").read_text(encoding="utf-8").splitlines():
                with contextlib.suppress(ValueError):
                    self.events.append(json.loads(line))
        self.state = "resting"
        self.plug: work_agents.Plug | None = None
        self.model = ""
        self.proc: subprocess.Popen | None = None
        self.born = self.quiet_since = 0.0
        self.turn = 0
        self.waiting: list[dict[str, Any]] = []
        self.between: list[int] = []  # sentences given in the middle of this turn: a turn that is cut off may not have come to them
        self.why_ended = ""
        self.renewed = 0                    # how often this turn went on with a new pass
        self.renewing: subprocess.Popen | None = None
        self.doing: dict[str, tuple[float, str]] = {}
        self.copy: Copy | None = None
        self.names: list[dict[str, str]] = []
        self.touched = False
        self.net: Path | None = None
        self.served: list[Any] = []
        self.lease: int | None = None
        if self.events and self.events[-1].get("state") == "working":
            self.tell("hs", "state", "HS was started anew in the middle of this. Write a sentence to go on from here.", state="resting")

    # ------------------------------------------------------------------------------------------------------- what is known

    def save(self) -> None:
        _atomic_write_json(self.own / "session.json", self.meta)

    def tell(self, by: str, kind: str, says: str, *, who: str = "", about: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
        with self.news:
            row = {"n": self.events[-1]["n"] + 1 if self.events else 1, "at": round(time.time(), 2), "by": by, **({"who": who} if who else {}), "kind": kind, "says": says, **({"about": about} if about else {}), **{k: v for k, v in more.items() if v is not None}}
            self.events.append(row)
            with (self.own / "events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.news.notify_all()
        return row

    def after(self, n: int, wait_s: float = 0.0) -> list[dict[str, Any]]:
        """The events after number ``n``; waits for one when there is none yet."""
        until = time.monotonic() + wait_s
        with self.news:
            while not (rows := self.events[n:] if n <= len(self.events) else []) and (rest := until - time.monotonic()) > 0:
                self.news.wait(rest)
        return rows

    def about(self) -> dict[str, Any]:
        plug = self.plug or work_agents.get(str(self.meta.get("agent") or ""))
        return {"key": self.key, "state": self.state, "begun": (self.desk / "design").is_dir(), "build": self.meta.get("build"), "folder": str(self.desk), "last": self.events[-1]["n"] if self.events else 0,
                "agent": {"id": plug.id, "label": plug.label, "model": self.model or self.meta.get("model") or None, "can": plug.can} if plug else None, "outside": self.meta.get("outside"), "since": self.meta.get("since"),
                "waiting": len(self.waiting), "changed": bool(self.meta.get("changed")), "judged": work_words._json(self.own / "judged.json") or None, "used": self.meta.get("used")}

    def verdict(self) -> dict[str, Any] | None:
        """What HS's tests said, where nothing on the desk has changed since."""
        judged = work_words._json(self.own / "judged.json")
        changed = next((e["at"] for e in reversed(self.events) if e["kind"] in ("file", "change")), 0.0)
        return judged["result"] if judged.get("result") and judged["at"] >= changed else None

    # ------------------------------------------------------------------------------------------------------------ the desk

    def set_up(self, state: dict[str, Any]) -> None:
        """Lay the project on the desk, once. A version kept from here goes on from here; one kept elsewhere meanwhile is said, not laid over the work."""
        with self.lock:
            if not (self.desk / "design").is_dir():
                work_brief.lay(state, self.desk)
                self.meta.update(build=state["id"], title=state.get("title"), changed=False)
                if state.get("asked_instead") and state.get("stage") == "session" and not any((self.desk / "design").iterdir()):
                    self.meta["first"] = "open"  # salvage, buy or build: answered before anything is drawn
                self.save()
            if self.copy is None:
                self.copy = Copy(self.desk, self.own / "seen")
                self.copy.look(whole=True)
                self.names = work_words.names_in(self.own / "seen")

    def look(self, whole: bool = False) -> None:
        """See what changed on the desk, copy it, and say it."""
        with self.lock:
            if self.copy is None:
                return
            before = work_words.parts_of(self.copy.seen)
            rows = self.copy.look(whole)
            self._keep_the_find(whole)
            rows = [r for r in rows if r["path"] not in BOOKS]
            if not rows:
                return
            if any(r["path"].startswith("design/") or r["path"] == splice_record.FILE for r in rows):
                self.touched = True
                if not self.meta.get("changed"):
                    self.meta["changed"] = True
                    self.save()
            if any(r["shows"] in ("parts", "joins") for r in rows):
                self.names = work_words.names_in(self.copy.seen)
                changes = work_words.differs(before, work_words.parts_of(self.copy.seen))
                for c in changes[:12]:
                    self.tell("agent", "change", c["says"], about=c["about"])
                if len(changes) > 12:
                    self.tell("agent", "change", f"And {len(changes) - 12} more changes to the parts list")
            shown = [r for r in rows if r["shows"] != "file"] or rows
            what = {"new": "New", "changed": "Changed", "gone": "Taken away"}
            says = "; ".join(f"{what[r['is']]}: {work_words.thing(r['path'])}" for r in shown[:3]) + (f", and {len(rows) - min(3, len(shown))} more files" if len(rows) > min(3, len(shown)) else "")
            self.tell("agent", "file", says, about=work_words.about(" ".join(Path(r["path"]).stem.replace("_", " ").replace("-", " ") for r in shown[:3]), self.names), files=rows[:60])

    def _keep_the_find(self, over: bool) -> None:
        """What was found finished stays with the project. An agent that writes its parts list anew leaves it out, and the page then said that nobody had looked, although HS had opened the
        product's page itself (26 Dec 2026). In HS's copy at once, on the desk when nobody writes there any more (``over``)."""
        from .buy_instead import FIELD

        rel, book = "design/machine.json", self.own / "find.json"
        machine, had = work_words._json(self.copy.seen / rel), work_words._json(book)
        if not machine:
            return
        said = machine.get(FIELD) if isinstance(machine.get(FIELD), dict) else {}
        whole = said if said.get("found") or not had else {**had, **said, "found": had.get("found") or []}
        if whole != had and whole.get("found"):
            _atomic_write_json(book, whole)
        if whole == said:
            return
        _atomic_write_json(self.copy.seen / rel, {**machine, FIELD: whole})
        if over and rel in self.copy.known:
            _atomic_write_json(self.desk / rel, {**machine, FIELD: whole})
            at = (self.desk / rel).stat()
            self.copy.known[rel] = self.copy.last[rel] = (at.st_mtime_ns, at.st_size)  # HS's own hand is no news

    # ------------------------------------------------------------------------------------------------- what the person does

    def say(self, state: dict[str, Any], text: str, about: dict[str, Any] | None = None, agent: str = "", model: str = "") -> dict[str, Any]:
        """A sentence of the person, at any moment. It starts the work, goes into the work that is under way, or waits for the step to end where the agent cannot hear in the middle."""
        text = text.strip()
        if not text:
            raise NotNow("Write what should happen.")
        with self.lock:
            busy = self.state != "resting"
            if busy and self.plug is None and self.meta.get("outside"):
                return self.tell("person", "person", text, about=about)  # it hears of it with its next call
            plug = work_agents.get(agent) if agent else self.plug or work_agents.get(str(self.meta.get("agent") or "")) or work_agents.first()
            if plug is None:
                raise NotNow("There is no agent on this machine that may work now." if not agent else "HS does not know that agent.")
            if busy and self.plug and plug.id != self.plug.id:
                raise NotNow(f"{self.plug.label} is still at work here. Stop it first, then {plug.label} can take over.")
            if not busy:
                can, why = plug.ready()
                if not can:
                    raise NotNow(why)
                if why := work_wall.ready():
                    raise NotNow(why)
                if shutil.disk_usage(self.own).free < KEEP_FREE:
                    raise NotNow("The disk is almost full. Make room first.")
            self.set_up(state)
            row = self.tell("person", "person", text, about=about)
            item = {"n": row["n"], "text": work_brief.pointed(text, about)}
            if busy:
                if plug.can.get("hears") and self._write(plug.say(item["text"], [])):
                    self.between.append(row["n"])
                    return row
                self.waiting.append(item)
                self.tell("hs", "state", f"{plug.label} takes this up when it has finished what it is at.", state=self.state)
                return row
            self._begin(plug, model or (self.model if plug is self.plug else "") or (str(self.meta.get("model") or "") if plug.id == self.meta.get("agent") else "") or (plug.models[0] if plug.models else ""), [item])
            return row

    def choose(self, state: dict[str, Any], plug: work_agents.Plug, model: str = "") -> None:
        """Who takes the next sentence. The one at work finishes or is stopped first."""
        with self.lock:
            if self.state != "resting" and self.plug is not plug:
                raise NotNow(f"{self.plug.label if self.plug else 'Another agent'} is still at work here. Stop it first, then {plug.label} can take over.")
            self.set_up(state)
            if self.plug is not None and self.plug is not plug:
                self.leave_program()
            before, self.plug = self.meta.get("agent"), plug
            if before != plug.id:
                self.meta["since"] = time.time()
            self.model = model or (self.model if before == plug.id else "") or (plug.models[0] if plug.models else "")
            if before != plug.id or model:
                self.tell("hs", "state", f"{plug.label} works on it from now on.", state=self.state, agent=plug.id)
            self.meta.update(agent=plug.id, model=self.model)
            self.save()

    def drop(self, state: dict[str, Any]) -> None:
        with self.lock:
            if self.state != "resting":
                raise NotNow("Somebody is at work here. Stop it first.")
            work_brief.lay(state, self.desk)
            self.look(whole=True)
            self.meta.update(build=state["id"], changed=False)
            (self.own / "judged.json").unlink(missing_ok=True)
            shutil.rmtree(self.own / "job", ignore_errors=True)
            papers.forget(state["id"], where="desk")
            self.save()
            self.leave_program()  # its folder was taken from under it
            self.tell("hs", "told", "The changes that were not kept are gone; the design lies here as it was last kept.")

    def told(self, says: str, about: dict[str, Any] | None = None) -> dict[str, Any]:
        """Something the person changed on the screen: the agent hears of it now if it can, else with the next sentence."""
        with self.lock:
            self.look(whole=True)
            row = self.tell("person", "told", says, about=about)
            if self.state == "working" and self.plug and self.plug.can.get("hears"):
                self._write(self.plug.say(work_brief.on_screen(says), []))
            return row

    def joined(self, payload: dict[str, Any]) -> dict[str, Any]:
        """What was taken and joined on the screen, laid on the desk; the agent is told what is different."""
        with self.lock:
            before, now = splice_record.load(self.desk), splice_record.checked(payload)
            splice_record.save(self.desk, payload)
            name = {"taken": lambda r: r["name"], "made": lambda r: r["name"], "devices": lambda r: r["name"], "joins": lambda r: f"{r.get('a')} to {r.get('b')}"}
            words = {"taken": ("took {} into the design", "took {} out of the design"), "joins": ("joined {}", "undid the join of {}"), "devices": ("added the old device {}", "took the old device {} away"), "made": ("added {}, made by hand", "took {} away")}
            for key, of_ in name.items():
                a, z = {of_(r): r for r in before[key]}, {of_(r): r for r in now[key]}
                says = [(words[key][0].format(n), n) for n in z if n not in a] + [(words[key][1].format(n), n) for n in a if n not in z] + [(f"changed {n}", n) for n in z if n in a and a[n] != z[n]]
                for line, n in says[:12]:
                    self.told(line, {"kind": {"joins": "join", "devices": "device"}.get(key, "part"), "name": n})
            return now

    def stop(self) -> None:
        self._end("You stopped it.")

    def _end(self, why: str) -> None:
        with self.lock:
            if self.state != "working":
                return
            if self.plug is None:  # one from outside: HS did not start it and cannot end it, only close the project to it
                self.state, self.meta["outside"] = "resting", None
                self.save()
                self.tell("hs", "state", f"{why.rstrip('.')}. The agent is in its own window: end it there too.", state="stopped")
                return
            self.state, self.why_ended, self.waiting = "stopping", why, []
            proc, turn = self.proc, self.turn
            soft = self.plug.interrupt() if self.plug and self.plug.stays and not self.between else None  # with sentences in line it would only go on to the next
            if soft is None or not self._write(soft):
                _kill(proc)
                return

        def hard() -> None:
            if self.turn == turn and self.state == "stopping":
                _kill(proc)
        timer = threading.Timer(STOP_S, hard)
        timer.daemon = True
        timer.start()

    def leave(self) -> None:
        """Close the agent's program. Nothing is lost: the next sentence opens it again where it was."""
        with self.lock:
            proc, self.proc = self.proc, None
            _kill(proc)
            for s in self.served:
                s.close()
            self.served = []
            if self.net:
                shutil.rmtree(self.net, ignore_errors=True)
                self.net = None
            if self.lease is not None:
                os.close(self.lease)
                self.lease = None

    # ------------------------------------------------------------------------------------------------------ the agent's side

    def _write(self, data: bytes) -> bool:
        proc = self.proc
        if proc is None or proc.poll() is not None or proc.stdin is None or proc.stdin.closed:
            return False
        try:
            proc.stdin.write(data)
            proc.stdin.flush()
            return True
        except OSError:
            return False

    def _hold(self) -> None:
        """Only one HS works in a project at a time."""
        if self.lease is None:
            fd, until = os.open(self.own / ".lock", os.O_CREAT | os.O_RDWR, 0o600), time.monotonic() + HANDS_OFF_S
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() > until:
                        os.close(fd)
                        raise NotNow("Another HS on this machine is at work in this project.") from None
                    time.sleep(0.2)  # after a restart the HS before this one may still be closing
            self.lease = fd

    def _place(self, plug: work_agents.Plug) -> work_wall.Place:
        if self.net is None:
            run = Path(f"/run/user/{os.getuid()}")
            self.net = Path(tempfile.mkdtemp(prefix="hs-work-", dir=run if run.is_dir() else None))
        place = work_wall.Place(desk=self.desk, own=self.own, net=self.net, ro=plug.reads(), memory={rel: self.own / "memory" / plug.id / rel.strip(".").replace("/", "_") for rel in plug.memory()})
        place.bin.mkdir(parents=True, exist_ok=True)
        if not self.served:
            from . import work_door

            reader = work_web.Reader(self.net / "read.sock", door=lambda method, path, body: work_door.answer(self, method, path, body))
            self.served = [work_web.Line(self.net / "line.sock"), reader]
            reader.authority.write(place.bin / ".web-ca.pem")
        work_wall.build(place)
        return place

    def _begin(self, plug: work_agents.Plug, model: str, items: list[dict[str, Any]]) -> None:
        self._hold()
        native = self.meta.setdefault("sessions", {}).setdefault(plug.id, {})
        text = work_brief.message(self, plug, native, items)
        if self.meta.get("first") == "asked":  # the person has answered
            self.meta["first"] = "done"
        new_hand = self.meta.get("agent") not in (None, plug.id)
        opened = self.proc is not None and self.proc.poll() is None and plug.stays and plug is self.plug and model == self.model and not plug.stale(self.born)
        if not opened:
            self.leave_program()
        self.plug, self.model, self.why_ended = plug, model, ""
        if new_hand or not self.meta.get("since"):
            self.meta["since"] = time.time()
        self.meta.update(agent=plug.id, model=model, outside=None)
        self.save()
        self.state, self.touched, self.turn, self.between, self.renewed = "working", False, self.turn + 1, [], 0
        self.doing.clear()
        self.tell("hs", "state", f"{plug.label} takes over from where the other left off." if new_hand else f"{plug.label} is at work.", state="working", agent=plug.id, model=model or None)
        threading.Thread(target=self._watch, args=(self.turn,), daemon=True, name=f"hs-work-watch-{self.key}").start()
        said = plug.say(text, [])
        if opened and self._write(said):
            return
        self.leave_program()
        threading.Thread(target=self._run, args=(plug, model, native.get("id") or "", said), daemon=True, name=f"hs-work-{self.key}").start()

    def leave_program(self) -> None:
        proc, self.proc = self.proc, None
        _kill(proc)

    def _run(self, plug: work_agents.Plug, model: str, resume: str, first: bytes) -> None:
        """One run of the agent's program, from its start to its end. The wall ends with the thread that made it, so this one stays until the last line."""
        proc: subprocess.Popen | None = None
        fds: dict[str, int] = {}
        errors = self.own / "program.log"
        try:
            place = self._place(plug)
            for rel, data in plug.files().items():
                fds[rel] = fd = os.memfd_create("hs-pass")
                os.write(fd, data)
                os.lseek(fd, 0, os.SEEK_SET)
            turn = work_agents.Turn(model=model, resume=resume, orders=work_brief.orders(self.desk), desk=self.desk, hs_mcp=["/bin/bash", "-c", "exec hs-mcp --workshop"])
            argv = work_wall.room(place, plug.argv(turn), plug.env(), fds)
            with errors.open("wb") as err:
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, pass_fds=list(fds.values()), start_new_session=True, env={"PATH": "/usr/bin:/bin"})
            self.proc, self.born = proc, time.time()
            if self.state in ("stopping", "resting"):  # it was stopped while it was being started
                _kill(proc)
            with contextlib.suppress(OSError):
                proc.stdin.write(first)
                proc.stdin.flush()
                if not plug.stays:
                    proc.stdin.close()
            for raw in proc.stdout:
                for act in plug.read(raw.decode("utf-8", "replace")):
                    self._act(plug, act, proc)
        except Exception as exc:  # noqa: BLE001 - whatever breaks here must end as a sentence on the page, not as a turn that hangs
            self.why_ended = self.why_ended or f"{plug.label} could not start: {str(exc)[:200]}"
        finally:
            for fd in fds.values():
                os.close(fd)
            _kill(proc)
            mine = (self.proc is proc or self.proc is None) and self.renewing is not proc
            if mine:
                self.proc = None
            if mine and self.state != "resting" and self.plug is plug:
                tail = errors.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:] if errors.is_file() else []
                self._over(plug, False, self.why_ended or f"{plug.label} ended without an answer{': ' + tail[0][:200] if tail else ''}.")

    def _act(self, plug: work_agents.Plug, act: dict[str, Any], proc: subprocess.Popen) -> None:
        what = act.get("do")
        if self.renewing is proc:  # another run of the program has taken over: what this one still says is the past
            return
        if self.state == "resting" and what in ("text", "step") and self.proc is proc:  # it goes on by itself, with a sentence it had in line
            with self.lock:
                self.state, self.touched, self.turn, self.between = "working", False, self.turn + 1, []
                self.tell("hs", "state", f"{plug.label} goes on.", state="working", agent=plug.id)
                threading.Thread(target=self._watch, args=(self.turn,), daemon=True).start()
        if what == "session":
            self.meta["sessions"][plug.id]["id"] = act["id"]
            self.save()
        elif what == "text" and str(act.get("text") or "").strip():
            text = act["text"].strip()
            self.tell("agent", "say", text, who=plug.label, about=work_words.about(text, self.names) if len(text) < 400 else None)
        elif what == "step":
            step = work_words.doing_of(act, self.desk)
            self.doing[str(act.get("id"))] = (time.time(), str(act.get("command") or ""))
            own = " ".join(str(act.get("says") or "").split())[:300]
            detail = str(act.get("command") or act.get("url") or act.get("path") or act.get("query") or "")[:2000]
            self.tell("agent", "do", step["says"], who=plug.label, id=str(act.get("id")), doing=step["doing"], on=step["on"], own=own or None, about=work_words.about(f"{own} {Path(step['on'] or '').stem.replace('_', ' ')}", self.names), detail=detail or None)
        elif what == "done":
            began = self.doing.pop(str(act.get("id")), None)
            if began is None:
                return
            out = str(act.get("out") or "")
            self.tell("agent", "did", "" if act.get("ok", True) else "That did not work", id=str(act.get("id")), ok=bool(act.get("ok", True)), seconds=round(time.time() - began[0], 1), out=out[-1500:] or None)
            for f in work_words.findings(began[1], out):
                self.tell("hs", "check", f["says"], tool=f["by_tool"], faults=f["faults"])
        elif what == "used":
            total = self.meta.get("used") or {}
            self.meta["used"] = {k: round(total.get(k, 0) + float(act.get(k) or 0)) for k in ("read", "written", "seconds")} | {"turns": total.get("turns", 0) + 1}
            self.save()
        elif what == "renew":
            self._renew(plug, proc)
        elif what == "ask":
            threading.Thread(target=self._think, args=(plug, act, proc, self.turn), daemon=True, name=f"hs-work-think-{self.key}").start()
        elif what == "pays":
            self.why_ended = str(act.get("says") or "It would have cost money, so HS ended it.")
            _kill(proc)
        elif what == "end":
            self._over(plug, bool(act.get("ok", True)) or self.state == "stopping", str(act.get("text") or "") if not act.get("ok", True) else "")

    def _renew(self, plug: work_agents.Plug, proc: subprocess.Popen) -> None:
        """The agent's pass ended in the middle of its work: the same turn goes on with a new one, twice at most."""
        with self.lock:
            if self.state != "working" or self.proc is not proc:
                return
            native = str(self.meta["sessions"][plug.id].get("id") or "")
            if self.renewed >= 2 or not native:
                self.why_ended = f"{plug.label} is not let in by its own service. Look whether it is still signed in."
                _kill(proc)
                return
            self.renewed, self.renewing, self.proc = self.renewed + 1, proc, None
        _kill(proc)
        said = plug.say("[Your connection was renewed in the middle of your work. Nothing is lost: go on where you were.]", [])
        threading.Thread(target=self._run, args=(plug, self.model, native, said), daemon=True, name=f"hs-work-{self.key}").start()

    def _think(self, plug: work_agents.Plug, act: dict[str, Any], proc: subprocess.Popen, turn: int) -> None:
        """A model that only chats is asked here, outside the walls; its hands inside get the answer. It is shown files of the desk only, from HS's own copy."""
        try:
            self.look(whole=True)
            top = (self.own / "seen").resolve()
            files = [p for rel in act.get("files") or [] if (p := (top / str(rel)).resolve()).is_file() and top in p.parents][:8]
            said = {"answer": plug.think(str(act.get("text") or ""), files, self.model, lambda: self.turn != turn or self.state != "working")}
        except Exception as exc:  # noqa: BLE001 - said to the person as the end of the turn
            said = {"failed": str(exc)[:400]}
        if self.proc is proc and self.turn == turn:
            self._write((json.dumps(said, ensure_ascii=False) + "\n").encode())

    def _over(self, plug: work_agents.Plug, ok: bool, why: str) -> None:
        """A turn is over: whatever changed is copied and judged, and what the person wrote meanwhile comes next."""
        self.look(whole=True)
        with self.lock:
            if self.state == "resting":
                return
            stopped, why, ok = self.state == "stopping", self.why_ended or why, ok and not self.why_ended  # what HS ended it for counts, whatever its last line said
            for step in list(self.doing):
                self.tell("agent", "did", "Cut off" if stopped else "", id=step, ok=not stopped, seconds=round(time.time() - self.doing.pop(step)[0], 1))
            first = self.meta.get("first") == "open" and ok and not stopped
            if first:
                self.meta["first"] = "asked"  # before it rests: whoever sees that it is over sees the question too
            self.state, self.why_ended, self.quiet_since = "resting", "", time.time()
            self.tell("hs", "state", why if stopped or why else f"{plug.label} has finished; it is your turn.", state="stopped" if stopped or not ok else "resting")
            self.meta["sessions"][plug.id]["seen"] = min(self.between) - 1 if stopped and self.between else self.events[-1]["n"]
            self.save()
            touched, items, self.waiting = self.touched and not first, self.waiting, []
            if items and not stopped:
                self._begin(plug, self.model, items)
        if first:
            threading.Thread(target=self._open_the_named, daemon=True, name=f"hs-work-first-{self.key}").start()
        if touched:
            threading.Thread(target=self._judged, daemon=True, name=f"hs-work-judge-{self.key}").start()

    def _open_the_named(self) -> None:
        """HS opens the pages of the products named in the first answer itself, so that the person reads which of them it has seen, and at what price."""
        from . import builds, buy_instead, own_fault, price_evidence as pe

        try:
            machine = work_words._json(self.own / "seen/design/machine.json")
            lines, job = buy_instead.lines(machine), builds.root() / str(self.meta.get("build"))
            if not lines or not job.is_dir():
                return
            pe.refresh(job, lines)
            got = buy_instead.look(machine, *pe.recorded(job))["found"]
            seen = [f for f in got if f["seen"]]
            self.tell("hs", "check", f"HS opened the {len(got)} page{'' if len(got) == 1 else 's'} named: " + (f"{len(seen)} {'is' if len(seen) == 1 else 'are'} a product at the price given" if seen else "none is a product at the price given")
                      + "".join(f". {f['item'].split(',')[0][:60]}: {f['why'][:140]}" for f in got if not f["seen"]) + ".", tool="HS", faults=len(got) - len(seen))
        except Exception as exc:  # noqa: BLE001 - told as a fault of HS
            self.tell("hs", "check", f"{own_fault.said('the pages of the first answer', exc, self.key)}.", tool="HS", faults=1)

    def _judged(self) -> None:
        """HS's look at what lies there now. Where HS itself breaks over it, the person reads that; a look that ends in silence would pass for a clean one."""
        from . import own_fault, work_judge

        try:
            work_judge.look(self)
        except Exception as exc:  # noqa: BLE001 - told, with the trace in a file
            says = own_fault.said("what lies on the desk", exc, self.key)
            work_judge._atomic_write_json(self.own / "judged.json", {"at": time.time(), "seconds": 0, "after": self.events[-1]["n"] if self.events else 0, "checks": [{"what": "HS", "state": own_fault.STATE, "says": says, "faults": [says]}],
                                                                     "result": None, "set_aside": None, "says": says, "faults": 1})
            self.tell("hs", "check", f"{says}.", tool="HS", faults=1)

    def _watch(self, turn: int) -> None:
        """While a turn is under way: the files on the desk each second, the allowance and the disk each few minutes."""
        looked = time.time()
        while self.turn == turn and self.state != "resting":
            time.sleep(LOOK_S)
            with contextlib.suppress(OSError):
                self.look()
            if time.time() - looked >= ALLOWANCE_S and self.state == "working" and self.plug:
                looked = time.time()
                if shutil.disk_usage(self.own).free < KEEP_FREE:
                    self._end("The disk is almost full, so HS stopped here.")
                can, why = self.plug.ready()
                if not can:
                    self._end(why)

    # ------------------------------------------------------------------------------------------------- an agent from outside

    def outside(self, state: dict[str, Any], who: str, kind: str, says: str, about: dict[str, Any] | None = None, step: str = "", ok: bool = True) -> dict[str, Any]:
        """An agent HS did not start (in somebody's terminal, over MCP) says what it does, in the same events. It works in ``desk``; HS's walls are not round it."""
        with self.lock:
            if self.state != "resting" and self.meta.get("outside") != who:
                raise NotNow(f"{self.plug.label if self.plug else 'Another agent'} is at work here.")
            if kind == "come":
                self._hold()
                self.set_up(state)
                self.state, self.touched, self.plug, self.turn = "working", False, None, self.turn + 1
                self.meta.update(outside=who, since=time.time())
                self.save()
                threading.Thread(target=self._watch, args=(self.turn,), daemon=True).start()
                return self.tell("hs", "state", f"{who} is at work, in its own window.", state="working")
            if self.meta.get("outside") != who:
                raise NotNow("Come in first.")
            self.look(whole=kind == "go")
            if kind == "go":
                self.state, touched = "resting", self.touched
                row = self.tell("hs", "state", says or f"{who} has finished; it is your turn.", state="resting")
                self.meta["outside"] = None
                self.save()
                if touched:
                    from . import work_judge

                    threading.Thread(target=work_judge.look, args=(self,), daemon=True).start()
                return row
            if kind == "did":
                return self.tell("agent", "did", says, who=who, id=step, ok=ok)
            if kind not in ("say", "do"):
                raise NotNow("kind must be come, say, do, did or go.")
            return self.tell("agent", kind, says, who=who, about=about or work_words.about(says, self.names), id=step or None)


def _kill(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        with contextlib.suppress(OSError, ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        if proc.stdin:
            proc.stdin.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(5)


_OPEN: dict[str, Session] = {}
_GUARD = threading.Lock()


def of(state: dict[str, Any]) -> Session:
    """The session of a project, opened from disk the first time."""
    return by_key(key_of(state))


def by_key(key: str) -> Session:
    with _GUARD:
        at = str(root() / key)
        if at not in _OPEN:
            _OPEN[at] = Session(key)
            if len(_OPEN) == 1:
                threading.Thread(target=_close_quiet_ones, daemon=True, name="hs-work-rest").start()
        return _OPEN[at]


def begun(state: dict[str, Any]) -> bool:
    return (root() / key_of(state) / "desk/design").is_dir()


def _close_quiet_ones() -> None:
    while True:
        time.sleep(60)
        for s in list(_OPEN.values()):
            with contextlib.suppress(Exception):
                if s.state == "resting" and s.proc is not None and time.time() - s.quiet_since > REST_S:
                    s.leave()


def close_all() -> None:
    for s in list(_OPEN.values()):
        s.leave()
    _OPEN.clear()
