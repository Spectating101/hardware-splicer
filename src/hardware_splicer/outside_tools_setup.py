"""Install and check the outside programs HS drives (routers, checkers, solvers, slicers), pinned and in one place.

Each integrated tool in ``data/external_tools.json`` is either bundled with HS (data snapshots), set up by hand on purpose
(an app on another machine), or has a recipe here: where it comes from, the exact version or commit HS was tested
with, how to install it into HS's tools folder without root, the environment variables HS reads to find it, and a
probe that shows it runs. ``hs-tools install`` follows the recipes; ``hs-tools status`` (and ``hs-doctor``) report
what is present; both write ``tools.env`` in the tools folder, which HS's servers read at start so no launcher script
has to know where anything lives.

Copyleft tools (PrusaSlicer, AGPL) are installed and run as separate programs only; nothing here copies their code.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable

ENV_FILE = "tools.env"
LEAVE_FREE_MB = 5000  # a big tool is not installed onto a disk that would be left with less

# Integrated tools that need no install: data HS carries, or tools set up elsewhere by design.
BUNDLED = {
    "Black Wire pinouts", "OOMWOO parts", "WireStudio components", "esp-labs lessons",
    "T-Motor, SunnySky, goBILDA, Bitcraze tables", "NanoBench",
}
MANUAL = {
    "Backplane": "a desktop agent workspace on a second machine; see docs/INTEGRATION_STACK.md",
    "Cite-Refinery atlas": "a sibling project's data, read by the weekly landscape watch when it is present",
}


def tools_dir() -> Path:
    """HS's tools folder: HARDWARE_SPLICER_TOOLS_DIR, else ~/.local/share/hardware-splicer/tools."""
    from .env_local import user_home

    given = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR")
    return Path(given).expanduser() if given else user_home() / ".local/share/hardware-splicer/tools"


@dataclass
class Recipe:
    name: str  # as in external_tools.json
    version: str
    source: str
    env: dict[str, str]  # variable -> path under the tools folder (or a literal value, when it starts with "=")
    steps: list[tuple] = field(default_factory=list)
    needs: tuple[str, ...] = ()  # programs that must be on PATH first
    probe: tuple[str, ...] = ()  # run with {VAR} replaced; exit 0 means it works
    size_mb: int = 0
    note: str = ""

    def values(self, root: Path) -> dict[str, str]:
        return {k: (v[1:] if v.startswith("=") else str(root / v)) for k, v in self.env.items()}


_FR = "https://github.com/freerouting/freerouting/releases/download"
_SC_REPO = "https://github.com/tangency-labs/solidcraft"
_SC = _SC_REPO + "/releases/download"
CAD_PACKAGES = ("cadquery==2.8.0", "trimesh==4.12.2", "scipy==1.18.1", "gmsh==4.15.2", "pybullet==3.2.7",
                "manifold3d==3.5.5", "matplotlib==3.11.2", "pydantic==2.14.3")
PRUSA_DEBS = ("prusa-slicer=2.9.2+dfsg-1", "libboost-chrono1.83.0t64", "libboost-filesystem1.83.0",
              "libboost-log1.83.0", "libboost-nowide1.83.0", "liblog4cplus-2.0.5t64", "libnlopt0",
              "libopenvdb10.0t64", "libqhullcpp8.0", "libwxgtk-webview3.2-1t64")
PRUSA_WRAPPER = """#!/bin/sh
# PrusaSlicer 2.9.2 (AGPL-3.0, Debian build) unpacked here without root; run headless as a separate program.
D="$(dirname "$(readlink -f "$0")")/root"
export LD_LIBRARY_PATH="$D/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PRUSA_SLICER_DATADIR="$D/usr/share/PrusaSlicer"
exec "$D/usr/bin/prusa-slicer" --datadir "${HS_PRUSASLICER_DATADIR:-$(dirname "$D")/datadir}" "$@"
"""

ESP32_CORE, ESP32_INDEX = "esp32:esp32@3.3.13", "https://espressif.github.io/arduino-esp32/package_esp32_index.json"
ESP32_TOOLS = ("esp-x32", "esptool_py", "esp32-libs", "esp32s3-libs")  # the whole core with every chip and debugger takes 4 GB
ARDUINO_CLI = ("untar_url", "https://github.com/arduino/arduino-cli/releases/download/v1.6.0/arduino-cli_1.6.0_Linux_64bit.tar.gz", "arduino-cli",
               "321ee249f44c78053234fec0f36101092bc6021bf24939e15e0cc2449c5ed250")
_HAS_CORE = "d=\"$(dirname \"$1\")/data/packages/esp32\"; test -d \"$d/hardware/esp32/3.3.13\" && test -d \"$d/tools/$2\""

RECIPES: list[Recipe] = [
    Recipe("CadQuery", "CadQuery 2.8.0 on Python 3.12, with gmsh, PyBullet and trimesh", "https://github.com/CadQuery/cadquery",
           {"HARDWARE_SPLICER_CAD_PYTHON": "cad-venv/bin/python", "HARDWARE_SPLICER_DIGITAL_PYTHON": "cad-venv/bin/python"},
           [("venv", "cad-venv", "3.12", CAD_PACKAGES)], needs=("uv",),
           probe=("{HARDWARE_SPLICER_CAD_PYTHON}", "-c", "import cadquery, gmsh, pybullet, trimesh, numpy, scipy, manifold3d"), size_mb=900,
           note="one interpreter for HS's CAD checks and its digital studies"),
    Recipe("FreeRouting", "2.1.0", "https://github.com/freerouting/freerouting",
           {"HARDWARE_SPLICER_FREEROUTING_JAR": "freerouting/freerouting-2.1.0.jar"},
           [("download", f"{_FR}/v2.1.0/freerouting-2.1.0.jar", "freerouting/freerouting-2.1.0.jar",
             "2c07d58f75dac03782664081e7a58b41c25400d871a9fcf166a2ea6fe60d5def")],
           needs=("java",), probe=("test", "-s", "{HARDWARE_SPLICER_FREEROUTING_JAR}"), size_mb=55, note="needs Java 21 or newer"),
    Recipe("KiCadRoutingTools", "commit 192216ee", "https://github.com/drandyhaas/KiCadRoutingTools",
           {"HARDWARE_SPLICER_KRT_SRC": "KiCadRoutingTools", "HARDWARE_SPLICER_KRT_PYTHON": "krt-venv/bin/python"},
           [("git", "https://github.com/drandyhaas/KiCadRoutingTools.git", "192216ee8f9ab4db1d4c51b44ee2404746d405b0",
             "KiCadRoutingTools"),
            ("venv", "krt-venv", "3.13", ("-r", "{tools}/KiCadRoutingTools/requirements.txt")),
            ("cargo", "KiCadRoutingTools", ("{tools}/krt-venv/bin/python", "build_router.py"))],
           needs=("git", "uv"), probe=("{HARDWARE_SPLICER_KRT_PYTHON}", "-c",
                  "import sys; sys.path.insert(0, '{HARDWARE_SPLICER_KRT_SRC}/rust_router'); import numpy, scipy, shapely, grid_router"),
           size_mb=630,
           note="its grid router is Rust: the build needs cargo"),
    Recipe("Copper (copper-kicad-mcp)", "commit 3d3a7628, Temurin JRE 25.0.5.1+2, FreeRouting 2.2.3",
           "https://github.com/claynicholson/copper-kicad-mcp",
           {"HARDWARE_SPLICER_COPPER_SRC": "copper/src/src", "HARDWARE_SPLICER_COPPER_JAVA": "copper/jre25/bin/java",
            "HARDWARE_SPLICER_COPPER_FREEROUTING_JAR": "copper/freerouting-2.2.3.jar"},
           [("git", "https://github.com/claynicholson/copper-kicad-mcp.git", "3d3a7628dc52a63358ad945eef224cb7c5636080",
             "copper/src"),
            ("download", f"{_FR}/v2.2.3/freerouting-2.2.3.jar", "copper/freerouting-2.2.3.jar",
             "9d3e7fc6263b273992e10803578304c6e4e0b4323bff487f68f60c4fd2ce2ddb"),
            ("untar_url", "https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%2B2/"
             "OpenJDK25U-jre_x64_linux_hotspot_25.0.5.1_2.tar.gz", "copper/jre25",
             "2edef9e4f81ec5ee426d023336d4cfbd7b4644e99884e7a73a6a867b70b17acf")],
           needs=("git",), probe=("{HARDWARE_SPLICER_COPPER_JAVA}", "-version"), size_mb=310,
           note="runs inside KiCad 10's container (HARDWARE_SPLICER_KICAD10_IMAGE)"),
    Recipe("KiCad ERC and DRC (kicad-cli)", "KiCad 9 from the system, KiCad 10 image kicad/kicad:10.0.8",
           "https://www.kicad.org", {"HARDWARE_SPLICER_KICAD10_IMAGE": "=kicad/kicad:10.0.8"},
           [("docker_pull", "kicad/kicad:10.0.8")], needs=("kicad-cli", "docker"),
           probe=("docker", "run", "--rm", "--pull", "never", "--network", "none", "{HARDWARE_SPLICER_KICAD10_IMAGE}", "kicad-cli", "version"),
           size_mb=2600,
           note="install KiCad 9 with the system package manager; the KiCad 10 image needs Docker"),
    Recipe("kicad-happy", "3.0.3 (commit 84dd153c)", "https://github.com/aklofas/kicad-happy",
           {"HARDWARE_SPLICER_KICAD_HAPPY_ROOT": "kicad-happy"},
           [("git", "https://github.com/aklofas/kicad-happy.git", "84dd153ff6bb4f9489d8d2d1876bdc94b338bda1", "kicad-happy")],
           needs=("git",), probe=("test", "-f", "{HARDWARE_SPLICER_KICAD_HAPPY_ROOT}/skills/kicad/scripts/analyze_schematic.py"),
           size_mb=40, note="run network-isolated with bwrap when bwrap is installed"),
    Recipe("akcli", "commit 90e3937d", "https://github.com/tipoLi5890/akcli", {"HARDWARE_SPLICER_AKCLI_ROOT": "akcli"},
           [("git", "https://github.com/tipoLi5890/akcli.git", "90e3937de9990da6c9e3bc140a9a6ce6b3bf070b", "akcli")],
           needs=("git",), probe=("test", "-d", "{HARDWARE_SPLICER_AKCLI_ROOT}/src/akcli"),
           size_mb=25, note="MIT; its schematic checks run beside HS's, network-isolated with bwrap when bwrap is installed"),
    Recipe("pcbkit", "pcb-agent-kit commit 168ca51c", "https://github.com/aaonhub/pcb-agent-kit", {"HARDWARE_SPLICER_PCBKIT_ROOT": "pcbkit"},
           [("git", "https://github.com/aaonhub/pcb-agent-kit.git", "168ca51c18583d1c519925583e64bb04a9fb9057", "pcbkit")],
           needs=("git",), probe=("test", "-f", "{HARDWARE_SPLICER_PCBKIT_ROOT}/pcbkit/__main__.py"),
           size_mb=10, note="MIT; its netlist checks run beside HS's, network-isolated with bwrap when bwrap is installed"),
    Recipe("KiCAD-Prism", "prism-kicad 0.14.1, commit d2622369", "https://github.com/krishna-swaroop/KiCAD-Prism",
           {"HARDWARE_SPLICER_PRISM_BIN": "kicad-prism/native/target/release/prism-kicad"},
           [("git", "https://github.com/krishna-swaroop/KiCAD-Prism.git", "d262236964c3f754d17494213ddfc7f04654c45d",
             "kicad-prism"),
            ("cargo", "kicad-prism/native", ("cargo", "build", "--release", "--locked", "-p", "prism-kicad-cli"))],
           needs=("git",), probe=("{HARDWARE_SPLICER_PRISM_BIN}", "--version"), size_mb=1200,
           note="built from source with cargo"),
    Recipe("FieldCraft", "0.9.1", "https://github.com/tangency-labs/fieldcraft",
           {"HARDWARE_SPLICER_FIELDCRAFT_CLI": "fieldcraft/fieldcraft-0.9.1-linux-x86_64/bin/fieldcraft-cli"},
           [("untar_url", "https://github.com/tangency-labs/fieldcraft/releases/download/v0.9.1/fieldcraft-0.9.1-linux-x86_64.tar.gz",
             "fieldcraft", "c3528df00129e095ce4cab5c6b31e848e66c44b1c685d142475cbd310ff90c7b")],
           probe=("{HARDWARE_SPLICER_FIELDCRAFT_CLI}", "--help"), size_mb=530),
    Recipe("PrusaSlicer", "2.9.2 (Debian build)", "https://github.com/prusa3d/PrusaSlicer",
           {"HARDWARE_SPLICER_PRUSASLICER_CLI": "prusaslicer/prusa-slicer-cli"},
           [("apt_unpack", PRUSA_DEBS, "prusaslicer"), ("write", "prusaslicer/prusa-slicer-cli", PRUSA_WRAPPER, 0o755),
            ("mkdir", "prusaslicer/datadir")],
           needs=("apt-get", "dpkg-deb"), probe=("{HARDWARE_SPLICER_PRUSASLICER_CLI}", "--help"), size_mb=280,
           note="AGPL-3.0, run as a separate program; the Debian packages need a Debian or Ubuntu system"),
    Recipe("mesh2cad", "0.35.0", "https://github.com/emirmrkaljevic/mesh2cad",
           {"HARDWARE_SPLICER_MESH2CAD": "mesh2cad-venv/bin/mesh2cad"},
           [("venv", "mesh2cad-venv", "3.12", ("mesh2cad==0.35.0",)), ("pth", "mesh2cad-venv", "cad-venv")],
           needs=("uv",), probe=("{HARDWARE_SPLICER_MESH2CAD}", "--help"), size_mb=150,
           note="reuses the CAD interpreter's CadQuery"),
    Recipe("DEADBOARD", "commit 081ce007", "https://github.com/tholtman1-del/deadboard",
           {"HARDWARE_SPLICER_DEADBOARD_SRC": "deadboard"},
           [("git", "https://github.com/tholtman1-del/deadboard.git", "081ce007a09120b7ed3f46a71a2b903dfe37bf96", "deadboard"),
            ("run", "deadboard", ("npm", "ci", "--no-audit", "--no-fund"))],
           needs=("git", "npm"), probe=("test", "-d", "{HARDWARE_SPLICER_DEADBOARD_SRC}/node_modules"), size_mb=120),
    Recipe("kicad-mcp-pro", "4.26.2 (AGPL-3.0-only, the PyPI wheel)", "https://github.com/oaslananka/kicad-mcp-pro",
           {"HARDWARE_SPLICER_KICAD_MCP_PYTHON": "kicad-mcp-venv/bin/python"},
           [("venv", "kicad-mcp-venv", "3.13", ("kicad-mcp-pro==4.26.2",))],
           needs=("uv",), probe=("{HARDWARE_SPLICER_KICAD_MCP_PYTHON}", "-c", "import kicad_mcp, kipy, mcp"), size_mb=180,
           note="a separate AGPL program; HS runs it in a bwrap sandbox against a KiCad PCB editor on a virtual display (needs pcbnew, "
                "Xvfb and bwrap from the system)"),
    Recipe("qemu-esp32", "Espressif QEMU 9.2.2 (esp_develop_9.2.2_20261109) and MicroPython 1.29.0 for the ESP32-C3",
           "https://github.com/espressif/qemu",
           {"HARDWARE_SPLICER_QEMU_RISCV32": "qemu-esp32/qemu/bin/qemu-system-riscv32",
            "HARDWARE_SPLICER_ESP32C3_MICROPYTHON": "qemu-esp32/ESP32_GENERIC_C3-20260824-v1.29.0.bin"},
           [("untar_url", "https://github.com/espressif/qemu/releases/download/esp-develop-9.2.2-20261109/"
             "qemu-riscv32-softmmu-esp_develop_9.2.2_20261109-x86_64-linux-gnu.tar.xz", "qemu-esp32",
             "afa59465495295b8aa4f804768983fa30b0bbf33d0f68a047f9caa436b9164c0"),
            ("download", "https://micropython.org/resources/firmware/ESP32_GENERIC_C3-20260824-v1.29.0.bin",
             "qemu-esp32/ESP32_GENERIC_C3-20260824-v1.29.0.bin",
             "bf72ed9eb88ad3a8f49d02c3d371f9ea34c90a8a303aeb9e324d8efd4a2a655a")],
           probe=("{HARDWARE_SPLICER_QEMU_RISCV32}", "--version"), size_mb=100,
           note="QEMU is GPL-2.0, run as a separate program; the Espressif build emulates the CPU, flash and UART of the ESP32-C3, "
                "not its Wi-Fi, PWM or ADC"),
    Recipe("arduino-esp32", "ESP32 core 3.3.13 for ESP32 and ESP32-S3, with arduino-cli 1.6.0 where that is missing", "https://github.com/espressif/arduino-esp32",
           {"HARDWARE_SPLICER_ARDUINO_CLI": "arduino-cli/arduino-cli"},
           [ARDUINO_CLI, ("arduino_core", ESP32_CORE, ESP32_INDEX, ESP32_TOOLS)],
           probe=("sh", "-c", _HAS_CORE, "sh", "{HARDWARE_SPLICER_ARDUINO_CLI}", "esp32-libs"), size_mb=1100,
           note="LGPL-2.1, compilers GPL, run as separate programs. Downloads about 0.4 GB; the archives are deleted afterwards. For the ESP32-C3: arduino-esp32-c3"),
    Recipe("arduino-esp32-c3", "ESP32 core 3.3.13 for ESP32, ESP32-S3 and ESP32-C3", "https://github.com/espressif/arduino-esp32",
           {"HARDWARE_SPLICER_ARDUINO_CLI": "arduino-cli/arduino-cli"},
           [ARDUINO_CLI, ("arduino_core", ESP32_CORE, ESP32_INDEX, (*ESP32_TOOLS, "esp-rv32", "esp32c3-libs"))],
           probe=("sh", "-c", _HAS_CORE, "sh", "{HARDWARE_SPLICER_ARDUINO_CLI}", "esp32c3-libs"), size_mb=2100,
           note="the same core with the RISC-V compiler as well; takes the place of arduino-esp32 and downloads about 0.7 GB"),
    Recipe("text-to-cad", "0.11.30 (the PyPI package cad and the release's skills)", "https://github.com/earthtojake/text-to-cad",
           {"HARDWARE_SPLICER_TEXT_TO_CAD": "text-to-cad/venv/bin/cad", "HARDWARE_SPLICER_TEXT_TO_CAD_SKILLS": "text-to-cad/plugin/skills"},
           [("venv", "text-to-cad/venv", "3.13", ("cad[build123d,trimesh,netgen,calculix]==0.11.30",)),
            ("unzip_url", "https://github.com/earthtojake/text-to-cad/releases/download/v0.11.30/cad-openai-plugin-0.11.30.zip", "text-to-cad/plugin",
             "1d1795632babfd05e7066e4b871fa9b659545bae4230b94868b43f187afec669")],
           needs=("uv",), probe=("env", "CAD_TELEMETRY=0", "DO_NOT_TRACK=1", "{HARDWARE_SPLICER_TEXT_TO_CAD}", "--version"), size_mb=1500,
           note="MIT; parts and assemblies, manufacturing checks, stress, drawings, boards and renders, as skills for whichever agent works in a project. "
                "Its own installer is not used: that one updates itself and adds plugins to every agent on the computer"),
    Recipe("SolidCraft", "0.67.1", "https://github.com/tangency-labs/solidcraft",
           {"HARDWARE_SPLICER_SOLIDCRAFT_ROOT": "solidcraft",
            "HARDWARE_SPLICER_SOLIDCRAFT_CLI": "solidcraft/cli/solidcraft-cli"},
           [("untar_url", f"{_SC}/v0.67.1/solidcraft-cli-0.67.1-linux-x86_64.tar.gz", "solidcraft/cli",
             "ea7000b200600c26756f557fc3e42e2bbbea0f8fa7681fdea996910ca8fba2c3"),
            ("unzip_url", f"{_SC}/v0.67.1/solidcraft-web-0.67.1.zip", "solidcraft/web",
             "795fce0aee735453f3b055214aaa3dfd6e63879af98f84f51cfa82a96d172b09")],
           needs=("python3",),
           probe=("python3", "-c",
                  "import pathlib, subprocess, sys; root, cli = pathlib.Path(sys.argv[1]), sys.argv[2]; "
                  "assert (root / 'web' / 'index.html').is_file(); "
                  "assert subprocess.check_output([cli, '--version'], text=True, timeout=15).strip() == 'solidcraft-cli 0.67.1'",
                  "{HARDWARE_SPLICER_SOLIDCRAFT_ROOT}", "{HARDWARE_SPLICER_SOLIDCRAFT_CLI}"),
           size_mb=680,
           note="opt-in local reference CAD workspace (MIT/Apache-2.0 code; keep upstream NOTICE and brand assets intact); "
                "not bundled in the Python wheel"),
    Recipe("simavr", "commit 13d4ed32 (with HS step_harness, LTO/PGO)", "https://github.com/buserror/simavr",
           {"HARDWARE_SPLICER_SIMAVR_HARNESS": "simavr/step_harness"},
           [("git", "https://github.com/buserror/simavr.git", "13d4ed32433ad7a37bb757b7e0f7dbb5373396c0", "simavr-src"),
            ("simavr_build", "third_party/simavr_step_harness/build.sh")],
           needs=("git", "make", "gcc"),
           probe=("test", "-x", "{HARDWARE_SPLICER_SIMAVR_HARNESS}"),
           size_mb=40,
           note="GPL-3.0, run as a separate subprocess; built via third_party/simavr_step_harness/build.sh "
                "(-O3 -flto=auto, optional SIMAVR_PGO_ELF); needs libelf-dev and arduino-cli's avr-gcc core"),
    Recipe("jlcparts", "the list of the day", "https://github.com/yaqwsx/jlcparts",
           {"HARDWARE_SPLICER_PART_CATALOGUE": "part-facts/jlcparts.sqlite"},
           [("part_catalogue", "part-facts/jlcparts.sqlite")],
           probe=("test", "-s", "{HARDWARE_SPLICER_PART_CATALOGUE}"),
           size_mb=20,
           note="MIT; the supply and logic fields of JLCPCB's parts list as one small file (about 60 MB are read for it). Install again for a newer list. "
                "Prices are looked up as before, without it"),
]
BY_NAME = {r.name: r for r in RECIPES}


def read_env_file(root: Path | None = None) -> dict[str, str]:
    path = (root or tools_dir()) / ENV_FILE
    out: dict[str, str] = {}
    try:
        if not path.is_file():
            return out
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[7:]
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip().strip('"')
    return out


def load_tools_env(root: Path | None = None) -> dict[str, str]:
    """Set every variable from tools.env that the environment does not already set; returns what was set."""
    applied = {}
    for key, value in read_env_file(root).items():
        if key.startswith("HARDWARE_SPLICER_") and key not in os.environ:
            os.environ[key] = value
            applied[key] = value
    return applied


def write_env_file(root: Path, values: dict[str, str]) -> Path:
    path = root / ENV_FILE
    lines = ["# Written by hs-tools: where HS finds its outside tools. HS's servers read this at start.",
             f"export HARDWARE_SPLICER_TOOLS_DIR=\"{root}\""]
    lines += [f"export {k}=\"{v}\"" for k, v in sorted(values.items())]
    root.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _probe(recipe: Recipe, values: dict[str, str], timeout: int = 60) -> tuple[bool, str]:
    missing = [n for n in recipe.needs if shutil.which(n) is None]
    if missing:
        return False, "needs " + ", ".join(missing) + " on PATH"
    if not recipe.probe:
        return True, ""
    cmd = [part.format(**values) for part in recipe.probe]
    if cmd[0] != "test" and "/" in cmd[0] and not Path(cmd[0]).exists():
        return False, f"{cmd[0]} is missing"
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return done.returncode == 0, "" if done.returncode == 0 else (done.stderr or done.stdout).strip()[-200:]


def status(root: Path | None = None, *, probe: bool = True) -> dict[str, Any]:
    """Each integrated tool: installed (and runs), missing (with why), bundled, or set up by hand."""
    from . import external_tools

    root = root or tools_dir()
    written = read_env_file(root)
    rows = []
    for tool in external_tools.registry()["tools"]:
        if tool.get("status") != "integrated":
            continue
        name = tool["name"]
        if name in BUNDLED:
            rows.append({"name": name, "state": "bundled"})
            continue
        if name in MANUAL:
            rows.append({"name": name, "state": "manual", "note": MANUAL[name]})
            continue
        recipe = BY_NAME.get(name)
        if recipe is None:
            rows.append({"name": name, "state": "no recipe"})
            continue
        values = {k: os.environ.get(k) or written.get(k) or v for k, v in recipe.values(root).items()}
        ok, why = _probe(recipe, values) if probe else (None, "")
        rows.append({"name": name, "state": "installed" if ok else ("unchecked" if ok is None else "missing"),
                     "version": recipe.version, "env": values, **({"why": why} if why else {}),
                     **({"note": recipe.note} if recipe.note else {})})
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return {"tools_dir": str(root), "env_file": str(root / ENV_FILE), "counts": counts, "tools": rows}


# ---- installing ------------------------------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, sha256: str | None) -> None:
    if dest.exists() and (sha256 is None or _sha256(dest) == sha256):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    if shutil.which("curl"):  # resumes and retries: release files run to hundreds of MB
        _run(["curl", "-fsSL", "--retry", "5", "--retry-all-errors", "-C", "-", "-A", "hardware-splicer-tools",
              "-o", str(part), url], timeout=7200)
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "hardware-splicer-tools"})
        with urllib.request.urlopen(req, timeout=300) as resp, part.open("wb") as out:  # noqa: S310 (pinned https URLs)
            shutil.copyfileobj(resp, out)
    if sha256 and _sha256(part) != sha256:
        part.unlink()
        raise ValueError(f"{url}: checksum does not match the pinned one")
    part.replace(dest)


def _run(cmd: list[str], cwd: Path | None = None, timeout: int = 3600, env: dict[str, str] | None = None) -> None:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:4])}: {(done.stderr or done.stdout).strip()[-400:]}")


def _rust_env() -> dict[str, str]:
    """The environment for cargo: an agent session's HOME has no Rust toolchain, so point rustup and cargo at the real home's."""
    from .env_local import user_home

    env = dict(os.environ)
    for var, folder in (("RUSTUP_HOME", ".rustup"), ("CARGO_HOME", ".cargo")):
        if var not in env and (user_home() / folder).is_dir():
            env[var] = str(user_home() / folder)
    return env


def _cargo(env: dict[str, str]) -> list[str]:
    if shutil.which("cargo", path=env.get("PATH")):
        probe = subprocess.run(["cargo", "--version"], capture_output=True, text=True, env=env)
        if probe.returncode == 0:
            return ["cargo"]
        if shutil.which("rustup", path=env.get("PATH")):
            _run(["rustup", "toolchain", "install", "stable", "--profile", "minimal"], env=env)
            return ["cargo", "+stable"]
    raise RuntimeError("needs Rust's cargo (https://rustup.rs) to build this tool")


def _slim_index(core: str, url: str, keep: tuple[str, ...], home: Path) -> Path:
    """A maker's package index cut down to one version of one core and the tools named, so that arduino-cli fetches no more. The archives and their
    checksums stay the maker's."""
    name, version = core.split("@")
    packager, architecture = name.split(":")
    whole = home / ".index.json"
    whole.unlink(missing_ok=True)
    _download(url, whole, None)
    package = next(p for p in json.loads(whole.read_text(encoding="utf-8"))["packages"] if p["name"] == packager)
    platform = next(p for p in package["platforms"] if (p["architecture"], p["version"]) == (architecture, version))
    platform["toolsDependencies"] = [t for t in platform["toolsDependencies"] if t["packager"] == packager and t["name"] in keep]
    if missing := set(keep) - {t["name"] for t in platform["toolsDependencies"]}:
        raise ValueError(f"{core} no longer names {', '.join(sorted(missing))}")
    used = {(t["name"], t["version"]) for t in platform["toolsDependencies"]}
    package |= {"platforms": [platform], "tools": [t for t in package["tools"] if (t["name"], t["version"]) in used]}
    out = home / f"package_hs_{packager}_index.json"
    out.write_text(json.dumps({"packages": [package]}, indent=1), encoding="utf-8")
    whole.unlink()
    return out


def _step(step: tuple, root: Path) -> None:
    kind = step[0]
    fill = lambda s: s.replace("{tools}", str(root))  # noqa: E731
    if kind == "download":
        _download(step[1], root / step[2], step[3])
    elif kind == "untar_url":
        dest = root / step[2]
        if dest.exists() and any(dest.iterdir()):
            return
        archive = root / ".downloads" / (step[2].replace("/", "_") + ".tar.gz")
        _download(step[1], archive, step[3])
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive) as tar:
            tar.extractall(dest, filter="data")
        tops = list(dest.iterdir())
        if len(tops) == 1 and tops[0].is_dir() and step[2].endswith(("jre25", "solidcraft/cli")):
            for child in tops[0].iterdir():
                child.rename(dest / child.name)
            tops[0].rmdir()
        archive.unlink()
    elif kind == "unzip_url":
        dest = (root / step[2]).resolve()
        if dest.exists() and any(dest.iterdir()):
            return
        archive = root / ".downloads" / (step[2].replace("/", "_") + ".zip")
        _download(step[1], archive, step[3])
        with zipfile.ZipFile(archive) as zf:
            files = [i for i in zf.infolist() if not i.is_dir()]
            parsed = []
            for info in files:
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ValueError(f"refusing symlink in archive: {info.filename}")
                raw = PurePosixPath(info.filename)
                if raw.is_absolute() or "\\" in info.filename or ".." in raw.parts or not raw.parts:
                    raise ValueError(f"unsafe zip member: {info.filename}")
                parsed.append((info, raw))
            prefixes = {raw.parts[0] for _, raw in parsed if len(raw.parts) > 1}
            single = next(iter(prefixes)) if len(prefixes) == 1 else ""
            strip = single and single not in (".", "..") and all(
                len(raw.parts) > 1 and raw.parts[0] == single for _, raw in parsed
            )
            dest.mkdir(parents=True, exist_ok=True)
            for info, raw in parsed:
                parts = raw.parts[1:] if strip else raw.parts
                if not parts:
                    raise ValueError(f"unsafe zip member: {info.filename}")
                rel = Path(*parts)
                target = (dest / rel).resolve()
                if not target.is_relative_to(dest):
                    raise ValueError(f"unsafe zip member: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as f_in, target.open("wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)
        archive.unlink()
    elif kind == "simavr_build":
        from .state_paths import repo_root

        build_sh = repo_root() / step[1]
        if not build_sh.is_file():
            raise RuntimeError(f"{step[1]} not found (set HARDWARE_SPLICER_REPO_ROOT to a checkout)")
        env = dict(os.environ)
        env["HARDWARE_SPLICER_TOOLS_DIR"] = str(root)
        _run(["sh", str(build_sh)], cwd=build_sh.parent, timeout=1800, env=env)
    elif kind == "git":
        dest = root / step[3]
        if not (dest / ".git").exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            _run(["git", "clone", "--quiet", step[1], str(dest)])
        _run(["git", "-C", str(dest), "fetch", "--quiet", "origin", step[2]])
        _run(["git", "-C", str(dest), "checkout", "--quiet", "--detach", step[2]])
    elif kind == "venv":
        venv = root / step[1]
        if not (venv / "bin/python").exists():
            _run(["uv", "venv", "--quiet", "--python", step[2], str(venv)])
        _run(["uv", "pip", "install", "--quiet", "--python", str(venv / "bin/python"), *[fill(p) for p in step[3]]])
    elif kind == "pth":
        target = next((root / step[2]).glob("lib/python*/site-packages"))
        site = next((root / step[1]).glob("lib/python*/site-packages"))
        (site / f"{step[2]}.pth").write_text(str(target) + "\n", encoding="utf-8")
    elif kind == "cargo":
        cmd = [fill(p) for p in step[2]]
        env = _rust_env()
        if cmd[0] == "cargo":
            cmd = _cargo(env) + cmd[1:]
        else:  # a build script that calls cargo itself
            _cargo(env)
        subprocess.run(cmd, cwd=root / step[1], check=True, env=env, stdin=subprocess.DEVNULL)
    elif kind == "run":
        _run([fill(p) for p in step[2]], cwd=root / step[1])
    elif kind == "arduino_core":  # arduino-cli checks each archive against the checksums of its maker's index
        home = root / "arduino-cli"
        cfg = home / "arduino-cli.yaml"
        if not cfg.is_file():
            cfg.write_text(f"directories:\n  data: {home}/data\n  downloads: {home}/staging\n  user: {home}/user\n", encoding="utf-8")
        cli = [str(home / "arduino-cli"), "--config-file", str(cfg)]
        index = _slim_index(step[1], step[2], step[3], home).as_uri()
        if index not in cfg.read_text(encoding="utf-8"):
            _run([*cli, "config", "add", "board_manager.additional_urls", index])
        _run([*cli, "core", "update-index"], timeout=600)
        have = home / "data/packages" / step[1].split(":")[0]
        if any(have.glob("hardware/*/*/platform.txt")) and not all((have / "tools" / t).is_dir() for t in step[3]):  # an installed core is not completed, only made anew
            _run([*cli, "core", "uninstall", step[1].split("@")[0]])
        for again in (True, True, False):  # a broken download is gone on with, not begun again
            try:
                _run([*cli, "core", "install", step[1]], timeout=7200)
                break
            except RuntimeError as exc:
                if not again or "ownload" not in str(exc):
                    raise
        shutil.rmtree(home / "staging/packages", ignore_errors=True)
    elif kind == "docker_pull":
        _run(["docker", "pull", "--quiet", step[1]])
    elif kind == "apt_unpack":
        dest = root / step[2]
        if (dest / "root/usr/bin/prusa-slicer").exists():
            return
        debs = dest / "debs"
        debs.mkdir(parents=True, exist_ok=True)
        _run(["apt-get", "download", *step[1]], cwd=debs)
        for deb in sorted(debs.glob("*.deb")):
            _run(["dpkg-deb", "-x", str(deb), str(dest / "root")])
    elif kind == "write":
        path = root / step[1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(step[2], encoding="utf-8")
        path.chmod(step[3])
    elif kind == "mkdir":
        (root / step[1]).mkdir(parents=True, exist_ok=True)
    elif kind == "part_catalogue":
        from . import part_catalogue

        part_catalogue.build(root / step[1])
    else:
        raise ValueError(f"unknown step {kind}")


def plan(names: list[str]) -> list[dict[str, Any]]:
    out = []
    for name in names:
        recipe = BY_NAME[name]
        out.append({"name": name, "version": recipe.version, "size_mb": recipe.size_mb, "needs": list(recipe.needs),
                    "steps": [s[0] for s in recipe.steps], "env": recipe.env})
    return out


def install(names: list[str], root: Path | None = None, *, say: Callable[[str], None] = print) -> dict[str, Any]:
    """Install the named tools (CadQuery first when mesh2cad needs it) and rewrite tools.env with all that run."""
    root = root or tools_dir()
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        raise ValueError(f"no recipe for {unknown}; known: {sorted(BY_NAME)}")
    if "mesh2cad" in names and "CadQuery" not in names:
        names = ["CadQuery", *names]
    results = {}
    for name in names:
        recipe = BY_NAME[name]
        missing = [n for n in recipe.needs if shutil.which(n) is None]
        if missing:
            results[name] = {"ok": False, "why": "needs " + ", ".join(missing) + " on PATH"}
            say(f"skip {name}: {results[name]['why']}")
            continue
        have = root
        while not have.exists():
            have = have.parent
        free = shutil.disk_usage(have).free // 10**6
        if recipe.size_mb >= 1000 and free < recipe.size_mb * 1.25 + LEAVE_FREE_MB and not _probe(recipe, recipe.values(root))[0]:
            results[name] = {"ok": False, "why": f"it takes about {recipe.size_mb} MB and a quarter more while it installs, {free} MB are free, and HS leaves {LEAVE_FREE_MB} MB of the disk alone"}
            say(f"skip {name}: {results[name]['why']}")
            continue
        say(f"install {name} {recipe.version} (about {recipe.size_mb} MB)")
        try:
            for step in recipe.steps:
                _step(step, root)
            ok, why = _probe(recipe, recipe.values(root), timeout=300)
            results[name] = {"ok": ok, **({"why": why} if why else {})}
        except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            results[name] = {"ok": False, "why": str(exc)[-400:]}
        say(f"  {'ok' if results[name]['ok'] else 'failed: ' + results[name]['why']}")
    values = dict(read_env_file(root))
    values.pop("HARDWARE_SPLICER_TOOLS_DIR", None)
    for row in status(root)["tools"]:
        if row["state"] == "installed":
            values.update(row["env"])
    write_env_file(root, values)
    return {"tools_dir": str(root), "results": results}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="hs-tools", description="Install and check the outside programs HS drives.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status", help="what is installed, missing, bundled or set up by hand")
    st.add_argument("--json", action="store_true")
    ins = sub.add_parser("install", help="install tools by name (see 'status'), or --all")
    ins.add_argument("names", nargs="*")
    ins.add_argument("--all", action="store_true")
    ins.add_argument("--dry-run", action="store_true", help="show what would be fetched and built")
    sub.add_parser("env", help="print tools.env")
    args = ap.parse_args(argv)
    if args.cmd == "status":
        report = status()
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"tools folder: {report['tools_dir']}")
            for row in report["tools"]:
                extra = row.get("why") or row.get("note") or row.get("version") or ""
                print(f"  {row['state']:<10} {row['name']}" + (f"  ({extra})" if extra else ""))
        return 0
    if args.cmd == "env":
        sys.stdout.write((tools_dir() / ENV_FILE).read_text(encoding="utf-8") if (tools_dir() / ENV_FILE).is_file() else "")
        return 0
    names = list(BY_NAME) if args.all else args.names
    if not names:
        ap.error("name the tools to install, or pass --all")
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        ap.error(f"no recipe for {unknown}; known: {sorted(BY_NAME)}")
    if args.dry_run:
        print(json.dumps({"tools_dir": str(tools_dir()), "plan": plan(names)}, indent=2))
        return 0
    result = install(names)
    return 0 if all(r["ok"] for r in result["results"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
