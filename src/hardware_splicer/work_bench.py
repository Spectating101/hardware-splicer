#!/usr/bin/python3 -I
"""The bench stays up as long as the room does, so that what a command leaves running (a CAD server, a simulator) is there for the next one.

Three small programs in one file, on the standard library only, run inside the walls of ``work_wall``:

    room BENCH... -- AGENT...   in the room: opens the bench (BENCH is the bwrap command that walls it), then becomes the agent's program
    serve FD                    on the bench: runs what it is handed, as itself: whatever comes has the bench's walls round it, not the room's
    (as bash, sh or dash)       in the room, in the place of every shell: hands the command to the bench with its own input and output, and ends as it ended

The socket between them lies in the room only. A command on the bench cannot see it.
"""
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

AT = "/hs/run/bench.sock"
DROP = {"HOME", "PATH", "SHELL", "USER", "LOGNAME", "PWD", "OLDPWD", "SHLVL", "_", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY", "no_proxy", "TMPDIR", "LD_PRELOAD", "LD_LIBRARY_PATH"}


def relay(port: int, to: str) -> None:
    """The way out of these walls, as a proxy on this side."""
    subprocess.Popen(["/usr/bin/socat", f"TCP-LISTEN:{port},fork,reuseaddr,bind=127.0.0.1", f"UNIX-CONNECT:{to}"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return
        except OSError:
            time.sleep(0.01)


def room(argv: list[str]) -> None:
    at = argv.index("--")
    bench, agent = argv[:at], argv[at + 1:]
    door = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    door.bind(AT)
    door.listen(64)
    subprocess.Popen([w if w != "{fd}" else str(door.fileno()) for w in bench], pass_fds=[door.fileno()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env={})
    door.close()
    relay(3128, "/hs/net/line.sock")
    os.execvp(agent[0], agent)


def _one(conn: socket.socket) -> None:
    with conn:
        try:
            head, fds, _, _ = socket.recv_fds(conn, 4, 3)
            size, data = struct.unpack("!I", head)[0], b""
            while len(data) < size:
                more = conn.recv(size - len(data))
                if not more:
                    return
                data += more
            said = json.loads(data)
        except (OSError, ValueError, struct.error):
            return
        env = {**os.environ, **{k: v for k, v in said["env"].items() if k not in DROP}}
        cwd = said["cwd"] if os.path.isdir(said["cwd"]) else os.environ["HS_DESK"]
        try:
            run = subprocess.Popen([f"/usr/bin/{said['as']}", *said["args"]], stdin=fds[0], stdout=fds[1], stderr=fds[2], cwd=cwd, env=env, start_new_session=True)
        except OSError as exc:
            os.write(fds[2], f"{exc}\n".encode())
            conn.sendall(struct.pack("!i", 126))
            return
        finally:
            for fd in fds:
                os.close(fd)

        def gone() -> None:  # the one who asked has given up: its command ends with it
            try:
                if not conn.recv(1) and run.poll() is None:
                    os.killpg(run.pid, signal.SIGKILL)
            except OSError:
                pass
        threading.Thread(target=gone, daemon=True).start()
        code = run.wait()
        try:
            conn.sendall(struct.pack("!i", code if code >= 0 else 128 - code))
        except OSError:
            pass


def serve(fd: int) -> None:
    relay(3129, "/hs/net/read.sock")
    door = socket.socket(fileno=fd)
    os.set_inheritable(fd, False)
    while True:
        conn, _ = door.accept()
        threading.Thread(target=_one, args=(conn,), daemon=True).start()


def hand_over(name: str, args: list[str]) -> int:
    said = json.dumps({"as": name if name in ("bash", "sh", "dash") else "bash", "args": args, "cwd": os.getcwd(), "env": dict(os.environ)}).encode("utf-8", "surrogateescape")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        for n in range(300):
            try:
                s.connect(AT)
                break
            except OSError:
                time.sleep(0.02)
        else:
            print("HS: the bench did not open.", file=sys.stderr)
            return 126
        socket.send_fds(s, [struct.pack("!I", len(said))], [0, 1, 2])
        s.sendall(said)
        got = s.recv(4)
    return struct.unpack("!i", got)[0] if len(got) == 4 else 137


if __name__ == "__main__":
    name = os.path.basename(sys.argv[0])
    if len(sys.argv) > 2 and sys.argv[1] == "--hs-room":
        room(sys.argv[2:])
    elif len(sys.argv) > 2 and sys.argv[1] == "--hs-serve":
        serve(int(sys.argv[2]))
    else:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, lambda *_: os._exit(143))
        sys.exit(hand_over(name, sys.argv[1:]))
