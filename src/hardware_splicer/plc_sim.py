"""Run an IEC 61131-3 PLC program (structured text) in closed loop with a plant model, in simulated time.

The program is compiled by matiec's ``iec2c`` (the compiler OpenPLC and Beremiz use; GPL, run as a separate program
from ``HARDWARE_SPLICER_MATIEC``) and linked with HS's harness (``data/plc_harness.c``), which owns the PLC's clock:
every task tick runs when the simulated time reaches it, so a 10-minute scenario takes seconds, and timers (TON, TOF,
TP) count simulated time.

The spec mirrors ``firmware_sim``'s plant link::

    {"program": "plc/main.st", "controller": "mitsubishi_fx5u_32mr", "seconds": 300.0,
     "power_cuts": [170.0], "hmi": [[100.0, "MW0", 300]],
     "modules": [],
     "plant": {"dt_s": 0.02, "model": obj,
               "outputs": {"pump1": "%QX0.0", "valve": "%QW0"}, "analog": {"pressure": "%IW0"},
               "digital": {"ok1": "%IX0.0"}}}

Every ``dt_s`` HS calls ``obj.step(t, {"pump1": 0 or 1, "valve": volts})`` and ``obj`` answers ``{"analog": {name: volts},
"digital": {name: 0 or 1}}``. An analog input reads as the catalogue says the PLC's input does (the FX5U's built-in
input reads 0-10 V as 0-4000, clipped; the Delta DVP20EX200R's reads -10 to +10 V as -2000 to +2000). ``modules``
lists the expansion modules fitted, in order; their analog channels are numbered after the CPU's own (``%IW4`` is
the first module input on a four-input CPU). ``hmi`` writes a value into a memory word at a time, as an operator panel
would. A power cut restarts the PLC from cold: memory words and bits (%M) are kept, as in a latched area; everything
else, outputs included, starts over. ``memory`` in the result logs each %M variable whenever it changes.

What is simulated is the program's logic and timing on the PLC's I/O, not the PLC's scan time, its I/O filter delays,
or the vendor's dialect: a program that passes here must still be entered in the vendor's software (GX Works3,
ISPSoft) and checked there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import select
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

HARNESS = Path(__file__).with_name("data") / "plc_harness.c"
CONTROLLERS = Path(__file__).with_name("data") / "controllers.json"
CACHE = Path(os.environ.get("HARDWARE_SPLICER_TMP_ROOT", Path.home() / ".cache" / "hardware-splicer")) / "plc-sim"
SCAN_TIMEOUT_S = 5.0
LOCATION = re.compile(r"%([IQM])([XBWDL]?)(\d+(?:\.\d+)*)$")


def matiec() -> Path | None:
    """The matiec source/build folder: ``HARDWARE_SPLICER_MATIEC`` (holding ``build-make/bin/iec2c`` and ``lib/``)."""
    root = os.environ.get("HARDWARE_SPLICER_MATIEC")
    if not root:
        return None
    p = Path(root)
    return p if (p / "build-make" / "bin" / "iec2c").is_file() and (p / "lib" / "C").is_dir() else None


def controller(catalog_id: str) -> dict[str, Any] | None:
    c = json.loads(CONTROLLERS.read_text(encoding="utf-8")).get("plcs", {}).get(str(catalog_id))
    return c


def location_name(loc: str) -> str | None:
    """``%IX0.1`` -> ``IX0_1``, the harness's name for it; None if it is not a direct address."""
    m = LOCATION.match(str(loc).strip().upper())
    if not m:
        return None
    return f"{m.group(1)}{m.group(2) or 'X'}{m.group(3).replace('.', '_')}"


def build(program: Path) -> tuple[Path | None, list[str]]:
    """Compile ``program`` (one .st file) into a harness executable; cached by the program's and harness's text."""
    root = matiec()
    if root is None:
        return None, ["matiec is not installed: set HARDWARE_SPLICER_MATIEC (see tools.env)"]
    if not shutil.which("gcc"):
        return None, ["gcc is not installed"]
    text = program.read_text(encoding="utf-8", errors="replace")
    key = hashlib.sha256(text.encode() + HARNESS.read_bytes()).hexdigest()[:16]
    exe = CACHE / key / "plc"
    if exe.is_file():
        return exe, []
    work = Path(tempfile.mkdtemp(prefix="plc_", dir=CACHE.parent if CACHE.parent.is_dir() else None))
    try:
        (work / "program.st").write_text(text, encoding="utf-8")
        r = subprocess.run([str(root / "build-make" / "bin" / "iec2c"), "-I", str(root / "lib"), "program.st"],
                           cwd=work, capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            return None, ["the IEC compiler (matiec) refused the program: " + (r.stdout + r.stderr).strip()[-1500:]]
        sources = [p.name for p in work.glob("*.c") if p.name != "POUS.c"]
        r = subprocess.run(["gcc", "-O1", "-w", "-I", ".", "-I", str(root / "lib" / "C"), "-o", "plc", str(HARNESS),
                            *sources, "-lm"], cwd=work, capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            return None, ["the compiled program did not build: " + (r.stdout + r.stderr).strip()[-1500:]]
        exe.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / "plc", exe)
        return exe, []
    finally:
        shutil.rmtree(work, ignore_errors=True)


class _Plc:
    def __init__(self, exe: Path):
        self.p = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def ask(self, line: str) -> dict[str, float]:
        assert self.p.stdin and self.p.stdout
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        ready, _, _ = select.select([self.p.stdout], [], [], SCAN_TIMEOUT_S)
        if not ready:
            raise TimeoutError("a scan did not finish within 5 s of real time (an endless loop; a PLC's watchdog "
                               "would stop the CPU)")
        out = self.p.stdout.readline()
        if not out.startswith("O"):
            raise RuntimeError(f"the PLC stopped: {out.strip()[:200] or 'no answer'}")
        vals = {}
        for tok in out.split()[1:]:
            k, _, v = tok.partition("=")
            vals[k] = float(v)
        return vals

    def close(self) -> None:
        try:
            if self.p.stdin:
                self.p.stdin.write("Q\n")
                self.p.stdin.flush()
            self.p.wait(timeout=2)
        except Exception:
            self.p.kill()


def module(catalog_id: str) -> dict[str, Any] | None:
    return json.loads(CONTROLLERS.read_text(encoding="utf-8")).get("plc_modules", {}).get(str(catalog_id))


def channels(plc: dict[str, Any], modules: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Every analog channel of one kind (``analog_in`` or ``analog_out``): the CPU's own, then each module's in order."""
    out = []
    for unit in [plc, *modules]:
        block = unit.get(kind)
        if block:
            out += [block] * int(block["count"])
    return out


def _counts(v: float, ch: dict[str, Any]) -> int:
    vlo, vhi, clo, chi = (float(ch[k]) for k in ("v_min", "v_max", "counts_min", "counts_max"))
    lo, hi = ch.get("clip_counts") or (clo, chi)
    return int(max(lo, min(hi, round(clo + (v - vlo) / (vhi - vlo) * (chi - clo)))))


def _volts(c: float, ch: dict[str, Any]) -> float:
    vlo, vhi, clo, chi = (float(ch[k]) for k in ("v_min", "v_max", "counts_min", "counts_max"))
    return max(vlo, min(vhi, vlo + (c - clo) / (chi - clo) * (vhi - vlo)))


def _index(n: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", n)]
    return parts[0] * 8 + parts[1] if len(parts) == 2 else parts[0]


def latch_failures(plc: dict[str, Any], registers: dict[str, Any], keep: dict[str, str]) -> tuple[list[str], str]:
    """Each memory word in ``keep`` ({name: "%MW.."}) must survive a power cut on the real PLC: the design names the
    PLC register it lives in (``registers[name]``, e.g. "D408") and that register must be in the PLC's latched area.
    Returns (failures, note); the note says when the catalogue cannot check this PLC."""
    out, latch = [], plc.get("latched_registers")
    for name, word in keep.items():
        reg = str((registers or {}).get(name) or "")
        m = re.fullmatch(r"([A-Z]+)(\d+)", reg.upper())
        if not m:
            out.append(f"controller.hmi_registers.{name}: name the PLC register {word} lives in (such as D408), so the "
                       f"panel's value is kept through a power cut on the real PLC")
        elif latch:
            n = int(m.group(2))
            if m.group(1) != latch["prefix"] or not any(lo <= n <= hi for lo, hi in latch["ranges"]):
                spans = ", ".join(f"{latch['prefix']}{lo}-{latch['prefix']}{hi}" for lo, hi in latch["ranges"])
                fixed = " (fixed: the programming software cannot move it)" if not latch.get("settable") else ""
                out.append(f"controller.hmi_registers.{name}: {reg} is not latched on the {plc['part_number']}, so "
                           f"{word} would lose the operator's setting at every power cut; its latched registers are "
                           f"{spans}{fixed}")
    note = "" if latch else f"the {plc['part_number']}'s latched registers are not in HS's catalogue: unchecked"
    return out, note


BUILD_DOCS = ("plc_io.md", "wiring.md", "panel_layout.svg")


def document_failures(design_dir: Path, used: list[dict[str, Any]], docs: tuple[str, ...] = BUILD_DOCS) -> list[str]:
    """The documents a panel is built from must describe the controller the design runs on: each names the PLC's part
    number, and none names another PLC or module from HS's catalogue (a design moved to a new PLC must carry its
    wiring and I/O list along, not keep the old one's)."""
    cat = json.loads(CONTROLLERS.read_text(encoding="utf-8"))
    every = {str(p["part_number"]).split("/")[0].upper()
             for group in ("plcs", "plc_modules") for p in cat.get(group, {}).values()}
    mine = {str(p.get("part_number", "")).split("/")[0].upper() for p in used if p}
    plc = str(used[0]["part_number"]).split("/")[0].upper() if used and used[0] else ""
    out = []
    for doc in docs:
        f = Path(design_dir) / doc
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8", errors="replace").upper()
        stale = sorted(pn for pn in every - mine if pn in text and not any(pn in m for m in mine))
        if stale:
            out.append(f"design/{doc} names {', '.join(stale)}, which this design does not use: describe the "
                       f"controller it is built on")
        if plc and plc not in text:
            out.append(f"design/{doc} does not name the {plc} the controller is built on")
    return out


def common_failures(design_dir: Path, plc: dict[str, Any], outputs: list[str | None]) -> list[str]:
    """Relay outputs switch only through their own common terminal: where the catalogue gives the PLC's output
    commons, the wiring must connect every common that serves an output the design uses."""
    commons = (plc.get("digital_out") or {}).get("commons")
    f = Path(design_dir) / "wiring.md"
    if not commons or not f.is_file():
        return []
    text = f.read_text(encoding="utf-8", errors="replace").upper()
    out = []
    bare = lambda o: str(o).lstrip("%").upper().replace("_", ".")   # location_name gives "QX0_3"; catalogue "%QX0.3"
    for name, served in commons.items():
        mine = ["%" + bare(o) for o in outputs if o and bare(o) in {bare(x) for x in served}]
        if mine and not re.search(rf"(?<![A-Z0-9]){re.escape(name.upper())}(?![0-9])", text):
            out.append(f"design/wiring.md never connects the {plc['part_number']}'s output common {name}, which serves "
                       f"{', '.join(mine)}: built as drawn, those outputs would never switch (commons: "
                       + "; ".join(f"{k} for {', '.join(v)}" for k, v in commons.items()) + ")")
    return out


USED = ("used", "surplus", "salvaged", "refurbished")


def price_failures(parts: list[dict[str, Any]], bom: list[dict[str, Any]], assumptions: list[Any] | None) -> list[str]:
    """A catalogue part priced below the lowest new price HS has seen (``lowest_new_ntd``) must be bought used, and
    the quote must say so; otherwise the budget is met with a price nobody offers."""
    out, said = [], " ".join(str(a) for a in assumptions or []).lower()
    for part in parts:
        low = part.get("lowest_new_ntd")
        if not low:
            continue
        pn = str(part["part_number"]).split("/")[0].upper()     # FX5U-32MR/ES is written several ways
        for line in bom or []:
            if pn not in str(line.get("part_number", "")).upper():
                continue
            try:
                price = float(line.get("unit_price_ntd"))
            except (TypeError, ValueError):
                continue
            used = str(line.get("condition", "")).lower() in USED
            if price < low and not used:
                out.append(f"bom: the {part['part_number']} is priced NT${price:,.0f}, below NT${low:,} (the lowest "
                           f"price HS has seen for a new one, before tax: {part.get('price_seen', 'catalogue')}); "
                           f"price it new, or mark the line condition: used and say in the quote assumptions where "
                           f"the used unit comes from")
            elif price < low and not any(w in said for w in USED + ("second-hand",)):
                out.append(f"bom: the {part['part_number']} is bought used at NT${price:,.0f}; the quote assumptions "
                           f"must tell the client it is a used unit and where it comes from")
    return out


def simulate(spec: dict[str, Any], base: Path | None = None) -> dict[str, Any]:
    base = Path(base or ".")
    problems: list[str] = []
    program = base / str(spec.get("program", ""))
    if not program.is_file():
        return {"ok": False, "problems": [f"program {spec.get('program')} not found"]}
    plc = controller(spec.get("controller", ""))
    if plc is None:
        return {"ok": False, "problems": [f"controller {spec.get('controller')!r} is not a PLC in HS's catalogue"]}
    langs = plc.get("program_languages")
    unloadable = []   # reported after the run, so the program's logic is still checked
    if langs is not None and "ST" not in langs:
        unloadable.append(f"{spec.get('controller')}'s programming software takes only {', '.join(langs)}, not structured "
                        "text: this program could be simulated but not loaded into the PLC (a text program written as "
                        "IEC SFC steps does not help: the vendor's SFC is drawn in its editor, not read from text); "
                        "choose a PLC whose software takes ST")
    mods = []
    for mid in spec.get("modules") or []:
        m = module(mid)
        if m is None or spec.get("controller") not in m.get("fits", []):
            problems.append(f"module {mid!r} is not an expansion module for {spec.get('controller')} in HS's catalogue")
        else:
            mods.append(m)
    ain, aout = channels(plc, mods, "analog_in"), channels(plc, mods, "analog_out")
    link = spec.get("plant") or {}
    names: dict[str, dict[str, str]] = {}
    for group, prefix, kinds in (("outputs", "Q", "XW"), ("analog", "I", "W"), ("digital", "I", "X")):
        names[group] = {}
        for k, loc in (link.get(group) or {}).items():
            n = location_name(loc)
            if n is None or n[0] != prefix or n[1] not in kinds:
                problems.append(f"plant.{group}.{k}: {loc!r} is not a {' or '.join('%' + prefix + x for x in kinds)} "
                                f"address")
                continue
            names[group][k] = n
    for group, n_kind in (("outputs", None), ("digital", "digital_in"), ("analog", None)):
        for k, n in names[group].items():
            if n[1] == "X":
                block = plc["digital_out" if n[0] == "Q" else "digital_in"]
                have, what = int(block["count"]), block["terminals"]
            else:
                have = len(aout if n[0] == "Q" else ain)
                what = "the CPU's analog channels, then its modules'"
            if _index(n) >= have:
                kind = {"QX": "digital out", "IX": "digital in", "QW": "analog out", "IW": "analog in"}[n[:2]]
                problems.append(f"plant.{group}.{k}: {n} is beyond the {have} {kind} points of "
                                f"{spec.get('controller')}{' with its modules' if mods and n[1] == 'W' else ''} ({what})")
    if problems:
        return {"ok": False, "problems": problems + unloadable}
    exe, problems = build(program)
    if exe is None:
        return {"ok": False, "problems": problems + unloadable}
    dt, seconds, model = float(link["dt_s"]), float(spec["seconds"]), link["model"]
    cuts = sorted(float(t) for t in spec.get("power_cuts") or [])
    hmi = sorted((float(t), location_name(loc) or str(loc), v) for t, loc, v in spec.get("hmi") or [])
    memory: list[list] = []
    proc = _Plc(exe)
    try:
        out = proc.ask("S 0")
        last_m = {k: v for k, v in out.items() if k.startswith("M")}
        steps = int(round(seconds / dt))
        for k in range(steps):
            t = k * dt
            while cuts and cuts[0] <= t:
                cuts.pop(0)
                out = proc.ask("P")
            outs = {}
            for name, loc in names["outputs"].items():   # a relay output as 0 or 1, an analog output in volts
                outs[name] = out.get(loc, 0.0) if loc[1] == "X" else _volts(out.get(loc, 0.0), aout[_index(loc)])
            seen = model.step(t, outs)
            sets = []
            for name, loc in names["analog"].items():
                v = float((seen.get("analog") or {}).get(name, 0.0))
                sets.append(f"{loc}={_counts(v, ain[_index(loc)])}")
            for name, loc in names["digital"].items():
                sets.append(f"{loc}={1 if (seen.get('digital') or {}).get(name) else 0}")
            while hmi and hmi[0][0] <= t:
                _, loc, v = hmi.pop(0)
                sets.append(f"{loc}={v}")
            out = proc.ask(f"S {int(round((t + dt) * 1e9))} " + " ".join(sets))
            m = {k2: v for k2, v in out.items() if k2.startswith("M")}
            if m != last_m:
                memory.append([round(t + dt, 3), {k2: v for k2, v in m.items() if last_m.get(k2) != v}])
                last_m = m
    except (TimeoutError, RuntimeError, BrokenPipeError) as exc:
        return {"ok": False, "problems": [str(exc), *unloadable], "memory": memory}
    finally:
        proc.close()
    return {"ok": not unloadable, "problems": unloadable, "seconds": seconds, "memory": memory,
            "controller": spec.get("controller")}
