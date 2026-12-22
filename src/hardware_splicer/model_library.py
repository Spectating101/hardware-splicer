"""Look for an existing 3D model before drawing one, and take a file only where its owner allows it.

    PYTHONPATH=src python -m hardware_splicer.model_library find "pump bracket | syringe bracket"
    PYTHONPATH=src python -m hardware_splicer.model_library take "github:owner/repo@commit:path.step" out/ --use adapt

``data/model_sources.json`` records what each site's own terms say. HS searches only the ones whose terms allow a program:

* **building blocks**: parametric libraries (screws, inserts, bearings, threads, gears, hinges) named part by part, so a designer
  calls one instead of modelling a screw;
* **repositories** in that file, read through the GitHub API as one file list each, kept for a month;
* **step.parts**, a catalogue of common bought parts made for programs to search: fasteners, profiles, pulleys, clamps, boards;
* **KiCad's** 3D parts, through GitLab's API: connectors, switches and boards to cut an opening for;
* **all of GitHub**, by file name, through its code search.

Printables, Thingiverse, GrabCAD, MakerWorld, Thangs and the makers' catalogues are for a person to open; HS does not search them.

``find`` puts files whose names hold the words first, then editable CAD before meshes and free licences before strict ones. ``may``
says what HS may do with each: ``adapt`` (change it, with credit), ``use unchanged`` (keep it a separate file: a changed copy would
have to carry the same licence, or may not be made at all) or ``look only`` (non-commercial, no licence, or one HS cannot read).

``take`` believes nothing it is handed: it reads the licence again at the source, the nearest licence file to the model first, and
refuses when that does not allow the use, or when the file or the repository's notices say it is somebody else's work, which a
repository's own licence cannot free. Beside the file it writes where it came from, who made it, the licence, the SHA-256 and the credit line.

A name match is not a fit and a published model is not proof that it was printed or works: ``look`` opens the file and measures it.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from . import part_shapes
from .github_data_sources import ABSORB
from .state_paths import scratch_dir

SCHEMA = "hardware_splicer.model_library.v1"
SOURCES = Path(__file__).with_name("data") / "model_sources.json"
CLIENT = "hs-model-library/1.0"
MAX_BYTES = 40 * 1024 * 1024
KEEP_S = 30 * 86400
BOUNDARY = ("Found by name. HS has not judged whether it fits, is strong enough or was ever printed; open it with hs_step_fit and check it "
            "like a part drawn here.")

ADAPT, UNCHANGED, LOOK = "adapt", "use unchanged", "look only"
_GRADE = {ADAPT: 2, UNCHANGED: 1, LOOK: 0}
FREE = ABSORB | {"MIT-0", "CERN-OHL-P-2.0", "BSD-3-Clause-Clear", "WTFPL", "PostgreSQL", "CC-BY-2.0", "CC-BY-2.5"}
SAME_LICENCE = ("GPL", "LGPL", "AGPL", "MPL", "EPL", "EUPL", "CERN-OHL-S", "CERN-OHL-W", "CC-BY-SA", "TAPR-OHL")

# extension -> (what it is, 2 editable / 1 solid without its history / 0 mesh, what it is good for)
FORMATS = {
    "step": ("STEP", 2, "an exact solid: measure it, cut it and join it in CadQuery"),
    "stp": ("STEP", 2, "an exact solid: measure it, cut it and join it in CadQuery"),
    "fcstd": ("FreeCAD", 2, "FreeCAD's own file with its dimensions; needs FreeCAD to open"),
    "scad": ("OpenSCAD", 2, "source with named dimensions; needs OpenSCAD, which gives a mesh and not a STEP"),
    "brep": ("BREP", 1, "an exact solid without its history"),
    "stl": ("STL", 0, "a mesh: print it as it is or take outside sizes from it, not for changing"),
    "3mf": ("3MF", 0, "a mesh with print settings: print it as it is"),
}
_VENDOR = re.compile(r"mcmaster|misumi|traceparts|partcommunity|cadenas|grabcad|thingiverse|3dcontentcentral", re.I)
_MCMASTER = re.compile(r"(?<![0-9A-Z])\d{4,5}[A-Z]\d{2,4}(?![0-9A-Z])")
_WEAPON = re.compile(r"fosscad|firearm|\bar-?15\b|\bglock|silencer|suppressor|\brifles?\b|\bpistols?\b", re.I)
_LICENCE_FILE = re.compile(r"^(licen[cs]e|copying|licencia)([-_. ].*)?$", re.I)
_NOTICES = re.compile(r"^(third[-_ ]?party|notice|attribution|credits)", re.I)
_NC = re.compile(r"non[- ]?commercial|\bby-nc\b", re.I)

Get = Callable[[str], bytes]
Gh = Callable[[list[str]], Any]


class Refused(ValueError):
    """The licence or the source does not allow this."""


# ---------------------------------------------------------------------------------------------------------------- licences

def may(licence: str | None) -> str:
    """What HS may do with a model under this SPDX licence. Anything it does not know is look only."""
    name = re.sub(r"-(only|or-later)$|\+$", "", (licence or "").strip())
    if "-NC" in name:
        return LOOK
    if name in FREE:
        return ADAPT
    if "-ND" in name or name.startswith(SAME_LICENCE):
        return UNCHANGED
    return LOOK


def licence_in(text: str) -> str | None:
    """The one licence a licence file states, or None when it states none, several, or one HS does not know."""
    t = " ".join(text.split()).lower()
    found = set()
    for m in re.finditer(r"(?:creative commons |cc[- ])?(?:attribution|\bby)((?:[- ]*(?:noncommercial|non-commercial|sharealike|share-alike|noderivatives|noderivs|noderivative|\bnc\b|\bsa\b|\bnd\b))*)\s*(\d\.\d)", t):
        part = m.group(1)
        found.add("CC-BY" + ("-NC" if re.search(r"non-?commercial|\bnc\b", part) else "") + ("-SA" if re.search(r"share-?alike|\bsa\b", part) else "")
                  + ("-ND" if re.search(r"noderiv|\bnd\b", part) else "") + "-" + m.group(2))
    for spdx, says in (("CERN-OHL-S-2.0", r"cern-ohl-s|strongly reciprocal"), ("CERN-OHL-W-2.0", r"cern-ohl-w|weakly reciprocal"), ("CERN-OHL-P-2.0", r"cern-ohl-p|cern open hardware licence version 2 - permissive"),
                       ("CC0-1.0", r"cc0 1\.0|cc0-1\.0"), ("MIT", r"permission is hereby granted, free of charge"), ("Apache-2.0", r"apache license,? version 2\.0"),
                       ("BSD-3-Clause", r"redistribution and use in source and binary forms.*neither the name"), ("Unlicense", r"free and unencumbered software released into the public domain")):
        if re.search(says, t):
            found.add(spdx)
    if "BSD-3-Clause" not in found and "redistribution and use in source and binary forms" in t:
        found.add("BSD-2-Clause")
    head = t[:400]  # the GNU licences name one another further down
    for spdx, says in (("AGPL-3.0", "gnu affero general public license"), ("LGPL-3.0", "gnu lesser general public license"), ("GPL-3.0", "gnu general public license")):
        if says in head:
            v2 = "version 2" in head
            found.add("LGPL-2.1" if v2 and spdx.startswith("LGPL") else "GPL-2.0" if v2 else spdx)
            break
    return found.pop() if len(found) == 1 else None


# ----------------------------------------------------------------------------------------------------- the places HS may ask

def sources() -> dict[str, Any]:
    return json.loads(SOURCES.read_text(encoding="utf-8"))


def _get(url: str) -> bytes:
    """A file from one of the fixed hosts below, under a plain client name. A redirect may not leave them."""
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            _host(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    _host(url)
    request = urllib.request.Request(url, headers={"User-Agent": CLIENT})
    with urllib.request.build_opener(Stay).open(request, timeout=60) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Refused(f"the file is over {MAX_BYTES // 1024 // 1024} MB")
    return data


def _host(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ("raw.githubusercontent.com", "media.githubusercontent.com", "gitlab.com", "api.step.parts"):
        raise Refused(f"HS does not download from {parts.hostname}")


def _gh(args: list[str]) -> Any:
    """GitHub's API through the owner's own ``gh``, which carries its rate limit."""
    if shutil.which("gh") is None:
        raise RuntimeError("the gh command is not installed")
    run = subprocess.run(["gh", "api", "-X", "GET", *args], capture_output=True, text=True, timeout=90, check=False)
    if run.returncode != 0:
        raise RuntimeError(run.stderr.strip()[:200] or "gh failed")
    return json.loads(run.stdout)


def _kept(name: str, make: Callable[[], Any], keep_s: float = KEEP_S) -> Any:
    """What a source answered, kept on disk so the same question is not asked again."""
    path = Path(scratch_dir()) / "model_library" / (hashlib.sha256(name.encode()).hexdigest()[:24] + ".json")
    try:
        if time.time() - path.stat().st_mtime < keep_s:
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    got = make()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(got), encoding="utf-8")
    tmp.replace(path)
    return got


_ASKING = threading.Lock()
_NEXT = [0.0]


def _code_search(query: str, gh: Gh) -> list[dict[str, str]]:
    """GitHub code search allows ten questions a minute: HS leaves seven seconds between two, and stops when told to."""
    def ask():
        with _ASKING:
            time.sleep(max(0.0, _NEXT[0] - time.time()))
            _NEXT[0] = time.time() + (7 if gh is _gh else 0)
            data = gh(["search/code", "-f", f"q={query}", "-f", "per_page=30"])
        out = []
        for hit in data.get("items", []):
            m = re.search(r"/blob/([0-9a-f]{40})/", hit.get("html_url", ""))
            if m:
                out.append({"repo": hit["repository"]["full_name"], "sha": m.group(1), "path": hit["path"], "blob": hit.get("sha")})
        return out

    return _kept(f"code:{query}", ask, 7 * 86400)


def _tree(repo: str, gh: Gh, ref: str = "HEAD") -> dict[str, Any]:
    """Every file path in a repository at one commit. ``HEAD`` is resolved once and pinned."""
    def ask():
        sha = ref if ref != "HEAD" else gh([f"repos/{repo}/commits/HEAD"])["sha"]
        tree = gh([f"repos/{repo}/git/trees/{sha}", "-f", "recursive=1"])
        return {"sha": sha, "whole": not tree.get("truncated"), "paths": [n["path"] for n in tree["tree"] if n["type"] == "blob"]}

    return _kept(f"tree:{repo}@{ref}", ask)


def _repo(repo: str, gh: Gh) -> dict[str, Any]:
    def ask():
        d = gh([f"repos/{repo}"])
        return {"licence": (d.get("license") or {}).get("spdx_id"), "stars": d.get("stargazers_count") or 0, "fork": bool(d.get("fork")),
                "description": (d.get("description") or "")[:200]}

    return _kept(f"repo:{repo}", ask)


# ------------------------------------------------------------------------------------------------------------------- finding

def _words(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).lower()
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z]+|\d+", text)]


def _match(wanted: list[str], text: str) -> float:
    """The share of the words the text holds. A word may be glued to its neighbour ("fanduct"), but is not found inside another
    ("duct" is not in "inductor")."""
    have = _words(text)
    glued = {a + b for a, b in zip(have, have[1:])}
    def there(i: int, w: str) -> bool:
        pair = {w + n for n in wanted[i + 1:i + 2]} | {p + w for p in wanted[max(0, i - 1):i]}
        return w in have or w in glued or bool(pair & set(have))
    return sum(there(i, w) for i, w in enumerate(wanted)) / len(wanted) if wanted else 0.0


def _item(source: str, ident: str, title: str, author: str, licence: str | None, page: str, ext: str, *, stars: int = 0, note: str = "") -> dict[str, Any]:
    name, editable, good = FORMATS[ext]
    allowed = may(licence)
    return {"id": ident, "source": source, "title": title, "author": author, "licence": licence or "none stated", "page": page, "format": name,
            "editable": editable == 2, "good_for": good, "may": allowed, "stars": stars, **({"note": note} if note else {}),
            "credit": credit(title, author, licence, page) if allowed != LOOK else None}


def credit(title: str, author: str, licence: str | None, page: str, changed: bool | None = None) -> str:
    """The line that must stand in the design's files when a model is used."""
    end = "" if changed is None else " Changed for this design." if changed else " Used unchanged."
    return f'"{title}" by {author}, {licence}, {page}.{end}'


def _alternatives(words: str) -> list[str]:
    alts = [" ".join(re.findall(r"[A-Za-z0-9.+-]+", a)) for a in str(words).split("|")]
    alts = [a for a in alts if _words(a)][:3]
    if not alts:
        raise ValueError("say what to look for, such as 'fan duct | fan shroud'")
    return alts


def blocks(alts: list[str]) -> list[dict[str, Any]]:
    """The parts in proven parametric libraries that answer these words."""
    out = []
    for lib in sources()["building_blocks"]:
        for part in lib["parts"]:
            best = max(max(_match(_words(a), name) for name in part["names"]) for a in alts)
            if best >= 0.99:
                out.append({"id": f"block:{lib['id']}:{part['call']}", "source": lib["name"], "title": part["names"][0], "call": part["call"],
                            "author": lib["author"], "licence": lib["licence"], "page": lib["page"], "format": lib["format"], "editable": True, "may": may(lib["licence"]),
                            "good_for": part["good_for"], "needs": lib["needs"], "checked": part.get("checked", "not run by HS"),
                            "credit": credit(lib["name"], lib["author"], lib["licence"], lib["page"])})
    return out


def _from_repositories(alts: list[str], gh: Gh, missed: list[str]) -> list[tuple[float, dict[str, Any]]]:
    out, entries = [], sources()["repositories"]
    for entry, tree in zip(entries, _several(lambda e: _tree(e["repo"], gh), entries)):
        repo = entry["repo"]
        if isinstance(tree, Exception):
            missed.append(f"{repo}: {tree}")
            continue
        for path in tree["paths"]:
            ext = path.rsplit(".", 1)[-1].lower()
            if ext not in FORMATS or not path.startswith(entry.get("under", "")) or (score := _score(alts, path)) < 0.5:
                continue
            out.append((score, _github_item(repo, tree["sha"], path, entry["licence"], entry.get("stars", 0), entry.get("author", ""))))
    return out


def _score(alts: list[str], path: str) -> float:
    """How well a path answers: its file name counts whole, its folders four fifths."""
    p = PurePosixPath(path)
    return max(max(_match(_words(a), p.stem), 0.8 * _match(_words(a), str(p.with_suffix("")))) for a in alts)


def _not_theirs(path: str) -> str | None:
    """Why a file is probably somebody else's work, whatever licence the repository has."""
    if _VENDOR.search(path) or _MCMASTER.search(path):
        return "its name is a supplier's or a model site's: the repository's licence does not free it"
    if ".3dshapes/" in path:
        return "it sits in a KiCad library folder, mostly copies of KiCad's or a maker's models: take KiCad's own instead"
    return None


def _github_item(repo: str, sha: str, path: str, licence: str | None, stars: int, author: str = "") -> dict[str, Any]:
    page = f"https://github.com/{repo}/blob/{sha}/{urllib.parse.quote(path)}"
    note = _not_theirs(path) or ""
    if note:
        licence = None
    return _item("github", f"github:{repo}@{sha}:{path}", PurePosixPath(path).stem, author or repo.split("/")[0], licence, page, path.rsplit(".", 1)[-1].lower(), stars=stars, note=note)


def _from_code_search(alts: list[str], gh: Gh, missed: list[str]) -> list[tuple[float, dict[str, Any]]]:
    known = {e["repo"] for e in sources()["repositories"]} | set(sources()["searched_otherwise"])
    hits: dict[tuple[str, str], dict[str, str]] = {}
    for ext in ("step", "stl", "scad"):
        for alt in alts:
            if ext != "step" and len(hits) >= 25:
                break
            try:
                for h in _code_search(f"{alt} extension:{ext} in:path", gh):
                    hits.setdefault((h["repo"], h["path"]), h)
            except (RuntimeError, KeyError, ValueError, subprocess.SubprocessError, OSError) as exc:
                missed.append(f"GitHub code search: {exc}")
                return _described(hits, alts, known, gh, missed)  # told no once is enough
    return _described(hits, alts, known, gh, missed)


def _described(hits, alts, known, gh, missed):
    rows = [(_score(alts, h["path"]), h) for h in hits.values() if h["repo"] not in known and not _WEAPON.search(h["repo"] + "/" + h["path"])]
    rows = sorted((r for r in rows if r[0] >= 0.5 and _ext(r[1]["path"]) in FORMATS), key=lambda r: -r[0])
    repos = list(dict.fromkeys(h["repo"] for _, h in rows))[:25]
    info = dict(zip(repos, _several(lambda r: _repo(r, gh), repos)))
    missed += [f"{r}: {i}" for r, i in info.items() if isinstance(i, Exception)]
    out = []
    for score, h in rows:
        i = info.get(h["repo"])
        if isinstance(i, dict):
            item = _github_item(h["repo"], h["sha"], h["path"], None if i["licence"] in ("NOASSERTION", "NONE") else i["licence"], i["stars"])
            out.append((score, {**item, "blob": h.get("blob")}))
    return out


_STEP_PARTS = "https://api.step.parts/v1/parts"
_STEP_PARTS_FILE = "https://media.githubusercontent.com/media/earthtojake/step.parts/"


def _step_parts_licence(record: dict[str, Any]) -> tuple[str | None, str]:
    """step.parts mixes its own files (MIT) with ones from four libraries, and most records no longer say which. A record that names its
    source has that library's licence; one that does not gets the strictest of them; a maker's product page is no licence at all."""
    came = urllib.parse.unquote(str(record.get("stepSource") or ""))
    for where, licence in (("/FreeCAD/FreeCAD-library/", "CC-BY-3.0"), ("/adafruit/Adafruit_CAD_Parts/", "MIT"), ("/sparkfun/SparkFun-KiCad-Libraries/", "CC-BY-4.0"),
                           ("/sparkfun/3D_Models/", "CC-BY-SA-4.0"), ("/kicad/libraries/", "CC-BY-SA-4.0")):
        if where in came:
            return licence, came
    if came or record.get("productPage"):
        return None, f"its record names {came or record['productPage']} and no licence"
    return "CC-BY-SA-4.0", "step.parts' THIRD_PARTY_NOTICES: the strictest it lists, because the record does not say where the part came from"


_DRAWN_AS_MADE = {"electronics", "fastener", "bearing", "profile", "pin", "stock", "spacer"}


def _stand_in(record: dict[str, Any]) -> bool:
    """step.parts fills out some families with generated blocks: all seven HS opened on 22 December 2026 (belt clamps, fan ducts, a
    grille, a motor bracket, a hinge) were plain plates or boxes. Parts with a source or a standard, and the families above, were real."""
    if "generic" in record["id"] and record.get("category") != "stock":
        return True
    return not (record.get("stepSource") or record.get("standard") or record.get("productPage") or record.get("category") in _DRAWN_AS_MADE)


def _step_parts_item(record: dict[str, Any]) -> dict[str, Any]:
    licence, _ = _step_parts_licence(record)
    return _item("step.parts", f"step.parts:{record['id']}", record["name"], "step.parts and the libraries it draws on", licence,
                 f"https://www.step.parts/parts/{urllib.parse.quote(record['id'])}", "step",
                 note="probably a plain block standing in for the part: open it before relying on its shape" if _stand_in(record) else str(record.get("description") or "")[:160])


def _from_step_parts(alts: list[str], get: Get, missed: list[str]) -> list[tuple[float, dict[str, Any]]]:
    out: dict[str, tuple[float, dict[str, Any]]] = {}
    for alt in alts:
        url = f"{_STEP_PARTS}?{urllib.parse.urlencode({'q': alt, 'pageSize': 100})}"
        try:
            rows = _kept(url, lambda: [{k: i.get(k) for k in ("id", "name", "description", "category", "standard", "stepSource", "productPage")} for i in json.loads(get(url))["items"]], 7 * 86400)
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
            missed.append(f"step.parts: {exc}")
            break
        for record in rows:  # its search finds words inside words ("duct" in "product"), so the name is held to HS's own test
            if (score := _score(alts, record["id"] + ".step")) >= 0.75:
                out[record["id"]] = (score / 2 if _stand_in(record) else score, _step_parts_item(record))
    return list(out.values())


def _several(ask: Callable[[Any], Any], things: list[Any]) -> list[Any]:
    """Each answer in order, or the error it raised; four at a time."""
    def one(thing):
        try:
            return ask(thing)
        except (RuntimeError, KeyError, ValueError, subprocess.SubprocessError, OSError) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(one, things))


def _gitlab(path: str, get: Get) -> list[str]:
    """The names in one folder of KiCad's 3D library."""
    base = "https://gitlab.com/api/v4/projects/kicad%2Flibraries%2Fkicad-packages3D/repository/tree"
    def ask():
        names: list[str] = []
        for page in range(1, 11):
            rows = json.loads(get(f"{base}?ref={part_shapes.RELEASE}&per_page=100&page={page}&path={urllib.parse.quote(path)}"))
            names += [r["name"] for r in rows]
            if len(rows) < 100:
                break
        return names

    return _kept(f"kicad:{part_shapes.RELEASE}:{path}", ask)


def _from_kicad(alts: list[str], get: Get, missed: list[str]) -> list[tuple[float, dict[str, Any]]]:
    out = []
    try:
        folders = [f for f in _gitlab("", get) if f.endswith(".3dshapes")]
        near = sorted(((max(sum(w in _words(f) for w in _words(a)) for a in alts), f) for f in folders), key=lambda n: (-n[0], len(n[1])))
        for hits, folder in near[:3]:
            if not hits:
                continue
            for name in _gitlab(folder, get):
                score = _score(alts, f"{folder[:-9]}/{name}")
                if name.lower().endswith(".step") and score >= 0.75:
                    row = _item("kicad", f"kicad:{part_shapes.RELEASE}:{folder}/{name}", name[:-5], "the KiCad library contributors", "CC-BY-SA-4.0",
                                f"https://gitlab.com/kicad/libraries/kicad-packages3D/-/blob/{part_shapes.RELEASE}/{folder}/{urllib.parse.quote(name)}", "step",
                                note="KiCad waives share-alike and credit for designs made with it; a changed copy given out as a library stays CC-BY-SA")
                    row["good_for"] = "the outside shape of an electronic part, to place it and cut its opening"
                    out.append((score, row))
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        missed.append(f"KiCad's 3D library: {exc}")
    return out


def find(words: str, contents: list[Any] | None = None, *, limit: int = 12, gh: Gh = _gh, get: Get = _get, wide: bool = True) -> dict[str, Any]:
    """Existing models for these words (``|`` between up to three names for the same thing), best first.

    ``contents`` is what the part has to hold or fit, as names or ``{"name": ..., "size_mm": [...]}``: a file that also names one of them
    comes before one that does not. ``wide=False`` leaves out the search of all of GitHub."""
    alts = _alternatives(words)
    missed: list[str] = []
    rows = _from_repositories(alts, gh, missed) + _from_step_parts(alts, get, missed) + _from_kicad(alts, get, missed)
    if wide:
        rows += _from_code_search(alts, gh, missed)
    plain = lambda item: " ".join(_words(item["title"]))  # noqa: E731
    first = {"kicad": 0, "step.parts": 1, "github": 2}  # the original of a named part, not somebody's copy of it
    held = {}
    for _, item in rows:
        held[plain(item)] = min(held.get(plain(item), 2), first[item["source"]])
    rows = [r for r in rows if first[r[1]["source"]] == held[plain(r[1])] or len(plain(r[1]).split()) < 3]
    names = [str(c.get("name") or "") if isinstance(c, dict) else str(c) for c in contents or []]

    chosen = {e["repo"] for e in sources()["repositories"]}

    def order(row):
        score, item = row
        also = any(_match(_words(n), item["id"]) >= 0.99 for n in names if _words(n))
        read = item["source"] != "github" or item["id"][7:].split("@")[0] in chosen  # HS has read this library's terms; elsewhere files may be copies
        return (-round(score * 4), -also, -(FORMATS[_form(item)][1] + _GRADE[item["may"]] + read), _form(item) not in ("step", "stp"), not read,
                -math.log10(item["stars"] + 1))

    best, per_repo, titles = [], {}, set()
    for score, item in sorted(rows, key=order):
        repo = item["id"].split("@")[0] if item["source"] == "github" else item["source"]
        title = item["title"].lower().replace(" ", "_")
        blob = item.pop("blob", None)
        if (repo, title) in titles or blob in titles:  # one model saved in three formats, or the same bytes in another repository
            continue
        titles |= {(repo, title)} | ({blob} if blob else set())
        if per_repo.get(repo, 0) >= 3:
            continue
        per_repo[repo] = per_repo.get(repo, 0) + 1
        best.append({**item, "words_matched": round(score, 2)})
    best = best[:limit]
    return {"schema_version": SCHEMA, "words": alts, "building_blocks": blocks(alts), "models": best, "seen": len(rows),
            "usable": sum(m["may"] != LOOK for m in best), "not_answered": missed, "ask_a_person": ask_a_person(alts[0]), "claim_boundary": BOUNDARY}


def ask_a_person(words: str) -> list[dict[str, str]]:
    """The sites HS must not search: links a person can open. The licence on each page decides what may be done with it."""
    q = urllib.parse.quote(words)
    return [{"site": s["name"], "open": s["search_page"].replace("{q}", q), "licence": s["licence"]} for s in sources()["sources"] if s.get("search_page")]


# ------------------------------------------------------------------------------------------------------------------- taking

def _ext(ident: str) -> str:
    return ident.rsplit(".", 1)[-1].lower()


def _form(item: dict[str, Any]) -> str:
    return "step" if item["source"] == "step.parts" else _ext(item["id"])


_GITHUB_ID = re.compile(r"^github:([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+)@([0-9a-f]{40}):(.+)$")
_KICAD_ID = re.compile(r"^kicad:" + re.escape(part_shapes.RELEASE) + r":([A-Za-z0-9_.+-]+\.3dshapes/[A-Za-z0-9_.,+()\- ]+\.step)$")


def _licence_at_source(repo: str, sha: str, path: str, gh: Gh) -> tuple[str | None, str]:
    """The licence that covers one file, and where it was read: the nearest licence file above it, else the repository's own."""
    tree = _tree(repo, gh, sha)
    if not tree["whole"]:
        return None, "the repository is too large to list, so a licence nearer the file could be missed"
    if path not in tree["paths"]:
        raise Refused("there is no such file at that commit")
    folders = [str(p) for p in PurePosixPath(path).parents if str(p) != "."]
    for folder in folders:
        near = [p for p in tree["paths"] if str(PurePosixPath(p).parent) == folder and _LICENCE_FILE.match(PurePosixPath(p).name)]
        if near:
            text = "\n".join(_text(repo, sha, p, gh) for p in near)
            return licence_in(text), f"{near[0]} beside the model"
    entry = next((e for e in sources()["repositories"] if e["repo"] == repo and path.startswith(e.get("under", ""))), None)
    if entry:
        return entry["licence"], entry["licence_from"]
    others = next((p for p in tree["paths"] if "/" not in p and _NOTICES.match(p)), None)
    if others:
        return None, f"{others} says some of the repository is other people's work: read it to see whose this is"
    readme = next((p for p in tree["paths"] if re.fullmatch(r"readme(\.\w+)?", p, re.I)), None)
    if readme and _NC.search(_text(repo, sha, readme, gh)):
        return None, "the README speaks of non-commercial use, whatever the licence file says"
    spdx = _repo(repo, gh)["licence"]
    if spdx in (None, "NOASSERTION", "NONE"):
        root = [p for p in tree["paths"] if "/" not in p and _LICENCE_FILE.match(p)]
        return (licence_in("\n".join(_text(repo, sha, p, gh) for p in root)), root[0]) if root else (None, "the repository has no licence file")
    return spdx, "the repository's licence file"


def _text(repo: str, sha: str, path: str, gh: Gh) -> str:
    data = gh([f"repos/{repo}/contents/{urllib.parse.quote(path)}", "-f", f"ref={sha}"])
    return base64.b64decode(data.get("content") or "").decode("utf-8", "replace")


def _authors(repo: str, sha: str, path: str, gh: Gh) -> str:
    """Who made the file, from its commits; the repository's owner when they do not say."""
    try:
        commits = gh([f"repos/{repo}/commits", "-f", f"path={path}", "-f", f"sha={sha}", "-f", "per_page=30"])
        names = list(dict.fromkeys(str(c["commit"]["author"]["name"]) for c in reversed(commits)))
    except (RuntimeError, KeyError, TypeError, ValueError, subprocess.SubprocessError, OSError):
        names = []
    return f"{', '.join(names[:3])} ({repo})" if names else repo


def take(item: dict[str, Any] | str, out_dir: Path | str, use: str = ADAPT, *, gh: Gh = _gh, get: Get = _get) -> dict[str, Any]:
    """Download one model for ``use`` (``adapt`` or ``use unchanged``), with a record beside it. Raises ``Refused`` when that is not allowed."""
    ident = str(item.get("id") if isinstance(item, dict) else item)
    if use not in (ADAPT, UNCHANGED):
        raise ValueError(f"use must be {ADAPT!r} or {UNCHANGED!r}")
    if ident.startswith("block:"):
        raise Refused("a building block is called from its library, not downloaded: see its 'needs' and 'call'")
    github, kicad, common = _GITHUB_ID.match(ident), _KICAD_ID.match(ident), re.fullmatch(r"step\.parts:([A-Za-z0-9_]+)", ident)
    wanted_sha, ext = None, _ext(ident)
    if github and _ext(ident) in FORMATS and ".." not in github.group(3).split("/"):
        repo, sha, path = github.groups()
        if _WEAPON.search(repo + "/" + path):
            raise Refused("HS does not take weapon parts")
        licence, read_at = _licence_at_source(repo, sha, path, gh)
        if (why := _not_theirs(path)):
            raise Refused(why)
        url, page = f"https://raw.githubusercontent.com/{repo}/{sha}/{urllib.parse.quote(path)}", f"https://github.com/{repo}/blob/{sha}/{urllib.parse.quote(path)}"
    elif kicad:
        path, licence, read_at = kicad.group(1), "CC-BY-SA-4.0", "https://www.kicad.org/libraries/license/"
        url, page = f"{part_shapes.SOURCE}/{urllib.parse.quote(path)}", f"{part_shapes.SOURCE.replace('/-/raw/', '/-/blob/')}/{urllib.parse.quote(path)}"
    elif common:
        record = json.loads(get(f"{_STEP_PARTS}/{common.group(1)}"))
        record = record.get("item") or record.get("part") or record
        licence, read_at = _step_parts_licence(record)
        url, page, path, ext, wanted_sha = str(record["stepUrl"]), f"https://www.step.parts/parts/{common.group(1)}", str(record["name"]), "step", record.get("sha256")
        if not url.startswith(_STEP_PARTS_FILE):
            raise Refused(f"step.parts points to a place HS does not know: {url[:80]}")
    else:
        raise Refused("HS takes files only from GitHub, step.parts and KiCad's library, by the id hs_model_search gives")
    allowed = may(licence)
    if allowed == LOOK or (use == ADAPT and allowed != ADAPT):
        raise Refused(f"licence {licence or 'unknown'} ({read_at}): HS may {'only look at it' if allowed == LOOK else 'use it unchanged, not adapt it'}")
    data = get(url)
    head = data[:20000].decode("utf-8", "replace")
    if head.startswith("version https://git-lfs"):
        raise Refused("the repository keeps this file in Git LFS and serves only a pointer to it")
    if ext in ("step", "stp") and not data.lstrip().startswith(b"ISO-10303-21"):
        raise Refused("the file is not a STEP file")
    if (vendor := _VENDOR.search(head)):
        raise Refused(f"the file itself says it came from {vendor.group(0)}: the repository's licence does not free it")
    if not common and "distributed by step.parts" in head.lower():
        raise Refused("the file is a copy from step.parts: take it from there, where its licence is known")
    if wanted_sha and hashlib.sha256(data).hexdigest() != wanted_sha:
        raise Refused("the file is not the one its catalogue describes: the SHA-256 differs")
    author = _authors(repo, sha, path, gh) if github else "step.parts and the libraries it draws on" if common else "the KiCad library contributors"
    title = path if common else PurePosixPath(path).stem
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    target = out / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', title).strip('._') or 'model'}-{digest[:8]}.{ext}"
    target.write_bytes(data)
    record = {"schema_version": SCHEMA, "id": ident, "title": title, "author": author, "licence": licence, "licence_read_at": read_at, "page": page, "url": url,
              "sha256": digest, "bytes": len(data), "taken_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "use": use, "may": allowed,
              "credit": credit(title, author, licence, page, changed=use == ADAPT)}
    if allowed == UNCHANGED:
        record["keep"] = "Keep this a separate file and hand it on with its licence and this record. A changed copy needs the owner's word first."
    record_path = target.with_name(target.name + ".source.json")
    record_path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {**record, "file": str(target), "record": str(record_path)}


# ------------------------------------------------------------------------------------------------------------------ looking

def look(path: Path | str) -> dict[str, Any]:
    """Open a model and measure it: is it a closed, valid solid, and how big? Runs in HS's CAD interpreter. A size is in the file's own
    millimetres for STEP; an STL carries no unit, so its size is only a guess at millimetres."""
    src, ext = Path(path), _ext(str(path))
    if ext in ("step", "stp", "brep"):
        import cadquery as cq

        shapes = [cq.Shape.importBrep(str(src))] if ext == "brep" else cq.importers.importStep(str(src)).vals()
        solids = [s for shape in shapes for s in shape.Solids()]
        if not solids:
            return {"opens": True, "solids": 0, "valid": False, "why": "surfaces only, no solid body"}
        box = solids[0].BoundingBox()
        for s in solids[1:]:
            box = box.add(s.BoundingBox())
        volume = sum(s.Volume() for s in solids)
        return {"opens": True, "solids": len(solids), "valid": all(s.isValid() and s.Volume() > 0 for s in solids), "size_mm": [round(v, 2) for v in (box.xlen, box.ylen, box.zlen)],
                "volume_mm3": round(volume, 1), "round_holes_mm": _holes(solids), "plain_block": volume > 0.995 * box.xlen * box.ylen * box.zlen}
    if ext in ("stl", "3mf"):
        import trimesh

        mesh = trimesh.load(str(src), force="mesh")
        return {"opens": True, "solids": int(mesh.body_count), "valid": bool(mesh.is_volume), "size_mm": [round(float(v), 2) for v in mesh.extents],
                "volume_mm3": round(float(mesh.volume), 1) if mesh.is_volume else None, "units": "none in the file; read as mm"}
    return {"opens": False, "why": f"HS has nothing installed that opens .{ext}"}


def _holes(solids) -> list[float]:
    """The diameters of round holes (at least half a turn of wall), smallest first: what tells a bracket for M3 from one for M5."""
    from OCP.TopAbs import TopAbs_REVERSED

    found = set()
    for face in (f for s in solids for f in s.Faces() if f.geomType() == "CYLINDER"):
        cylinder = face._geomAdaptor().Cylinder()
        u0, u1, _, _ = face._uvBounds()
        if u1 - u0 > 3.1 and (face.wrapped.Orientation() == TopAbs_REVERSED) == cylinder.Direct():  # its wall faces the axis
            found.add(round(2 * cylinder.Radius(), 2))
    return sorted(found)[:20]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="do", required=True)
    f = sub.add_parser("find")
    f.add_argument("words")
    f.add_argument("--contents", action="append", default=[])
    f.add_argument("--limit", type=int, default=12)
    f.add_argument("--known-only", action="store_true", help="leave out the search of all of GitHub")
    t = sub.add_parser("take")
    t.add_argument("id")
    t.add_argument("out", type=Path)
    t.add_argument("--use", choices=(ADAPT, UNCHANGED), default=ADAPT)
    k = sub.add_parser("look", help="run this one with HS's CAD interpreter")
    k.add_argument("path", type=Path)
    ns = ap.parse_args(argv)
    try:
        got = find(ns.words, ns.contents, limit=ns.limit, wide=not ns.known_only) if ns.do == "find" else take(ns.id, ns.out, ns.use) if ns.do == "take" else look(ns.path)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(got, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
