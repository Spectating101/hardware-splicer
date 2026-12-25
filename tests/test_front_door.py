"""No page of the web speaks to the app, on any route it has. The routes are walked, not listed, so a new one is tested the day it is added."""
from __future__ import annotations

import asyncio
import json
import re

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient
from starlette.routing import Mount

from hardware_splicer import front_door, route_table
from hardware_splicer.product_api import create_product_app
from hardware_splicer.project_store import ProjectStore

PORT = 8799
OWN = f"http://127.0.0.1:{PORT}"
EVIL = "https://evil.example"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_product_app(ProjectStore(tmp_path_factory.mktemp("projects")))


@pytest.fixture(autouse=True)
def no_names(monkeypatch):
    monkeypatch.delenv(front_door.ENV, raising=False)


def routes(app):
    """(method, path) of everything the app answers to, with something in the place of each {name}."""
    for r in route_table.every(app):
        path = re.sub(r"\{[^}]*\}", "a", r.path)
        if isinstance(getattr(r, "original_route", r), Mount):
            yield "GET", f"{path}/index.html"
        for method in getattr(r, "methods", None) or ():
            yield method, path


def ask(app, method, path, *, server=("127.0.0.1", PORT), scheme="http", **headers):
    """(status, answer, whether the request came through to the app itself). The app is never run: a stand-in behind the door says so."""
    through = []

    async def inner(scope, receive, send):
        through.append(scope["path"])
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})
    sent = []

    async def go():
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)
        rows = [(k.replace("_", "-").encode(), v.encode()) for k, v in {"host": f"127.0.0.1:{PORT}", **headers}.items() if v is not None]
        await front_door.FrontDoor(inner)({"type": "http", "method": method, "path": path, "scheme": scheme, "server": server, "headers": rows}, receive, send)
    asyncio.run(go())
    return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:]), bool(through)


def test_the_door_stands_before_everything_the_app_has(app):
    assert app.user_middleware[0].cls is front_door.FrontDoor
    walked = set(routes(app))
    assert ("POST", "/v1/builds/a/session/say") in walked and ("GET", "/v1/builds/a/session/stream") in walked


def test_the_walk_misses_no_route_the_app_tells_of(app):
    told = {(method.upper(), re.sub(r"\{[^}]*\}", "a", path)) for path, ways in app.openapi()["paths"].items() for method in ways if method in ("get", "put", "post", "delete", "patch", "head", "options", "trace")}
    walked = set(routes(app))
    assert len(told) > 300 and not told - walked, sorted(told - walked)[:10]


def test_a_foreign_name_or_page_is_refused_by_the_real_app_on_every_route(app):
    web = TestClient(app, base_url=OWN)  # not entered: nothing is started
    for method, path in routes(app):
        got = web.request(method, path, headers={"Host": "evil.example"})
        assert got.status_code == 403, (method, path)
        assert method == "HEAD" or got.json() == {"detail": front_door.WRONG_HOST}
        for said in ({"Origin": EVIL}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
            if method not in ("GET", "HEAD") or path.endswith(("/stream", "/events")) or "Origin" in said:
                assert web.request(method, path, headers=said).status_code == 403, (method, path, said)


def test_ones_own_page_and_programs_without_a_page_come_through_on_every_route(app):
    for method, path in routes(app):
        assert ask(app, method, path)[2], (method, path)
        assert ask(app, method, path, origin=OWN, sec_fetch_site="same-origin")[2], (method, path)


@pytest.mark.parametrize("host", ["evil.example", f"evil.example:{PORT}", "127.0.0.1", "127.0.0.1:1", f"127.0.0.1.evil.example:{PORT}", f"evil.example@127.0.0.1:{PORT}", f"127.0.0.1:{PORT}@evil.example",
                                  f"localhost.:{PORT}", f"0.0.0.0:{PORT}", f"192.168.1.5:{PORT}", "", "127.0.0.1:abc", f"127.0.0.1:{PORT}/x", "testserver", None])
def test_only_this_machine_at_the_port_that_is_served(host):
    status, body, through = ask(None, "GET", "/", host=host)
    assert status == 403 and not through and json.loads(body)["detail"] == front_door.WRONG_HOST


@pytest.mark.parametrize("host", [f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"LOCALHOST:{PORT}", f"[::1]:{PORT}"])
def test_the_three_names_of_this_machine(host):
    assert ask(None, "POST", "/v1/x", host=host)[2] and ask(None, "POST", "/v1/x", host=host, origin=f"http://{host}")[2]
    assert ask(None, "GET", "/", server=("127.0.0.1", 80), host=host.rsplit(":", 1)[0])[2]


def test_two_hosts_are_none():
    door = {"type": "http", "method": "GET", "path": "/", "scheme": "http", "server": ("127.0.0.1", PORT)}
    assert front_door.refusal({**door, "headers": [(b"host", f"127.0.0.1:{PORT}".encode()), (b"host", b"evil.example")]}) == front_door.WRONG_HOST
    assert front_door.refusal({**door, "headers": [(b"host", f"127.0.0.1:{PORT}".encode()), (b"origin", OWN.encode()), (b"origin", EVIL.encode())]}) == front_door.WRONG_PAGE


def test_a_name_counts_only_when_it_was_set_on_purpose(monkeypatch):
    monkeypatch.setenv(front_door.ENV, "HS.example.org, box:8443")
    assert ask(None, "POST", "/v1/x", host="hs.example.org", origin="https://hs.example.org")[2] and ask(None, "GET", "/", host="box:8443")[2]
    assert not ask(None, "GET", "/", host="box")[2] and not ask(None, "GET", "/", host="other.example.org")[2] and not ask(None, "POST", "/v1/x", host="hs.example.org", origin=EVIL)[2]


@pytest.mark.parametrize("origin", [EVIL, "null", "", "http://127.0.0.1:3000", f"https://127.0.0.1:{PORT}.evil.example", f"ftp://127.0.0.1:{PORT}", f"{OWN}/x", "file://", "chrome-extension://abc"])
def test_another_page_changes_nothing_even_one_on_this_machine(origin):
    for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        status, body, through = ask(None, method, "/v1/builds/a/session/say", origin=origin)
        assert status == 403 and not through and json.loads(body)["detail"] == front_door.WRONG_PAGE


def test_a_link_from_elsewhere_opens_the_page_and_no_more():
    link = {"sec_fetch_site": "cross-site", "sec_fetch_mode": "navigate", "sec_fetch_dest": "document"}
    assert ask(None, "GET", "/", **link)[2]
    assert not ask(None, "POST", "/", **link)[2] and not ask(None, "GET", "/v1/builds/a/session/stream", **link)[2]
    assert not ask(None, "GET", "/", **{**link, "sec_fetch_dest": "iframe"})[2]  # a page laid invisibly over another one
    assert not ask(None, "GET", "/v1/builds", sec_fetch_site="cross-site", sec_fetch_mode="no-cors", sec_fetch_dest="script")[2]


def test_a_web_socket_goes_through_the_same_door():
    sent = []

    async def go():
        async def receive():
            return {"type": "websocket.connect"}

        async def send(message):
            sent.append(message)
        await front_door.FrontDoor(None)({"type": "websocket", "path": "/ws", "scheme": "ws", "server": ("127.0.0.1", PORT), "headers": [(b"host", f"127.0.0.1:{PORT}".encode()), (b"origin", EVIL.encode())]}, receive, send)
    asyncio.run(go())
    assert sent == [{"type": "websocket.close", "code": 1008, "reason": front_door.WRONG_PAGE}]


def test_what_a_design_brings_along_does_not_run_as_a_page_of_hs():
    app = FastAPI()
    app.add_middleware(front_door.FrontDoor)
    app.get("/v1/page")(lambda: HTMLResponse("<script>1</script>"))
    app.get("/v1/drawing")(lambda: Response("<svg/>", media_type="image/svg+xml"))
    app.get("/v1/viewer")(lambda: HTMLResponse("x", headers={"Content-Security-Policy": "sandbox allow-scripts"}))
    app.get("/v1/data")(lambda: {"a": 1})
    app.get("/")(lambda: HTMLResponse("HS itself"))
    web = TestClient(app, base_url=OWN)
    for path in ("/v1/page", "/v1/drawing"):
        got = web.get(path).headers
        assert got["content-security-policy"].startswith("sandbox;") and "script" not in got["content-security-policy"] and got["x-content-type-options"] == "nosniff"
    assert web.get("/v1/viewer").headers["content-security-policy"] == "sandbox allow-scripts"  # a page that was thought about keeps its own, which never says allow-same-origin
    assert "content-security-policy" not in web.get("/v1/data").headers and web.get("/v1/data").headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in web.get("/").headers


def test_files_are_given_out_only_where_the_door_makes_them_harmless(app):
    outside = {p for _, p in routes(app) if not p.startswith(("/v1/", "/api/"))}
    assert outside <= {"/", "/health", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/a", "/assets/index.html", "/solidcraft/index.html"}, outside
