"""A finished design made outside HS's own designers, kept beside the builds: ``hs-project keep FOLDER``.

The folder has ``project.json`` at its top (schema ``hs.project.v1``): what the thing is, its pictures, models, parts with prices,
steps, tests, reviews and what is still open. ``read`` checks it and gives every problem at once in plain words; ``keep`` copies the
files it names into HS's state, where the build routes serve them, and with them what belongs to a design and no paper names: the whole
``design`` of a job, and beside it the job's tests, rules, shop answers, readings and simulated run, so that a kept project can be tested
again. Keeping reports what the folder says: it tests nothing and makes no design more ready than it was. The same ``slug`` again is a
new version of the same project.

    hs-project check FOLDER      say what is wrong with it, keep nothing
    hs-project keep FOLDER       keep it (HARDWARE_SPLICER_STATE_DIR says where)
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from . import builds, design_papers, price_evidence, splice_record, whole_bill
from .agent_run_receipts import RunUnavailable

FILE = "project.json"
SCHEMA = "hs.project.v1"
FOLDER = "design"  # where the copy lies in the job folder, so the build routes find its files
FIELDS = {"schema", "slug", "title", "summary", "standing", "goal", "budget_ntd", "have", "pictures", "models", "parts", "steps", "tests", "reviews", "open", "docs"}
BESIDE = ("acceptance.py", "function_spec.json", "job_spec.json", "request.txt", "rules.json", ".hs-job.json", "price_answers.json", "price_checks.json", "owned.json", "inventory.json",
          "design_research.json", "result.json", "rulings.json", "playback.json", "splice.json", "reviews", "disputes")  # where a build has them: beside its design
MAX_FILES, MAX_BYTES = 500, 256 * 1024 * 1024
OLD_S = 24 * 3600
_KEEP = threading.Lock()


class NotAProject(builds.BuildError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} thing{'' if len(problems) == 1 else 's'} to put right in {FILE}:\n" + "\n".join(f"- {p}" for p in problems))


class _Reader:
    """One pass over the document. Each check notes its problem and goes on, so that a person hears of all of them at once."""

    def __init__(self, folder: Path):
        self.folder, self.problems, self.files = folder, [], []

    def no(self, problem: str) -> None:
        self.problems.append(problem)

    def text(self, row: dict, key: str, where: str, need: bool = True) -> str:
        value = row.get(key)
        if value is None and not need:
            return ""
        if not isinstance(value, str) or (need and not value.strip()):
            self.no(f"{where}: '{key}' is missing or is not text.")
            return ""
        return value

    def one_of(self, row: dict, key: str, choices: tuple[str, ...], where: str) -> str | None:
        if row.get(key) in choices:
            return row[key]
        self.no(f"{where}: '{key}' is {json.dumps(row.get(key), ensure_ascii=False)}; it must be {', '.join(choices[:-1])} or {choices[-1]}.")
        return None

    def number(self, row: dict, key: str, where: str, least: float = 0) -> float | None:
        value = row.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < least:
            self.no(f"{where}: '{key}' must be a number, {least:g} or more.")
            return None
        return value

    def day(self, row: dict, key: str, where: str) -> str:
        value = row.get(key)
        try:
            return date.fromisoformat(value).isoformat()
        except (TypeError, ValueError):
            self.no(f"{where}: '{key}' must be a day such as 2026-12-24.")
            return ""

    def path(self, value: Any, where: str, ends: tuple[str, ...] = (), folder_ok: bool = False) -> list[str]:
        """The files a path names, from the folder's top; empty when it names none that may be taken."""
        parts = value.split("/") if isinstance(value, str) else []
        if not parts or value.startswith("/") or "\\" in value or any(p in ("", ".", "..") for p in parts):
            self.no(f"{where}: {json.dumps(value, ensure_ascii=False)} is not a path inside the project's folder.")
            return []
        at = self.folder
        for part in parts:
            at = at / part
            if at.is_symlink():
                self.no(f"{where}: {value} is a link to somewhere else; put the file itself in the folder.")
                return []
        if any(p.startswith(".") for p in parts):
            self.no(f"{where}: {value} is a hidden file; those are not taken.")
            return []
        if at.is_dir() and folder_ok:
            found = [p.relative_to(self.folder).as_posix() for p in sorted(at.rglob("*")) if p.is_file() and not p.is_symlink()
                     and not any(q.startswith(".") for q in p.relative_to(self.folder).parts) and at.resolve() in p.resolve().parents]
            if not found:
                self.no(f"{where}: the folder {value} has no files in it.")
            self.files += found
            return found
        if not at.is_file():
            self.no(f"{where}: there is no file {value}.")
            return []
        if ends and at.suffix.lower() not in ends:
            self.no(f"{where}: {value} must be one of {', '.join(ends)}.")
            return []
        self.files.append(value)
        return [value]

    def rows(self, doc: dict, key: str, need: str, fields: set[str]) -> list[tuple[str, dict]]:
        """The rows of a list, each with the words that say which one it is."""
        value = doc.get(key) or []
        if not isinstance(value, list):
            self.no(f"'{key}' must be a list.")
            return []
        out = []
        for n, row in enumerate(value, 1):
            if not isinstance(row, dict):
                self.no(f"{key}, number {n}: must be an object with '{need}'.")
                continue
            name = str(row.get(need) or "")[:60]
            where = f"{key}, number {n}" + (f" ({name})" if name else "")
            self.known(row, fields, where)
            out.append((where, row))
        return out

    def known(self, row: dict, fields: set[str], where: str) -> None:
        for key in sorted(set(row) - fields):
            self.no(f"{where}: HS does not know '{key}'. It knows {', '.join(sorted(fields))}.")


def slug_of(doc: dict[str, Any]) -> str:
    return str(doc.get("slug") or "") or re.sub(r"[^a-z0-9]+", "-", str(doc.get("title") or "").lower()).strip("-")[:60]


def read(folder: Path | str) -> dict[str, Any]:
    """The project in a folder, with its ``files``. Raises ``NotAProject`` with everything that is wrong."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise NotAProject([f"There is no folder {folder}."])
    at = folder / FILE
    if not at.is_file() or at.is_symlink():
        raise NotAProject([f"The folder {folder} has no {FILE}."])
    try:
        doc = json.loads(at.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotAProject([f"{FILE} is not readable JSON: {exc}"]) from None
    if not isinstance(doc, dict):
        raise NotAProject([f"{FILE} must hold one object."])
    r = _Reader(folder)
    r.known(doc, FIELDS, "the project")
    if doc.get("schema") != SCHEMA:
        r.no(f"'schema' must be \"{SCHEMA}\".")
    if len(r.text(doc, "title", "the project")) > 80:
        r.no("the project: keep 'title' to 80 characters.")
    r.text(doc, "summary", "the project")
    if not 12 <= len(r.text(doc, "goal", "the project").strip() or " " * 12) <= 6000:
        r.no("the project: 'goal' must say what was asked, in 12 to 6,000 characters.")
    if "slug" in doc and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", str(doc["slug"])):
        r.no("the project: 'slug' may hold only small letters, digits and dashes, at most 60.")
    elif not slug_of(doc):
        r.no("the project: give it a 'slug'; none can be made from its title.")
    r.number(doc, "budget_ntd", "the project", least=1)
    standing = doc.get("standing")
    if isinstance(standing, dict):
        r.known(standing, {"state", "says", "why"}, "standing")
        state = r.one_of(standing, "state", ("reviewed", "design", "unfinished"), "standing")
        r.text(standing, "says", "standing")
        r.text(standing, "why", "standing")
        if state == "reviewed" and not doc.get("reviews"):
            r.no("standing: it says reviewed, and no review is listed under 'reviews'.")
    else:
        r.no("'standing' is missing: say where the design stands (state, says, why).")
    for where, row in r.rows(doc, "have", "name", {"name", "note"}):
        r.text(row, "name", where)
        r.text(row, "note", where, need=False)
    for where, row in r.rows(doc, "pictures", "path", {"path", "caption", "kind"}):
        r.path(row.get("path"), where, tuple(builds.PICTURE_TYPES))
        r.text(row, "caption", where)
        r.one_of(row, "kind", ("picture", "drawing"), where)
    for where, row in r.rows(doc, "models", "path", {"path", "name"}):
        for p in r.path(row.get("path"), where, builds.MODEL_SUFFIXES):
            if (folder / p).stat().st_size > builds.MAX_MODEL_BYTES:
                r.no(f"{where}: the model is over {builds.MAX_MODEL_BYTES // 1024 // 1024} MB, too large to show.")
        r.text(row, "name", where)
    for where, row in r.rows(doc, "parts", "name", {"number", "name", "qty", "from", "donor", "unit_ntd", "price", "seen_on", "link", "note", "delivery"}):
        _part(r, where, row)
    numbers = [str(p["number"]) for p in doc.get("parts") or [] if isinstance(p, dict) and p.get("number")]
    for n in sorted({n for n in numbers if numbers.count(n) > 1}):
        r.no(f"parts: the number {n} stands on more than one line; it has to mean one.")
    for where, row in r.rows(doc, "steps", "title", {"title", "text", "picture", "check"}):
        r.text(row, "title", where)
        r.text(row, "text", where)
        r.text(row, "check", where, need=False)
        if row.get("picture") is not None:
            r.path(row["picture"], where, tuple(builds.PICTURE_TYPES))
    for where, row in r.rows(doc, "tests", "says", {"says", "result", "how", "note"}):
        r.text(row, "says", where)
        r.text(row, "note", where, need=False)
        result = r.one_of(row, "result", ("passed", "failed", "not_tested"), where)
        if row.get("how") is not None:
            r.one_of(row, "how", ("simulated", "calculated", "read", "by hand"), where)
        elif result in ("passed", "failed"):
            r.no(f"{where}: it says {result} and not how. Add 'how': simulated, calculated, read or by hand.")
    for where, row in r.rows(doc, "reviews", "by", {"by", "on", "verdict", "found", "fixed", "path"}):
        r.text(row, "by", where)
        r.day(row, "on", where)
        r.text(row, "verdict", where)
        found, fixed = r.number(row, "found", where), r.number(row, "fixed", where)
        if found is not None and fixed is not None and fixed > found:
            r.no(f"{where}: more was fixed ({fixed:g}) than was found ({found:g}).")
        if row.get("path") is not None:
            r.path(row["path"], where)
    for where, row in r.rows(doc, "open", "says", {"says", "blocks"}):
        r.text(row, "says", where)
        if not isinstance(row.get("blocks"), bool):
            r.no(f"{where}: 'blocks' must be true or false: does it stop somebody from building this?")
    docs = []
    for where, row in r.rows(doc, "docs", "path", {"path", "name"}):
        r.text(row, "name", where)
        found = r.path(row.get("path"), where, folder_ok=True)
        docs += [{"path": p, "name": row.get("name") if p == row.get("path") else f"{row.get('name')}: {p[len(str(row['path'])) + 1:]}"} for p in found]
    files = sorted({*r.files, *_unnamed(folder)})
    if len(files) > MAX_FILES or sum((folder / p).stat().st_size for p in files) > MAX_BYTES:
        r.no(f"the project has {len(files)} files; at most {MAX_FILES} and {MAX_BYTES // 1024 // 1024} MB are kept.")
    if r.problems:
        raise NotAProject(r.problems)
    return {"own_list": bool(doc.get("parts")), **{k: doc.get(k) or [] for k in ("have", "pictures", "models", "parts", "steps", "tests", "reviews", "open")},
            **{k: doc[k] for k in ("schema", "title", "summary", "standing", "goal")}, "budget_ntd": doc.get("budget_ntd"),
            "docs": docs, "slug": slug_of(doc), "files": files, **({} if doc.get("parts") else {"parts": rows_of(folder)})}


def _unnamed(folder: Path) -> list[str]:
    """Files of a design that its papers need not name: all of a job's ``design``, the list of the bodies beside a model, the model that is shown coming together."""
    top = design_papers.home(folder)
    whole = top != folder and (top / "machine.json").is_file()
    return [p.relative_to(folder).as_posix() for p in design_papers.files(top) if not p.is_symlink() and (whole or p.name.endswith(".parts.json") or p in (top / "machine.json", top / design_papers.STAGE))]


def _part(r: _Reader, where: str, row: dict) -> None:
    r.text(row, "name", where)
    for key in ("number", "donor", "note"):
        r.text(row, key, where, need=False)
    if r.number(row, "qty", where) in (None, 0):
        r.no(f"{where}: 'qty' says how many; it must be more than 0.")
    source = r.one_of(row, "from", ("buy", "own", "salvage"), where)
    if source == "salvage" and not str(row.get("donor") or "").strip():
        r.no(f"{where}: it is salvaged and does not say from what ('donor').")
    priced = r.number(row, "unit_ntd", where) is not None
    if priced and row.get("price") is None:
        r.no(f"{where}: it has a price and not what kind. Add 'price': shop, used or estimate.")
    elif row.get("price") is not None:
        kind = r.one_of(row, "price", ("shop", "used", "estimate"), where)
        if not priced:
            r.no(f"{where}: it names a kind of price and gives none ('unit_ntd').")
        elif kind in ("shop", "used") and not (row.get("link") and row.get("seen_on")):
            r.no(f"{where}: a price from a shop or a used one needs its 'link' and the day it was seen ('seen_on'); else call it an estimate.")
    if row.get("seen_on") is not None:
        r.day(row, "seen_on", where)
    if row.get("link") is not None and not re.match(r"https?://[^\s]+$", str(row["link"])):
        r.no(f"{where}: 'link' must be a web address.")


def _job_of(folder: Path) -> Path:
    """Where a job's own papers lie for a project's folder: in it, or beside it once it is kept."""
    return folder.parent if folder.name == FOLDER else folder


def rows_of(folder: Path) -> list[dict[str, Any]]:
    """The rows of the page out of a job's own parts list, where the project's papers bring none: then there is one list, and one sum."""
    machine, out = design_papers.load(folder).machine, []
    for line, r in zip([q for q in machine.get("bom") or [] if isinstance(q, dict)], builds._parts(machine, set(), {}, _job_of(folder))["rows"]):
        said, day = r["price"] or {}, str((r["price"] or {}).get("seen") or "")[:10]
        shop = said.get("state") == "found" and r["link"] and re.fullmatch(r"\d{4}-\d\d-\d\d", day)
        note = "; ".join(str(n)[:200] for n in (line.get("why_not_salvaged"), not shop and said.get("why")) if n)
        out.append({"name": r["name"], "qty": r["qty"], "from": "own" if r["yours"] else "salvage" if r["reused"] else "buy", **({"number": str(r["part_number"])} if r["part_number"] else {}), **({"note": note} if note else {}),
                    **({"donor": str(line.get("owned") or line.get("donor") or "")} if r["reused"] else {}), **({"link": r["link"]} if r["link"] else {}), **({"seen_on": day} if shop else {}),
                    **({"unit_ntd": r["unit_ntd"], "price": ("used" if line.get("origin") == "used" else "shop") if shop else "estimate"} if said and r["unit_ntd"] is not None else {})})
    return out


# ------------------------------------------------------------------------------------------------------------ keeping

def kept() -> list[dict[str, Any]]:
    """Every kept project's record, all versions."""
    journal, out = builds.receipts(), []
    for path in journal.root.glob("*.json"):
        try:
            state = journal.get(path.stem)
        except (RunUnavailable, OSError):
            continue
        if state.get("kept"):
            out.append(state)
    return out


def beside(folder: Path) -> list[str]:
    """Which of a job's own papers (``BESIDE``) lie in a folder."""
    return [p.relative_to(folder).as_posix() for name in BESIDE for p in ([folder / name] if (folder / name).is_file() else sorted((folder / name).rglob("*")))
            if p.is_file() and not p.is_symlink() and "pack" not in p.relative_to(folder).parts]


def number(home: Path, parts: list[dict[str, Any]]) -> None:
    """The record of a new version's joins and bodies with the numbers of its lines in place of their names."""
    record = splice_record.load(home)
    if any(record.get(k) for k in (*splice_record.LISTS, "links")):
        splice_record.save(home, splice_record.numbered(record, with_numbers(home, parts)))


def with_numbers(job: Path, parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of a project's page, each with the number that its line has in machine.json: the line of the very same name."""
    lines = [(line.name, n) for n, (_, line) in design_papers.load(job).numbered().items()]
    names = [name for name, _ in lines]
    return [{**r, "number": n} if (n := r.get("number") or next((n for name, n in lines if name == r["name"].strip() and names.count(name) == 1), None)) else r for r in parts]


def carry(folder: Path, to: Path) -> None:
    """A job's own papers, copied."""
    for rel in beside(folder):
        (to / rel).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(folder / rel, to / rel)


def keep(folder: Path | str, job: Path | None = None) -> dict[str, Any]:
    """Copy a checked project into HS's state. One that is kept already, to the last byte, comes back as it is, ``unchanged``. ``job``: where its tests, rules and
    answers lie, where that is not the folder: those of an earlier version, never the ones that an agent could write."""
    folder = Path(folder).expanduser()
    papers = Path(job or folder)
    with _KEEP:
        project = read(folder)
        build_id = uuid.uuid4().hex[:12]
        home = builds.root() / build_id
        try:
            for rel in [FILE, *project["files"]]:
                to = home / FOLDER / rel
                to.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copyfile(folder / rel, to)
            carry(papers, home)
            project = read(home / FOLDER)  # what was copied is what is kept, whatever happened to the folder meanwhile
            digest = _digest(home / FOLDER, [FILE, *project["files"]])
            papers_as_found = _digest(home, beside(home))
            number(home, project["parts"])
            before = max((s for s in kept() if s.get("slug") == project["slug"]), key=lambda s: s.get("version") or 0, default=None)
            if before and before.get("digest") == digest and _digest(was := Path(before["job_dir"]), beside(was)) in (papers_as_found, _digest(home, beside(home))):
                shutil.rmtree(home)
                return {**before, "unchanged": True}
            now = time.time()
            state: dict[str, Any] = {
                "id": build_id, "kind": "build", "kept": True, "slug": project["slug"], "version": (before.get("version") or 0) + 1 if before else 1,
                "state": "done", "stage": "finished", "title": project["title"], "job_dir": str(home), "standing": project["standing"], "digest": digest,
                "request": {"goal": project["goal"], "budget_ntd": project["budget_ntd"],
                            "have": [{"name": h["name"], "condition": h.get("note") or ""} for h in project["have"]]},
                "model": None, "started_at": now, "finished_at": now, "turns": [], "result": None, "buildability_gate": None, "error": None,
                "picture": f"{FOLDER}/{project['pictures'][0]['path']}" if project["pictures"] else None,
                **({"after": before["id"]} if before else {})}
            os.close(builds.receipts().begin(state))
        except BaseException:
            shutil.rmtree(home, ignore_errors=True)
            raise
        return state


def _digest(folder: Path, files: list[str]) -> str:
    whole = hashlib.sha256()
    for rel in files:
        whole.update(f"{rel}\0{hashlib.sha256((folder / rel).read_bytes()).hexdigest()}\n".encode())
    return whole.hexdigest()


# ----------------------------------------------------------------------------------------------------------- showing

def cost(parts: list[dict[str, Any]], bill: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the rows come to, by the kind of price. ``bill``: the same list with its delivery (``whole_bill``), where the rows are the job's own list."""
    sums = {"shop": 0.0, "used": 0.0, "estimate": 0.0}
    for p in parts:
        if p.get("unit_ntd") is not None:
            sums[p["price"]] += p["qty"] * p["unit_ntd"]
    sent = [p for p in parts if p.get("delivery") is True or design_papers.is_delivery(p["name"])]
    # a list without a line for it is a sum without delivery, and says so: a turntable once stood at NT$699 under a budget of 700 and cost 1,240 at the door
    if bill:
        return {**cost(parts), **{k: bill[k] for k in ("total_ntd", "delivery_ntd", "delivery_estimated")}, "at_least": any(s["at_least"] for s in bill["sellers"])}
    return {"total_ntd": round(sum(sums.values())), **{k: round(v) for k, v in sums.items()}, "delivery_ntd": round(sum(p["qty"] * (p.get("unit_ntd") or 0) for p in sent)) if sent else None,
            "unpriced": sum(1 for p in parts if p["from"] == "buy" and p.get("unit_ntd") is None)}


def _second_list(job: Path, parts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """An older version may have its parts twice, on its page and in machine.json, which HS's tests read. Where the two differ this is the other one's sum."""
    lines = [line for _, line in design_papers.load(job).numbered().values()]
    total = round(sum(line.qty * (line.price or 0) for line in lines))
    return {"lines": len(lines), "total_ntd": total} if lines and (len(lines) != len(parts) or abs(total - cost(parts)["total_ntd"]) > 1) else None


_OWN = re.compile(r"own-(\d+)")


def _called(donor: Any, have: list[dict[str, Any]]) -> Any:
    """An old thing by the name the person gave it: a design's papers number them "own-1", "own-2", in the order of ``have``."""
    m = _OWN.fullmatch(str(donor or "").strip())
    if not m or not 0 < int(m[1]) <= len(have):
        return donor
    names = [str(h.get("name") or "") for h in have]
    name = names[int(m[1]) - 1]
    return f"{name}, number {names[:int(m[1])].count(name)}" if names.count(name) > 1 else name or donor


# HS's own line for its test of the parts list, as it stood in papers until 27 Dec 2026: "Checks out: ... and the budget" beside "NT$414 over your budget", because the test counts no delivery
PARTS_ONCE, PARTS_ALONE = "Parts, prices, salvage and the budget", "Parts, prices and salvage; the parts alone, without delivery, are within the budget"


def view(state: dict[str, Any]) -> dict[str, Any]:
    """The project as the page shows it: every path is the one the build routes take, and every old thing has its name."""
    job = Path(state["job_dir"])
    p = read(job / FOLDER)
    if p.pop("own_list"):
        p["cost"] = {**cost(p["parts"]), **({"other": other} if (other := _second_list(job, p["parts"])) else {})}
    else:
        p["cost"] = cost(p["parts"], whole_bill.bill(design_papers.machine(job).get("bom"), *price_evidence.recorded(job), p["budget_ntd"]))
    p["parts"] = [{**r, "donor": _called(r["donor"], p.get("have") or [])} if r.get("donor") else r for r in with_numbers(job, p["parts"])]
    p["tests"] = [{**t, "says": PARTS_ALONE} if t["says"] == PARTS_ONCE else t for t in p["tests"]]
    here = lambda row, key="path": {**row, key: f"{FOLDER}/{row[key]}"} if row.get(key) else row  # noqa: E731
    return {**{k: v for k, v in p.items() if k != "files"}, **{k: [here(r) for r in p[k]] for k in ("pictures", "models", "reviews", "docs")},
            "steps": [here(s, "picture") for s in p["steps"]]}


_HEAD = re.compile(r"^#{1,4}\s+(?:(?:step|part)\s+)?(\d{1,2}|[A-Z])[.:)]\s+(.+?)\s*$", re.I | re.M)


def _plain(text: str) -> str:
    return re.sub(r"[^\w ]+", "", re.sub(r"\s*\([^)]*\)", "", text)).lower().strip()


def step_labels(steps: list[dict[str, Any]], texts: list[str]) -> list[str | None]:
    """What the project's own documents call each step ("0", "7", "A"), so that "step 6" in a text is the step it means. Without such a
    document, or where two steps would share a name, they are counted from 1."""
    counted = [str(n) for n in range(1, len(steps) + 1)]
    for text in texts:
        heads = [(m[1].upper(), _plain(m[2])) for m in _HEAD.finditer(text)]
        found = [next((label for label, head in heads if head and (head == _plain(s["title"]) or len(head) > 7 and head in _plain(s["title"]))), None) for s in steps]
        named = [x for x in found if x]
        if len(named) > len(steps) / 2 and len(set(named)) == len(named):
            return found
    return counted


def warm(state: dict[str, Any]) -> None:
    """Turn a kept project's CAD files into what the 3D view shows, in the background: a STEP file of a few hundred parts takes most of a
    minute, and nobody should wait for it with the page open."""
    if state["id"] in _WARMED:
        return
    _WARMED.add(state["id"])

    def convert() -> None:
        for model in view(state)["models"]:
            with contextlib.suppress(Exception):  # whoever opens it is told why it cannot be shown
                builds.model_glb(Path(state["job_dir"]), model["path"])
    threading.Thread(target=convert, daemon=True, name=f"hs-warm-{state['id']}").start()


_WARMED: set[str] = set()


def restore(build_id: str) -> dict[str, Any]:
    """An older version of a kept project as its newest one. Nothing is taken away: the version it replaces stays in the list."""
    state = builds.receipts().get(build_id)
    if not state.get("kept"):
        raise builds.BuildError("Only a kept project has versions to go back to.")
    return keep(Path(state["job_dir"]) / FOLDER, Path(state["job_dir"]))


def made(state: dict[str, Any]) -> dict[str, Any]:
    project = view(state)
    texts = [(Path(state["job_dir"]) / d["path"]).read_text(encoding="utf-8", errors="replace") for d in project["docs"] if d["path"].lower().endswith(".md")]
    for step, label in zip(project["steps"], step_labels(project["steps"], texts)):
        step["label"] = label
    return {**builds.deliverables(state), "project": project, "best_model": project["models"][0]["path"] if project["models"] else None}


def row(state: dict[str, Any]) -> dict[str, Any]:
    """What a card needs of a kept project beyond what a build's card has."""
    out = {k: state.get(k) for k in ("kept", "slug", "version", "standing")}
    try:
        p = view(state)
    except builds.BuildError:  # its folder was changed by hand: the project page says what is wrong
        return out
    results = [t["result"] for t in p["tests"]]
    return {**out, "summary": p["summary"], "cost_ntd": p["cost"]["total_ntd"],
            "counts": {**{r: results.count(r) for r in ("passed", "failed", "not_tested")}, "blocks": sum(1 for o in p["open"] if o["blocks"]), "parts": len(p["parts"])}}


def folded(state: dict[str, Any], now: float | None = None) -> bool:
    """An old draft that came to nothing: kept, and not what a person opens the page for."""
    if state.get("kept") or state.get("state") in ("running", "waiting") or (state.get("result") or {}).get("ok"):
        return False
    return (now or time.time()) - float(state.get("finished_at") or state.get("started_at") or 0) > OLD_S


def in_order(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The order to show them in: what is running or waiting, then what is kept or recent, then old drafts that came to nothing. Newest first in each."""
    now = time.time()
    return sorted(states, key=lambda s: (0 if s.get("state") in ("running", "waiting") else 2 if folded(s, now) else 1, -float(s.get("started_at") or 0)))


def brief_section(state: dict[str, Any]) -> str:
    """The kept design, for the brief of a new version of it."""
    p = view(state)
    says = lambda r: f" ({r['note']})" if r.get("note") else ""  # noqa: E731
    lines = ["", "## The design this is a new version of", "",
             f"{p['title']}: {p['summary']} Where it stands: {p['standing']['says']}. {p['standing']['why']}",
             "Start from it and keep what still serves the request above; the request is what counts where they differ. Nothing in it is a checked fact unless a test below says passed.", "",
             "Parts:", *(f"- {x['qty']:g} x {x['name']}, {x['from']}" + (f" from {x['donor']}" if x.get("donor") else "") + (f", NT${x['unit_ntd']:g} each ({x['price']})" if x.get("unit_ntd") is not None else "")
                         + (f", {x['link']}" if x.get("link") else "") + says(x) for x in p["parts"]),
             "", "How it is built:", *(f"{n}. {s['title']}. {s['text']}" for n, s in enumerate(p["steps"], 1)),
             "", "Tests:", *(f"- {t['result'].replace('_', ' ')}: {t['says']}{says(t)}" for t in p["tests"]),
             "", "Still open:", *(f"- {o['says']}" for o in p["open"]), ""]
    return "\n".join(lines)[:40_000]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hs-project", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="do", required=True)
    for name, says in (("check", "say what is wrong with a project folder and keep nothing"), ("keep", "keep a project folder in My projects")):
        sub.add_parser(name, help=says).add_argument("folder", type=Path)
    ns = ap.parse_args(argv)
    try:
        if ns.do == "check":
            p = read(ns.folder)
            print(f"{p['title']}: ready to keep as {p['slug']}, {len(p['files'])} files.")
            return 0
        state = keep(ns.folder)
    except builds.BuildError as exc:
        print(exc)
        return 1
    print(f"{state['title']}: " + (f"nothing changed since version {state['version']}" if state.get("unchanged") else f"kept as version {state['version']}")
          + f" ({state['id']}). {state['standing']['says']}.\nIn {state['job_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
