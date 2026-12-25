"""Who may speak to the app: the person's own pages and programs on this machine, and no page of the web.

HS has no login, and an agent with a shell stands behind it. A page from anywhere can make the browser send requests here, and a page that lets its own
name point to 127.0.0.1 (DNS rebinding) would even pass for a page of HS. So every request says for whom it is (``Host``), and that must be this machine at the
port HS answers on, or a name set on purpose in HARDWARE_SPLICER_ALLOWED_HOSTS ("hs.example.org, box:8443"; a name without a port stands for any port).
Where a browser says who asks (``Origin``, ``Sec-Fetch-Site``), that must be HS's own page. Programs that send neither, such as an agent's tools, go on working.

What a design brings along is written by an agent. Where such a file could run as a page of this address, it is sent with everything switched off.
"""
from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlsplit

ENV = "HARDWARE_SPLICER_ALLOWED_HOSTS"
HERE = ("127.0.0.1", "localhost", "::1")
WRONG_HOST = f"HS answers at 127.0.0.1 or localhost only, or under a name set in {ENV}."
WRONG_PAGE = "HS takes this only from its own page, not from another website."
CAN_RUN = ("text/html", "image/svg+xml", "application/xhtml+xml", "text/xml", "application/xml")
STILL = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"


def split(host: str) -> tuple[str, int | None] | None:
    """("127.0.0.1", 8799) of "127.0.0.1:8799"; None for what is no host and port."""
    if not host or host != host.strip() or any(c in host for c in "/\\@?#, \t"):
        return None
    try:
        got = urlsplit(f"//{host}")
        return (got.hostname, got.port) if got.hostname else None
    except ValueError:
        return None


def named() -> set[tuple[str, int | None]]:
    """The names somebody set on purpose. Read each time, so that nothing has to be built anew for it."""
    return {got for n in os.environ.get(ENV, "").split(",") if (got := split(n.strip().lower()))}


def known(host: str, scheme: str, served: int | None) -> bool:
    got = split(host.lower())
    if got is None:
        return False
    usual = 443 if scheme in ("https", "wss") else 80
    name, port = got[0], got[1] or usual
    return name in HERE and port == (served or usual) or bool({(name, None), (name, port)} & named())


def refusal(scope: dict[str, Any]) -> str:
    """Why this request is not let in; empty when it is."""
    said: dict[bytes, list[str]] = {}
    for k, v in scope.get("headers") or []:
        said.setdefault(k.lower(), []).append(v.decode("latin-1"))
    server = scope.get("server") or (None, None)
    hosts = said.get(b"host", [])
    if len(hosts) != 1 or not known(hosts[0], scope.get("scheme") or "http", server[1]):
        return WRONG_HOST
    for origin in said.get(b"origin", []):
        page = urlsplit(origin) if origin.count("/") == 2 else None
        if page is None or page.scheme not in ("http", "https") or not known(page.netloc, page.scheme, server[1]):
            return WRONG_PAGE  # "null" too: a page that was switched off, or one that hides where it is from
    if "cross-site" in said.get(b"sec-fetch-site", []):
        # a link on another site may open HS's page, and nothing more: not its data, not in a frame, and nothing that changes something
        follows = scope.get("method") in ("GET", "HEAD") and said.get(b"sec-fetch-mode") == ["navigate"] and said.get(b"sec-fetch-dest") == ["document"]
        if not follows or str(scope.get("path") or "").startswith(("/v1/", "/api/")):
            return WRONG_PAGE
    return ""


class FrontDoor:
    """The outermost layer of the app; mounts, streams and web sockets are behind it too."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if why := refusal(scope):
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": 1008, "reason": why[:120]})
                return
            body = json.dumps({"detail": why}).encode()
            await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": b"" if scope.get("method") == "HEAD" else body})
            return
        data = str(scope.get("path") or "").startswith(("/v1/", "/api/"))

        async def out(message: dict[str, Any]) -> None:
            if data and message["type"] == "http.response.start":
                rows = list(message.get("headers") or [])
                have = {k.lower(): v for k, v in rows}
                kind = have.get(b"content-type", b"").split(b";")[0].strip().lower().decode("latin-1")
                if b"x-content-type-options" not in have:
                    rows.append((b"x-content-type-options", b"nosniff"))
                if kind in CAN_RUN and b"content-security-policy" not in have:
                    rows.append((b"content-security-policy", STILL.encode()))
                message = {**message, "headers": rows}
            await send(message)
        await self.app(scope, receive, out)
