"""The two ways out of the walls of ``work_wall``, each a unix socket served by HS outside.

``Line`` is for the agent's own program: it passes encrypted connections through to public addresses, so that the program can reach its model and
read the web, and to nothing on this machine or in the house (HS's own app on 127.0.0.1 is such a thing).

``Reader`` is for the commands the agent runs: the web for reading. GET and HEAD go through, without cookies and without a login; anything that sends is
answered with a plain sentence. To see which it is, HS opens encrypted connections itself, with a certificate that only the inside of this wall
trusts and that lives as long as the session. ``http://hs.door/`` leads to HS (``work_door``), not to the web.
"""
from __future__ import annotations

import contextlib
import datetime
import http.client
import ipaddress
import json
import os
import select
import socket
import ssl
import threading
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from . import source_terms

PORTS = (80, 443)
DOOR = "hs.door"
READS = ("GET", "HEAD")
MOST_BODY = 2 * 1024 * 1024
_DROP = {"proxy-connection", "connection", "keep-alive", "cookie", "authorization", "proxy-authorization", "te", "upgrade", "transfer-encoding"}
_BACK_DROP = {"connection", "keep-alive", "transfer-encoding", "set-cookie", "alt-svc", "strict-transport-security"}


class Refused(Exception):
    pass


def public(host: str, port: int) -> tuple[int, Any]:
    """(family, address) of a host on the open internet. Everything on this machine and in the house is refused, whatever name it goes by."""
    if port not in PORTS:
        raise Refused(f"port {port} is closed here; only web pages can be read")
    if why := source_terms.barred(host):
        raise Refused(why)
    try:
        found = socket.getaddrinfo(host.strip("[]"), port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise Refused(f"there is no address for {host}") from None
    for family, _, _, _, at in found:
        ip = ipaddress.ip_address(at[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise Refused(f"{host} is on this machine or in the house, and closed to an agent")
    found.sort(key=lambda f: f[0] != socket.AF_INET)
    return found[0][0], found[0][4]


def _connect(host: str, port: int) -> socket.socket:
    family, at = public(host, port)
    s = socket.socket(family, socket.SOCK_STREAM)
    s.settimeout(30)
    try:
        s.connect(at)
    except BaseException:
        s.close()
        raise
    return s


class _Served:
    """A unix socket, one thread a connection, until it is closed."""

    def __init__(self, at: Path):
        self.at = at
        at.unlink(missing_ok=True)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(at))
        os.chmod(at, 0o600)
        self.sock.listen(64)
        self.open = True
        threading.Thread(target=self._loop, daemon=True, name=f"hs-{type(self).__name__.lower()}").start()

    def _loop(self) -> None:
        while self.open:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn: socket.socket) -> None:
        with contextlib.suppress(OSError, ssl.SSLError, ValueError), conn:
            conn.settimeout(120)
            self.serve(conn)

    def serve(self, conn: socket.socket) -> None:
        raise NotImplementedError

    def close(self) -> None:
        self.open = False
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()
        self.at.unlink(missing_ok=True)


def _head(conn: socket.socket) -> tuple[str, str, list[tuple[str, str]], bytes]:
    """(method, target, headers, what already came of the body)."""
    data = b""
    while b"\r\n\r\n" not in data:
        more = conn.recv(65536)
        if not more:
            raise ValueError("closed")
        data += more
        if len(data) > 256 * 1024:
            raise ValueError("too much")
    top, rest = data.split(b"\r\n\r\n", 1)
    first, *lines = top.decode("latin-1").split("\r\n")
    method, target, _ = first.split(" ", 2)
    return method.upper(), target, [(k.strip(), v.strip()) for k, _, v in (line.partition(":") for line in lines)], rest


def _say(conn: socket.socket, status: int, body: bytes | str, kind: str = "text/plain; charset=utf-8", reason: str = "") -> None:
    body = body.encode() if isinstance(body, str) else body
    conn.sendall(f"HTTP/1.1 {status} {reason or http.client.responses.get(status, 'Answer')}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)


def _host(target: str, port: int) -> tuple[str, int]:
    host, _, p = target.rpartition(":")
    return (host, int(p)) if host and p.isdigit() else (target, port)


class Line(_Served):
    def serve(self, conn: socket.socket) -> None:
        method, target, _, _ = _head(conn)
        if method != "CONNECT":
            return _say(conn, 403, "HS: only encrypted connections go through here.\n")
        try:
            out = _connect(*_host(target, 443))
        except Refused as exc:
            return _say(conn, 403, f"HS: {exc}.\n")
        except OSError:
            return _say(conn, 502, "HS: that address did not answer.\n")
        with out:
            conn.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            conn.settimeout(None)
            out.settimeout(None)
            while True:
                able, _, _ = select.select([conn, out], [], [], 900)
                if not able:
                    return
                for s in able:
                    data = s.recv(65536)
                    if not data:
                        return
                    (out if s is conn else conn).sendall(data)


class Authority:
    """A certificate maker for one session. Its key is never written down; only its certificate goes inside the wall."""

    def __init__(self) -> None:
        from cryptography import x509
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        self.key = ec.generate_private_key(ec.SECP256R1())
        self.name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HS reading room, this session only")])
        self.cert = self._sign(self.name, self.key.public_key(), [(x509.BasicConstraints(ca=True, path_length=0), True),
                               (x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), True)])
        self.leaf = ec.generate_private_key(ec.SECP256R1())
        self.made: dict[str, ssl.SSLContext] = {}
        self.lock = threading.Lock()

    def _sign(self, subject: Any, public_key: Any, extra: list[tuple[Any, bool]]) -> Any:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes

        now = datetime.datetime.now(datetime.timezone.utc)
        made = (x509.CertificateBuilder().subject_name(subject).issuer_name(self.name).public_key(public_key).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self.key.public_key()), False))
        for ext, critical in extra:
            made = made.add_extension(ext, critical)
        return made.sign(self.key, hashes.SHA256())

    def write(self, at: Path) -> None:
        """The system's own certificates and this one."""
        from cryptography.hazmat.primitives.serialization import Encoding

        system = Path(ssl.get_default_verify_paths().cafile or "/etc/ssl/certs/ca-certificates.crt")
        at.write_bytes((system.read_bytes() if system.is_file() else b"") + b"\n" + self.cert.public_bytes(Encoding.PEM))

    def context(self, host: str) -> ssl.SSLContext:
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

        with self.lock:
            if host in self.made:
                return self.made[host]
            try:
                alt: Any = x509.IPAddress(ipaddress.ip_address(host.strip("[]")))
            except ValueError:
                alt = x509.DNSName(host)
            cert = self._sign(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host[:60])]), self.leaf.public_key(),
                              [(x509.SubjectAlternativeName([alt]), False), (x509.BasicConstraints(ca=False, path_length=None), True), (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)])
            fd = os.memfd_create("hs-leaf")  # the ssl module takes a file only; this one is in memory
            with os.fdopen(fd, "wb") as fh:
                fh.write(self.leaf.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) + cert.public_bytes(Encoding.PEM))
                fh.flush()
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(f"/proc/self/fd/{fd}")
            self.made[host] = ctx
            return ctx


class Reader(_Served):
    def __init__(self, at: Path, door: Callable[[str, str, bytes], tuple[int, Any]] | None = None, seen: Callable[[str, int], None] | None = None):
        self.authority, self.door, self.seen = Authority(), door, seen
        super().__init__(at)

    def serve(self, conn: socket.socket) -> None:
        method, target, headers, rest = _head(conn)
        if method != "CONNECT":
            u = urlsplit(target)
            return self._pass(conn, method, "http", u.hostname or "", u.port or 80, (u.path or "/") + (f"?{u.query}" if u.query else ""), headers, rest)
        host, port = _host(target, 443)
        try:
            public(host, port)
        except Refused as exc:
            return _say(conn, 403, f"HS: {exc}.\n")
        conn.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        with self.authority.context(host).wrap_socket(conn, server_side=True) as inside:
            method, target, headers, rest = _head(inside)
            self._pass(inside, method, "https", host, port, target, headers, rest)
            with contextlib.suppress(OSError, ssl.SSLError):
                inside.unwrap()

    def _body(self, conn: socket.socket, headers: list[tuple[str, str]], rest: bytes) -> bytes:
        size = next((int(v) for k, v in headers if k.lower() == "content-length" and v.isdigit()), None)
        if size is None:  # git sends its larger questions in pieces
            if not any(k.lower() == "transfer-encoding" and "chunked" in v.lower() for k, v in headers):
                return b""
            raw, out = rest, b""
            while True:
                while b"\r\n" not in raw:
                    raw += conn.recv(65536)
                n, raw = raw.split(b"\r\n", 1)
                size = int(n.split(b";")[0], 16)
                while len(raw) < size + 2:
                    raw += conn.recv(65536)
                if not size:
                    return out
                out, raw = out + raw[:size], raw[size + 2:]
                if len(out) > MOST_BODY:
                    raise ValueError("too much")
        if size > MOST_BODY:
            raise ValueError("too much")
        if size and any(k.lower() == "expect" for k, v in headers):
            conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
        while len(rest) < size:
            more = conn.recv(65536)
            if not more:
                raise ValueError("closed")
            rest += more
        return rest

    def _pass(self, conn: socket.socket, method: str, scheme: str, host: str, port: int, path: str, headers: list[tuple[str, str]], rest: bytes) -> None:
        if host == DOOR:
            if self.door is None:
                return _say(conn, 404, "HS: nobody is at the door.\n")
            try:
                status, body = self.door(method, path, self._body(conn, headers, rest))
            except Exception as exc:  # noqa: BLE001 - whatever went wrong is told to the one who asked
                status, body = 500, {"error": f"HS could not do that: {str(exc)[:300]}"}
            return _say(conn, status, json.dumps(body, ensure_ascii=False) + "\n", "application/json")
        url = f"{scheme}://{host}{path}"
        fetches = method == "POST" and scheme == "https" and urlsplit(path).path.endswith("/git-upload-pack")  # how git reads a repository
        if method not in READS and not fetches:
            if self.seen:
                self.seen(url, 405)
            return _say(conn, 405, f"HS: the web is for reading here. {method} would send something to {host}, and nothing is sent, ordered, published or logged in to from a project.\n")
        body = self._body(conn, headers, rest) if fetches else b""
        out: http.client.HTTPConnection | None = None
        try:
            sock = _connect(host, port)
            if scheme == "https":
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host.strip("[]"))
            sock.settimeout(60)
            out = http.client.HTTPConnection(host, port)
            out.sock = sock
            out.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in headers:
                if k.lower() not in _DROP | {"content-length", "expect"}:
                    out.putheader(k, v)
            if fetches:
                out.putheader("Content-Length", str(len(body)))
            out.putheader("Connection", "close")
            out.endheaders(body or None)
            got = out.getresponse()
        except Refused as exc:
            return _say(conn, 403, f"HS: {exc}.\n")
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            if out:
                out.close()
            return _say(conn, 502, f"HS: {host} did not answer ({type(exc).__name__}).\n")
        try:
            if self.seen:
                self.seen(url, got.status)
            lines = [f"HTTP/1.1 {got.status} {got.reason or 'Answer'}", *(f"{k}: {v}" for k, v in got.getheaders() if k.lower() not in _BACK_DROP), "Connection: close"]
            conn.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1", "replace"))
            while method != "HEAD" and (data := got.read(65536)):
                conn.sendall(data)
        finally:
            out.close()
