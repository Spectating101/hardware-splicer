"""Compile an Arduino sketch with arduino-cli and report whether it builds and how much flash and RAM it uses.

    python -m hardware_splicer.firmware_compile path/to/sketch.ino --fqbn arduino:avr:uno

HS writes and reviews firmware but, until this module, never compiled any. arduino-cli (Apache-2.0 for the CLI,
cores under their own licences) runs as a separate program from ``HARDWARE_SPLICER_ARDUINO_CLI`` (default: ``arduino-cli/`` in
``HARDWARE_SPLICER_TOOLS_DIR``), with its own config file beside it so cores and libraries stay out of the user's Arduino folders. The check
installs nothing: a core or library the sketch needs and the tools folder lacks is reported, not fetched.

A sketch that compiles is not proof the firmware works: it only rules out syntax, missing symbols and a build that does
not fit the board.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import bounded_process

SCHEMA = "hardware_splicer.firmware_compile.v1"
RAM_WARN = 0.75  # an AVR with globals over 75% of RAM leaves little for the stack; the IDE warns from about this point


def cli_path() -> Path | None:
    env = os.environ.get("HARDWARE_SPLICER_ARDUINO_CLI")
    tools = os.environ.get("HARDWARE_SPLICER_TOOLS_DIR")
    cands = [Path(env)] if env else []
    cands += [Path(tools) / "arduino-cli" / "arduino-cli"] if tools else []
    cands += [Path(shutil.which("arduino-cli") or "/nonexistent")]
    for cand in cands:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def _config(cli: Path) -> list[str]:
    cfg = cli.parent / "arduino-cli.yaml"
    return ["--config-file", str(cfg)] if cfg.is_file() else []


def _usage(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    flash = re.search(r"Sketch uses (\d+) bytes \((\d+)%\) of program storage space\. Maximum is (\d+)", text)
    ram = re.search(r"Global variables use (\d+) bytes \((\d+)%\) of dynamic memory.*?Maximum is (\d+)", text, re.S)
    if flash:
        out["flash_bytes"], out["flash_max"] = int(flash[1]), int(flash[3])
        out["flash_share"] = round(int(flash[1]) / int(flash[3]), 3)
    if ram:
        out["ram_bytes"], out["ram_max"] = int(ram[1]), int(ram[3])
        out["ram_share"] = round(int(ram[1]) / int(ram[3]), 3)
    return out


# ------------------------------------------------------------------------------------------- what is tested is what ships
# Firmware HS tests must be the firmware a person flashes. Code that is in the sketch and not in the chip was not tested, whatever
# its comments say, so it is named here, and the checks refuse it.

# Names the compiler, the board or a library's header settles, not the sketch: code they switch off is for another board.
_PLATFORM = re.compile(r"ARDUINO\w*|__AVR\w*|AVR\w*|ESP32\w*|ESP8266\w*|ESP_\w+|STM32\w*|SAMD?\w*|TEENSY\w*|CORE_TEENSY\w*|ENERGIA|RP2040\w*|__cplusplus|__GNUC\w*|__clang\w*"
                       r"|__STDC\w*|__has_include|__OPTIMIZE\w*|__[A-Z]+_MAX__|__SIZEOF_\w+|__FLASH|USBCON|USB_[A-Z]+|F_CPU|RAMEND|RAMSTART|E2END|FLASHEND|SPM_PAGESIZE|PROGMEM|pgm_read_\w+"
                       r"|SDA|SCL|MOSI|MISO|SCK|SS|LED_BUILTIN|TXLED\w*|RXLED\w*|NUM_\w+_PINS|A\d{1,2}|SERIAL_\w+|HAVE_HWSERIAL\d|_USING_\w+|[A-Z]+_vect|BUFFER_LENGTH|TWI_\w+|WIRE_\w+"
                       r"|(?:UBRR|UCSR|TCCR|TIMSK|TIFR|OCR|ICR|TCNT|PRR|PORT|DDR|PIN|PCMSK|PCICR|EICR|EIMSK|ADCSR|ADMUX|MUX|CLKPR|MCUSR|MCUCR|WDTCSR|SPCR|SPSR|TWCR|WGM|COM|CS)\d*[A-L]?\d?[HL]?")
_TYPE = r"(?:unsigned\s+(?:int|long|char|short)|bool|boolean|int|byte|char|short|long|size_t|u?int(?:8|16|32)_t)"
_TOKEN = re.compile(r"\s*(?:(0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)[uUlL]*(?![\w.])|([A-Za-z_]\w*)|(&&|\|\||[=!<>]=|<<|>>|[-+*/%<>!()&|^~?:,]))")


@functools.lru_cache(maxsize=4)
def _toolchain_names(cli: Path) -> frozenset[str]:
    """Every name the installed cores and the compiler's own headers define: a sketch may ask for one without defining it."""
    names: set[str] = set()
    data = cli.parent / "data" / "packages"
    for folder in [*data.glob("*/hardware/*/*/cores"), *data.glob("*/hardware/*/*/libraries"), *data.glob("*/hardware/*/*/variants"), *data.glob("*/tools/avr-gcc/*/avr/include")]:
        for p in folder.rglob("*.h"):
            names |= set(re.findall(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)", p.read_text(encoding="utf-8", errors="replace")))
    return frozenset(names)


def _outside(name: str) -> bool:
    """Whether a name is settled by the compiler, the board or a header that is not the sketch's."""
    cli = cli_path()
    return bool(_PLATFORM.fullmatch(name)) or cli is not None and name in _toolchain_names(cli)


def _bare(text: str) -> tuple[str, list[tuple[int, str]]]:
    """(the code with comments and the insides of strings blanked out, line for line; the comments, by line)."""
    comments: list[tuple[int, str]] = []

    def blank(m: re.Match) -> str:
        s = m.group(0)
        if s[0] == "/":
            line = text.count("\n", 0, m.start()) + 1
            comments.extend((line + i, part) for i, part in enumerate(s.split("\n")))
            return re.sub(r"[^\n]", " ", s)
        return s[0] + re.sub(r"[^\n]", " ", s[1:-1]) + s[-1] if len(s) > 1 else s

    return re.sub(r"//(?:[^\n\\]|\\.|\\\n)*|/\*.*?(?:\*/|\Z)|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'", blank, text, flags=re.S), comments


class _Sum:
    """The value of a C condition: a number, or None where it hangs on something only the chip or another board knows."""

    def __init__(self, text: str, known: Any):
        self.known, self.at, self.toks = known, 0, []
        pos, text = 0, text.strip()
        while pos < len(text):
            m = _TOKEN.match(text, pos)
            if m is None:
                self.toks = None
                return
            self.toks.append(m.group(1) or m.group(2) or m.group(3))
            pos = m.end()

    def value(self) -> int | None:
        if not self.toks:
            return None
        v = self._level(0)
        return v if self.at == len(self.toks) else None

    _LEVELS = (("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="), ("<<", ">>"), ("+", "-"), ("*", "/", "%"))

    def _peek(self) -> str:
        return self.toks[self.at] if self.at < len(self.toks) else ""

    def _level(self, n: int) -> int | None:
        if n == len(self._LEVELS):
            return self._one()
        a = self._level(n + 1)
        while self._peek() in self._LEVELS[n]:
            op = self.toks[self.at]
            self.at += 1
            b = self._level(n + 1)
            if op == "&&":
                a = 0 if a == 0 or b == 0 else None if None in (a, b) else 1
            elif op == "||":
                a = 1 if a or b else None if None in (a, b) else 0
            elif a is None or b is None or op in "/%" and b == 0 or op in ("<<", ">>") and not 0 <= b < 64:
                a = None
            else:
                a = int({"|": a | b, "^": a ^ b, "&": a & b, "==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b, "+": a + b, "-": a - b,
                         "*": a * b}[op] if op not in ("<<", ">>", "/", "%") else a << b if op == "<<" else a >> b if op == ">>" else int(a / b) if op == "/" else a - b * int(a / b))
        return a

    def _one(self) -> int | None:
        t = self._peek()
        self.at += 1
        if t in ("!", "-", "+", "~"):
            v = self._one()
            return None if v is None else int(not v) if t == "!" else -v if t == "-" else ~v if t == "~" else v
        if t == "(":
            v = self._level(0)
            if self._peek() != ")":
                self.at = len(self.toks) + 1
                return None
            self.at += 1
            return v
        if t[:1].isdigit():
            return int(t, 8) if re.fullmatch(r"0[0-7]+", t) else int(t, 0)
        if not re.match(r"[A-Za-z_]", t):
            self.at = len(self.toks) + 1
            return None
        if self._peek() == "(" or t == "defined":  # defined(X), defined X, or a call
            inside = []
            if self._peek() == "(":
                depth = 0
                while self.at < len(self.toks):
                    depth += {"(": 1, ")": -1}.get(self.toks[self.at], 0)
                    inside.append(self.toks[self.at])
                    self.at += 1
                    if depth == 0:
                        break
                inside = inside[1:-1]
            elif self.at < len(self.toks):
                inside = [self.toks[self.at]]
                self.at += 1
            return self.known(inside[0], True) if t == "defined" and len(inside) == 1 else None
        return self.known(t, False)


class _Unit:
    """One file the compiler is given, with the sketch's own headers it includes, read as the preprocessor reads it."""

    def __init__(self, root: Path, unwritten: dict[str, str]):
        self.root, self.unwritten = root, unwritten     # unwritten: names defined only in a comment, and where
        self.macros: dict[str, str | None] = {}
        self.live: dict[Path, str] = {}
        self.dead: list[str] = []

    def _known(self, name: str, asks: bool, deep: int = 0) -> int | None:
        if name in ("true", "false") and not asks:
            return int(name == "true")
        if name in self.macros:
            if asks:
                return 1
            body = self.macros[name]
            return None if body is None or deep > 8 else 0 if not body.strip() else _Sum(body, lambda n, a: self._known(n, a, deep + 1)).value()
        return None if name not in self.unwritten and _outside(name) else 0

    def _why(self, cond: str) -> str:
        names = [n for n in dict.fromkeys(re.findall(r"[A-Za-z_]\w*", cond)) if n != "defined" and (n in self.unwritten or not _outside(n))]
        for n in names:
            if n not in self.macros:
                return f"`{n}` is defined only in a comment ({self.unwritten[n]})" if n in self.unwritten else f"nothing in the sketch defines `{n}`"
        return " and ".join(f"`{n}` is {(self.macros[n] or '').strip() or 'defined'}" for n in names) or f"`{cond.strip()}` is never so"

    def read(self, path: Path) -> None:
        if path in self.live:
            return
        text = path.read_text(encoding="utf-8", errors="replace")
        code, _ = _bare(text)
        lines, keep = code.split("\n"), []
        self.live[path] = ""
        stack: list[dict[str, Any]] = []
        i = 0
        while i < len(lines):
            first, line = i, lines[i]
            while line.rstrip().endswith("\\") and i + 1 < len(lines):
                i += 1
                line = line.rstrip()[:-1] + " " + lines[i]
            i += 1
            m = re.match(r"\s*#\s*(\w+)\b(.*)", line)
            word, rest = (m.group(1), m.group(2)) if m else ("", "")
            on = all(f["on"] for f in stack)
            if word in ("if", "ifdef", "ifndef"):
                cond = rest if word == "if" else ("!" if word == "ifndef" else "") + f"defined({(rest.split() or ['?'])[0]})"
                f = {"cond": cond, "outer": on, "taken": False, "hid": []}
                self._branch(f, cond, first)
                if not on and stack:
                    self._keep_dead(stack, line)
                stack.append(f)
            elif word in ("elif", "else", "endif") and stack:
                f = stack.pop()
                self._close(path, f, first)
                if word != "endif":
                    self._branch(f, rest if word == "elif" else "1", first, f["cond"])
                    if word == "elif":
                        f["cond"] = rest
                    stack.append(f)
            elif on:
                if word == "define" and (d := re.match(r"\s*(\w+)(\([^)]*\))?(.*)", rest)):
                    sure = all(f["sure"] for f in stack)  # under a condition HS cannot settle, the name's value is not settled either
                    self.macros[d.group(1)] = None if d.group(2) or not sure else d.group(3)
                elif word == "undef":
                    self.macros.pop(rest.strip(), None)
                elif word == "include" and (d := re.match(r'\s*#\s*include\s*"([^"]+)"', text.split("\n")[first])):
                    for base in (path.parent, self.root, self.root / "src"):
                        if (base / d.group(1)).is_file():
                            self.read((base / d.group(1)).resolve())
                            break
                keep.append((first, i, "" if word else line))
            else:
                self._keep_dead(stack, line)
        out = [""] * len(lines)
        for a, _, line in keep:
            out[a] = line
        self.live[path] = "\n".join(out)

    def _keep_dead(self, stack: list[dict[str, Any]], line: str) -> None:
        f = next((f for f in stack if not f["on"]), None)
        if f is not None and line.strip():
            f["hid"].append(line.strip())

    def _branch(self, f: dict[str, Any], cond: str, line: int, before: str = "") -> None:
        v = 0 if f["taken"] else _Sum(cond, self._known).value()
        f.update(on=v != 0, sure=v is not None and f.get("sure", True), line=line, hid=[], why=self._why(before or cond) if f["outer"] and v == 0 else "",
                 default=re.fullmatch(r"\s*!\s*defined\s*\(?\s*(\w+)\s*\)?\s*", cond))
        f["taken"] = f["taken"] or bool(v)      # an unknown condition settles nothing: this branch and the next may both be the one

    def _close(self, path: Path, f: dict[str, Any], line: int) -> None:
        hid = [h for h in f["hid"] if not re.match(r"#\s*(?:error|warning|pragma)\b", h)]
        if f["default"]:  # "#ifndef X, #define X 5": the sketch's own X stands
            hid = [h for h in hid if not re.match(rf"#\s*define\s+{f['default'].group(1)}\b", h)]
        if f["on"] or not f["outer"] or not hid:
            return
        self.dead.append(f"{path.relative_to(self.root)} lines {f['line'] + 1}-{line + 1}: this code is switched off, because {f['why']}")


def _closing(text: str, at: int) -> int:
    """Where the bracket at ``at`` is closed."""
    pair, depth = {"(": ")", "{": "}"}[text[at]], 0
    for i in range(at, len(text)):
        depth += (text[i] == text[at]) - (text[i] == pair)
        if depth == 0:
            return i
    return len(text) - 1


def _statement(text: str, at: int) -> tuple[int, int]:
    """(start, end) of the statement that begins at or after ``at``, a block or up to its semicolon, with any else of its own."""
    while at < len(text) and text[at].isspace():
        at += 1
    if at < len(text) and text[at] == "{":
        return at, _closing(text, at) + 1
    if m := re.compile(r"(?:if|while|for|switch)\s*(?:constexpr\s*)?\(").match(text, at):
        end = _statement(text, _closing(text, m.end() - 1) + 1)[1]
        while text.startswith("if", at) and (e := re.compile(r"\s*else\b").match(text, end)):
            end = _statement(text, e.end())[1]
        return at, end
    i = at
    while i < len(text) and text[i] != ";":
        i = _closing(text, i) + 1 if text[i] in "({" else i + 1
    return at, min(i + 1, len(text))


def _constants(code: str, macros: dict[str, str | None]) -> dict[str, int]:
    """Names in the code whose value never changes: const, constexpr, plain #defines, and flags that are only ever asked."""
    out: dict[str, int] = {}

    def look(name: str, asks: bool, deep: int = 0) -> int | None:
        if name in ("true", "false", "HIGH", "LOW"):
            return int(name in ("true", "HIGH"))
        if name in out:
            return out[name]
        body = macros.get(name)
        return _Sum(body, lambda n, a: look(n, a, deep + 1)).value() if body and deep < 8 and not asks else None

    for m in re.finditer(rf"\b(?:(?:const|constexpr)\s+(?:static\s+)?{_TYPE}|{_TYPE}\s+const)\s+([^;{{}}()]*?=[^;]*);", code):
        for part in m.group(1).split(","):
            if (d := re.fullmatch(r"\s*(\w+)\s*=\s*(.+?)\s*", part, re.S)) and (v := _Sum(d.group(2), look).value()) is not None:
                out[d.group(1)] = v
    for m in re.finditer(r"(?m)^\s*(?:static\s+)?bool(?:ean)?\s+(\w+)\s*=\s*(true|false)\s*;", code):
        uses = [u for u in re.finditer(rf"\b{m.group(1)}\b", code) if u.start() != m.start(1)]
        # only ever asked, as "if (flag" or "&& !flag": never assigned, never handed to anything that could change it
        if code.count("{", 0, m.start()) == code.count("}", 0, m.start()) and uses and \
                all(re.search(r"(?:\b(?:if|while)\s*\(\s*|&&\s*|\|\|\s*)[!(\s]*$", code[:u.start()]) and re.match(r"\s*(?:\)|&&|\|\||[=!]=)", code[u.end():]) for u in uses):
            out[m.group(1)] = int(m.group(2) == "true")
    for name, body in macros.items():
        if body and (v := look(name, False)) is not None:
            out[name] = v
    # a name declared twice may mean something else where it is used
    return {n: v for n, v in out.items() if len(re.findall(rf"\b{_TYPE}\s+(?:const\s+)?[&*]?\s*{n}\b", code)) <= 1}


def _never_runs(name: str, code: str, constants: dict[str, int], own: str) -> list[str]:
    """Code behind a condition that is the same in every run. Only what is certain: a condition with anything else in it is left alone."""
    out: list[str] = []

    def at(i: int) -> str:
        return f"{name} line {code.count(chr(10), 0, i) + 1}"

    def value(cond: str) -> int | None:
        return _Sum(cond, lambda n, asks: constants.get(n, {"true": 1, "false": 0}.get(n))).value()

    for m in re.finditer(r"\b(if|while)\s*(?:constexpr\s*)?\(", code):
        close = _closing(code, m.end() - 1)
        cond = " ".join(code[m.end():close].split())
        v = value(cond)
        if v is None:
            continue
        a, b = _statement(code, close + 1)
        if m.group(1) == "while":
            if v == 0 and code[a:b].strip(" ;{}\n\t"):
                out.append(f"{at(m.start())}: `while ({cond})` never runs what is in it")
            continue
        other = re.compile(r"\s*else\b").match(code, b)
        body = code[a:b]
        if v == 0 and body.strip(" ;{}\n\t"):
            out.append(f"{at(m.start())}: `if ({cond})` is never so, and what it guards never runs")
        elif v and other:
            out.append(f"{at(m.start())}: `if ({cond})` is always so, and its else never runs")
        elif v and re.search(r"\b(?:return\b[^;]*|continue|break)\s*;\s*\}?\s*$", body) and code[b:].lstrip()[:1] not in ("}", ""):
            out.append(f"{at(m.start())}: `if ({cond})` is always so and leaves, and what follows it never runs")
    for m in re.finditer(r"\bfor\s*\([^;()]*;\s*\w+\s*<\s*(\w+)\s*;", code):
        if value(m.group(1)) == 0:
            out.append(f"{at(m.start())}: a loop up to `{m.group(1)}`, which is 0, never runs")
    for m in re.finditer(r"(?:(?<![=!<>])=|[(,{;]|\breturn\b)\s*(!?\s*[A-Za-z_]\w*)\s*\?([^:;?]*):([^;,?]*)", code):
        v = value(m.group(1))
        if v is not None and re.search(r"\w\s*\(", m.group(3 if v else 2)):
            out.append(f"{at(m.start())}: `{m.group(1)} ?` always goes one way, and the other never runs")
    if own:  # the sketch's own functions; a shared header may hold one that only another sketch calls
        depth = [0]
        for ch in own:
            depth.append(depth[-1] + (ch == "{") - (ch == "}"))
        for m in re.finditer(r"(?m)^[ \t]*(?:[A-Za-z_][\w<>*&]*\s+)+[*&]?(\w+)\s*\([^;{}()]*\)\s*\{", own):
            fn = m.group(1)
            if depth[m.start()] or fn in ("setup", "loop", "main", "yield", "if", "while", "for", "switch") or re.match(r"serialEvent|ISR", fn) or "ISR" in m.group(0):
                continue
            used = [u for u in re.finditer(rf"\b{fn}\b", code) if not re.match(r"\s*\([^;{}()]*\)\s*\{", code[u.end():])
                    and not re.search(rf"(?m)^[ \t]*(?:(?!(?:else|return|do)\b)[A-Za-z_][\w<>*&]*\s+)+[*&]?{fn}\s*\([^;{{}}]*\)\s*;", code[code.rfind("\n", 0, u.start()) + 1:code.find("\n", u.end()) if "\n" in code[u.end():] else None])]
            if not used:
                out.append(f"{at(own.count(chr(10), 0, 0) + m.start(1))}: nothing calls `{fn}()`, so it never runs")
    return out


_UNDO = re.compile(r"\bun-?comment(?:s|ed|ing)?\b", re.I)
_SOURCES = (".ino", ".h", ".hpp", ".c", ".cpp", ".S")


def told_to_change(papers: Path) -> list[str]:
    """Where a design's own papers (.md) tell a person to change the firmware before flashing it."""
    return [f"{p.relative_to(papers)} line {i}: \"{line[max(0, m.start() - 40):m.end() + 60].strip()}\" tells a person to change the firmware after it was tested"
            for p in sorted(papers.rglob("*.md")) for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if (m := _UNDO.search(line))]


def not_shipped(sketch: Path | str) -> list[str]:
    """What is in a sketch and would not be in the chip HS tests, each with where and why: code behind a name nothing defines or a condition
    that is never so, a header nothing includes, a function nothing calls, and a comment that tells a person to change the firmware before
    flashing it. Empty when what is tested is what ships."""
    sketch = Path(sketch)
    ino = sketch if sketch.suffix == ".ino" else next(iter(sorted(sketch.glob("*.ino"))), None)
    if ino is None or not ino.is_file():
        return []
    root = ino.parent.resolve()
    ino = root / ino.name
    files = sorted({p.resolve() for pat in ("*", "src/**/*") for p in root.glob(pat) if p.suffix in _SOURCES and p.is_file() and p.resolve().is_relative_to(root)})
    out, unwritten = [], {}
    for p in files:
        for line, said in _bare(p.read_text(encoding="utf-8", errors="replace"))[1]:
            if m := re.search(r"#\s*define\s+(\w+)", said):
                unwritten.setdefault(m.group(1), f"{p.relative_to(root)} line {line}")
            if _UNDO.search(said):
                out.append(f"{p.relative_to(root)} line {line}: \"{said.strip(' /*')[:120]}\" tells a person to change the firmware after it was tested")
    seen: set[Path] = set()
    inos = [ino, *(p for p in files if p.suffix == ".ino" and p != ino)]
    for group in [inos, *([p] for p in files if p.suffix in (".c", ".cpp"))]:  # the Arduino tools join every .ino into one file
        unit = _Unit(root, unwritten)
        for p in group:
            unit.read(p)
        out += [d for d in unit.dead if d not in out]
        code = "\n".join(unit.live.values())
        constants = _constants(code, unit.macros)
        for p, live in unit.live.items():
            if p in seen:
                continue
            ran = [n for n in _never_runs(str(p.relative_to(root)), live, constants, "") if n not in out]
            out += ran
        if group is inos:
            for p in inos:
                out += [n for n in _never_runs(str(p.relative_to(root)), unit.live[p], {}, unit.live[p]) if "nothing calls" in n and not _used_elsewhere(n, unit.live, p)]
        seen |= set(unit.live)
    out += [f"{p.relative_to(root)}: nothing includes this file, so it is not in the firmware" for p in files if p not in seen and p.suffix != ".S"]
    return list(dict.fromkeys(out))


STALE = "the firmware handed in is not all in the chip that would be tested"


def stale(sketch: Path, design_dir: Path | None = None) -> list[str]:
    """``not_shipped`` and ``told_to_change`` as things to put right; the checks run nothing while this has a line in it."""
    found = [*not_shipped(sketch), *(f"design/{w}" for w in (told_to_change(design_dir) if design_dir else []))]
    return [f"{w}. HS tests what the client will flash: keep one version, the one that ships" for w in found]


def _used_elsewhere(said: str, live: dict[Path, str], own: Path) -> bool:
    fn = re.search(r"`(\w+)\(\)`", said).group(1)
    return any(re.search(rf"\b{fn}\b", text) for p, text in live.items() if p != own)


def _chip_missing(cli: Path, fqbn: str) -> str:
    """The ESP32 chip a board has and the installed core has no libraries for; empty where that is not so, or not told by the board's name."""
    m = re.search(r"(?<![a-z0-9])(?:esp32[-_]?)?([chps]\d)(?![0-9])", fqbn.split(":", 2)[-1].split(":")[0].lower()) if fqbn.startswith("esp32:") else None
    tools = cli.parent / "data/packages/esp32/tools"
    return m[1].upper() if m and tools.is_dir() and not (tools / f"esp32{m[1]}-libs").is_dir() else ""


def core_missing(core: str, chip: str = "") -> str:
    """What a person reads when this machine has no compiler for the board."""
    if chip and chip != "C3":
        return f"cannot be compiled here: HS's ESP32 core has no libraries for the ESP32-{chip}. Compile it in the Arduino IDE. Until then nothing is known of this sketch, good or bad"
    if core.split(":")[0] == "esp32":
        from .outside_tools_setup import BY_NAME

        r = BY_NAME["arduino-esp32-c3" if chip else "arduino-esp32"]
        return (f"cannot be compiled here: ESP32 core missing{f' for the ESP32-{chip}' if chip else ''}. Get it with `hs-tools install {r.name}` (free, about {r.size_mb / 1000:.1f} GB on the disk). "
                "Until then nothing is known of this sketch, good or bad")
    return f"cannot be compiled here: the {core} core is not installed in the HS tools folder. Get it with `arduino-cli core install {core}` there. Until then nothing is known of this sketch, good or bad"


def compile_sketch(sketch: Path | str, fqbn: str, *, timeout_s: int = 300) -> dict[str, Any]:
    """Build ``sketch`` (a .ino file or its folder) for ``fqbn``. The folder is copied so its name matches the .ino."""
    cli = cli_path()
    if cli is None:
        return {"schema": SCHEMA, "ok": False, "compiled": False,
                "problems": ["arduino-cli not found: set HARDWARE_SPLICER_ARDUINO_CLI"]}
    sketch = Path(sketch)
    ino = sketch if sketch.suffix == ".ino" else next(iter(sorted(sketch.glob("*.ino"))), None)
    if ino is None or not ino.is_file():
        return {"schema": SCHEMA, "ok": False, "compiled": False, "problems": [f"no .ino sketch at {sketch}"]}
    with tempfile.TemporaryDirectory(prefix="hs_fw_") as tmp:
        work = Path(tmp) / ino.stem
        shutil.copytree(ino.parent, work)
        try:
            proc = subprocess.run([str(cli), *_config(cli), "compile", "--fqbn", fqbn, str(work)],
                                  capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"schema": SCHEMA, "ok": False, "compiled": False, "problems": [bounded_process.too_slow(f"compiling {ino.name}", timeout_s)]}
    text = proc.stdout + proc.stderr
    errors = [ln.replace(str(work), ino.stem) for ln in text.splitlines() if re.search(r"error:|Error|not found", ln)]
    result: dict[str, Any] = {"schema": SCHEMA, "fqbn": fqbn, "sketch": str(ino), "compiled": proc.returncode == 0,
                              **_usage(text), "errors": errors[:40]}
    problems, warnings = [], []
    if proc.returncode != 0:
        missing_core = re.search(r"[Pp]latform '([^']+)' not found", text)
        missing_lib = re.findall(r"fatal error: ([\w./]+\.h): No such file", text)
        if missing_core:
            result["cannot_compile_here"] = True  # it says nothing of the sketch
            problems.append(core_missing(missing_core[1], (re.search(r"(?<![a-z0-9])(?:esp32)?c3", fqbn.lower()) and "C3") or ""))
        elif chip := _chip_missing(cli, fqbn):
            result["cannot_compile_here"] = True
            problems.append(core_missing("esp32", chip))
        for header in sorted(set(missing_lib)):
            problems.append(f"{header} not found: the library that provides it is not installed (HS installs nothing)")
        if not problems:
            problems.append(f"does not compile: {errors[0] if errors else text.strip().splitlines()[-1:]}")
    if result.get("ram_share", 0) > RAM_WARN:
        warnings.append(f"globals use {result['ram_share']:.0%} of RAM, leaving {result['ram_max'] - result['ram_bytes']} "
                        "bytes for the stack and locals")
    result.update({"ok": not problems, "problems": problems, "warnings": warnings,
                   "claim_boundary": "Compiles for the named board; not run on hardware or in an emulator."})
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sketch", type=Path)
    ap.add_argument("--fqbn", required=True)
    ns = ap.parse_args(argv)
    res = compile_sketch(ns.sketch, ns.fqbn)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
