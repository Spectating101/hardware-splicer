"""The walls round an agent that works in a project, the same for every agent. HS builds them; the agent does not need to agree.

Two walls, both made by bubblewrap (user namespaces, no root):

- The **room** holds the agent's own program. In it are the system, HS and its tools (read only), the project's desk, a scratch folder, the
  agent's memory of this project, and a pass to its own plan where it needs one. Nothing else of the person's disk exists there: no home folder, no keys, no other
  project. Its only way out is a socket to ``work_web.Line``, which connects to public addresses and to nothing on this machine or in the house.
- The **bench** is where every command the agent runs lands, because ``bash`` and ``sh`` in the room are the door to it (``work_bench``). It stands as long as the room, and is the room
  without the agent's pass and memory, and without its line out: the web is there for reading only (``work_web.Reader``).

What an agent may do in its folder is not limited: it has a real shell and every tool HS found on this machine.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .state_paths import import_root, repo_root

SYSTEM = ("/usr", "/opt/quarto")
LINKS = ("/bin", "/sbin", "/lib", "/lib64", "/lib32")
# of /etc only what programs need to start; it also holds logins to networks and mail
ETC = ("passwd", "group", "ld.so.cache", "ld.so.conf", "ld.so.conf.d", "ssl", "ca-certificates", "fonts", "alternatives", "localtime", "timezone", "nsswitch.conf", "hosts", "mime.types", "magic", "ImageMagick-7",
       "java", "java-21-openjdk", "java-17-openjdk", "python3", "python3.13", "OpenCL", "vulkan", "glvnd", "locale.alias", "terminfo", "os-release", "paperspecs", "openal", "R")
# of the checkout only what git holds and the tools read; a checkout can have .env files, logs and other work beside it
HS_PARTS = ("src", "docs", "examples", "projects", "assets", "third_party", "scripts", "mcp", "hardware", "skills", "pyproject.toml")
DESK_PORT, WEB_PORT = 3128, 3129
AGENT_HOME, BENCH_HOME, HS_BIN, HS_SKILLS, REAL = "/hs/agent", "/hs/home", "/hs/bin", "/hs/skills", "/hs/real"
SHELLS = ("bash", "dash")

class NoWall(RuntimeError):
    """The walls cannot be made here, so no agent is let in."""


def ready() -> str:
    """Why the walls cannot stand on this machine; empty when they can."""
    for name, what in (("bwrap", "bubblewrap"), ("socat", "socat")):
        if shutil.which(name) is None:
            return f"The program that walls an agent in ({what}) is not installed, so HS lets none work in a project."
    if not _stand(shutil.which("bwrap")):
        return "This machine does not let a program make walls for an agent (no user namespaces), so HS lets none work in a project."
    return ""


_STOOD: set[str] = set()


def _stand(bwrap: str) -> bool:
    """Whether walls really go up here: many containers have the program and forbid what it does. Once they stood it is not tried again."""
    if bwrap not in _STOOD:
        try:
            if subprocess.run([bwrap, "--unshare-all", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev", "true"], capture_output=True, timeout=20).returncode == 0:
                _STOOD.add(bwrap)
        except (OSError, subprocess.TimeoutExpired):
            return False
    return bwrap in _STOOD


@dataclass
class Place:
    """Where a session's things lie on the real disk. ``desk`` is the only one of them the agent and the person both use."""
    desk: Path
    own: Path                 # HS's side of the session: never inside any wall, except the parts named below
    net: Path                 # holds line.sock and read.sock
    ro: list[Path] = field(default_factory=list)      # more to read, such as the agent's program
    memory: dict[str, Path] = field(default_factory=dict)  # {path under the agent's home: folder on disk}, kept from day to day

    @property
    def scratch(self) -> Path:
        return self.own / "scratch"

    @property
    def home(self) -> Path:
        return self.own / "home"

    @property
    def bin(self) -> Path:
        return self.own / "bin"


def _tools() -> Path | None:
    from .outside_tools_setup import tools_dir

    at = tools_dir()
    return at if at.is_dir() else None


def _uv() -> Path | None:
    found = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
    return Path(found).resolve() if Path(found).is_file() else None


def _python_places() -> list[Path]:
    """The interpreters HS's own code and its CAD tools run on, with everything their links lead through."""
    out = [Path(sys.prefix), Path(sys.base_prefix)]
    tools = _tools()
    for venv in [tools.glob("*venv*"), tools.glob("*/venv")] if tools else []:
        for v in venv:
            real = (v / "bin/python").resolve()
            if real.is_file():
                out.append(real.parent.parent)
    return [p for p in dict.fromkeys(out) if not str(p).startswith("/usr")]


def base(place: Place) -> list[str]:
    """What the room and the bench have in common."""
    args = ["--unshare-all", "--die-with-parent", "--clearenv", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/run", "--dir", "/etc", "--dir", "/hs", "--dir", "/hs/net", "--dir", HS_SKILLS]
    for p in SYSTEM:
        if Path(p).is_dir():
            args += ["--ro-bind", p, p]
    for p in LINKS:
        if os.path.islink(p):
            args += ["--symlink", os.readlink(p), p]
        elif os.path.isdir(p):
            args += ["--ro-bind", p, p]
    for name in ETC:
        if os.path.exists(f"/etc/{name}"):
            args += ["--ro-bind", os.path.realpath(f"/etc/{name}") if os.path.islink(f"/etc/{name}") else f"/etc/{name}", f"/etc/{name}"]
    root, package = repo_root(), import_root()
    read = [root / n for n in HS_PARTS] + [package, *_python_places(), *([t] if (t := _tools()) else []), *place.ro]
    for p in dict.fromkeys(read):
        if p.exists():
            args += ["--ro-bind", str(p), str(p)]
    if (repo_skills := root / "skills").is_dir():
        args += ["--ro-bind", str(repo_skills), f"{HS_SKILLS}/hs"]
    if (t := _tools()) and (cad_skills := t / "text-to-cad/plugin/skills").is_dir():  # pinned and checked by hs-tools, MIT
        args += ["--ro-bind", str(cad_skills), f"{HS_SKILLS}/text-to-cad"]
    if uv := _uv():
        args += ["--ro-bind", str(uv), "/hs/uv"]
    args += ["--ro-bind", str(place.bin), HS_BIN, "--ro-bind", str(place.net / "read.sock"), "/hs/net/read.sock",
             "--bind", str(place.scratch), "/tmp", "--bind", str(place.home), BENCH_HOME, "--bind", str(place.desk), str(place.desk)]
    if (place.bin / ".web-ca.pem").is_file():
        args += ["--ro-bind", str(place.bin / ".web-ca.pem"), "/etc/ssl/certs/ca-certificates.crt"]
    return args


def bench_env(place: Place) -> dict[str, str]:
    from .outside_tools_setup import read_env_file

    package = import_root()
    proxy = f"http://127.0.0.1:{WEB_PORT}"
    ca = "/etc/ssl/certs/ca-certificates.crt"
    return {**{k: v for k, v in read_env_file().items() if k.startswith("HARDWARE_SPLICER_")}, "PATH": f"{HS_BIN}:/usr/local/bin:/usr/bin:/bin", "HOME": BENCH_HOME, "TMPDIR": "/tmp", "USER": "agent", "LOGNAME": "agent",
            "LANG": os.environ.get("LANG") or "C.UTF-8", "TERM": "dumb", "SHELL": "/bin/bash", "PYTHONPATH": str(package), "HARDWARE_SPLICER_REPO_ROOT": str(repo_root()),
            "HARDWARE_SPLICER_STATE_DIR": f"{BENCH_HOME}/hs-state", "HARDWARE_SPLICER_TMP_ROOT": "/tmp/hs", "HS_DESK": str(place.desk), "HS_DOOR": "http://hs.door",
            "http_proxy": proxy, "https_proxy": proxy, "HTTP_PROXY": proxy, "HTTPS_PROXY": proxy, "no_proxy": "", "SSL_CERT_FILE": ca, "REQUESTS_CA_BUNDLE": ca, "CURL_CA_BUNDLE": ca, "NODE_EXTRA_CA_CERTS": ca, "PIP_CERT": ca, "GIT_SSL_CAINFO": ca,
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
            "CAD_TELEMETRY": "0", "DO_NOT_TRACK": "1", "CAD_UPDATE_CHECK": "0", "CAD_KICAD_CLI": "/usr/bin/kicad-cli", "UV_SYSTEM_CERTS": "1"}


def _env_args(env: dict[str, str]) -> list[str]:
    return [a for k, v in env.items() for a in ("--setenv", k, v)]


def _programs(place: Place) -> dict[str, str]:
    """Short names for the tools that lie outside the usual places, as small scripts in ``/hs/bin``."""
    from .outside_tools_setup import read_env_file

    env, python = read_env_file(), shlex.quote(sys.executable)
    tools = _tools()
    out = {"python": f'exec {python} "$@"', "python3": f'exec {python} "$@"', "hs-job": f'exec {python} -m hardware_splicer.agent_job_cli "$@"', "hs-project": f'exec {python} -m hardware_splicer.kept_projects "$@"',
           "hs-mcp": f'exec {python} -m hardware_splicer.mcp_server "$@"', "hs-ask": f'exec {python} -m hardware_splicer.work_door "$@"'}
    named = {"cad-python": "CAD_PYTHON", "freerouting": "", "prusa-slicer": "PRUSASLICER_CLI", "solidcraft": "SOLIDCRAFT_CLI", "mesh2cad": "MESH2CAD", "qemu-system-riscv32": "QEMU_RISCV32", "avr-harness": "SIMAVR_HARNESS", "cad": "TEXT_TO_CAD"}
    for name, key in named.items():
        at = env.get(f"HARDWARE_SPLICER_{key}") if key else None
        if at and Path(at).exists():
            out[name] = f'exec {shlex.quote(at)} "$@"'
    if (jar := env.get("HARDWARE_SPLICER_FREEROUTING_JAR")) and Path(jar).is_file():
        out["freerouting"] = f'exec java -jar {shlex.quote(jar)} "$@"'
    if (cli := env.get("HARDWARE_SPLICER_ARDUINO_CLI")) and Path(cli).is_file():
        cfg = Path(cli).parent / "arduino-cli.yaml"
        out["arduino-cli"] = f'exec {shlex.quote(cli)} {f"--config-file {shlex.quote(str(cfg))}" if cfg.is_file() else ""} "$@"'
    if _uv():
        out["uv"] = 'exec /hs/uv "$@"'
    if tools and (tools / "blender/blender").is_file():
        out["blender"] = f'case " $* " in *" -b "*|*" --background "*|*" --version "*|*" --help "*) exec {shlex.quote(str(tools / "blender/blender"))} "$@";; *) exec {shlex.quote(str(tools / "blender/blender"))} -b "$@";; esac'
    return out


def build(place: Place) -> None:
    """Lay out the folders and write the door between the room and the bench."""
    if why := ready():
        raise NoWall(why)
    for p in (place.desk, place.scratch, place.home, place.bin, *place.memory.values()):
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, line in _programs(place).items():
        (place.bin / name).write_text(f"#!/bin/sh\n{line}\n", encoding="utf-8")
        (place.bin / name).chmod(0o755)
    shutil.copyfile(Path(__file__).with_name("work_bench.py"), place.bin / ".bench")
    (place.bin / ".bench").chmod(0o755)


def _bench_in_room(place: Place) -> list[str]:
    """The command that walls the bench, as it is given inside the room: the same places, by the names the room has for them."""
    inner = base(place)
    for shell in SHELLS:  # here they are themselves again
        if Path(f"/usr/bin/{shell}").is_file():
            inner += ["--ro-bind", f"{REAL}/{shell}", f"/usr/bin/{shell}"]
    seen = {str(place.bin): HS_BIN, str(place.net / "read.sock"): "/hs/net/read.sock", str(place.scratch): "/tmp", str(place.home): BENCH_HOME, str(place.bin / ".web-ca.pem"): "/etc/ssl/certs/ca-certificates.crt"}
    for n, word in enumerate(inner):
        if word in ("--ro-bind", "--bind"):
            inner[n + 1] = seen.get(inner[n + 1]) or _in_room(inner[n + 1], inner[n + 2])
    return ["/usr/bin/bwrap", *inner, "--remount-ro", "/", *_env_args(bench_env(place)), "--chdir", str(place.desk), "/usr/bin/python3", "-I", f"{HS_BIN}/.bench", "--hs-serve", "{fd}"]


def _in_room(source: str, dest: str) -> str:
    """Where the room has what the disk has at ``source``: files of /etc, the skills and uv were laid out under their own names."""
    return dest if dest.startswith(("/etc/", HS_SKILLS, "/hs/uv")) else source


def room(place: Place, argv: list[str], env: dict[str, str], files: dict[str, int] | None = None) -> list[str]:
    """The command that runs an agent's program in the room. ``files``: {path under its home: an open file descriptor}: laid in memory, never on disk."""
    args = ["bwrap", *base(place), "--ro-bind", str(place.net / "line.sock"), "/hs/net/line.sock", "--dir", REAL, "--perms", "0700", "--tmpfs", "/hs/run"]
    for shell in SHELLS:  # the real ones first, then the door in their place
        if Path(f"/usr/bin/{shell}").is_file():
            args += ["--ro-bind", f"/usr/bin/{shell}", f"{REAL}/{shell}"]
    for shell in SHELLS:
        args += ["--ro-bind", str(place.bin / ".bench"), f"/usr/bin/{shell}"]
    args += ["--perms", "0700", "--tmpfs", AGENT_HOME]
    for rel, at in place.memory.items():
        args += ["--bind", str(at), f"{AGENT_HOME}/{rel}"]
    for rel, fd in (files or {}).items():
        args += ["--perms", "0600", "--file", str(fd), f"{AGENT_HOME}/{rel}"]
    proxy = f"http://127.0.0.1:{DESK_PORT}"
    whole = {"PATH": f"{HS_BIN}:/usr/local/bin:/usr/bin:/bin", "HOME": AGENT_HOME, "TMPDIR": "/tmp", "USER": "agent", "LOGNAME": "agent", "LANG": os.environ.get("LANG") or "C.UTF-8", "TERM": "dumb", "SHELL": "/bin/bash",
             "HTTPS_PROXY": proxy, "HTTP_PROXY": proxy, "https_proxy": proxy, "http_proxy": proxy, "NO_PROXY": "", **env}
    return [*args, "--remount-ro", "/", *_env_args(whole), "--chdir", str(place.desk), "/usr/bin/python3", "-I", f"{HS_BIN}/.bench", "--hs-room", *_bench_in_room(place), "--", *argv]

