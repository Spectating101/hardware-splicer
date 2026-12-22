"""The model library: what a licence allows, where HS may look, and what it refuses to take. No network."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer import model_library as ml

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40
STEP = b"ISO-10303-21;\nHEADER;\nFILE_NAME('duct.step','2024-01-01',('Ann'),(''),'','','');\nENDSEC;\n"
MIT = "MIT License\nPermission is hereby granted, free of charge, to any person obtaining a copy"


class GitHub:
    """A stand-in for the GitHub API: repositories as {name: (spdx, {path: text})}."""

    def __init__(self, repos, authors=("Ann Lee",)):
        self.repos, self.authors, self.asked = repos, authors, []

    def __call__(self, args):
        self.asked.append(args)
        where, given = args[0], dict(a.split("=", 1) for a in args[1:] if "=" in a)
        if where == "search/code":
            words, ext = re.match(r"(.*) extension:(\w+) in:path", given["q"]).groups()
            hits = [(r, p) for r, (_, files) in self.repos.items() for p in files if p.endswith("." + ext) and all(w in p.lower() for w in words.split())]
            return {"items": [{"repository": {"full_name": r}, "path": p, "html_url": f"https://github.com/{r}/blob/{SHA}/{p}"} for r, p in hits]}
        repo, rest = re.match(r"repos/([^/]+/[^/]+)/?(.*)", where).groups()
        if repo not in self.repos:
            raise RuntimeError("Not Found")
        spdx, files = self.repos[repo]
        if not rest:
            return {"license": {"spdx_id": spdx} if spdx else None, "stargazers_count": 10}
        if rest == "commits/HEAD":
            return {"sha": SHA}
        if rest == "commits":
            return [{"commit": {"author": {"name": n}}} for n in reversed(self.authors)]
        if rest.startswith("git/trees/"):
            return {"truncated": False, "tree": [{"type": "blob", "path": p} for p in files]}
        path = rest.removeprefix("contents/").replace("%20", " ")
        return {"content": base64.b64encode(files[path].encode()).decode()}


@pytest.fixture(autouse=True)
def own_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_TMP_ROOT", str(tmp_path / "cache"))
    known = ml.sources()
    known["repositories"] = [{"repo": "known/lib", "licence": "CC-BY-3.0", "licence_from": "LICENSE", "stars": 5}]
    monkeypatch.setattr(ml, "sources", lambda: known)


def nothing(url):
    raise OSError("no network in tests")


def test_a_licence_decides_what_may_be_done():
    for name in ("MIT", "Apache-2.0", "BSD-2-Clause", "CC0-1.0", "CC-BY-4.0", "CERN-OHL-P-2.0"):
        assert ml.may(name) == ml.ADAPT, name
    for name in ("GPL-3.0", "GPL-3.0-or-later", "LGPL-2.1", "CC-BY-SA-4.0", "CERN-OHL-S-2.0", "CERN-OHL-W-2.0", "CC-BY-ND-4.0"):
        assert ml.may(name) == ml.UNCHANGED, name
    for name in ("CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0", None, "", "NOASSERTION", "Something-Else"):
        assert ml.may(name) == ml.LOOK, name


def test_a_licence_file_is_read_for_the_one_licence_it_states():
    assert ml.licence_in(MIT) == "MIT"
    assert ml.licence_in("Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International") == "CC-BY-NC-SA-4.0"
    assert ml.licence_in("Licensed under CC BY-NC 4.0") == "CC-BY-NC-4.0"
    assert ml.licence_in("Creative Commons Attribution 3.0 Unported") == "CC-BY-3.0"
    assert ml.licence_in("GNU GENERAL PUBLIC LICENSE Version 3, 29 June 2007 " + "x " * 400 + "GNU Lesser General Public License") == "GPL-3.0"
    assert ml.licence_in("GNU GENERAL PUBLIC LICENSE Version 2, June 1991") == "GPL-2.0"
    assert ml.licence_in(MIT + "\nHardware: CERN-OHL-S") is None  # two licences: which one covers the model is not known
    assert ml.licence_in("All rights reserved.") is None


def test_words_match_names_and_not_the_insides_of_other_words():
    assert ml._match(["fan", "duct"], "80mm_Fan-Duct v2") == 1.0
    assert ml._match(["fan", "duct"], "FanDuct") == 1.0
    assert ml._match(["fan", "duct"], "fanduct") == 1.0
    assert ml._match(["duct"], "Inductor_SMD") == 0.0
    assert ml._match(["d", "pad"], "DPAD") == 1.0
    assert ml._match(ml._words("hinges"), "Hinge_200") == 1.0


def test_find_puts_the_right_name_then_editable_then_free_first():
    gh = GitHub({"known/lib": (None, {"HVAC/fan duct.stl": ""}), "a/mesh": ("MIT", {"fan_duct.stl": ""}), "b/gpl": ("GPL-3.0", {"fan duct.step": ""}),
                 "c/free": ("MIT", {"cad/fan-duct.step": ""}), "d/none": (None, {"fan_duct.step": ""})})
    got = ml.find("fan duct", gh=gh, get=nothing)
    assert [m["id"].split("@")[0] for m in got["models"]][:2] == ["github:c/free", "github:b/gpl"]
    by = {m["id"].split("@")[0]: m for m in got["models"]}
    assert by["github:known/lib"]["licence"] == "CC-BY-3.0" and by["github:known/lib"]["may"] == ml.ADAPT and not by["github:known/lib"]["editable"]
    assert by["github:d/none"]["may"] == ml.LOOK and by["github:d/none"]["credit"] is None
    assert "MIT" in by["github:c/free"]["credit"] and SHA in by["github:c/free"]["credit"]
    assert any("KiCad" in m for m in got["not_answered"])  # a source that did not answer is said, not hidden


def test_the_same_bytes_in_two_repositories_are_one_model_and_a_shared_name_is_not():
    class Copies(GitHub):
        def __call__(self, args):
            got = super().__call__(args)
            for hit in got.get("items", []) if isinstance(got, dict) else []:
                hit["sha"] = "other" if hit["repository"]["full_name"] == "c/other" else "same"
            return got

    files = {"gt2 belt clamp.step": ""}
    got = ml.find("belt clamp", gh=Copies({"known/lib": (None, {}), "a/one": ("MIT", files), "b/copy": ("GPL-3.0", files), "c/other": (None, files)}), get=nothing)["models"]
    assert [m["id"].split("@")[0] for m in got] == ["github:a/one", "github:c/other"] and got[0]["may"] == ml.ADAPT and "blob" not in got[0]


def test_find_names_what_the_part_holds_first_and_keeps_weapons_out():
    gh = GitHub({"known/lib": (None, {}), "a/one": ("MIT", {"pump bracket.step": ""}), "b/two": ("MIT", {"peristaltic/pump bracket.step": ""}),
                 "x/fosscad-repo": ("MIT", {"pump bracket.step": ""})})
    ids = [m["id"] for m in ml.find("pump bracket", [{"name": "peristaltic", "size_mm": [30, 30, 40]}], gh=gh, get=nothing)["models"]]
    assert ids[0].startswith("github:b/two") and not any("fosscad" in i for i in ids)


def test_a_refused_code_search_is_not_asked_again():
    class Busy(GitHub):
        def __call__(self, args):
            if args[0] == "search/code":
                self.asked.append(args)
                raise RuntimeError("HTTP 403: rate limit exceeded")
            return super().__call__(args)

    gh = Busy({"known/lib": (None, {"belt clamp.step": ""})})
    got = ml.find("belt clamp | belt clip", gh=gh, get=nothing)
    assert sum(a[0] == "search/code" for a in gh.asked) == 1 and len(got["models"]) == 1
    assert any("rate limit" in m for m in got["not_answered"])


def test_sites_that_do_not_allow_programs_are_links_only():
    got = ml.find("fan duct", gh=GitHub({"known/lib": (None, {})}), get=nothing)
    sites = {s["site"]: s["open"] for s in got["ask_a_person"]}
    assert {"Printables", "Thingiverse", "GrabCAD Library", "MakerWorld", "Thangs"} <= set(sites) and "fan%20duct" in sites["Printables"]
    for url in ("https://www.printables.com/x", "https://grabcad.com/x", "http://gitlab.com/x", "https://gitlab.com.evil.org/x"):
        with pytest.raises(ml.Refused):
            ml._host(url)


def test_take_writes_the_file_and_where_it_came_from(tmp_path):
    gh = GitHub({"c/free": ("MIT", {"cad/fan duct.step": "", "LICENSE": MIT, "README.md": "A duct."})}, authors=("Ann Lee", "Bo Ek"))
    urls = []
    got = ml.take(f"github:c/free@{SHA}:cad/fan duct.step", tmp_path, gh=gh, get=lambda u: urls.append(u) or STEP)
    assert urls == [f"https://raw.githubusercontent.com/c/free/{SHA}/cad/fan%20duct.step"]
    record = json.loads(Path(got["record"]).read_text(encoding="utf-8"))
    assert Path(got["file"]).read_bytes() == STEP and record["sha256"] == hashlib.sha256(STEP).hexdigest()
    assert record["licence"] == "MIT" and record["author"] == "Ann Lee, Bo Ek (c/free)" and record["page"].startswith("https://github.com/c/free/blob/")
    assert "Changed for this design" in record["credit"] and "Ann Lee" in record["credit"]


def test_take_reads_the_licence_itself_and_the_nearest_one_wins(tmp_path):
    nc = "Creative Commons Attribution-NonCommercial 4.0 International"
    gh = GitHub({"m/mixed": ("MIT", {"LICENSE": MIT, "cad/LICENSE.txt": nc, "cad/duct.step": "", "other/duct.step": ""}),
                 "r/readme": ("MIT", {"LICENSE": MIT, "README.md": "Models are for non-commercial use.", "duct.step": ""}),
                 "g/gpl": ("GPL-3.0", {"duct.step": ""}), "n/none": (None, {"duct.step": ""})})
    def take(where, use="adapt"):
        return ml.take({"id": where, "licence": "MIT", "may": "adapt"}, tmp_path, use, gh=gh, get=lambda u: STEP)  # what the caller says is not believed

    assert take(f"github:m/mixed@{SHA}:other/duct.step")["licence"] == "MIT"
    for where, says in ((f"github:m/mixed@{SHA}:cad/duct.step", "CC-BY-NC"), (f"github:r/readme@{SHA}:duct.step", "README"),
                        (f"github:n/none@{SHA}:duct.step", "no licence"), (f"github:g/gpl@{SHA}:duct.step", "unchanged")):
        with pytest.raises(ml.Refused, match=says):
            take(where)
    kept = take(f"github:g/gpl@{SHA}:duct.step", "use unchanged")
    assert "separate file" in kept["keep"] and "Used unchanged" in kept["credit"]


def test_take_refuses_suppliers_files_pointers_and_other_places(tmp_path):
    gh = GitHub({"c/free": ("MIT", {"kicad/My.3dshapes/usb.step": "", "duct.step": "", "91290A115_screw.step": "", "code.py": ""})})
    here = f"github:c/free@{SHA}:"
    vendor = STEP.replace(b"'Ann'", b"'McMASTER-CARR'")
    for ident, data, says in ((here + "91290A115_screw.step", STEP, "supplier"), (here + "kicad/My.3dshapes/usb.step", STEP, "KiCad library folder"), (here + "duct.step", vendor, "McMASTER"),
                              (here + "duct.step", b"version https://git-lfs.github.com/spec/v1\noid sha256:0", "LFS"),
                              (here + "duct.step", b"<html>", "not a STEP"), (here + "code.py", STEP, "only from"), (here + "../duct.step", STEP, "only from"),
                              (here + "gone.step", STEP, "no such file"), ("https://grabcad.com/library/x", STEP, "only from"),
                              ("kicad:9.0.2:../../x.step", STEP, "only from"), ("block:cq_warehouse:x", STEP, "building block")):
        with pytest.raises(ml.Refused, match=says):
            ml.take(ident, tmp_path / "out", gh=gh, get=lambda u: data)
    assert not (tmp_path / "out").exists()


def test_kicad_parts_are_found_by_folder_and_used_unchanged(tmp_path):
    def get(url):
        if "/tree?" not in url:
            return STEP
        names = ["USB_C_Receptacle.step", "USB_C_Receptacle.wrl"] if "path=Connector_USB" in url else ["Connector_USB.3dshapes", "Fuse.3dshapes"]
        return json.dumps([{"name": n} for n in names]).encode()

    gh = GitHub({"known/lib": (None, {"copied/USB_C_Receptacle.step": ""})})
    assert [m["source"] for m in ml.find("usb c receptacle", gh=gh, get=get)["models"]] == ["kicad"]
    row = next(m for m in ml.find("usb c receptacle", gh=gh, get=get, wide=False)["models"] if m["source"] == "kicad")
    assert row["may"] == ml.UNCHANGED
    with pytest.raises(ml.Refused):
        ml.take(row, tmp_path, "adapt", gh=gh, get=get)
    assert ml.take(row, tmp_path, "use unchanged", gh=gh, get=get)["licence"] == "CC-BY-SA-4.0"


def test_step_parts_gives_the_strictest_licence_when_a_record_names_no_source(tmp_path):
    base = "https://media.githubusercontent.com/media/earthtojake/step.parts/abc/catalog/step/"
    records = {"gt2_belt_clamp": {"category": "stock"}, "gt2_belt_clamp_w6": {"category": "power-transmission"}, "gt2_pulley_x": {"stepSource": "https://raw.githubusercontent.com/FreeCAD/FreeCAD-library/2e/GT2Pulley.stp"},
               "maker_motor": {"productPage": "https://shop.example/motor"}, "moved": {"stepUrl": "https://elsewhere.example/moved.step"}, "changed": {"sha256": "0" * 64}}
    records = {k: {"id": k, "name": k.replace("_", " "), "stepUrl": f"{base}{k}.step", "sha256": hashlib.sha256(STEP).hexdigest(), **v} for k, v in records.items()}

    def get(url):
        if url.startswith(base):
            return STEP
        if not url.startswith("https://api.step.parts/v1/parts"):
            raise OSError("no network in tests")
        return json.dumps({"items": list(records.values())} if "?" in url else records[url.rsplit("/", 1)[1]]).encode()

    gh = GitHub({"known/lib": (None, {}), "copy/cat": ("MIT", {"gt2_belt_clamp.step": ""})})
    found = [m for m in ml.find("gt2 belt clamp", gh=gh, get=get)["models"]]
    assert [m["id"] for m in found] == ["step.parts:gt2_belt_clamp", "step.parts:gt2_belt_clamp_w6"] and "plain block" in found[1]["note"]
    assert found[0]["may"] == ml.UNCHANGED  # the copy in an MIT repository is neither a second model nor a freer one
    assert ml.take("step.parts:gt2_belt_clamp", tmp_path, "use unchanged", get=get)["licence"] == "CC-BY-SA-4.0"
    assert ml.take("step.parts:gt2_pulley_x", tmp_path, "adapt", get=get)["licence"] == "CC-BY-3.0"
    for ident, says in (("gt2_belt_clamp", "unchanged"), ("maker_motor", "no licence"), ("moved", "does not know"), ("changed", "SHA-256")):
        with pytest.raises(ml.Refused, match=says):
            ml.take(f"step.parts:{ident}", tmp_path, "adapt" if ident == "gt2_belt_clamp" else "use unchanged", get=get)
    with pytest.raises(ml.Refused, match="copy from step.parts"):
        ml.take(f"github:copy/cat@{SHA}:gt2_belt_clamp.step", tmp_path, gh=gh, get=lambda u: STEP + b"/* Distributed by step.parts */")


def test_a_repository_that_says_it_holds_others_work_is_not_freed_by_its_own_licence(tmp_path):
    gh = GitHub({"a/b": ("MIT", {"LICENSE": MIT, "THIRD_PARTY_NOTICES.md": "", "duct.step": ""})})
    with pytest.raises(ml.Refused, match="other people's work"):
        ml.take(f"github:a/b@{SHA}:duct.step", tmp_path, gh=gh, get=lambda u: STEP)


def test_common_parts_come_from_proven_libraries():
    for words, source in (("heat set insert", "cq_warehouse"), ("M3 screw | screw", "cq_warehouse"), ("herringbone gear", "cq_gears"), ("living hinge", "BOSL2"), ("knurled knob", "BOSL2")):
        hit = next(b for b in ml.blocks(ml._alternatives(words)) if b["source"] == source)
        assert hit["needs"] and hit["call"] and hit["may"] == ml.ADAPT, words


def test_the_survey_is_complete_and_the_page_says_the_same():
    data = json.loads(ml.SOURCES.read_text(encoding="utf-8"))
    page = (ROOT / "docs" / "MODEL_LIBRARIES.md").read_text(encoding="utf-8")
    for s in data["sources"]:
        assert s["verdict"] in ("use", "link only", "leave alone") and s["terms"] and all(u.startswith("https://") for u in s["terms"]), s["id"]
        assert re.search(rf"^\| {re.escape(s['name'])} \|.*\| \*\*{s['verdict']}\*\* \|", page, re.M), s["id"]
        assert ("search_page" in s) == (s["verdict"] == "link only"), s["id"]
    assert all(ml.may(r["licence"]) != ml.LOOK and r["licence_from"] for r in data["repositories"])
    assert all(ml.may(b["licence"]) == ml.ADAPT for b in data["building_blocks"])


def test_the_tool_gives_the_credit_line(tmp_path, monkeypatch):
    gh = GitHub({"known/lib": (None, {}), "c/free": ("MIT", {"LICENSE": MIT, "fan duct.step": ""})})
    monkeypatch.setattr(ml.find, "__kwdefaults__", {**ml.find.__kwdefaults__, "gh": gh, "get": nothing})
    monkeypatch.setattr(ml.take, "__kwdefaults__", {"gh": gh, "get": lambda u: STEP})
    monkeypatch.setattr(tb, "_native_function", lambda *a, **k: {"opens": True, "valid": True, "solids": 1, "size_mm": [80.0, 80.0, 30.0]})
    monkeypatch.setenv("HARDWARE_SPLICER_AGENT_DESIGN_OUTPUT", "1")
    monkeypatch.setenv("HARDWARE_SPLICER_WORKSPACE", str(tmp_path))
    found = tb.call("hs_model_search", {"query": "fan duct"})
    assert found["ok"] and found["result"]["models"][0]["credit"]
    took = tb.call("hs_model_search", {"take": found["result"]["models"][0]["id"]})
    assert took["ok"] and took["result"]["credit"] in took["summary"] and Path(took["result"]["file"]).parent == tmp_path / "design" / "models"
    refused = tb.call("hs_model_search", {"take": "https://grabcad.com/library/x"})
    assert not refused["ok"] and refused["problems"]


def test_look_measures_a_solid():
    cq = pytest.importorskip("cadquery")
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "plate.step"
        cq.exporters.export(cq.Workplane().box(40, 20, 5).faces(">Z").workplane().hole(3.2).edges("|Z").fillet(2), str(path))
        got = ml.look(path)
    assert got["valid"] and got["solids"] == 1 and got["size_mm"] == [40.0, 20.0, 5.0] and got["round_holes_mm"] == [3.2] and not got["plain_block"]
