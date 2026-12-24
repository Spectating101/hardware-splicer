"""A job folder as a kept project (``hs.project.v1``): what the design is, what was shown of it, and what was not.

``project.json`` is written from the files, never from the designer's word for how well it went: the standing, the tests and the
reviews come from HS's own record. The designer gives the two sentences that say what it is, and the pictures' captions.
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any

from . import agent_job as aj, agent_job_rulings as rulings, before_buying

PICTURES = (".png", ".jpg", ".jpeg")
MODELS = (".step", ".stp", ".kicad_pcb", ".stl")


def _parts(job: Path, mj: dict[str, Any]) -> list[dict[str, Any]]:
    from . import owned_parts, price_evidence

    answers, checks = price_evidence.recorded(job)
    out = []
    for line in aj.bom_of(mj):
        if not isinstance(line, dict):
            continue
        name = str(line.get("item") or line.get("description") or line.get("part_number") or "part")
        salvaged = str(line.get("origin") or "new").lower() == "salvaged"
        owned = salvaged and owned_parts.is_owned(line)
        row: dict[str, Any] = {"name": name, "qty": line.get("qty") or 1, "from": "own" if owned else "salvage" if salvaged else "buy"}
        if salvaged:
            row["donor"] = str(line.get("owned") or line.get("donor") or "")
        note = [str(line.get(k)).strip() for k in ("part_number", "why_not_salvaged") if line.get(k)]
        if price_evidence.bought(line):
            proof = price_evidence.judge(line, answers, checks)
            ntd = proof.get("ntd")
            if ntd is not None:
                sure = proof["state"] == price_evidence.FOUND and proof.get("link")
                day = str(proof.get("seen") or "")[:10]
                shop = sure and re.fullmatch(r"\d{4}-\d\d-\d\d", day)
                row |= {"unit_ntd": round(float(ntd), 1), "price": ("used" if line.get("origin") == "used" else "shop") if shop else "estimate", **({"link": proof["link"], "seen_on": day} if shop else {})}
                if not shop:
                    note.append(f"price: {proof['why']}"[:200])
                    if str(proof.get("link") or "").startswith("http"):
                        row["link"] = proof["link"]
        out.append(row | ({"note": "; ".join(note)} if note else {}))
    return out


def steps(job: Path) -> list[dict[str, Any]]:
    """``assembly.md``, cut at its headings. A line that begins "Check:" is how a person knows the step is right."""
    path = job / "design/assembly.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    level = "##" if len(re.findall(r"(?m)^## +\S", text)) > 1 else "###" if len(re.findall(r"(?m)^### +\S", text)) > 1 else "#"
    out = []
    for part in re.split(rf"(?m)^{level} +(?=\S)", text)[1:]:
        title, _, body = part.partition("\n")
        if before_buying.is_risks(f"## {title}"):  # those are open points, not work
            continue
        checks = [m.group(1).strip() for m in re.finditer(r"(?im)^\W*check\W*:\W*(.+)$", body)]
        picture = next((m.group(1) for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", body) if (job / "design" / m.group(1)).is_file()), None)
        body = re.sub(r"(?im)^\W*check\W*:\W*.+$\n?", "", re.sub(r"!\[[^\]]*\]\([^)]+\)", "", body)).strip()
        if body:
            out.append({"title": title.strip("# ").strip()[:120], "text": body, **({"picture": f"design/{picture}"} if picture else {}), **({"check": "; ".join(checks)} if checks else {})})
    return out


def _tests(job: Path) -> list[dict[str, Any]]:
    result, spec, mark = aj.load(job / aj.RESULT) or {}, aj.load(job / aj.SPEC) or {}, aj.design_mark(job)
    current = result.get("design") == mark and result.get("tests") == aj.tests_mark(job)
    out = []
    ran = {r["id"]: r for r in result.get("rules") or []} if current else {}
    for r in spec.get("rules") or []:
        got = ran.get(r["id"], {})
        state = {"passed": "passed", "failed": "failed"}.get(got.get("result"), "not_tested")
        note = got.get("why") or ("" if got else "the whole suite has not run on the design as it is now")
        if r.get("corrected_in"):
            note = f"HS's first test of this was corrected by a second reader ({r['corrected_in']}). {note}".strip()
        out.append({"says": got.get("says") or r["says"], "result": state, **({"how": "simulated"} if state != "not_tested" else {}), **({"note": f"{note}" if note else f"in {got['runs']} simulated runs"} if note or got.get("runs") else {})})
    report = result.get("report") or {}
    if current:
        fails = result.get("failures") or []
        from .agent_job_checks import WHAT, group

        failed = {group(f) for f in fails}
        for name, has in (("parts", True), ("power", "power_sim" in report or "load_w" in report), ("heat", "thermal" in report), ("fit", bool((report.get("mechanical") or {}).get("cad"))), ("board", bool(report.get("ecad"))), ("model", bool(report.get("model"))), ("form", bool((report.get("form") or {}).get("ran")))):
            if has or name in failed:
                said = [f for f in fails if group(f) == name]
                out.append({"says": WHAT[name][0].upper() + WHAT[name][1:], "result": "failed" if said else "passed", "how": "simulated" if name == "power" else "calculated", **({"note": "; ".join(said)[:600]} if said else {})})
    seen = {t["says"] for t in out}
    for n in (result.get("not_tested") if current else spec.get("not_checked")) or []:
        if n.get("quote") and n.get("kind") not in ("rule",) and n["quote"] not in seen:
            out.append({"says": n["quote"], "result": "not_tested", "note": str(n.get("why") or "")})
    for c in rulings.every(job):
        if c.get("ruling") == "test_wrong" and not c.get("over") and c["test"]["kind"] != "rule":
            out.append({"says": c["said"], "result": "not_tested", "note": f"HS's test was set aside by {c['by']} ({c['id']}): {c['because']}"})
    return out


def _reviews(job: Path) -> list[dict[str, Any]]:
    out = []
    for r in rulings.rounds(job):
        if not r.get("read"):
            continue
        found = r["findings"]
        blocking = sum(f["blocking"] for f in found)
        mended = sum((f.get("answer") or {}).get("is") == "mended" for f in found)
        verdict = r.get("summary") or f"{blocking} blocking, {len(found) - blocking} other"
        out.append({"by": r["by"] + (" (asked by HS)" if r.get("asked_by_hs") else ""), "on": str(r["read"])[:10], "verdict": verdict, "found": len(found), "fixed": mended, "path": f"reviews/{r['id']}/reading.md"})
    return out


def _open(job: Path, standing: dict[str, Any], mj: dict[str, Any]) -> list[dict[str, Any]]:
    last = aj.load(job / aj.RESULT) or {}
    rows = [{"says": f"Not covered by any test: {r}", "blocks": False} for r in last.get("risks") or []] + [{"says": f, "blocks": True} for f in last.get("failures") or []]
    read = [r for r in rulings.rounds(job) if r.get("read")]
    for f in read[-1]["findings"] if read else []:
        if not f.get("closed"):
            answer = f.get("answer") or {}
            rows.append({"says": f"{f['claim']}" + (f" The designer: {answer['is'].replace('_', ' ')}. {answer['why']}" if answer else " Not answered.") + (" No reader has looked at that answer." if answer and f["blocking"] else ""), "blocks": f["blocking"]})
    for c in rulings.every(job):
        if c.get("ruling") in (None, "cannot_tell"):
            rows.append({"says": f"Whether HS's test of \"{c['quote'] or c['what']}\" is right: " + (c.get("because") or "nobody has ruled yet"), "blocks": True})
    if standing["state"] != "reviewed":
        rows.append({"says": standing["why"], "blocks": True})
    first = [str(m["what"]) for line in aj.bom_of(mj) if isinstance(line, dict) for m in line.get("measure") or [] if isinstance(m, dict) and m.get("what")]
    if first:
        rows.append({"says": f"{len(first)} figures of used and bought parts are assumed and have to be measured before anything is cut; test_procedure.md has each with its limits: {'; '.join(first)}", "blocks": False})
    rows.append({"says": "Nothing has been built or measured by hand", "blocks": False})
    return rows


def pictures(job: Path) -> list[dict[str, Any]]:
    said = aj.load(job / "design/pictures/captions.json") or {}
    out = []
    for p in sorted((job / "design").rglob("*")):
        if p.suffix.lower() in PICTURES and p.is_file():
            row = said.get(p.name) if isinstance(said, dict) else None
            row = row if isinstance(row, dict) else {"caption": row} if row else {}
            out.append({"path": p.relative_to(job).as_posix(), "caption": row.get("caption") or p.stem.replace("-", " ").replace("_", " ").capitalize(), "kind": row.get("kind") or ("picture" if "picture" in p.stem or "render" in p.stem else "drawing")})
    order = list(said) if isinstance(said, dict) else []
    return sorted(out, key=lambda r: order.index(Path(r["path"]).name) if Path(r["path"]).name in order else 99)


def picture(path: Path | str) -> dict[str, Any]:
    """A picture of the model as designed, put in ``design/pictures``: to look at, and for the app."""
    from . import builds

    job = aj.folder(path)
    steps_ = sorted((job / "design").rglob("*assembly*.step"))
    if not steps_:
        raise aj.JobError("there is no design/**/*assembly*.step to picture yet")
    began = time.time()
    try:
        png = builds.picture_png(job, steps_[0].relative_to(job).as_posix())
    except FileNotFoundError:
        raise aj.JobError("Blender is not installed for Hardware Splicer, so there is no picture (hs-tools install blender)") from None
    except builds.BuildError as exc:
        raise aj.JobError(str(exc)) from None
    to = job / "design/pictures/picture.png"
    to.parent.mkdir(parents=True, exist_ok=True)
    if not to.is_file() or to.read_bytes() != png.read_bytes():
        shutil.copyfile(png, to)
    aj.note(job, "picture", time.time() - began)
    return {"picture": str(to), "seconds": round(time.time() - began, 1), "next": "look at it: is it the thing that was asked for, and would somebody want it?"}


def document(path: Path | str, summary: str = "", title: str = "") -> dict[str, Any]:
    job = aj.folder(path)
    meta, mj = aj.load(job / aj.META) or {}, aj.machine(job)
    summary = " ".join((summary or str(meta.get("summary") or "")).split())
    if len(summary) < 20:
        raise aj.JobError("say what it is and does in one or two plain sentences: --summary \"...\"")
    title = " ".join((title or str(meta.get("title") or "")).split())[:80]
    aj.save(job / aj.META, {**meta, "summary": summary, "title": title})
    stand = aj.standing(job)
    models = [p for p in sorted((job / "design").rglob("*")) if p.suffix.lower() in MODELS and p.is_file()]
    models.sort(key=lambda p: "assembly" not in p.name)
    docs = [(job / "design/form.md", "Which product it follows"), (job / "design/test_procedure.md", "What to measure first"), (job / "design/assembly.md", "How to build it"), (job / "design/decisions.md", "Decisions"), (job / "brief.md", "What was asked and what was tested"),
            (job / "design/machine.json", "The design as data"), (job / "design/firmware", "Firmware"), (job / "design/electrical", "Circuit"), (job / "notes.md", "The designer's notes")]
    docs += [(p, f"Drawing: {p.stem}") for p in sorted((job / "design").rglob("*")) if p.suffix.lower() in (".pdf", ".dxf", ".svg") and p.is_file()]
    docs += [(p, f"Disputed test {p.parent.name}") for p in sorted((job / "disputes").glob("D*/case.md"))]
    return {"schema": "hs.project.v1", "slug": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60], "title": title, "summary": summary, "standing": {k: stand[k] for k in ("state", "says")} | {"why": stand["why"][0].upper() + stand["why"][1:] + "."},
            "goal": str(meta.get("goal") or (aj.load(job / "job_spec.json") or {}).get("prompt") or ""), **({"budget_ntd": meta["budget_ntd"]} if meta.get("budget_ntd") else {}),
            "have": [{"name": h["name"], "note": h.get("condition") or ""} for h in meta.get("have") or []], "pictures": pictures(job), "models": [{"path": p.relative_to(job).as_posix(), "name": "The whole machine" if "assembly" in p.name else p.stem.replace("_", " ")} for p in models],
            "parts": _parts(job, mj), "steps": steps(job), "tests": _tests(job), "reviews": _reviews(job), "open": _open(job, stand, mj),
            "docs": [{"path": p.relative_to(job).as_posix(), "name": name} for p, name in docs if p.is_file() or p.is_dir() and any(q.is_file() for q in p.rglob("*"))]}


def keep(path: Path | str, summary: str = "", title: str = "", bring_in: bool = True) -> dict[str, Any]:
    """Write ``project.json`` and bring the folder into the app."""
    job = aj.folder(path)
    doc = document(job, summary, title)
    aj.save(job / "project.json", doc)
    out = {"project": str(job / "project.json"), "title": doc["title"], "standing": doc["standing"], "tests": {r: sum(t["result"] == r for t in doc["tests"]) for r in ("passed", "failed", "not_tested")}, "pictures": len(doc["pictures"]), "steps": len(doc["steps"])}
    if not doc["pictures"]:
        out["note"] = "there is no picture; hs-job picture makes one"
    if not bring_in:
        return out
    from . import kept_projects

    try:
        state = kept_projects.keep(job)
    except kept_projects.NotAProject as exc:
        raise aj.JobError("project.json is written, and HS does not take it yet:\n" + "\n".join(f"- {p}" for p in exc.problems)) from None
    aj.note(job, "keep", 0.0, standing=doc["standing"]["state"])
    return {**out, "id": state["id"], "version": state.get("version"), **({"unchanged": True} if state.get("unchanged") else {})}
