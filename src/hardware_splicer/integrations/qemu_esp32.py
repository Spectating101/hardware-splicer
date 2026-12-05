"""Run a MicroPython module on an emulated ESP32-C3 and compare it with the same module on a PC.

Espressif's QEMU build (GPL-2.0, https://github.com/espressif/qemu, run as a separate program) emulates the ESP32-C3's CPU,
flash and UART. HS boots the pinned MicroPython image in it, copies the firmware's own module onto the emulated board's file
system, runs a test script there and on the host Python, and lines the two outputs up. That catches what a PC test cannot:
MicroPython's 32-bit floats, its unordered dictionaries and any syntax or library gap the board's interpreter has.

What it does not do: the emulated chip has no Wi-Fi, PWM or ADC, so a module that talks to them cannot run there. Keep the
logic that decides (limits, cut-offs, parsing) in a hardware-free module, as the salvage rover's ``rover_logic.py`` is, and
run that. The result is evidence about the logic on the target interpreter; it approves nothing.

The test script prints each result as a line starting with ``@@HS|`` and ends with ``print("@@HS|END")``.
"""
from __future__ import annotations

import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

QEMU_ENV = "HARDWARE_SPLICER_QEMU_RISCV32"
IMAGE_ENV = "HARDWARE_SPLICER_ESP32C3_MICROPYTHON"
MARK = "@@HS|"
FLASH_BYTES = 4 * 1024 * 1024
BOUNDARY = (
    "The module's own logic run on the ESP32-C3 MicroPython interpreter (Espressif QEMU, GPL-2.0, run as a separate program) "
    "and on the host Python. Wi-Fi, PWM, ADC and timing are not emulated, so this says nothing about them; it approves nothing."
)
_FLOAT = re.compile(r"-?\d+\.\d+(?:e[+-]?\d+)?")


class Esp32QemuError(RuntimeError):
    """The emulated board could not run the script."""


class Esp32QemuUnavailable(Esp32QemuError):
    """QEMU or the MicroPython image is not installed."""


def _tool(env: str, default_rel: str) -> Path | None:
    from .. import outside_tools_setup as ots

    given = os.environ.get(env)
    if given is None:
        given = ots.read_env_file().get(env)
    if given is None:
        given = str(ots.tools_dir() / default_rel)
    path = Path(given).expanduser() if given.strip() else None
    return path if path and path.is_file() else None


def qemu_binary() -> Path | None:
    return _tool(QEMU_ENV, "qemu-esp32/qemu/bin/qemu-system-riscv32")


def micropython_image() -> Path | None:
    return _tool(IMAGE_ENV, "qemu-esp32/ESP32_GENERIC_C3-20260824-v1.29.0.bin")


def _sandbox(work: Path, argv: list[str]) -> list[str]:
    """Inside bwrap when it is installed: read-only filesystem, no network, only the work folder writable."""
    if shutil.which("bwrap") is None:
        return argv
    return ["bwrap", "--unshare-net", "--unshare-pid", "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--bind", str(work), str(work), *argv]


def _marked(text: str) -> list[str]:
    return [ln[len(MARK):] for ln in text.replace("\r", "").split("\n") if ln.startswith(MARK)]


def run_on_host(modules: list[Path], script: str, work: Path, timeout_s: int = 60) -> list[str]:
    """The same script on the host Python, with the modules importable, in a sandbox with no network."""
    host = work / "host"
    host.mkdir(parents=True, exist_ok=True)
    for module in modules:
        shutil.copy2(module, host / module.name)
    (host / "vector.py").write_text(script, encoding="utf-8")
    done = subprocess.run(_sandbox(work, [sys.executable, "-I", "-c", "import sys; sys.path.insert(0, '.'); exec(open('vector.py').read())"]),
                          cwd=host, capture_output=True, text=True, timeout=timeout_s, stdin=subprocess.DEVNULL,
                          env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    lines = _marked(done.stdout)
    if not lines or lines[-1] != "END":
        raise Esp32QemuError("the script did not finish on the host: " + (done.stderr.strip()[-300:] or "no END line"))
    return lines[:-1]


def run_on_c3(modules: list[Path], script: str, work: Path, timeout_s: int = 120) -> dict[str, Any]:
    """Boot MicroPython on an emulated ESP32-C3, put the modules on its file system, run the script, collect its lines."""
    qemu, image = qemu_binary(), micropython_image()
    if qemu is None or image is None:
        raise Esp32QemuUnavailable("needs QEMU and the MicroPython image (hs-tools install qemu-esp32)")
    flash = work / "flash.bin"
    blob = image.read_bytes()
    flash.write_bytes(blob + b"\xff" * (FLASH_BYTES - len(blob)))
    cmd = _sandbox(work, [str(qemu), "-nographic", "-machine", "esp32c3", "-drive", f"file={flash},if=mtd,format=raw"])
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=work,
                            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    seen = b""

    def read_until(token: bytes, seconds: float) -> bool:
        nonlocal seen
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([proc.stdout], [], [], 0.5)
            if ready:
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    return False
                seen += chunk
                if token in seen:
                    return True
        return False

    def send(data: bytes) -> None:
        for i in range(0, len(data), 256):  # the chip's UART has a small FIFO: a steady stream of short writes
            proc.stdin.write(data[i:i + 256])
            proc.stdin.flush()
            time.sleep(0.05)

    try:
        if not read_until(b">>> ", 90):
            raise Esp32QemuError("MicroPython did not reach its prompt")
        boot_s = round(time.time() - t0, 1)
        banner = next((ln for ln in seen.decode(errors="replace").replace("\r", "").split("\n") if ln.startswith("MicroPython")), "")
        seen = b""
        upload = "".join(f"_f = open({m.name!r}, 'w'); _f.write({m.read_text(encoding='utf-8')!r}); _f.close()\n"
                         f"print({MARK + 'UP|' + m.name + '|'!r} + str(len(open({m.name!r}).read())))\n" for m in modules)
        send(b"\x05")  # paste mode
        time.sleep(0.3)
        send((upload + script).encode("utf-8"))
        send(b"\x04")
        if not read_until(("\r\n" + MARK + "END\r\n").encode(), timeout_s):
            raise Esp32QemuError("the script did not finish on the emulated board; its last output: "
                                 + seen.decode(errors="replace")[-300:].replace("\r", ""))
    finally:
        proc.kill()
        proc.wait(timeout=10)
    lines = _marked(seen.decode(errors="replace"))
    uploaded = {ln.split("|")[1]: int(ln.split("|")[2]) for ln in lines if ln.startswith("UP|")}
    for module in modules:
        sent = len(module.read_text(encoding="utf-8"))
        if uploaded.get(module.name) != sent:
            raise Esp32QemuError(f"{module.name} reached the board damaged ({uploaded.get(module.name)} of {sent} characters)")
    return {"micropython": banner, "boot_seconds": boot_s, "seconds": round(time.time() - t0, 1),
            "lines": [ln for ln in lines if not ln.startswith("UP|") and ln != "END"]}


def _round_floats(line: str) -> str:
    return _FLOAT.sub(lambda m: f"{float(m.group()):.4g}", line)


def classify(host: str, target: str) -> str:
    """identical; float_or_order_only (the same tokens once floats are rounded to 4 digits, whatever their order); or differs."""
    if host == target:
        return "identical"
    split = lambda s: sorted(t for t in re.split(r"[\s,{}()\[\]'\"]+", _round_floats(s)) if t)  # noqa: E731
    return "float_or_order_only" if split(host) == split(target) else "differs"


def compare(modules: list[Path | str], script: str | Path, *, work_dir: Path | str | None = None, timeout_s: int = 120) -> dict[str, Any]:
    """Run ``script`` against ``modules`` on the emulated ESP32-C3 and on the host; line up the two outputs."""
    paths = [Path(m).resolve() for m in modules]
    for p in paths:
        if p.suffix != ".py" or not p.is_file():
            raise Esp32QemuError(f"{p} is not a Python file")
    text = script.read_text(encoding="utf-8") if isinstance(script, Path) else str(script)
    work = Path(work_dir).resolve() if work_dir else Path(tempfile.mkdtemp(prefix="hs-c3-"))
    work.mkdir(parents=True, exist_ok=True)
    target = run_on_c3(paths, text, work, timeout_s=timeout_s)
    host = run_on_host(paths, text, work)
    tl = target["lines"]
    rows = [{"line": i, "host": h, "target": tl[i] if i < len(tl) else None,
             "kind": classify(h, tl[i]) if i < len(tl) else "differs"} for i, h in enumerate(host)]
    counts = {k: sum(1 for r in rows if r["kind"] == k) for k in ("identical", "float_or_order_only", "differs")}
    return {"tool": "qemu-esp32", "micropython": target["micropython"], "boot_seconds": target["boot_seconds"], "seconds": target["seconds"],
            "lines": len(host), "target_lines": len(tl), **counts, "differing": [r for r in rows if r["kind"] != "identical"],
            "approved": False}


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("script")
    ap.add_argument("modules", nargs="+")
    args = ap.parse_args(argv)
    try:
        out = compare(args.modules, Path(args.script))
    except Esp32QemuError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(out, indent=1))
    return 0 if out["differs"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
