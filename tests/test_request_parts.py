"""From the words of a request to the parts of the old devices: used, stays, out, open, or not said; never more than the words give."""
import json

import pytest

from hardware_splicer import builds, idea_reader, request_parts, splice_joins, splice_record

PHONE, LAPTOP = "Xiaomi 11 Lite 5G", "ThinkPad T440"
CAMERAS = "rear_cameras front_camera"


def said(goal, *have):
    """{state: modules} of the first device, "not said" being what no row speaks of."""
    rows = [h if isinstance(h, tuple) else (h, "") for h in have]
    got = request_parts.read(builds.owned_things([{"name": n, "condition": c} for n, c in rows], goal), goal)
    for d in got:
        assert all(m["says"] and m["by"] and (m.get("quote") or m["state"] == "stays") for m in d["modules"])
    return [{s: {m["module"] for m in d["modules"] if m["state"] == s} for s in request_parts.STATES} for d in got]


@pytest.mark.parametrize("goal, have, want", [
    ("run the phone without its battery, 4.0 V up to 3 A, the right resistors on the small pins, a fuse, a switch, a light, NT$600", ("dead " + PHONE, "12 V 3 A adapter"), {"used": "main_board display", "out": "battery"}),
    ("Turn my old phone into a security camera that watches the front door.", (("Samsung Galaxy S8", "cracked screen"),), {"used": "rear_cameras", "stays": "main_board", "open": "display"}),
    ("Take the motor and gearbox out of my drill and turn a small rotisserie with them.", (("Bosch cordless drill", "battery is dead"),), {"used": "motor gearbox"}),
    ("Make a home server from my laptop, with the lid closed and no battery.", ("Dell Latitude E7440",), {"used": "main_board", "out": "battery_pack"}),
    ("I want a camera slider. Use the carriage rail and its motor from the printer.", (("Epson inkjet printer", "ink heads clogged"),), {"used": "carriage_axis"}),
    ("A lamp for my desk that shows the time on a small screen. I have an old phone too but it can stay in the drawer.", ("old Android phone",), {}),
    ("An outdoor light that runs from my Makita battery and stops before the battery is empty.", ("Makita 18V tool battery",), {"used": "pack"}),
    ("Give my 3D printer Wi-Fi with the old router, without its case.", ("TP-Link Archer C7",), {"out": "case"}),
    ("Take the battery out of the phone and power it from a plug.", (PHONE,), {"used": "main_board display", "out": "battery"}),
    ("Replace the phone's battery with a plug-in supply so it can run all year as a weather display.", (PHONE,), {"used": "main_board display", "replaced": "battery"}),
    ("Build a small Bluetooth speaker from the laptop speakers and the laptop battery.", (("Dell Latitude E7440", "screen smashed"),), {"used": "speakers battery_pack", "open": "screen"}),
    ("I need a tester for phone batteries: it charges a battery to 80 % and shows the voltage.", ("Android phone",), {}),
    ("Use my old laptop as a digital photo frame. The keyboard is broken anyway, and I don't want the fan noise.", (LAPTOP,), {"used": "screen", "open": "keyboard"}),
    ("用舊手機的螢幕做一個時鐘，不要電池，相機也拆掉", ("小米 11 Lite 5G",), {"used": "display", "stays": "main_board", "out": f"battery {CAMERAS}"}),
    ("把電鑽的馬達拆下來做一台小風扇", (("牧田充電電鑽", "電池壞了"),), {"used": "motor"}),
    ("讓這支手機不用電池也能開機，用 12 V 變壓器供電", ("小米 11 Lite 5G", "12 V 變壓器"), {"used": "main_board display", "out": "battery"}),
    ("我想把舊筆電改成家裡的伺服器，螢幕拿掉，電池留著防停電", ("ThinkPad T480",), {"used": "main_board battery_pack", "out": "screen"}),
    ("用印表機的滑軌和馬達做窗簾開關", ("Epson 噴墨印表機",), {"open": "carriage_axis scanner_axis paper_feed"}),
    ("我有一台壞掉的筆電，想用它的電池和充電器做一個不斷電系統", (("ThinkPad T480", "主機板壞了"),), {"used": "battery_pack charger", "open": "main_board"}),
    ("用舊路由器控制陽台的燈，不要用原本的外殼", ("路由器",), {"out": "case"}),
    ("做一個手機支架，充電時有風扇散熱", ("小米手機",), {})])
def test_the_parts_a_request_speaks_of(goal, have, want):
    got = said(goal, *have)[0]
    assert {k: v for k, v in got.items() if v} == {k: set(v.split()) for k, v in want.items()}


def test_two_phones_spoken_of_together_are_both_meant_and_two_of_three_are_not():
    goal = "Two phones become one folding computer: keep both screens and both batteries, throw away the cameras."
    for got in said(goal, ("Android phone", "works"), ("Android phone", "cracked back")):
        assert got["used"] == {"display", "main_board", "battery"} and got["out"] == set(CAMERAS.split())
    assert not any(got["used"] for got in said("Two phones become the two screens.", ("Android phone", "a"), ("Android phone", "b"), ("Android phone", "c")))


def test_the_rest_can_go_leaves_out_what_is_not_named():
    got = said("Use the laptop's screen as a second monitor for my PC. The rest can go.", LAPTOP)[0]
    assert got["used"] == {"screen"} and "keyboard" in got["out"] and "main_board" in got["out"]


def test_what_a_model_answers_counts_only_with_a_module_of_the_map_and_the_persons_words():
    goal = "Make something to watch the birds with the old phone."
    owned = builds.owned_things([{"name": PHONE, "condition": ""}], goal)
    rows = [{"id": "own-1", "module": "rear_cameras", "state": "used", "quote": "to watch the birds"}, {"id": "own-1", "module": "battery", "state": "out", "quote": "it must be light"},
            {"id": "own-1", "module": "telescope", "state": "used", "quote": "to watch the birds"}, {"id": "own-2", "module": "display", "state": "used", "quote": "old phone"}, "nonsense"]
    kept = request_parts.held(rows, owned, goal)
    assert [r["module"] for r in kept] == ["rear_cameras"]
    got = {m["module"]: m for m in request_parts.read(owned, goal, None, kept)[0]["modules"]}
    assert got["rear_cameras"]["by"] == "reading" and got["main_board"]["state"] == "stays" and "battery" not in got


def test_a_rule_is_not_overruled_by_a_model():
    goal = "Run the phone without its battery."
    owned = builds.owned_things([{"name": PHONE, "condition": ""}], goal)
    got = request_parts.read(owned, goal, None, [{"id": "own-1", "module": "battery", "state": "used", "quote": "its battery"}])[0]["modules"]
    assert next(m for m in got if m["module"] == "battery")["state"] == "out"


def test_the_reading_of_the_request_is_asked_in_the_same_call_only_where_parts_are_open():
    seen = []
    reply = json.dumps({"title": "t", "understood": "u", "verdict": "as_asked", "lines": [{"en": "It runs.", "says": "It runs."}], "inside": [{"id": "own-1"}]})
    goal = "Make something nice out of it"
    asks = request_parts.question(builds.owned_things([{"name": PHONE, "condition": ""}], goal), goal)
    assert idea_reader.read(goal, PHONE, inside=asks, ask=lambda p: seen.append(p) or reply)["inside"] == [{"id": "own-1"}]
    assert '"inside": [{"id"' in seen[0] and "rear_cameras (Rear cameras)" in seen[0]
    assert "inside" not in idea_reader.read(goal, "", ask=lambda p: seen.append(p) or reply) and '"inside"' not in seen[1]


def test_the_request_reaches_the_joins_at_once():
    got = builds.reading("run the phone without its battery, 4.0 V up to 3 A", ["dead " + PHONE, "12 V 3 A adapter"])
    power = next(n for n in got["joins"]["needs"] if n["what"] == "power" and n["module"] == "main_board")
    adapter = next(s for s in power["sources"] if s["name"] == "12 V 3 A adapter")
    assert adapter["state"] == "refused" and "Step-down" in adapter["missing"]["name"]


def test_a_dead_battery_is_no_supply():
    got = builds.reading("Use my old laptop as a digital photo frame.", [{"name": LAPTOP, "condition": "dead battery"}, {"name": PHONE, "condition": "dead battery"}])
    assert not any("attery" in s["name"] for n in got["joins"]["needs"] for s in n["sources"])


def test_what_a_person_changed_stays_and_what_hs_said_before_goes(tmp_path):
    row = lambda module, state: {"module": module, "state": state, "says": "x", "by": "rule"}  # noqa: E731
    record = lambda *rows: {"by": request_parts.BY, "devices": [{"name": "p", "id": "own-1", "map": "m", "modules": list(rows)}]}  # noqa: E731
    states = lambda got: {m["module"]: m.get("state") for m in got["devices"][0]["modules"]}  # noqa: E731
    splice_record.fill(tmp_path, record(row("a", "used"), row("b", "used"), row("c", "used")))
    now = splice_record.load(tmp_path)
    now["devices"][0]["modules"][0]["state"] = "out"
    del now["devices"][0]["modules"][2]["state"]  # held at "not said"
    now["made"] = [{"name": "bracket"}]
    splice_record.save(tmp_path, now)
    got = splice_record.fill(tmp_path, record(row("a", "used"), row("c", "out"), row("d", "used")))
    assert states(got) == {"a": "out", "c": None, "d": "used"} and got["made"] == [{"name": "bracket"}]


def test_a_build_says_its_parts_before_and_after_the_request_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_STATE_DIR", str(tmp_path))
    goal, seen = "Make something to watch the birds with the old phone, no battery.", {}

    def idea_of(goal, have):
        job = next(p for p in builds.root().iterdir() if p.name != "receipts")
        seen["before"] = {m["module"]: m["state"] for m in splice_record.load(job)["devices"][0]["modules"]}
        seen["asked"] = request_parts.ASKED.get()
        return {"ran": True, "lines": [{"id": "a1", "en": "x", "says": "x", "from": "assumed"}], "questions": [{"id": "q1", "ask": "?", "suggest": "y", "en": "y", "options": []}],
                "inside": [{"id": "own-1", "module": "rear_cameras", "state": "used", "quote": "watch the birds"}]}
    state = builds.start({"goal": goal, "have": [PHONE]}, idea_of=idea_of, reader=lambda t: {"ran": False}, wait=True)
    assert seen["before"] == {"battery": "out"} and "rear_cameras" in seen["asked"] and "inside" not in state["idea"]
    got = {m["module"]: m["state"] for m in splice_record.load(builds.Path(state["job_dir"]))["devices"][0]["modules"]}
    assert got == {"battery": "out", "rear_cameras": "used", "main_board": "stays"}
    assert splice_joins.look(splice_record.load(builds.Path(state["job_dir"])))["needs"]
