"""Does every part on a KiCad board resolve, at its distributor, to the part the board assumes?

    python -m hardware_splicer.distributor_check BOARD.net|BOARD.kicad_sch [--cache FILE] [--offline]

For each component with an LCSC code in its fields (LCSC, LCSC Part, JLCPCB, ...), the LCSC product record is fetched
and compared with the schematic:

* ``package_mismatch``: the footprint's package (0402, SOT-23-5, SOIC-8, QFN-56 ...) is not the record's package. The board
  would be assembled with a part that does not fit its pads, or ordered wrong.
* ``other_kind_of_part``: the code belongs to another kind of part (a USB interface chip where the board has a USB socket). An error, whatever the
  package says: nothing about it is "an approved equivalent".
* ``value_mismatch``: a resistor, capacitor or inductor value differs from the record's.
* ``code_not_found``: LCSC has no product under that code.
* ``out_of_stock`` (note) and ``mpn_differs`` (note: the schematic names another manufacturer part number).

Both sides are only compared where they parse into the same vocabulary; anything else is skipped, never guessed. The
record is a distributor's listing fetched at run time (cached), not a datasheet; stock changes daily.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

SCHEMA = "hardware_splicer.distributor_check.v1"
LCSC_URL = "https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={code}"
CODE = re.compile(r"^C\d{1,9}$")
# LCSC, LCSC Part, LCSC Part #, LCSC_PN, JLCPCB Part No. ... (icepi-zero names it "LCSC Part #").
CODE_FIELDS = re.compile(r"^(lcsc|jlc(pcb)?)([ _#-]*(part|pn|no|number|code))*[ _#.:-]*$", re.I)
MPN_FIELDS = re.compile(r"^(mpn|partno|part ?number|manufacturer[ _]?part[ _]?(number|no)?|mfr[ _]?(pn|part))$", re.I)
IMPERIAL = ("01005", "0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512")
FAMILIES = re.compile(r"\b(SOT-?23(?:-\d)?L?|SOT-?223|SOT-?89(?:-\d)?|SOT-?323|SOT-?363|SC-?70(?:-\d)?|SC-?88|SOD-?\d{3}F?|SOIC-?\d+|SOP-?\d+|TSSOP-?\d+|MSOP-?\d+|"
                      r"[LVWU]?QFN-?\d+|[LVWU]?DFN-?\d+|[LT]QFP-?\d+|TO-?\d+|SMA|SMB|SMC)\b", re.I)


def _package(text: str) -> str | None:
    """A comparable package name: an imperial passive size, or a family with its pin count."""
    text = str(text or "")
    size = re.search(r"(?<!\d)(" + "|".join(IMPERIAL) + r")(?!\d)", text)
    if size and re.search(r"(^|[:_ ])(R|C|L|D|LED|FB|F)_|resistor|capacitor|inductor|chip|^\d{4}$", text, re.I):
        return size.group(1)
    family = FAMILIES.search(text.replace("_", "-").replace(" ", "-"))
    if not family:
        return size.group(1) if size and text.strip() == size.group(1) else None
    name = family.group(1).upper().replace("--", "-")
    name = re.sub(r"^([A-Z]+)-?(\d)", r"\1-\2", name)                # SOT23 -> SOT-23, SOIC8 -> SOIC-8
    name = re.sub(r"^[LVWU](QFN|DFN)", r"\1", name)                   # LQFN/VQFN/WQFN are QFN outlines; pins decide
    name = re.sub(r"^(SOP)-", "SOIC-", name)                          # LCSC writes SOP-8 for the SOIC-8 outline
    # One outline, several names: LCSC writes SOT-23-6L, SC-70-6 and SC-88 for SOT-23-6 and SOT-363.
    name = re.sub(r"^(SOT-23(?:-\d)?)L$", r"\1", name)
    return {"SOT-23-3": "SOT-23", "SC-70-6": "SOT-363", "SC-88": "SOT-363", "SC-70": "SOT-323", "SC-70-3": "SOT-323",
            "SOT-89-3": "SOT-89"}.get(re.sub(r"^(SOD-\d{3})F$", r"\1", name), re.sub(r"^(SOD-\d{3})F$", r"\1", name))


_SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "R": 1.0}


def _value(text: str, unit: str) -> float | None:
    """10k, 4k7, 5.1kΩ, 100nF, 0.1u, 1uF, 4.7uH, 10R, 0R -> a number in base units."""
    text = str(text or "").replace("Ω", "").replace("ohm", "").replace("Ohm", "").replace("μ", "u").replace("µ", "u").strip()
    text = re.sub(r"(\d)\s+([pnumkKMRFH])", r"\1\2", text)  # "22 uF", "100 nF": KiCad values often have a space
    text = re.split(r"[\s/,]", text)[0] if text else ""
    tail = f"(?:{unit})?" if unit else ""
    m = re.fullmatch(r"(\d+)([pnuµmkKMR])(\d+)" + tail, text)  # 4k7, 2u2, 4R7
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * _SI[m.group(2)]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([pnuµmkKMR]?)" + tail, text)
    if m and m.group(2) in _SI:
        return float(m.group(1)) * _SI[m.group(2)]
    return None


def _kind(ref: str) -> tuple[str, str] | None:
    for prefix, param, unit in (("R", "Resistance", ""), ("C", "Capacitance", "F"), ("L", "Inductance", "H")):
        if re.fullmatch(prefix + r"\d+", ref):
            return param, unit
    return None


# The kinds a schematic symbol and an LCSC catalogue name can be told apart by. A part neither side places is never accused.
_THEIR_KIND = [("connector", r"connector|header|socket|terminal|plug|jack"), ("diode", r"diode|TVS|rectifier|ESD"), ("LED", r"\bLED"), ("resistor", r"^resistors?\b"), ("capacitor", r"^capacitors?\b"),
               ("inductor", r"inductor|ferrite|choke"), ("crystal or oscillator", r"crystal|oscillator|resonator"), ("switch", r"^switches$|tactile switch"), ("fuse", r"\bfuses?\b"), ("relay", r"^relays?\b"),
               ("transistor", r"transistor|MOSFET|thyristor|triac"),
               ("chip", r"power management|embedded processors|interface|memory|sensors|amplifiers|logic|communication modules|RF and wireless|data acquisition|clock and timing|clock/timing|isolators?\b|isolation|motor driver|driver ics|microcontroller|audio products")]
_OUR_LIB = [("connector", r"^(?:Connector|USB_|Terminal)"), ("switch", r"^Switch$"), ("relay", r"^Relay$"), ("transistor", r"^Transistor_(?!Array)"), ("diode", r"^Diode$"), ("LED", r"^LED$"),
            ("chip", r"^(?:MCU(?!_Module)|Regulator|Interface|Memory|Sensor|Amplifier|Analog|Logic|74|4xxx|RF|Driver|Battery_Management|Power_|Timer|Audio|Comparator|CPU|FPGA|DSP)")]  # a display or a controller board may well be ordered as the socket it stands in
_OUR_DEVICE = [("resistor", r"^R(?:_|$)"), ("capacitor", r"^C(?:_|P(?:_|$)|$)"), ("LED", r"^LED"), ("inductor", r"^(?:L|Ferrite\w*)(?:_|$)"), ("crystal or oscillator", r"^(?:Crystal|Resonator)"), ("diode", r"^D(?:_|$)"), ("fuse", r"^(?:Fuse|Polyfuse)"), ("transistor", r"^Q_")]
_OUR_FOOTPRINT = [("connector", r"^(?:Connector|TerminalBlock)"), ("switch", r"^Button_Switch"), ("resistor", r"^Resistor_"), ("capacitor", r"^Capacitor_"), ("LED", r"^LED_"), ("inductor", r"^Inductor_"), ("crystal or oscillator", r"^(?:Crystal|Oscillator)")]
_OUR_REF = [("resistor", r"R\d+"), ("capacitor", r"C\d+")]
# Drawn as one, sold as the other: an LED with a chip in it, a protection array drawn as a chip, a connector with a switch, a solder jumper or shunt.
_NEAR = [{"LED", "diode"}, {"LED", "chip"}, {"diode", "chip"}, {"transistor", "chip"}, {"transistor", "diode"}, {"crystal or oscillator", "chip"}, {"inductor", "resistor"}, {"inductor", "chip"}, {"connector", "switch"}, {"relay", "chip"}, {"relay", "switch"}, {"fuse", "resistor"}]


def _plain(text: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def their_kind(record: dict[str, Any]) -> str | None:
    """What kind of part LCSC files a code under; a record kept before HS noted the catalogue is told by its name."""
    shelf = record.get("shelf") or [record.get("name")]
    for text in (*reversed(shelf),):
        if hit := next((k for k, rx in _THEIR_KIND if re.search(rx, str(text or ""), re.I)), None):
            return hit
    return None


def our_kind(ref: str, comp: dict[str, Any]) -> str | None:
    """What kind of part the schematic draws, from KiCad's symbol library, else the footprint's library, else R and C by designator."""
    lib, part, foot = str(comp.get("lib") or ""), str(comp.get("part") or ""), str(comp.get("footprint") or "")
    for table, text in ((_OUR_DEVICE if lib == "Device" else _OUR_LIB, part if lib == "Device" else lib), (_OUR_FOOTPRINT, foot)):
        if hit := next((k for k, rx in table if text and re.search(rx, text)), None):
            return hit
    return next((k for k, rx in _OUR_REF if re.fullmatch(rx, ref)), None)


def lcsc_fetcher(cache_path: Path | None = None, offline: bool = False, delay: float = 0.6) -> Callable[[str], dict | None]:
    """Fetch LCSC product records by code, caching each one; offline uses the cache only."""
    cache: dict[str, Any] = json.loads(cache_path.read_text()) if cache_path and cache_path.is_file() else {}
    last = [0.0]

    def fetch(code: str) -> dict | None:
        if code in cache and (offline or "shelf" in cache[code] or not cache[code].get("found")):
            return cache[code]
        if offline:
            return None
        wait = delay - (time.monotonic() - last[0])
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(LCSC_URL.format(code=code), headers={"User-Agent": "hardware-splicer-part-check"})
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310 - fixed https host
            body = json.loads(reply.read().decode("utf-8"))
        last[0] = time.monotonic()
        result = body.get("result") or {}
        record = {"code": code, "found": bool(result.get("productModel")), "model": result.get("productModel"),
                  "package": result.get("encapStandard"), "name": result.get("productNameEn"), "stock": result.get("stockNumber"),
                  "shelf": [x for x in (result.get("parentCatalogName"), result.get("catalogName")) if x],
                  "params": {p.get("paramNameEn"): p.get("paramValueEn") for p in result.get("paramVOList") or [] if p.get("paramNameEn")},
                  "fetched": time.strftime("%Y-%m-%d")}
        cache[code] = record
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, indent=0, ensure_ascii=False))
        return record

    return fetch


def check_components(components: dict[str, dict[str, Any]], fetch: Callable[[str], dict | None]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    checked = skipped = 0

    def finding(severity, rule, ref, message, record):
        findings.append({"severity": severity, "rule": rule, "components": [ref], "message": message,
                         "basis": f"LCSC product record {record['code']} ({record.get('model')}), fetched {record.get('fetched')}"})

    for ref, comp in sorted(components.items()):
        fields = comp.get("fields", {})
        code = next((v.strip() for k, v in fields.items() if CODE_FIELDS.match(k.strip()) and CODE.match(v.strip())), None)
        if code is None:
            skipped += 1
            continue
        record = fetch(code)
        if record is None:
            skipped += 1
            continue
        checked += 1
        if not record.get("found"):
            finding("warning", "code_not_found", ref, f"{ref}: LCSC has no product {code}. The part cannot be ordered under this code.", record)
            continue
        mine, sold = our_kind(ref, comp), their_kind(record)
        what = " / ".join(record.get("shelf") or []) or record.get("name") or sold
        same = any(_plain(v) and _plain(v)[:6] == _plain(record.get("model"))[:6] for v in (comp.get("value"), comp.get("part"), *(v for k, v in fields.items() if MPN_FIELDS.match(k.strip()))))
        if mine and sold and mine != sold and {mine, sold} not in _NEAR and not same:
            finding("error", "other_kind_of_part", ref, f"{ref}: the board has a {mine} here ({comp.get('value') or comp.get('part')}), but {code} is {record.get('model')}, "
                    f"which LCSC sells as {what}. The order code belongs to another part: look up the right one.", record)
            continue  # its package, value and name are another part's
        ours, theirs = _package(comp.get("footprint", "")), _package(record.get("package", ""))
        named = _package(record.get("name") or "")
        if ours and theirs and ours != theirs and named and named != theirs:
            # The listing contradicts itself (C552486: package SC-70, name "... SOT-23"): report it, do not judge the board on it.
            finding("info", "listing_inconsistent", ref, f"{ref}: {code} lists package {record.get('package')} but its name says {named}; "
                    f"the footprint is {ours}. Check the datasheet.", record)
        elif ours and theirs and ours != theirs:
            finding("error", "package_mismatch", ref,
                    f"{ref}: footprint {comp.get('footprint')} is {ours}, but {code} ({record.get('model')}) is {record.get('package')}. "
                    "The part will not fit the pads.", record)
        kind = _kind(ref)
        if kind:
            param, unit = kind
            want, have = _value(comp.get("value", ""), unit), _value(record.get("params", {}).get(param, ""), unit)
            if want is not None and have is not None and not math.isclose(want, have, rel_tol=0.011, abs_tol=1e-15):
                finding("error", "value_mismatch", ref,
                        f"{ref}: the schematic says {comp.get('value')}, but {code} is {record['params'][param]} ({record.get('name')}).", record)
        if record.get("stock") == 0:
            finding("info", "out_of_stock", ref, f"{ref}: {code} ({record.get('model')}) shows 0 in stock at LCSC.", record)
        mpn = next((v.strip() for k, v in fields.items() if MPN_FIELDS.match(k.strip()) and v.strip()), None)
        if mpn and record.get("model") and re.sub(r"[^A-Z0-9]", "", mpn.upper())[:8] != re.sub(r"[^A-Z0-9]", "", record["model"].upper())[:8]:
            finding("info", "mpn_differs", ref, f"{ref}: the schematic names {mpn}; {code} is {record['model']}"
                    + (f", also a {sold}. Fine only if it is an approved equivalent." if mine and mine == sold else ". HS cannot tell that they are the same kind of part: compare the two data sheets."), record)
    counts = {s: sum(f["severity"] == s for f in findings) for s in ("error", "warning", "info")}
    return {"schema_version": SCHEMA, "parts_with_codes": checked, "parts_without_codes": skipped, "findings": findings, "counts": counts,
            "claim_boundary": "Compares the schematic with LCSC's product listing; a listing is not a datasheet, and only the kind of part, parsed packages and "
                              "R/C/L values are compared."}


def check_netlist(path: Path, fetch: Callable[[str], dict | None]) -> dict[str, Any]:
    from .kicad_design_review import parse_netlist, review_schematic  # noqa: F401 - review_schematic exports .kicad_sch

    if path.suffix == ".net":
        model = parse_netlist(path.read_text(encoding="utf-8", errors="replace"))
    else:
        import subprocess
        import tempfile

        from .model3d import resolve_kicad_cli

        from .kicad_sheet_files import exportable

        with tempfile.TemporaryDirectory() as tmp, exportable(path) as (sheet, _sheets):
            out = Path(tmp) / "board.net"
            subprocess.run([resolve_kicad_cli() or "kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "--output", str(out), str(sheet)],
                           capture_output=True, timeout=300, check=False)
            model = parse_netlist(out.read_text(encoding="utf-8", errors="replace"))
    return check_components(model["components"], fetch)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cache = None
    if "--cache" in args:
        i = args.index("--cache")
        cache, args = Path(args[i + 1]), args[:i] + args[i + 2:]
    offline = "--offline" in args
    args = [a for a in args if a != "--offline"]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    print(json.dumps(check_netlist(Path(args[0]), lcsc_fetcher(cache, offline)), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
