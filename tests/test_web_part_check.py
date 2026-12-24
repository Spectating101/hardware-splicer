"""A page as a machine's panel: read, opened as a phone would, and pressed, with a stand-in for the machine."""
from __future__ import annotations

import pytest

from hardware_splicer import web_part_check as wp

PAGE = """<!doctype html><meta name="viewport" content="width=device-width"><style>button{min-height:60px;min-width:120px}</style>
<h1 id="s">waiting</h1><button id="go">Start</button><button id="halt">Stop</button><script src="panel.js"></script>"""
SCRIPT = """const s = document.getElementById("s"); let w, heard = 0;
function open() { w = new WebSocket("ws://" + location.host + "/ws"); w.onmessage = e => { heard = Date.now(); s.textContent = e.data; }; w.onclose = () => { s.textContent = "no link to the machine"; }; }
open(); go.onclick = () => w.send("start 5"); halt.onpointerdown = () => w.send("stop");
"""
MACHINE = {"path": "/ws", "says": [{"after_ms": 0, "send": "idle"}, {"when": r"^start (\d)", "send": "running $1"}, {"when": "^stop", "send": "stopped", "after_ms": 30}]}
needs_browser = pytest.mark.skipif(wp.playwright_dir() is None, reason="needs Node with Playwright")


@pytest.fixture
def app(tmp_path):
    (tmp_path / "index.html").write_text(PAGE)
    (tmp_path / "panel.js").write_text(SCRIPT)
    return tmp_path


def test_names_what_a_browser_keeps_for_secure_pages(app, monkeypatch):
    # MDN, "Features restricted to secure contexts", lists all of these; full screen and WebSocket are not on it.
    (app / "panel.js").write_text("// navigator.usb is only talked about here\nnavigator.mediaDevices.getUserMedia({audio: true}); navigator.wakeLock?.request('screen'); navigator.serial; document.body.requestFullscreen(); new WebSocket('ws://x');")
    assert set(wp.secure_only(app)) == {"microphone and camera", "screen wake lock", "Web Serial"}
    monkeypatch.setattr(wp, "playwright_dir", lambda: None)
    res = wp.check({"app": str(app), "needs_secure": ["microphone and camera"]})
    assert "microphone" in res["problems"][0] and len(res["warnings"]) == 2
    assert not wp.check({"app": str(app), "served_as": "https"})["warnings"]


def test_without_a_browser_it_is_not_a_pass(app, monkeypatch):
    monkeypatch.setattr(wp, "playwright_dir", lambda: None)
    res = wp.check({"app": str(app)})
    assert not res["ok"] and not res["tested"] and res["problems"][0].startswith("not tested")


@needs_browser
def test_a_panel_that_works(app):
    res = wp.check({"app": str(app), "partner": MACHINE, "steps": [
        {"says": "it hears the machine", "expect_text": "idle"}, {"says": "start", "tap": "#go", "expect_sent": "^start", "expect_text": "running 5"},
        {"says": "stop reaches the machine at once", "tap": "#halt", "expect_sent": "^stop$", "within_ms": 1000, "expect_text": "stopped"},
        {"says": "the person is told when the machine is gone", "partner": "away", "expect_text": "no link"}]})
    assert res["ok"], res["problems"]
    assert res["screens"][0]["secure_context"] is False
    assert res["screens"][0]["steps"][2]["after_ms"] < 1000


@needs_browser
def test_a_panel_that_does_not(app):
    (app / "index.html").write_text(PAGE.replace("min-height:60px", "min-height:20px;height:20px") + '<link rel="stylesheet" href="https://fonts.example/roboto.css"><div style="width:900px">.</div>')
    (app / "panel.js").write_text(SCRIPT.replace('halt.onpointerdown = () => w.send("stop")', 'halt.onclick = () => { throw Error("no such thing") }'))
    res = wp.check({"app": str(app), "partner": MACHINE, "steps": [{"says": "stop", "tap": "#halt", "expect_sent": "^stop$", "within_ms": 500}, {"says": "silence", "wait_ms": 100, "not_sent": "."}]})
    text = "\n".join(res["problems"])
    assert not res["ok"]
    assert "https://fonts.example/roboto.css" in text and "step failed: stop" in text and "no such thing" in text and "slides sideways" in text
    assert any("Stop" in w and "fingertip" in w for w in res["warnings"])


@needs_browser
def test_holding_a_button(app):
    (app / "panel.js").write_text('const w = new WebSocket("ws://" + location.host + "/ws"); let t; go.onpointerdown = () => { t = setInterval(() => w.send("hold"), 50); }; onpointerup = () => { clearInterval(t); w.send("let go"); };')
    res = wp.check({"app": str(app), "partner": {"path": "/ws", "says": []}, "steps": [{"tap": "#go", "hold_ms": 400, "expect_sent": "^let go"}, {"wait_ms": 200, "not_sent": "^hold"}]})
    assert res["ok"], res["problems"]
    assert 4 <= res["screens"][0]["sent"].count("hold") <= 9


@pytest.mark.parametrize("bad", [{"start": "other.html"}, {"served_as": "pigeon"}, {"needs_secure": ["telepathy"]}])
def test_refuses_a_page_that_is_not_there(app, bad):
    with pytest.raises(ValueError):
        wp.check({"app": str(app), **bad})


def test_the_tool_opens_pages_of_its_workspace_only(app, monkeypatch):
    from hardware_splicer import engineering_toolbelt as tb
    monkeypatch.setattr(wp, "playwright_dir", lambda: None)
    monkeypatch.setenv("HARDWARE_SPLICER_WORKSPACE", str(app))
    inside = tb._web_part({"app": ".", "picture": "/etc/x.png"}, None)
    assert inside["result"]["served_as"] == "device" and not inside["ok"]
    outside = tb._web_part({"app": "/etc", "start": "hostname"}, None)
    assert outside["problems"][0].startswith("no page to open")
