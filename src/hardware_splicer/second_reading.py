"""What second readers found in a design, and which of it still stands in the version a person is looking at.

A design was read three times and its page said "Nobody has read this design a second time" (24 Dec 2026): the readings lived in the loop's log and
reached the page only when a run ended by itself. So every reading is kept here beside the design, with a mark of the very version it is about, and
``of`` answers for the version there is now: how often it was read, which serious faults are open in it, and which were mended.

A fault is ``mended`` only when a later reader says so. One that a later reading merely does not name is ``not named again``, one the designer says it
mended is ``worked on``; neither is called mended. Where the design has changed since its last reading, what was found then still counts as known.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

FILE = "readings.json"
PLAIN_ASK = ("\n\nBegin every numbered finding with one short bold sentence in plain words, without file names or symbols, that the person who ordered the thing understands: what is wrong, and what "
         "happens to them because of it. The evidence comes after it.")
_ITEM = re.compile(r"^\s{0,2}(?:[#>-]+\s*)?(?:\*\*)?(\d{1,2})[.)]\s*(.*)$")
_END = re.compile(r"^\W*polish\b|^#{1,4}\s*(?!\W*blocking)\D|^\*\*(?!\s*\d)[^*]+\*\*\W*$|^earlier\s+\d", re.I)
_AGAIN = re.compile(r"^\W*earlier\s+(\d{1,2})\W+(?:is\s+|was\s+)?(mended|fixed|gone|still there|still open|not mended|not fixed|partly|unclear)", re.I | re.M)
_REF = re.compile(r"\s*\((?:[^()]*\b[\w-]+\.(?:md|json|ino|cir|step|h|cpp)\b[^()]*)\)")
_SMALL = set("this that with from have were they them then than when what which while will would could should into onto over under does only also more most some same other their there because figure figures says design does never above below still run least part parts figures".split())


def plain(item: str) -> tuple[str, str]:
    """(the finding in one sentence, the rest of it)."""
    text = item.strip()
    whole = re.match(r"^\*\*(.+?)\*\*[ \t]*(.*)$", text, re.S)
    if whole:
        says, rest = whole[1], whole[2]
    elif "**" in (first := text.split("\n", 1)[0]) and (end := first.find("**")) > 8:  # "**1. Title**": the opening mark went with the number
        says, rest = first[:end], first[end + 2:] + text[len(first):]
    else:
        cut = re.search(r"[.!?](?=\s+[A-Z\-*]|\s*$)", text)
        says, rest = (text[:cut.end()], text[cut.end():]) if cut else (first, text[len(first):])
    says = " ".join(_REF.sub("", says).replace("`", "").replace("**", "").split())
    says = says if len(says) <= 260 else says[:257].rsplit(" ", 1)[0] + "..."
    return (says[:1].upper() + says[1:]).rstrip(" .:") + ".", rest.strip()


def faults_in(text: str) -> list[dict[str, str]]:
    """The serious findings of a reader's answer, in its order: [{says, more}]. Empty where the answer has no list HS can read."""
    from .machine_agent_loop import blocking_count

    if not blocking_count(text):
        return []
    items: list[list[str]] = []
    begun = False
    for line in text.splitlines():
        if not begun:
            begun = blocking_count(line) is not None
            continue
        m = _ITEM.match(line)
        if m and int(m[1]) == len(items) + 1:
            items.append([m[2]])
        elif items and _END.match(line):
            break
        elif items:
            items[-1].append(line)
    out = []
    for lines in items[:blocking_count(text)]:
        says, more = plain("\n".join(lines))
        out.append({"says": says, "more": more[:4000]})
    return out


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _rows(value: Any) -> list[dict[str, Any]]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


_MARKS: dict[str, tuple[Any, str]] = {}


def mark(holder: Path) -> str:
    """Of the design in ``holder``, by content; worked out again only when a file changed. "" where there is none."""
    from .agent_job import design_mark

    files = [p for p in sorted((holder / "design").rglob("*")) if p.is_file()] if (holder / "design").is_dir() else []
    if not files:
        return ""
    seen = tuple((str(p), (s := p.stat()).st_mtime_ns, s.st_size) for p in files)
    had = _MARKS.get(str(holder))
    fresh = max(at for _, at, _ in seen) / 1e9 > time.time() - 2  # written this moment: a second write in the same tick of the clock would not show
    if had is None or had[0] != seen or fresh:
        if len(_MARKS) > 400:
            _MARKS.clear()
        had = _MARKS[str(holder)] = (seen, design_mark(holder))
    return had[1]


def record(job: Path, holder: Path, by: str, text: str) -> None:
    """Keep one reading of the design in ``holder``, whatever becomes of the run it was made in."""
    from .machine_agent_loop import blocking_count

    rows = _rows(_load(job / FILE))
    asked = outstanding(job)
    said = {int(n): word.lower() for n, word in _AGAIN.findall(text)}
    again = {asked[n - 1]: "mended" if word in ("mended", "fixed", "gone") else "still there" for n, word in said.items() if 0 < n <= len(asked)}
    from . import not_finished, papers

    rows.append({"at": time.time(), "by": by, "blocking": blocking_count(text), "of": mark(holder), "text": text[:40_000], "earlier": again, "parts": not_finished.told(job, holder / "design/machine.json", text)})
    tmp = job / f".{FILE}.part"
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(job / FILE)
    papers.looked_anew(job, "readings")  # a fresh reading of the whole design stands for those that are gone


def outstanding(job: Path) -> list[str]:
    """What earlier readings found and no later reader has called mended, in plain sentences."""
    names: list[str] = []
    for r in _rows(_load(job / FILE)):
        gone = {says for says, is_ in (r.get("earlier") or {}).items() if is_ == "mended"}
        names = [n for n in names if n not in gone]
        names += [f["says"] for f in faults_in(str(r.get("text") or "")) if f["says"] not in names]
    return names[:40]


def ask_again(job: Path) -> str:
    """What to add to the question of a later reading, so that "mended" is somebody's finding and not a guess."""
    names = outstanding(job)
    if not names:
        return ""
    return ("\n\nWhen your own list is done, and not before, look at what readers found in earlier versions of this design. For each write one line on its own, `Earlier 1: mended` or "
            "`Earlier 1: still there`, with what the files say now. One that is still there and stops the thing belongs in your own numbered list too, and counts.\n"
            + "\n".join(f"{i}. {n}" for i, n in enumerate(names, 1)))


def _when(text: str) -> float:
    try:
        return time.mktime(time.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return 0.0


def _from_log(job: Path) -> list[dict[str, Any]]:
    """The readings of a run made before they were kept by version: from the loop's own log, which says when but not of what."""
    try:
        lines = (job / "loop_log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        if '"review"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("kind") == "review":
            out.append({"at": _when(r.get("at")), "by": "", "blocking": r.get("blocking"), "of": None, "text": str(r.get("judge_said") or ""), "earlier": {}})
    return out


def _own_agent(folder: Path) -> list[dict[str, Any]]:
    """Readings that the person's own agent had made in its workshop (``hs-job review``), answered finding by finding."""
    rounds = [r for p in sorted((folder / "reviews").glob("R*/review.json"), key=lambda p: p.parent.name) if isinstance(r := _load(p), dict) and r.get("read")]
    rounds.sort(key=lambda r: int(re.sub(r"\D", "", str(r.get("id"))) or 0))
    out = []
    for r in rounds:
        found = [f for f in _rows(r.get("findings")) if f.get("blocking")]
        rows = []
        for f in found:
            claim = re.sub(r"\s*\(still open from .*", "", str(f.get("claim") or ""), flags=re.S)
            says, more = plain(claim)
            how = "carried on" if f.get("carried_to") else "mended" if f.get("closed") else {"mended": "worked on", "no_fault": "open", "left_open": "open"}.get(str((f.get("answer") or {}).get("is")), "open")
            why = str((f.get("answer") or {}).get("why") or "")
            rows.append({"says": says, "more": " ".join(filter(None, [more, f"The designer answered: {why}" if why else ""])), "is": how})
        fresh = [f for f, g in zip(rows, found) if "(still open from" not in str(g.get("claim"))]
        rows = [f for f, g in zip(rows, found) if "(still open from" not in str(g.get("claim")) or not any(_same(f["says"], x["says"]) for x in fresh)]  # carried on beside the reader's own words for it
        out.append({"at": _when(r.get("read")), "by": str(r.get("by") or ""), "blocking": len(rows), "of": r.get("design"), "text": "", "earlier": {}, "faults": rows, "parts": r.get("parts") or {}})
    return out


def handoff(state: dict[str, Any]) -> Path:
    from .build_flow import handoff_folder

    return handoff_folder(state)


def readings(state: dict[str, Any]) -> list[dict[str, Any]]:
    job = Path(str(state.get("job_dir") or "."))
    rows = _rows(_load(job / FILE)) or _from_log(job)
    result = state.get("result") or {}
    review = result.get("review") if isinstance(result.get("review"), dict) else None
    if not rows and review:
        first = review.get("first") if isinstance(review.get("first"), dict) else None
        rows = [{"at": 0.0, "by": str(review.get("by") or ""), "blocking": r.get("blocking"), "of": None, "text": str(r.get("text") or ""), "earlier": {}} for r in (first, review) if r]
    if rows and review and review.get("by") and not rows[-1].get("by"):
        rows[-1]["by"] = review["by"]
    own = _own_agent(job) or (_own_agent(handoff(state)) if state.get("id") else [])
    return sorted([*rows, *own], key=lambda r: float(r.get("at") or 0))


def parts_told(state: dict[str, Any]) -> dict[str, str]:
    """What readers called each line that nobody had found for sale (``not_finished.told``); a later word stands for an earlier one."""
    return {line: word for r in readings(state) for line, word in (r.get("parts") or {}).items()}


def _touched(design: Path) -> float:
    return max((p.stat().st_mtime for p in design.rglob("*") if p.is_file()), default=0.0) if design.is_dir() else 0.0


def _same(a: str, b: str) -> bool:
    """Whether two findings are likely one: most of the telling words of the shorter are in the other."""
    x, y = ({w.strip(".") for w in re.findall(r"[a-z0-9.-]{4,}", t.lower()) if w.strip(".") not in _SMALL} | {f"{float(n):g}{u.lower()}" for n, u in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(V|A|W|mm|cm)\b", t)} for t in (a, b))
    if set(re.findall(r"\"([^\"]{8,})\"", a)) & set(re.findall(r"\"([^\"]{8,})\"", b)):  # both quote the same claim
        return True
    return bool(x and y) and len(x & y) >= max(2, 0.5 * min(len(x), len(y)))


def _bom_lines(text: str) -> list[tuple[dict[str, Any], int, int]]:
    """Each line of the parts list with the first and last text line it stands on, because a reader cites "machine.json:211-212"."""
    m = re.search(r'"bom(?:_lines)?"\s*:\s*\[', text)
    out, at = [], m.end() if m else len(text)
    while m and (found := re.compile(r"[\s,]*").match(text, at)) and text[found.end():found.end() + 1] == "{":
        try:
            row, end = json.JSONDecoder().raw_decode(text, found.end())
        except ValueError:
            break
        out.append((row, text.count("\n", 0, found.end()) + 1, text.count("\n", 0, end) + 1))
        at = end
    return out


def _about(fault: dict[str, Any], lines: list[tuple[dict[str, Any], int, int]]) -> list[dict[str, Any]]:
    """The parts of the list a fault is about, the surest first; empty where its words do not say."""
    says, whole = str(fault.get("says") or "").lower(), f"{fault.get('says')} {fault.get('more')}"
    cited = [(int(a), int(b or a)) for a, b in re.findall(r"machine\.json:(\d+)(?:-(\d+))?", whole)]
    rows = []
    for i, (row, first, last) in enumerate(lines):
        name, number = str(row.get("item") or row.get("description") or row.get("part") or ""), str(row.get("part_number") or "")
        head = [w for w in re.findall(r"[a-z]{4,}", re.split(r"[(,;]| for | with | in | on ", name.lower())[0]) if w not in _SMALL and w not in ("module", "board", "small", "panel", "power", "round")]
        score = 3 * (len(number) > 3 and number.lower() in whole.lower()) + 2 * any(a <= last and b >= first for a, b in cited) + sum(2 for w in set(head[-3:]) if re.search(rf"\b{re.escape(w[:-1] if w.endswith('s') else w)}s?\b", says))
        if score >= 2 and name:
            rows.append((score, i, {"index": i, "part_number": number or None, "name": name if len(name) <= 90 else name[:87].rsplit(" ", 1)[0] + "..."}))
    best = max((s for s, _, _ in rows), default=0)
    return [r for s, _, r in sorted(rows, key=lambda x: (-x[0], x[1])) if s >= best - 1][:3]


def count(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def lost(state: dict[str, Any]) -> bool:
    """Whether HS had readings of this design that cannot be found now."""
    from . import papers

    return any(p["kind"] == ("design" if state.get("kept") else "readings") for p in papers.missing(state))


LOST = "The readings of this design cannot be found, so what they held against it is not known."


def _kept(job: Path) -> dict[str, Any]:
    """A kept project tells its readings itself. What still blocks it stands in its own open points, whoever found it, so none is counted as a reader's."""
    project = _load(job / "design/project.json")
    project = project if isinstance(project, dict) else {}
    read, blocks = _rows(project.get("reviews")), sum(1 for o in _rows(project.get("open")) if o.get("blocks"))
    says = f"Read {'once' if len(read) == 1 else 'twice' if len(read) == 2 else f'{len(read)} times'} by somebody who did not design it, last by {read[-1].get('by')}." if read else "Nobody has read this design a second time."
    return {"readings": len(read), "tried": False, "of_this": bool(read), "changed_since": False, "at": None, "by": str(read[-1].get("by") or "") if read else "", "known": None, "open": [], "earlier": [],
            "says": says + (f" {count(blocks, 'point')} {'is' if blocks == 1 else 'are'} to be settled before it is built." if blocks else ""), "line": f"{blocks} to settle before you build" if blocks else ""}


def of(state: dict[str, Any]) -> dict[str, Any]:
    """``_of``; where HS breaks over it, that is said, and it counts against the design as any unknown fault would."""
    try:
        return _of(state)
    except Exception as exc:  # noqa: BLE001 - told as a fault of HS, never as "nobody has read it"
        from . import own_fault

        says = own_fault.said("what second readers found", exc, str(state.get("title") or state.get("id") or ""))
        return {"readings": 0, "tried": True, "of_this": False, "changed_since": False, "at": None, "by": "", "known": None, "open": [], "earlier": [], "says": says + ".", "line": "", "lost": False, "broke": says}


def _of(state: dict[str, Any]) -> dict[str, Any]:
    """{readings, tried, of_this, changed_since, at, by, known, open, earlier, says, line}: ``known`` is the number of serious faults known of the version
    there is now, None when nobody read any; ``open`` names them, each with the ``parts`` of the list it is about (``index`` counts the list's lines from 0); ``earlier`` is what readings before found, each with what is known of it."""
    job = Path(str(state.get("job_dir") or "."))
    gone = lost(state)
    if state.get("kept"):
        return _kept(job) | ({"says": LOST, "lost": True, "tried": True} if gone else {"lost": False})
    running = state.get("state") == "running"
    holder = job / "draft" if running and (job / "draft/design").is_dir() else job
    every = readings(state)
    read = [r for r in every if r.get("blocking") is not None]
    out: dict[str, Any] = {"readings": len(read), "tried": len(every) > len(read), "of_this": False, "changed_since": False, "at": None, "by": "", "known": None, "open": [], "earlier": [], "says": "", "line": "", "lost": gone}
    if not read and gone:
        out.update(says=LOST, tried=True)
        return out
    if not read:
        out["says"] = ("A second reader was asked, but gave no verdict, so nobody has read this design a second time." if every else "Nobody has read this design a second time.") + " HS's tests only find what they look for."
        return out
    now = mark(holder)
    at = next((i for i in range(len(read) - 1, -1, -1) if read[i].get("of") and read[i]["of"] == now), None)
    if at is None and not any(r.get("of") for r in read):  # kept without a mark: the first reading after the last file of this version was written
        written = _touched(holder / "design")
        at = next((i for i, r in enumerate(read) if r["at"] and r["at"] >= written - 2), None if any(r["at"] for r in read) else len(read) - 1)
    last = read[at if at is not None else -1]
    named = last.get("faults") if last.get("faults") is not None else faults_in(str(last.get("text") or ""))
    open_ = [f for f in named if f.get("is") not in ("carried on", "mended")]
    known = len(open_) if last.get("faults") is not None else int(last["blocking"])
    before = read[:at if at is not None else -1]
    told: dict[str, str] = {}
    for r in read[:(at if at is not None else len(read) - 1) + 1]:
        told |= r.get("earlier") or {}
    earlier, seen = [], set()
    for r in before:
        for f in r.get("faults") if r.get("faults") is not None else faults_in(str(r.get("text") or "")):
            if f["says"] in seen or f.get("is") == "carried on":
                continue
            seen.add(f["says"])
            is_ = f.get("is") or told.get(f["says"]) or ("still there" if any(_same(f["says"], o["says"]) for o in open_) else "not named again")
            earlier.append({"says": f["says"], "is": is_})
    listed = []
    if open_:
        try:
            listed = _bom_lines((holder / "design/machine.json").read_text(encoding="utf-8"))
        except OSError:
            pass
    out.update(of_this=at is not None, changed_since=at is None, at=last["at"] or None, by=last.get("by") or "", known=known, open=[{"says": f["says"], "more": f.get("more", ""), "parts": _about(f, listed), **({"is": f["is"]} if f.get("is") else {})} for f in open_], earlier=earlier)
    times = "once" if len(read) == 1 else "twice" if len(read) == 2 else f"{len(read)} times"
    if at is not None:
        which = "" if at == len(read) - 1 else " This is not the version that was read last: that one was put aside."
        out["says"] = (f"A second reader has read this design {times}. " + (f"In this version {count(known, 'serious fault')} {'is' if known == 1 else 'are'} known." if known else "In this version it found nothing that stops it.") + which)
    elif running:
        out["says"] = f"A second reader has read this design {times}. " + (f"It last found {count(known, 'serious fault')}, and the designer is at work on {'it' if known == 1 else 'them'}; nobody has read it since." if known else "It last found nothing that stops it; the design has changed since.")
    else:
        out["says"] = f"A second reader has read this design {times}, but it has changed since and nobody has read this version. " + (f"The last reading found {count(known, 'serious fault')}; whether {'it is' if known == 1 else 'they are'} mended is not known." if known else "The last reading found nothing that stopped it.")
    out["line"] = f"{count(known, 'serious fault')} known" if known else ""
    mended = sum(1 for e in earlier if e["is"] == "mended")
    left = sum(1 for e in earlier if e["is"] in ("not named again", "worked on"))
    if gone:
        out["says"] += " Not every reading HS has had of it can be found, so there may be more."
    if mended or left:
        out["says"] += " Of what was found before, " + " and ".join(filter(None, [f"{mended} {'is' if mended == 1 else 'are'} mended according to a later reader" if mended else "", f"{left} {'was' if left == 1 else 'were'} worked on and not named again" if left else ""])) + "."
    return out
