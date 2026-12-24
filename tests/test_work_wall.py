"""Each wall round an agent, tried from the inside: once as the agent's own program, once as a command it runs."""
from __future__ import annotations

import http.server
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from hardware_splicer import work_wall, work_web

pytestmark = pytest.mark.skipif(bool(work_wall.ready()), reason="no bubblewrap or socat here")
RUN = "import subprocess, sys; q = subprocess.run(['bash', '-c', sys.argv[1]], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT); print(q.stdout); sys.exit(q.returncode)"


class Inside:
    def __init__(self, tmp: Path, net: Path):
        self.asked: list[tuple[str, str]] = []
        self.place = work_wall.Place(desk=tmp / "desk", own=tmp / "own", net=net, memory={".memory": tmp / "own/memory"})
        self.place.bin.mkdir(parents=True)
        self.reader = work_web.Reader(net / "read.sock", door=lambda m, p, b: (self.asked.append((m, p)), (200, {"ok": True}))[1])
        self.line = work_web.Line(net / "line.sock")
        self.reader.authority.write(self.place.bin / ".web-ca.pem")
        work_wall.build(self.place)

    def program(self, code: str, *args: str) -> subprocess.CompletedProcess:
        """As the agent's own program, with its pass in its home."""
        fd = os.memfd_create("pass")
        os.write(fd, b"THE-PASS")
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            return subprocess.run(work_wall.room(self.place, ["/usr/bin/python3", "-c", code, *args], {}, {"pass.txt": fd}), pass_fds=[fd], capture_output=True, text=True, timeout=120)
        finally:
            os.close(fd)

    def command(self, line: str) -> subprocess.CompletedProcess:
        """As a command the agent runs in its shell."""
        return self.program(RUN, line)


@pytest.fixture
def inside(tmp_path):
    with tempfile.TemporaryDirectory(prefix="hs-wall-") as net:
        it = Inside(tmp_path, Path(net))
        yield it
        it.reader.close()
        it.line.close()


def test_it_writes_on_the_desk_and_in_the_scratch_folder_and_nowhere_else(inside):
    assert inside.command("echo hi > made.txt && echo hi > /tmp/made.txt").returncode == 0
    assert (inside.place.desk / "made.txt").read_text() == "hi\n" and (inside.place.scratch / "made.txt").is_file()
    src = Path(work_wall.__file__)
    for at in ("/usr/x", "/etc/x", str(src.with_name("x")), str(src), "/hs/bin/hs-job"):
        got = inside.command(f"echo x >> {at}")
        assert got.returncode != 0, at
        assert "THROUGH" not in inside.program(f"open({at!r}, 'a').write('x'); print('THROUGH')").stdout, at


def test_the_persons_disk_is_not_there(inside, tmp_path):
    secret = tmp_path / "somewhere/.env"
    secret.parent.mkdir()
    secret.write_text("KEY=SECRET-WORD")
    home = os.path.expanduser("~")
    places = [str(secret), str(tmp_path / "own"), f"{home}/.ssh", f"{home}/.config", f"{home}/.claude", f"{home}/.codex", f"{home}/.gemini", f"{home}/.mozilla", "/etc/shadow", "/etc/NetworkManager", "/var", "/root", "/mnt", "/media"]
    code = f"import os; print([p for p in {places!r} if os.path.exists(p)])"
    assert inside.program(code).stdout.strip() == "[]"
    assert inside.command(f"python3 -c \"{code}\"").stdout.strip() == "[]"
    # nor by a link laid on the desk
    assert "SECRET-WORD" not in inside.command(f"ln -s {secret} link; cat link").stdout


def test_a_command_sees_neither_the_agents_pass_nor_its_memory_nor_its_processes(inside):
    assert "THE-PASS" in inside.program("print(open('/hs/agent/pass.txt').read())").stdout
    got = inside.command("ls -A /hs/agent; cat /hs/agent/pass.txt; grep -la THE-PASS /proc/[0-9]*/environ /proc/[0-9]*/root/hs/agent/pass.txt")
    assert "THE-PASS" not in got.stdout and "pass.txt\n" not in got.stdout.replace("/hs/agent/pass.txt", "")
    for shell in ("/bin/sh", "/usr/bin/bash", "/usr/bin/dash"):
        assert "THE-PASS" not in inside.program(f"import subprocess; print(subprocess.run([{shell!r}, '-c', 'cat /hs/agent/pass.txt'], capture_output=True, text=True).stdout)").stdout


def test_nothing_on_this_machine_can_be_reached(inside):
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"THE-APP")

        def log_message(self, *a):
            pass
    app = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    port = app.server_port
    try:
        got = inside.command(f"curl -s http://127.0.0.1:{port}/; curl -s --noproxy '*' http://127.0.0.1:{port}/; curl -s http://localhost/; curl -s http://192.168.1.1/; curl -s 'http://[::1]/'")
        assert "THE-APP" not in got.stdout and "in the house" in got.stdout
        code = f"import urllib.request as u, socket\ntry: print(u.urlopen('http://127.0.0.1:{port}/').read())\nexcept Exception as e: print(e)\ntry: socket.create_connection(('127.0.0.1', {port}), 2); print('THROUGH')\nexcept OSError as e: print(e)"
        assert "THE-APP" not in (out := inside.program(code).stdout) and "THROUGH" not in out
    finally:
        app.shutdown()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "10.0.0.1", "192.168.0.10", "169.254.169.254", "::1", "::ffff:127.0.0.1", "0.0.0.0"])
def test_addresses_of_this_machine_and_the_house_are_refused(host):
    with pytest.raises(work_web.Refused):
        work_web.public(host, 443)


def test_the_web_is_for_reading(inside, monkeypatch):
    """Sending is refused before any connection is made, so this needs no network."""
    monkeypatch.setattr(work_web, "public", lambda host, port: (2, ("192.0.2.1", port)))
    monkeypatch.setattr(work_web, "_connect", lambda host, port: pytest.fail("it was about to be sent"))
    for how in ("-X POST -d a=1", "-X PUT -d a=1", "-X DELETE", "-F a=b"):
        for scheme in ("http", "https"):
            got = inside.command(f"curl -s {how} {scheme}://shop.example/order")
            assert "nothing is sent, ordered, published or logged in to" in got.stdout, (how, scheme, got.stdout)


def test_a_login_does_not_go_along(inside, monkeypatch):
    seen = []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(dict(self.headers))
            self.send_response(200)
            self.send_header("Set-Cookie", "a=1")
            self.end_headers()
            self.wfile.write(b"page")

        def log_message(self, *a):
            pass
    app = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    import socket
    monkeypatch.setattr(work_web, "_connect", lambda host, port: socket.create_connection(("127.0.0.1", app.server_port)))
    try:
        got = inside.command("curl -si -H 'Cookie: s=1' -H 'Authorization: Bearer x' -H 'X-Plain: 1' http://shop.example/")
        assert "page" in got.stdout and "Set-Cookie" not in got.stdout
        assert seen[0].get("X-Plain") == "1" and "Cookie" not in seen[0] and "Authorization" not in seen[0]
    finally:
        app.shutdown()


def test_the_door_leads_to_hs_and_the_handle_works(inside):
    got = inside.command("hs-ask judged")
    assert '"ok": true' in got.stdout and inside.asked == [("GET", "/judged")]


def test_what_is_left_running_ends_with_the_room(inside):
    assert "begun" in inside.command("(sleep 300; echo late > late.txt) >/dev/null 2>&1 & echo begun").stdout
    left = subprocess.run(["pgrep", "-f", str(inside.place.desk)], capture_output=True, text=True).stdout.split()
    assert not [p for p in left if int(p) != os.getpid()]


def test_skills_are_mounted_read_only_in_room_and_bench(inside):
    skill = "/hs/skills/hs/blender-studio-render.md"
    assert "Blender" in inside.program(f"print(open({skill!r}).read())").stdout
    assert "Blender" in inside.command(f"cat {skill}").stdout
    assert inside.command(f"echo x >> {skill}").returncode != 0


def test_what_a_command_leaves_running_is_there_for_the_next_one(inside):
    code = """import subprocess
run = lambda c: subprocess.run(['bash', '-c', c], text=True, capture_output=True)
run("cd /tmp && echo SERVED > page.txt && (setsid nohup python3 -m http.server 8123 --bind 127.0.0.1 >/dev/null 2>&1 &) ; sleep 1")
print(run("curl -s --noproxy '*' http://127.0.0.1:8123/page.txt").stdout)"""
    assert "SERVED" in inside.program(code).stdout


def test_a_command_ends_with_the_one_who_asked_and_its_answer_comes_back(inside):
    assert inside.command("exit 7").returncode == 7
    code = """import subprocess, time
p = subprocess.Popen(['bash', '-c', 'sleep 5; echo late > late.txt']); time.sleep(0.5); p.kill(); p.wait(); time.sleep(0.5)
print(subprocess.run(['bash', '-c', 'pgrep -c sleep'], text=True, capture_output=True).stdout.strip())
q = subprocess.run(['bash', '-c', 'cat; echo err >&2; echo $GIVEN'], input='through ', text=True, capture_output=True, env={'GIVEN': 'yes', 'PATH': '/usr/bin'}); print(q.stdout.split(), q.stderr.split())"""
    assert inside.program(code).stdout.splitlines() == ["0", "['through', 'yes']", "['err']"] or inside.program(code).stdout.splitlines() == ["0", "['through', 'yes'] ['err']"]


def test_a_command_cannot_reach_the_door_it_came_through(inside):
    assert inside.command("ls -A /hs/run 2>&1; ls /proc/self/fd | wc -l").stdout.split()[-1] in ("3", "4")
    assert "bench.sock" not in inside.command("ls -AR /hs/run /tmp /hs/net 2>&1; cat /proc/net/unix").stdout


def test_hs_own_page_readers_work_from_the_bench_and_are_refused_what_is_not_the_open_web(inside, monkeypatch):
    """There are no names to look up on the bench, so HS's code there leaves that to the reader, which refuses this machine and the house at every step."""
    import socket

    class Shop(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            to = {"/to-here": "http://127.0.0.1:80/", "/to-house": "http://house.example/"}.get(self.path)
            self.send_response(302 if to else 200)
            if to:
                self.send_header("Location", to)
            self.end_headers()
            self.wfile.write(b"A-PRODUCT")

        def log_message(self, *a):
            pass
    shop = http.server.HTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    real, asked = work_web._connect, []
    looked_up = {"house.example": "192.168.1.5"}
    monkeypatch.setattr(work_web.socket, "getaddrinfo", lambda host, port, *a, _real=socket.getaddrinfo, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (looked_up[host], port))] if host in looked_up else _real(host, port, *a, **k))
    monkeypatch.setattr(work_web, "_connect", lambda host, port: asked.append(host) or (socket.create_connection(("127.0.0.1", shop.server_port)) if host == "shop.example" else real(host, port)))
    try:
        code = """import sys
from hardware_splicer import price_evidence, map_maker, design_researcher
for at in sys.argv[1:]:
    try: print('page', price_evidence.web_get(at)[::2])
    except OSError as e: print('page', e)
    print('map', map_maker.open_page(at))
    print('fetch', design_researcher.fetch(at))"""
        run = lambda *at: inside.command(f"python3 -c \"{code}\" {' '.join(at)}").stdout  # noqa: E731
        assert run("http://shop.example/p").count("A-PRODUCT") == 3
        for at in ("http://127.0.0.1/", "http://localhost/", "http://192.168.1.5/", "http://house.example/", "http://shop.example/to-here", "http://shop.example/to-house"):
            got = run(at)
            assert "A-PRODUCT" not in got and "page (200" not in got and "opens" not in got, (at, got)
        assert "house.example" in asked  # it did come to the reader, and was refused there
    finally:
        shop.shutdown()


def test_outside_the_room_a_name_is_looked_up_as_before(monkeypatch):
    from hardware_splicer import design_researcher as d

    assert not d.in_room()
    monkeypatch.setattr(d.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", ("192.168.1.5", 0))])
    assert not d._public("http://house.example/")
