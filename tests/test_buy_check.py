"""Check before I buy: what a fresh Claude claims is looked up, kept with the version it read, and never becomes "nothing wrong". No model and no shop is asked here."""
import json
import re
import threading
import time

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hardware_splicer import agent_job_cli, agent_job_mcp, before_buying as bb, build_flow, builds, buy_check as bc, buy_reader as br, claude_designer as cd, design_papers as dp, shop_card as sc
from hardware_splicer.builds_api import create_builds_router

R = "https://www.ruten.com.tw/item/show?2234719111350"
STEPS = "# Steps\n\n## Step 1: the pump\nPush the pump's 6 mm hose on.\n\n## Step 2: the lid\nGlue the lid down.\n"
SAID = {"parts": [{"n": 1, "is": "wrong", "why": "8 mm"}, {"n": 2, "is": "fits", "why": "same size"}, {"n": 3, "is": "cannot tell", "why": "no size on the page"}],
        "wrong": [{"title": "The pump takes an 8 mm hose", "what": "The design has 6 mm.", "harm": "stops", "part": 1, "seen": {"on": "page", "file": None, "line": None, "words": "出水口 外徑 8mm"}, "instead": "An 8 mm hose", "costs_ntd": 20, "costs": "about NT$20", "sure": "certain"}],
        "not_checked": [{"what": "The lid's weight", "why": "no figure"}],
        "may_fail": [{"what": w, "why": "y", "test": "t", "costs": "nothing"} for w in ("Leak", "Noise", "Mould", "A fourth")]}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A design of three bought parts with their pages, and a Claude that says what it is given."""
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HARDWARE_SPLICER_AUTOSTART", "0")
    monkeypatch.setenv("HARDWARE_SPLICER_ALLOWANCE", "")
    cards = {R + "1": ("5V 水泵", "小型水泵 出水口 外徑 8mm 內徑 6mm"), R + "2": ("矽膠管 6mm", "長 1 米"), R + "3": ("塑膠盒", "透明")}
    monkeypatch.setattr(sc, "kept", lambda url, ask=True, **_: {"name": cards[url][0], "ntd": [10, 10], "variants": [], "says": cards[url][1], "pictures": [url + ".jpg"], "why": ""} if url in cards else None)

    def pictures(card, folder, most=8):
        from PIL import Image

        folder.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 200), "red").save(folder / "a.jpg")
        return [folder / "a.jpg"]
    monkeypatch.setattr(sc, "pictures", pictures)
    monkeypatch.setattr(sc, "cache_folder", lambda: tmp_path / "cards")
    desk = type("Desk", (), {})()
    desk.why, desk.said, desk.asked, desk.cards = "", SAID, [], cards
    monkeypatch.setattr(cd, "why_not", lambda: desk.why)

    def claude(model, timeout_s, **how):
        def turn(ws, prompt):
            desk.asked.append({"files": sorted(p.relative_to(ws).as_posix() for p in ws.rglob("*") if p.is_file()), "all": "\n".join(p.read_text() for p in ws.rglob("*.md")), "prompt": prompt, "tools": how["tools"]})
            cd.USED.get()({"seconds": 60, "read": 1000, "written": 100, "left_before": 80, "left_after": 78})
            return {"ok": True, "said": "Here it is:\n" + json.dumps(desk.said) if isinstance(desk.said, dict) else desk.said, "error": None}
        return turn
    monkeypatch.setattr(cd, "claude_designer", claude)
    desk.home = tmp_path / "design"
    papers(desk.home)
    desk.kept = tmp_path / "answer"
    return desk


def papers(home):
    home.mkdir(parents=True, exist_ok=True)
    (home / "parts.csv").write_text("name,qty,from,donor,price_ntd,link,note\n" + "\n".join(f'"{n}",1,buy,,10,{R}{i},' for i, n in enumerate(("Pump 5 V", "Hose 6 mm", "Box for the pump"), 1)) + '\n"Glue",1,buy,,5,,\n"Old plate",1,own,,,,\n')
    (home / "STEPS.md").write_text(STEPS)
    (home / "project.json").write_text(json.dumps({"goal": "Water my plant", "budget_ntd": 300, "open": [{"says": "Which plant"}], "reviews": [{"verdict": "somebody else's verdict", "path": "review.md"}]}))
    (home / "review.md").write_text("The verdict of somebody else")
    (home / "pictures").mkdir(exist_ok=True)
    (home / "pictures/wiring.png").write_bytes(b"a drawing")
    (home / "pump.h").write_text("#define PUMP 5")
    (home / "page.h").write_text("x" * 70_000)


def seen(**place):
    return {**SAID, "wrong": [{**SAID["wrong"][0], "seen": place, "part": place.pop("part", 1)}]}


def test_the_reader_gets_the_papers_and_the_pages_and_nothing_of_what_the_rules_or_others_said(desk):
    desk.cards[R + "1"] = ("12V 水泵", "出水口 外徑 8mm")  # which the rules see
    out = bc.check(desk.home, desk.kept)
    asked = desk.asked[0]
    assert asked["tools"] == "Read,Glob,Grep"
    assert {"about.md", "parts.md", "steps.md", "papers/STEPS.md", "papers/parts.csv", "pictures/01.jpg", "pictures/01/1.jpg"} <= set(asked["files"])
    assert "12V 水泵" in asked["all"] and "STEPS.md:4: Push the pump's 6 mm hose on." in asked["all"] and "Water my plant" in asked["all"] and "Which plant" in asked["all"]
    assert "papers/pump.h" in asked["files"] and "- page.h" in asked["all"]  # too large to copy, and told as there
    assert "asks for 5 V" not in asked["all"] and "WRONG" not in asked["all"] and "verdict" not in asked["all"]
    assert [f["by"] for f in out["wrong"]] == ["Claude"] and "asks for 5 V" in out["wrong"][0]["also"][0]


def test_an_answer_is_told_with_its_page_its_mend_and_what_nobody_could_check(desk):
    out = bc.check(desk.home, desk.kept)
    first = out["wrong"][0]
    assert (first["title"], first["where"], first["found_again"], first["instead"], first["costs_ntd"], first["sure"]) == ("The pump takes an 8 mm hose", {"says": "the shop page", "link": R + "1"}, True, "An 8 mm hose", 20, "certain")
    open_ = {u["what"]: u["why"] for u in out["not_checked"]}
    assert open_["Glue"] == "No shop page is named for it." and open_["Box for the pump"] == "no size on the page" and "The lid's weight" in open_ and "Hose 6 mm" not in open_
    assert len(out["may_fail"]) == 3 and out["read_by"] and out["took"] == {"seconds": 60, "read": 1000, "written": 100}


def test_a_line_the_reader_passed_over_is_not_a_line_that_fits(desk):
    desk.said = {**SAID, "parts": []}
    assert {"Hose 6 mm", "Box for the pump"} <= {u["what"] for u in bc.check(desk.home, desk.kept)["not_checked"] if u["why"] == "Claude said nothing about it."}


@pytest.mark.parametrize("place, says, again", [
    ({"on": "steps", "file": "STEPS.md", "line": 7, "words": "Glue the lid"}, "STEPS.md, line 7, under “Step 2: the lid”", True),
    ({"on": "steps", "file": "papers/STEPS.md", "line": None, "words": "Glue ... lid down."}, "STEPS.md", True),
    ({"on": "page", "words": "出水口 外徑 9mm"}, "the shop page", False),
    ({"on": "pictures", "file": "pictures/01.jpg", "words": "a barbed end"}, "the pictures on the shop page", True),
    ({"on": "papers", "file": "pictures/wiring.png", "words": "5 V on the pin"}, "a drawing of the design", True),
])
def test_a_place_is_looked_up(desk, place, says, again):
    desk.said = seen(**place)
    got = bc.check(desk.home, desk.kept)["wrong"][0]
    assert says in got["where"]["says"] and got["found_again"] is again and (again or got["sure"] == "likely")


@pytest.mark.parametrize("place", [{"on": "steps", "file": "NOPE.md", "words": "Glue"}, {"on": "pictures", "file": "pictures/44.jpg", "part": 44}, {"on": "page", "part": 4, "words": "glue"}, {"on": "pictures", "file": "../../etc/passwd", "part": 4}, {}])
def test_a_place_that_is_not_there_is_thrown_away_and_counted(desk, place):
    desk.said = seen(**place)
    out = bc.check(desk.home, desk.kept)
    assert not [f for f in out["wrong"] if f["by"] == "Claude"] and out["dropped"] == 1


def test_where_claude_and_a_rule_differ_both_are_told(desk):
    desk.cards[R + "2"] = ("矽膠管 12V", "x")
    (desk.home / "parts.csv").write_text((desk.home / "parts.csv").read_text().replace("Hose 6 mm", "Hose 5 V"))
    last = bc.check(desk.home, desk.kept)["wrong"][-1]
    assert last["by"] == "HS's rules" and last["claude_thinks"] == "same size"


@pytest.mark.parametrize("why, said, expect", [("Claude's five hours are under the floor", SAID, "under the floor"), ("", "I could not.", "not in a form HS can use")])
def test_without_a_reading_it_says_so_and_hands_over_what_to_read(desk, why, said, expect):
    desk.why, desk.said = why, said
    out = bc.check(desk.home, desk.kept)
    assert out["read_by"] is None and expect in out["why_not_read"] and expect in out["not_checked"][0]["why"] and set(out["reading"]) == {"parts", "joints", "order"}
    text = "\n".join(agent_job_cli.say_before(out))
    assert "ONLY HS'S RULES" in text and "not a pass" in text


def test_an_answer_grows_old_when_the_design_changes_and_not_by_itself(desk):
    bc.check(desk.home, desk.kept)
    assert bc.look(desk.kept, [desk.home])["changed"] is False
    (desk.home / "STEPS.md").write_text(STEPS + "\nMore.")
    assert bc.look(desk.kept, [desk.home])["changed"] is True


def test_a_check_cut_short_by_a_restart_is_not_under_way(desk):
    desk.kept.mkdir()
    (desk.kept / "going.json").write_text(json.dumps({"since": time.time(), "pid": __import__("os").getpid()}))
    got = bc.look(desk.kept, [desk.home])
    assert got["going"] is None and "Ask again" in got["failed"]


def test_the_app_checks_a_project_once_and_names_the_version_that_was_checked(desk, monkeypatch):
    monkeypatch.setattr(build_flow, "watch", lambda: None)
    first = kept(desk, "aaaaaaaaaaa1")
    second = kept(desk, "aaaaaaaaaaa2", after=first)
    app = FastAPI()
    app.include_router(create_builds_router())
    client = TestClient(app)
    assert client.get(f"/v1/builds/{first}/before-buying").json()["check"] is None
    hold = threading.Event()
    gather = bb.gather
    monkeypatch.setattr(bb, "gather", lambda *a, **k: (hold.wait(10), gather(*a, **k))[1])
    assert client.post(f"/v1/builds/{first}/before-buying").json()["going"]
    assert client.post(f"/v1/builds/{first}/before-buying").json()["going"]
    hold.set()
    end = time.time() + 20
    while (got := client.get(f"/v1/builds/{first}/before-buying").json())["going"] and time.time() < end:
        time.sleep(0.05)
    assert got["check"]["wrong"][0]["part"] == 1 and got["changed"] is False and got["failed"] is None and len(desk.asked) == 1
    other = client.get(f"/v1/builds/{second}/before-buying").json()
    assert other["check"] is None and other["older"]["id"] == first and other["older"]["wrong"] == 1
    assert not [f for f in builds.files(builds.root() / first) if "before_buying" in f["path"]]


def kept(desk, build_id, after=None):
    import os

    job = builds.root() / build_id
    papers(job / "design")
    os.close(builds.receipts().begin({"id": build_id, "kind": "build", "kept": True, "state": "done", "stage": "finished", "title": "Pump", "job_dir": str(job), "request": {"goal": "Water my plant", "have": []},
                                      "started_at": 1, "finished_at": 1, "result": None, "error": None, **({"after": after} if after else {})}))
    return build_id


def test_the_command_and_the_workshop_give_the_same_answer(desk, capsys):
    assert agent_job_cli.main(["before-buying", str(desk.home), "--read"]) in (0, 1)
    said = capsys.readouterr().out
    assert re.search(r"1\. The pump takes an 8 mm hose\n.*\n\s+seen: the shop page https", said) and "test: t" in said
    again = agent_job_mcp.call("hs_job_before_buying", {"folder": str(desk.home), "read": True})
    assert again["check"]["wrong"][0]["title"] == "The pump takes an 8 mm hose" and len(desk.asked) == 1  # nothing changed, so nothing is spent
    assert "reading" in agent_job_mcp.call("hs_job_before_buying", {"folder": str(desk.home)})
    assert "no folder" in agent_job_mcp.call("hs_job_before_buying", {"folder": "/nowhere"})["error"]


def test_an_empty_folder_is_refused_in_words(tmp_path, desk):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="no parts list"):
        bc.check(tmp_path / "empty", desk.kept)


def test_a_search_link_is_not_a_fault_but_a_part_nobody_has_seen(desk, monkeypatch):
    monkeypatch.setattr(bc.buy_reader.pe, "allowed", lambda: False)
    (desk.home / "parts.csv").write_text((desk.home / "parts.csv").read_text().replace(R + "2", "https://biggo.com.tw/s/hose"))
    out = bc.check(desk.home, desk.kept)
    assert len(out["wrong"]) == 1 and any("search or a list" in u["why"] for u in out["not_checked"] if u["what"] == "Hose 6 mm")
    assert "THE LINK IS A SEARCH" in desk.asked[0]["all"] and br._pages(dp.load(desk.home), []) 


def test_what_the_reader_noted_in_its_working_and_did_not_tell_is_not_lost(desk):
    desk.said = {**SAID, "joins": [{"what": "Hose on pump", "design": "6 mm", "real": "8 mm", "ok": "no"}, {"what": "Cable through gland", "design": "7 mm", "real": "4 mm", "ok": "no"}],
                 "things": [{"thing": "3 mm drill bit", "at": "STEPS.md 4", "from": "NOWHERE"}, {"thing": "Glue", "at": "STEPS.md 7", "from": "list 4"}], "amounts": "nonsense"}
    said = {u["what"]: u["why"] for u in bc.check(desk.home, desk.kept)["not_checked"]}
    assert "in no list" in said["3 mm drill bit"] and "7 mm; really 4 mm" in said["Cable through gland"] and "Hose on pump" not in said


def _searching(desk, monkeypatch, found, price=10):
    text = (desk.home / "parts.csv").read_text().replace(R + "2", "https://biggo.com.tw/s/%E7%9F%BD%E8%86%A0%E7%AE%A1%206mm/").replace('"Hose 6 mm",1,buy,,10', f'"Hose 6 mm",1,buy,,{price}')
    (desk.home / "parts.csv").write_text(text)
    asked = []
    monkeypatch.setattr(br.pe, "allowed", lambda: True)
    monkeypatch.setattr(br.pe, "search", lambda shop, words, most: asked.append(words) or [{"url": f"https://ruten.example/{i}", "name": n, "ntd": [ntd, ntd]} for i, (n, ntd) in enumerate(found)])
    out = bc.check(desk.home, desk.kept)
    assert asked == ["矽膠管 6mm"]
    return next(u["why"] for u in out["not_checked"] if u["what"] == "Hose 6 mm")


def test_what_a_shop_shows_for_a_search_is_not_given_to_the_reader(desk, monkeypatch):
    _searching(desk, monkeypatch, [("食品級 矽膠管 6mm 一米", 45)])
    assert "食品級" not in desk.asked[0]["all"] and "HS searched" not in desk.asked[0]["all"] and "THE LINK IS A SEARCH" in desk.asked[0]["all"]


def test_a_found_price_twice_the_listed_one_says_look_at_the_price(desk, monkeypatch):
    why = _searching(desk, monkeypatch, [("食品級 矽膠管 6mm 一米", 45), ("矽膠管 6mm", 20), ("水族箱", 900)])
    assert why.startswith("The link is a search") and "Look at the price: the list counts NT$10" in why and "NT$20" in why and "ruten.example/1" in why


@pytest.mark.parametrize("found", [[("矽膠管 6mm", 19), ("矽膠管 6mm 五米", 300)], [("水族箱 6mm", 900)], [("6mm 鑽頭", 90)], []])
def test_a_like_price_or_another_kind_of_thing_says_nothing(desk, monkeypatch, found):
    assert "Look at the price" not in _searching(desk, monkeypatch, found)


@pytest.mark.parametrize("link, words", [("https://biggo.com.tw/s/3M%20DP420", "3M DP420"), ("https://shop.example/find?q=brass+rod&page=2", "brass rod"), (R + "1", "")])
def test_the_words_of_a_search_link(link, words):
    assert br.searched(link) == words


@pytest.fixture
def photos(desk, monkeypatch, tmp_path):
    """The same design with a 3D model of two bodies, and a Claude that is asked twice: which picture, then the whole."""
    from PIL import Image

    from hardware_splicer import photo_match as pm

    (desk.home / "model.step").write_text("a model")
    solids = [{"name": n, "at": [0, 0, 0], "to": [9, 9, 9], "size": [9, 9, 9]} for n in ("Pump", "Lid_of_the_box")]
    monkeypatch.setattr(bb.design_solids, "longest", lambda models: (desk.home / "model.step", solids))
    monkeypatch.setattr(bc.engineering_toolbelt, "_native_function", lambda *a, **k: None)
    tri = np.array([[[0, 0, 0], [9, 0, 0], [0, 9, 0]]], float)
    monkeypatch.setattr(pm, "bodies", lambda glb: {"Pump": [(tri, np.ones(3))], "Lid_of_the_box": [(tri, np.ones(3))]})
    white = np.full((pm.SIDE, pm.SIDE, 3), 255, "uint8")

    def beside(pieces, picture, box=None):
        if box == [0, 0, 0, 0]:
            raise pm.NoMatch("the ground behind the part is not plain")
        return {"photo": white, "drawn": [white, white], "outline": [0.95, 0.9]}
    monkeypatch.setattr(pm, "beside", beside)
    desk.which = {"pairs": [{"part": 1, "bodies": ["Pump"], "picture": "pictures/01/1.jpg", "box": [0, 0, 1, 1]}, {"part": 3, "bodies": ["Lid of the box"], "picture": "pictures/03/1.jpg", "box": [0, 0, 0, 0]}], "none": []}
    whole = cd.claude_designer

    def claude(model, timeout_s, **how):
        def turn(ws, prompt):
            if prompt != pm.PROMPT:
                return whole(model, timeout_s, **how)(ws, prompt)
            desk.first = (ws / "parts.md").read_text()
            if isinstance(desk.which, Exception):
                raise desk.which
            cd.USED.get()({"seconds": 20, "read": 500, "written": 10})
            return {"ok": True, "said": json.dumps(desk.which), "error": None}
        return turn
    monkeypatch.setattr(cd, "claude_designer", claude)
    return desk


LOOKS = [{"n": 1, "angle": 2, "same": "no", "differs": [{"what": "The outlet is on the other side", "matters": "yes", "why": "Step 1 pushes the hose on there"}, {"what": "The body is black", "matters": "no", "why": ""}]}]


def test_each_part_stands_beside_its_photograph_and_what_differs_is_told(photos):
    photos.said = {**SAID, "looks": LOOKS}
    out = bc.check(photos.home, photos.kept)
    assert "1. Pump 5 V" in photos.first and "- Lid_of_the_box: 9.0 x 9.0 x 0.0 mm" in photos.first and "Old plate" not in photos.first
    asked = photos.asked[0]
    assert "beside/01.jpg" in asked["files"] and "Beside our 3D model: beside/01.jpg (2 angles; bodies Pump)" in asked["all"]
    pump, lid = out["looks"]
    assert (pump["same"], pump["picture"], [d["matters"] for d in pump["differs"]]) == ("no", "01-2.jpg", ["yes", "no"]) and (photos.kept / "beside/01-2.jpg").is_file()
    assert lid["same"] is None and "not plain" in lid["why"] and "picture" not in lid
    assert out["took"] == {"seconds": 80, "read": 1500, "written": 110}


@pytest.mark.parametrize("said, why", [([], "said nothing"), ([{"n": 1, "angle": None, "same": "yes", "differs": []}], "could not tell"), ([{"n": 1, "angle": 9, "same": "yes"}], "could not tell")])
def test_a_sheet_nobody_settled_is_never_the_same(photos, said, why):
    photos.said = {**SAID, "looks": said}
    first = bc.check(photos.home, photos.kept)["looks"][0]
    assert first["same"] is None and why in first["why"]


def test_a_finding_on_the_sheet_leads_to_it(photos):
    photos.said = {**seen(on="pictures", file="beside/01.jpg", words="the outlet is on the left"), "looks": LOOKS}
    assert "beside our 3D model" in bc.check(photos.home, photos.kept)["wrong"][0]["where"]["says"]


def test_without_photographs_the_rest_of_the_check_goes_on_and_says_so(photos):
    photos.which = RuntimeError("no room on the disk")
    out = bc.check(photos.home, photos.kept)
    assert out["read_by"] and out["looks"] == [] and "no room" in out["no_photos"] and out["wrong"]


def test_only_a_picture_the_answer_names_is_shown(photos, monkeypatch, tmp_path):
    photos.said = {**SAID, "looks": LOOKS}
    bc.check(photos.home, photos.kept)
    monkeypatch.setattr(bc, "_of_build", lambda state: (photos.home, photos.kept, []))
    assert bc.photo_of_build({}, "01-2.jpg").is_file()
    assert [bc.photo_of_build({}, n) for n in ("01-1.jpg", "../check.json", "check.json")] == [None] * 3
