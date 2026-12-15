"""Translate an IEC 61131-3 Structured Text program (the matiec form HS simulates) into Delta ISPSoft's ST dialect for
the AS series, and translate the result back to IEC so HS's own suite can run the program the Delta PLC would run.

What the dialect needs (Delta's ISPSoft User Manual, ch. 13 "Structured Texts" and the TIME row of its data-type
table; the AS Delta Library manual's DFB_TON / DFB_R_TRIG pages; the AS Programming Manual's FLT, INT and FSQR):

* IEC timers and edge triggers are the Delta Library "Standard" blocks DFB_TON / DFB_TOF / DFB_R_TRIG / DFB_F_TRIG.
  DFB_TON's PT is an INT in 100 ms steps and each instance needs its own timer device (TMR_IN := Tn).
* Function-block pins take single operands (no expressions), every pin is listed in definition order, and outputs
  are bound with ``=>``; there are no TIME literals.
* There is no INT_TO_REAL / REAL_TO_INT / SQRT / MIN / MAX in expressions: applied instructions are statements
  (``FLT(S, D);``, ``INT(S, D);``, ``FSQR(S, D);``) and MIN / MAX become IF statements.
* Delta's INT instruction rounds down where IEC REAL_TO_INT rounds half away from zero, so ``INT(x + 0.5)`` is used
  (the same result for x >= 0, which is what HS programs convert).
* Symbols use the class VAR in both the Main Table (globals with device addresses) and a POU's local table.

Usage: python -m hardware_splicer.delta_st plc/main.st OUTDIR [--iw 0=SR168,1=SR169,2=D1010] [--qw 0=SR172,...]
writes OUTDIR/globals.csv, locals.csv, body.st (paste into a new ST program POU), notes.md and roundtrip.st.
"""
from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

HOIST = ("MIN", "MAX", "SQRT", "INT_TO_REAL", "REAL_TO_INT")
FB_TYPES = {"TON": ("IN", "PT"), "TOF": ("IN", "PT"), "R_TRIG": ("CLK",), "F_TRIG": ("CLK",)}
CONTROL = r"\b(?:THEN|ELSE|DO|REPEAT|END_IF|END_FOR|END_WHILE|END_CASE|END_REPEAT)\b"
DEFAULT_IW = {"0": "SR168", "1": "SR169"}   # AS218RX-A built-in AD (AS Operation Manual)
DEFAULT_QW = {"0": "SR172", "1": "SR173"}   # AS218RX-A built-in DA


class DialectError(ValueError):
    pass


@dataclass
class Converted:
    globals: list = field(default_factory=list)   # (name, address, type, init)
    locals: list = field(default_factory=list)    # (name, type, init)
    body: str = ""
    notes: list = field(default_factory=list)
    timers: dict = field(default_factory=dict)    # instance -> T device


def _split_args(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip()); cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return out


def _close(s: str, i: int) -> int:
    """Index of the parenthesis closing the one at s[i]."""
    depth = 0
    for j in range(i, len(s)):
        depth += s[j] == "("
        depth -= s[j] == ")"
        if depth == 0:
            return j
    raise DialectError(f"unbalanced parentheses in {s!r}")


def _time_ms(lit: str) -> int:
    m = re.fullmatch(r"T(?:IME)?#\s*(?:(\d+(?:\.\d+)?)s)?\s*(?:(\d+)ms)?", lit.strip(), flags=re.I)
    if not m or not (m.group(1) or m.group(2)):
        raise DialectError(f"PT must be a TIME literal like T#500ms or T#5s, got {lit!r}")
    return round(float(m.group(1) or 0) * 1000) + int(m.group(2) or 0)


def _parse(text: str):
    nocom = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    prog = nocom[nocom.index("PROGRAM"):nocom.index("END_PROGRAM")]
    decls = []
    for blk in re.findall(r"\bVAR\b(.*?)\bEND_VAR\b", prog, flags=re.S):
        for d in blk.split(";"):
            d = d.strip()
            if not d:
                continue
            m = re.fullmatch(r"(\w+)\s*(?:AT\s+(%\S+))?\s*:\s*(\w+)(?:\s*:=\s*(.+))?", d, flags=re.S)
            if not m:
                raise DialectError(f"cannot read declaration {d!r}")
            decls.append(m.groups())
    p0, p1 = text.index("PROGRAM"), text.index("END_PROGRAM")
    body = text[p0:p1]
    body = body[body.rindex("END_VAR") + len("END_VAR"):].strip("\n")
    # a D register named at the start of a declaration's comment wins over the %MWn number (latched ranges)
    dnote = dict(re.findall(r"(\w+)\s+AT\s+%MW\d+\s*:\s*\w+\s*;\s*\(\*\s*(D\d+)", text))
    return decls, body, dnote


def _address(at: str, iw: dict, qw: dict, dnote: str | None) -> str:
    m = re.fullmatch(r"%([IQM])([XW])(\d+)(?:\.(\d+))?", at)
    if not m:
        raise DialectError(f"unsupported address {at}")
    k, w, n, b = m.groups()
    if (k, w) == ("I", "X"):
        return f"X{n}.{b}"
    if (k, w) == ("Q", "X"):
        return f"Y{n}.{b}"
    if (k, w) == ("I", "W"):
        if n not in iw:
            raise DialectError(f"no device given for %IW{n}: add it to controller.device_map, e.g. "
                               f"{{\"%IW{n}\": \"D1010\"}} (the data register HWCONFIG maps that channel to)")
        return iw[n]
    if (k, w) == ("Q", "W"):
        if n not in qw:
            raise DialectError(f"no device given for %QW{n}: add it to controller.device_map, e.g. "
                               f"{{\"%QW{n}\": \"D1014\"}} (the data register HWCONFIG maps that channel to)")
        return qw[n]
    if (k, w) == ("M", "W"):
        return dnote or f"D{n}"
    raise DialectError(f"unsupported address {at}")


class _Hoister:
    def __init__(self, types: dict):
        self.types = types
        self.n = 0
        self.new: list[tuple[str, str]] = []

    def temp(self, typ: str) -> str:
        self.n += 1
        name = f"hs_t{self.n}"
        self.types[name] = typ
        self.new.append((name, typ))
        return name

    def is_real(self, expr: str) -> bool:
        if re.search(r"\d\.\d|\d[eE][+-]?\d", expr):
            return True
        return any(self.types.get(w) in ("REAL", "LREAL") for w in re.findall(r"\b[A-Za-z_]\w*\b", expr))

    def operand(self, expr: str, typ: str, pre: list) -> str:
        """An expression as a single variable (instructions take devices or symbols, not expressions)."""
        expr = expr.strip()
        if re.fullmatch(r"[A-Za-z_]\w*", expr) and expr.upper() not in ("TRUE", "FALSE"):
            return expr
        t = self.temp(typ)
        pre.append(f"{t} := {expr};")
        return t

    def expr(self, s: str, pre: list) -> str:
        while True:
            hits = list(re.finditer(r"\b(" + "|".join(HOIST) + r")\s*\(", s))
            if not hits:
                return s
            m = hits[-1]                        # the rightmost call holds no other call
            fn, a0 = m.group(1), m.end() - 1
            a1 = _close(s, a0)
            args = _split_args(s[a0 + 1:a1])
            if fn == "INT_TO_REAL":
                src = self.operand(args[0], "INT", pre)
                t = self.temp("REAL"); pre.append(f"FLT({src}, {t});")
            elif fn == "REAL_TO_INT":
                r = self.temp("REAL"); pre.append(f"{r} := {args[0]} + 0.5;")
                t = self.temp("INT"); pre.append(f"INT({r}, {t});")
            elif fn == "SQRT":
                src = self.operand(args[0], "REAL", pre)
                t = self.temp("REAL"); pre.append(f"FSQR({src}, {t});")
            else:
                if len(args) != 2:
                    raise DialectError(f"{fn} with {len(args)} arguments; only two are translated")
                typ = "REAL" if any(self.is_real(a) for a in args) else "INT"
                t = self.temp(typ)
                cmp = "<" if fn == "MIN" else ">"
                pre += [f"{t} := {args[0]};", f"IF {args[1]} {cmp} {t} THEN", f"  {t} := {args[1]};", "END_IF;"]
            s = s[:m.start()] + t + s[a1 + 1:]


def convert(text: str, iw: dict | None = None, qw: dict | None = None) -> Converted:
    iw = {**DEFAULT_IW, **(iw or {})}
    qw = {**DEFAULT_QW, **(qw or {})}
    decls, body, dnote = _parse(text)
    out = Converted()
    types = {}
    fbs = {}
    for name, at, typ, init in decls:
        types[name] = typ
        if typ in FB_TYPES:
            fbs[name] = typ
        if at:
            out.globals.append((name, _address(at, iw, qw, dnote.get(name)), typ, (init or "").strip()))
        else:
            out.locals.append((name, ("DFB_" + typ) if typ in FB_TYPES else typ, (init or "").strip()))
    timers = [n for n, t in fbs.items() if t in ("TON", "TOF")]
    out.timers = {n: f"T{k}" for k, n in enumerate(timers)}
    h = _Hoister(types)
    extra = [("dfb_err", "WORD")] if timers else []
    for n, t in fbs.items():
        pins = FB_TYPES[t]
        extra += [(f"{n}_{p.lower()}", "BOOL") for p in pins if p != "PT"] + [(f"{n}_q", "BOOL")]
        if t in ("TON", "TOF"):
            extra.append((f"{n}_et", "INT"))
    for n, t in extra:
        types[n] = t

    coms: list[str] = []
    prot = re.sub(r"\(\*.*?\*\)", lambda m: (coms.append(m.group()), f"\x01{len(coms) - 1}\x02")[1], body, flags=re.S)
    chunks = re.split(r"(?<=;)", prot)
    rounded = {}
    res = []
    for ch in chunks:
        kws = list(re.finditer(CONTROL, ch))
        cut = kws[-1].end() if kws else 0
        head, stmt = ch[:cut], ch[cut:]
        if re.search(r"\b(" + "|".join(HOIST) + r")\s*\(", re.sub(r"\x01\d+\x02", "", head)):
            raise DialectError(f"a function call in a condition is not translated: {head.strip()[:120]!r}")
        lead = re.match(r"(?:\s|\x01\d+\x02)*", stmt).group()   # whitespace and comments before the statement
        if lead and not lead[-1].isspace():
            lead = lead[: lead.rindex("\x02") + 1] + re.match(r"\s*", stmt[lead.rindex("\x02") + 1:]).group()
        lines_before = lead.rsplit("\n", 1)[0] + "\n" if "\n" in lead else ""
        ind = lead.rsplit("\n", 1)[-1] if "\n" in lead else ""
        text_s = stmt[len(lead):]
        if not text_s.strip():
            res.append(ch); continue
        pre: list[str] = []
        m = re.match(r"(\w+)\s*\((.*)\)\s*;\s*$", text_s, flags=re.S)
        if m and m.group(1) in fbs:
            n, t = m.group(1), fbs[m.group(1)]
            given = {}
            for a in _split_args(m.group(2)):
                k, _, v = a.partition(":=")
                given[k.strip().upper()] = v.strip()
            if set(given) - set(FB_TYPES[t]):
                raise DialectError(f"{n}: pins {sorted(set(given) - set(FB_TYPES[t]))} are not translated")
            args = []
            for p in FB_TYPES[t]:
                if p == "PT":
                    ms = _time_ms(given["PT"])
                    steps = math.ceil(ms / 100)
                    if steps * 100 != ms:
                        rounded[n] = (ms, steps * 100)
                    args.append(f"PT := {steps}")
                else:
                    var = f"{n}_{p.lower()}"
                    pre.append(f"{var} := {h.expr(given[p], pre)};")
                    args.append(f"{p} := {var}")
            if t in ("TON", "TOF"):
                args += [f"TMR_IN := {out.timers[n]}", f"Q => {n}_q", f"ET => {n}_et", "ErrCode => dfb_err"]
            else:
                args.append(f"Q => {n}_q")
            new = f"{n}({', '.join(args)});"
        else:
            new = h.expr(text_s, pre)
        res.append(head + lines_before + "".join(ind + p + "\n" for p in pre) + ind + new)
    body2 = "".join(res)
    for n in fbs:
        body2 = re.sub(rf"\b{n}\.Q\b", f"{n}_q", body2)
        body2 = re.sub(rf"\b{n}\.ET\b", f"{n}_et", body2)
    if re.search(r"\bT(?:IME)?#", body2):
        raise DialectError("a TIME literal is left outside a timer call")
    left = re.findall(r"\b\w+\.(?:Q|ET|CLK|IN)\b", body2)
    if left:
        raise DialectError(f"function-block members left: {sorted(set(left))}")
    out.body = re.sub(r"\x01(\d+)\x02", lambda m: coms[int(m.group(1))], body2)
    out.locals += [(n, t, "") for n, t in extra + h.new]
    if timers:
        out.notes.append("Include the Delta Library \"Standard\" function blocks (Function Blocks > Include Function "
                         "Blocks) before compiling.")
        out.notes.append("Timer devices: " + ", ".join(f"{n} {d}" for n, d in out.timers.items())
                         + ". Keep them outside any accumulative or latched timer range.")
    for n, (a, b) in rounded.items():
        out.notes.append(f"{n}: {a} ms is not a whole number of 100 ms timer steps; the Delta program uses {b} ms.")
    if re.search(r"\b0\.02\b", body) or "INTERVAL := T#20ms" in text:
        out.notes.append("The program counts time in 20 ms scans: in HWCONFIG enable Constant Scan Cycle Time and "
                         "set 20 ms.")
    return out


def to_files(c: Converted, outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    hdr = "Class,Identifiers,Address,Type,Initial Value,Comment"
    rows = [hdr] + [f"VAR,{n},{a},{t},{i}," for n, a, t, i in c.globals]
    (outdir / "globals.csv").write_bytes(("\r\n".join(rows) + "\r\n").encode())
    rows = [hdr] + [f"VAR,{n},,{t},{i}," for n, t, i in c.locals]
    (outdir / "locals.csv").write_bytes(("\r\n".join(rows) + "\r\n").encode())
    (outdir / "body.st").write_text(c.body + "\n")
    (outdir / "notes.md").write_text("# Loading this program into ISPSoft (AS series)\n\n"
                                     "1. Global Symbols > Main Table: import `globals.csv`.\n"
                                     "2. Programs > New: an ST program; in its Local Symbols import `locals.csv`.\n"
                                     "3. Paste `body.st` into the program and compile.\n\n"
                                     + "".join(f"- {n}\n" for n in c.notes))


_WRAPPERS = {
    "TON": """FUNCTION_BLOCK DFB_TON
  VAR_INPUT IN : BOOL; PT : INT; TMR_IN : INT; END_VAR
  VAR_OUTPUT Q : BOOL; ET : INT; ErrCode : WORD; END_VAR
  VAR tm : TON; END_VAR
  tm(IN := IN, PT := T#1s * (INT_TO_REAL(PT) / 10.0));
  Q := tm.Q; ET := 0; ErrCode := 0;
END_FUNCTION_BLOCK
""",
    "TOF": """FUNCTION_BLOCK DFB_TOF
  VAR_INPUT IN : BOOL; PT : INT; TMR_IN : INT; END_VAR
  VAR_OUTPUT Q : BOOL; ET : INT; ErrCode : WORD; END_VAR
  VAR tm : TOF; END_VAR
  tm(IN := IN, PT := T#1s * (INT_TO_REAL(PT) / 10.0));
  Q := tm.Q; ET := 0; ErrCode := 0;
END_FUNCTION_BLOCK
""",
    "R_TRIG": """FUNCTION_BLOCK DFB_R_TRIG
  VAR_INPUT CLK : BOOL; END_VAR
  VAR_OUTPUT Q : BOOL; END_VAR
  VAR e : R_TRIG; END_VAR
  e(CLK := CLK); Q := e.Q;
END_FUNCTION_BLOCK
""",
    "F_TRIG": """FUNCTION_BLOCK DFB_F_TRIG
  VAR_INPUT CLK : BOOL; END_VAR
  VAR_OUTPUT Q : BOOL; END_VAR
  VAR e : F_TRIG; END_VAR
  e(CLK := CLK); Q := e.Q;
END_FUNCTION_BLOCK
""",
}


def roundtrip(text: str, c: Converted) -> str:
    """The Delta program as IEC ST for matiec: the same statements, with Delta's instructions and library blocks
    modelled (timers in 100 ms steps, INT rounding down). Run HS's suite on this to test what the PLC would run.
    The wrappers use T#1s * x: matiec's TIME * number overflows an int on the nanosecond part (T#100ms * 22)."""
    body = c.body
    body = re.sub(r"\bFLT\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*;", r"\2 := INT_TO_REAL(\1);", body)
    body = re.sub(r"\bFSQR\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*;", r"\2 := SQRT(\1);", body)
    # INT rounds down; the source is always x + 0.5 here, so floor(x + 0.5) = REAL_TO_INT(x + 0.5 - 0.5) for x >= 0
    body = re.sub(r"\bINT\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*;", r"\2 := REAL_TO_INT(\1 - 0.5);", body)
    body = re.sub(r"TMR_IN\s*:=\s*T(\d+)", r"TMR_IN := \1", body)
    p0, p1 = text.index("PROGRAM"), text.index("END_PROGRAM")
    prog = text[p0:p1]
    head = prog[: prog.rindex("END_VAR") + len("END_VAR")]
    used = set()
    for t in FB_TYPES:
        head, k = re.subn(rf":\s*{t}\s*;", f": DFB_{t};", head)
        if k:
            used.add(t)
    declared = {d[0] for d in _parse(text)[0]}
    new = [f"    {n} : {t};" for n, t, i in c.locals if n not in declared]
    fbs = "".join(_WRAPPERS[t] + "\n" for t in FB_TYPES if t in used)
    return text[:p0] + fbs + head + "\n  VAR\n" + "\n".join(new) + "\n  END_VAR\n" + body + "\n" + text[p1:]


def build_kit(design_dir: Path, program_rel: str, device_map: dict | None = None) -> tuple[str | None, list[str],
                                                                                          list[str]]:
    """Write the ISPSoft files next to the program (plc/delta/) and return the round-trip program to simulate, as a
    path relative to design_dir, with failures and the loading notes. device_map is the design's controller.device_map,
    e.g. {"%IW2": "D1010", "%QW2": "D1014"} for expansion-module channels mapped to data registers in HWCONFIG."""
    src = design_dir / program_rel
    dm = {str(k).lstrip("%").upper(): str(v) for k, v in (device_map or {}).items()}
    iw = {k[2:]: v for k, v in dm.items() if k.startswith("IW")}
    qw = {k[2:]: v for k, v in dm.items() if k.startswith("QW")}
    text = src.read_text()
    try:
        c = convert(text, iw, qw)
    except DialectError as e:
        return None, [f"program: it cannot be written in Delta ISPSoft's structured text: {e}"], []
    out = src.parent / "delta"
    to_files(c, out)
    (out / "roundtrip.st").write_text(roundtrip(text, c))
    return str((out / "roundtrip.st").relative_to(design_dir)), [], c.notes


def _map(s: str | None) -> dict:
    return dict(kv.split("=", 1) for kv in s.split(",")) if s else {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("program", type=Path)
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--iw", help="%%IW channel devices, e.g. 0=SR168,1=SR169,2=D1010")
    ap.add_argument("--qw", help="%%QW channel devices, e.g. 0=SR172,1=SR173,2=D1014")
    a = ap.parse_args(argv)
    text = a.program.read_text()
    c = convert(text, _map(a.iw), _map(a.qw))
    to_files(c, a.outdir)
    (a.outdir / "roundtrip.st").write_text(roundtrip(text, c))
    print(f"{len(c.globals)} globals, {len(c.locals)} locals, {c.body.count(chr(10)) + 1} body lines; "
          f"{len(c.notes)} notes -> {a.outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
