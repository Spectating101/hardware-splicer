"""Fetch, cache, and excerpt part datasheets for per-IC schematic review.

For fitted ICs on a KiCad board, this module resolves a datasheet URL from the component's own fields or (when present)
its LCSC code via ``jlcparts_lookup``, caches downloaded PDFs under ``scratch_dir() / "datasheets"``, extracts text with
``pdftotext -layout`` or ``pypdf``, and builds a bounded excerpt of ratings, pin-function, electrical, and application
sections plus lines naming the part's pins alongside a pin-by-pin netlist view (with rail voltages from
``kicad_level_check._rail``).

What this does not claim: it does not verify that a datasheet URL matches the exact package or ordering code, it does
not parse schematics or tables inside PDFs completely, and an excerpt is only a prompt aid for the model review, never
a complete reading of the datasheet.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Callable

from . import jlcparts_lookup, state_paths
from .distributor_check import CODE, CODE_FIELDS
from .kicad_level_check import _rail, supplies

IC_REF = re.compile(r"^(U|IC)\d+", re.I)
_UNCONNECTED = re.compile(r"^unconnected-\(", re.I)
_PRODUCT_PAGE = re.compile(r"(?:lcsc\.com/product-detail|jlcpcb\.com/partdetail|szlcsc\.com)", re.I)
_URL_LCSC_CODE = re.compile(r"(?<![A-Za-z0-9])(C\d{3,})(?![A-Za-z0-9])")
_MPN_FIELD = re.compile(
    r"^(mpn|mfr[ _.-]?(part|pn|no)|manufacturer[ _]?(part)?[ _]?(number|no|pn)?|part[ _]?(number|no)|pn"
    r"|digi-?key([ _]?(part|pn|no))?|mouser([ _]?(part|pn|no))?)$",
    re.I,
)
_PASSIVE_VAL = re.compile(
    r"^(?:"
    r"\d+(?:\.\d+)?(?:[pnuµμmkKMR](?:[FfHhΩ]|ohms?)?|[PNU][FfHh]|ohms?|[FfHhRrΩ]|[kKmMG]?Hz)"
    r"|\d+[pnuµμkKMR]\d{1,2}[FfHhΩ]?"
    r")$"
)
_TWO_PIN_PASSIVE_REF = re.compile(r"^(?:FB|[RCL])\d", re.I)
_SUPPLY_OR_GROUND_NAME = re.compile(
    r"^(?:[ADPS]?GND\w*|GND\w*|VSS\w*|VEE\w*|V[+-]"
    r"|V(?:CC|DD|IN|IO|BUS|BAT|SYS|CAP|REG)\w*|IOVDD\w*|AVDD\w*|AVCC\w*"
    r"|DVDD\w*|DVCC\w*|OVDD\w*|PVDD\w*|PVIN\w*|VL|VS[+-]?)$",
    re.I,
)

HEADINGS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\babsolute\s+maximum\s+ratings?\b", re.I),
    re.compile(r"\brecommended\s+operating\s+conditions?\b", re.I),
    re.compile(r"\bpin\s+(?:configurations?|functions?|descriptions?|assignments?)\b", re.I),
    re.compile(r"\belectrical\s+characteristics\b", re.I),
    re.compile(r"\btypical\s+applications?\b", re.I),
    re.compile(r"\b(?:application|layout)\s+information\b", re.I),
    re.compile(r"\b(?:input|output)\s+capacitors?\b", re.I),
)


# A table-of-contents line ("6.1 Absolute Maximum Ratings ........ 4") names a section without holding it.
_TOC_LINE = re.compile(r"(?:\.\s?){3,}\s*\d+\s*$|\S\s{2,}\d{1,3}\s*$")
# A numbered subsection heading ("7.4 Thermal Information") ends the section before it. Single spaces only, so a pin
# table row ("1    VIN    I    Supply") does not count.
_SUBSECTION = re.compile(r"^\d+\.\d+(?:\.\d+)*\s[A-Z][A-Za-z]+(?: [A-Za-z&/()-]+){0,6}$")


def _in_toc(stripped: list[str], i: int) -> bool:
    """A heading line that is itself a contents entry, or sits among contents entries."""
    if _TOC_LINE.search(stripped[i]):
        return True
    near = [s for s in stripped[i + 1:i + 8] if s][:3]
    return sum(bool(_TOC_LINE.search(s)) for s in near) >= 2


def datasheet_url(comp: dict[str, Any]) -> str | None:
    """Return the component's http(s) datasheet URL, or None for '~', empty, or non-http values."""
    fields = comp.get("fields") or {}
    raw = comp.get("datasheet")
    if raw is None or str(raw).strip() in ("", "~"):
        raw = fields.get("Datasheet") if "Datasheet" in fields else fields.get("datasheet")
    url = str(raw or "").strip()
    return url if url.startswith(("http://", "https://")) else None


def lcsc_datasheet_url(code: str) -> str | None:
    """Look up an LCSC code via jlcparts and return its datasheet URL on an exact LCSC match, else None."""
    code = str(code or "").strip()
    if not code:
        return None
    try:
        hits = jlcparts_lookup.search(code, limit=1)
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, zlib.error):
        return None
    if not hits or not isinstance(hits[0], dict):
        return None
    rec = hits[0]
    if rec.get("lcsc") != code:
        return None
    url = str(rec.get("datasheet") or "").strip()
    return url if url.startswith(("http://", "https://")) else None


def mpn_datasheet_url(mpn: str) -> str | None:
    """Look up a manufacturer part number via jlcparts and return a matching datasheet URL, else None."""
    mpn = str(mpn or "").strip()
    if not mpn:
        return None
    try:
        hits = jlcparts_lookup.search(mpn, limit=5)
    except (OSError, EOFError, http.client.HTTPException, ValueError, TypeError, KeyError, zlib.error):
        return None
    q_norm = _norm_mpn(mpn)
    if not q_norm:
        return None
    for rec in hits or ():
        if not isinstance(rec, dict):
            continue
        r_norm = _norm_mpn(str(rec.get("mpn") or ""))
        if not _mpn_matches(q_norm, r_norm):
            continue
        url = str(rec.get("datasheet") or "").strip()
        if url.startswith(("http://", "https://")):
            return url
    return None


def _norm_mpn(mpn: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", mpn.upper())


def _mpn_matches(q_norm: str, r_norm: str) -> bool:
    if not q_norm or not r_norm:
        return False
    if q_norm == r_norm:
        return True
    shorter, longer = (q_norm, r_norm) if len(q_norm) <= len(r_norm) else (r_norm, q_norm)
    if len(shorter) < 6 or not longer.startswith(shorter):
        return False
    return not longer[len(shorter)].isdigit()


def _clean_mpn(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s or s == "~":
        return ""
    s = s.split("(", 1)[0].strip()
    s = re.sub(r"^\d{3}-", "", s)
    s = re.sub(r"-ND$", "", s, flags=re.I)
    return s.strip()


def _looks_like_mpn(val: str) -> bool:
    if len(val) < 5 or any(ch.isspace() for ch in val):
        return False
    if not (re.search(r"[A-Za-z]", val) and re.search(r"\d", val)):
        return False
    return not _PASSIVE_VAL.match(val)


def candidate_urls(
    comp: dict[str, Any],
    *,
    _cache: dict[tuple[str, str], str | None] | None = None,
    offline: bool = False,
) -> list[str]:
    """Return deduplicated candidate datasheet URLs for a component in priority order."""
    if not comp:
        return []
    urls: list[str] = []

    def add(u: str | None) -> None:
        if u and u not in urls:
            urls.append(u)

    def lookup(kind: str, key: str, fn: Callable[[str], str | None]) -> str | None:
        if offline:
            return None
        cache_key = (kind, key.upper() if kind == "mpn" else key)
        if _cache is not None and cache_key in _cache:
            return _cache[cache_key]
        res = fn(key)
        if _cache is not None:
            _cache[cache_key] = res
        return res

    ds_url = datasheet_url(comp)
    add(ds_url)

    if ds_url and _PRODUCT_PAGE.search(ds_url):
        codes = _URL_LCSC_CODE.findall(ds_url)
        if codes:
            add(lookup("lcsc", codes[-1], lcsc_datasheet_url))

    fields = comp.get("fields") or {}
    field_code = next(
        (str(v or "").strip() for k, v in fields.items()
         if CODE_FIELDS.match(str(k).strip()) and CODE.match(str(v or "").strip())),
        None,
    )
    if field_code:
        add(lookup("lcsc", field_code, lcsc_datasheet_url))

    mpns: list[str] = []
    seen_mpns: set[str] = set()
    for k, v in fields.items():
        if _MPN_FIELD.match(str(k).strip()):
            cleaned = _clean_mpn(v)
            if cleaned and cleaned.upper() not in seen_mpns:
                seen_mpns.add(cleaned.upper())
                mpns.append(cleaned)
    val_cleaned = _clean_mpn(comp.get("value"))
    if _looks_like_mpn(val_cleaned) and val_cleaned.upper() not in seen_mpns:
        seen_mpns.add(val_cleaned.upper())
        mpns.append(val_cleaned)
    for mpn in mpns:
        add(lookup("mpn", mpn, mpn_datasheet_url))

    return urls


def _load_failed(failed_path: Path) -> dict[str, str]:
    if not failed_path.is_file():
        return {}
    try:
        data = json.loads(failed_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _record_failed(cache_dir: Path, failed_path: Path, failed: dict[str, str], url: str, reason: str) -> None:
    failed[url] = reason[:200]
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        failed_path.write_text(json.dumps(failed, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        pass


def fetch_pdf(
    url: str,
    cache_dir: Path,
    *,
    offline: bool = False,
    max_bytes: int = 20_000_000,
    timeout: int = 30,
) -> Path | None:
    """Fetch a PDF into cache_dir/<sha1>.pdf, recording failures in failed.json; return the path or None."""
    cache_dir = Path(cache_dir)
    url = str(url or "").strip()
    if not url.startswith(("http://", "https://")):
        return None
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    pdf_path = cache_dir / f"{digest}.pdf"
    if pdf_path.is_file():
        return pdf_path
    if offline:
        return None

    failed_path = cache_dir / "failed.json"
    failed = _load_failed(failed_path)
    if url in failed:
        return None

    req = urllib.request.Request(url, headers={"User-Agent": "hardware-splicer-datasheet-read"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - caller-supplied http(s) datasheet URL
            data = resp.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        _record_failed(cache_dir, failed_path, failed, url, f"HTTP {exc.code}")
        return None
    except (OSError, urllib.error.URLError, http.client.HTTPException, ValueError) as exc:
        _record_failed(cache_dir, failed_path, failed, url, type(exc).__name__)
        return None

    if len(data) > max_bytes:
        _record_failed(cache_dir, failed_path, failed, url, "exceeds max_bytes")
        return None
    if not data.startswith(b"%PDF"):
        _record_failed(cache_dir, failed_path, failed, url, "not a PDF")
        return None

    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = pdf_path.with_suffix(".pdf.part")
        tmp.write_bytes(data)
        tmp.replace(pdf_path)
    except OSError:
        return None
    return pdf_path


def pdf_text(path: Path) -> str:
    """Extract text from a cached PDF with pdftotext -layout or pypdf, caching beside it as <stem>.txt."""
    path = Path(path)
    txt_path = path.with_suffix(".txt")
    if txt_path.is_file():
        try:
            return txt_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    if not path.is_file():
        return ""

    text = ""
    exe = shutil.which("pdftotext")
    if exe:
        try:
            done = subprocess.run(
                [exe, "-layout", str(path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            if done.returncode == 0:
                text = done.stdout
        except (OSError, subprocess.SubprocessError):
            text = ""
    if not text.strip():
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception:  # noqa: BLE001 - unreadable PDF yields empty text
            text = ""
    if not text.strip():
        return ""
    try:
        txt_path.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return text


def excerpt(text: str, pin_names: list[str], max_chars: int = 9000) -> str:
    """Extract priority datasheet sections and pin-mention context lines up to max_chars."""
    if not text or max_chars <= 0:
        return ""
    lines = text.splitlines()
    stripped = [line.strip() for line in lines]
    sections: list[str] = []
    included: set[int] = set()
    matched_headings: set[int] = set()
    used_chars = 0

    def add_section(chunk: str) -> None:
        nonlocal used_chars
        sep = 1 if sections else 0
        if used_chars + sep >= max_chars:
            return
        avail = max_chars - used_chars - sep
        if len(chunk) > avail:
            chunk = chunk[:avail]
        sections.append(chunk)
        used_chars += sep + len(chunk)

    for pat in HEADINGS:
        if used_chars >= max_chars:
            break
        idx = next(
            (i for i, s in enumerate(stripped)
             if i not in matched_headings and 0 < len(s) <= 80 and pat.search(s) and not _in_toc(stripped, i)),
            None,
        )
        if idx is None:
            continue
        matched_headings.add(idx)
        header = f"--- {stripped[idx]} ---"
        sep = 1 if sections else 0
        if used_chars + sep + len(header) > max_chars:
            break
        body_budget = min(2200, max_chars - used_chars - sep - len(header) - 1)
        body: list[str] = []
        body_chars = 0
        last_idx = idx
        for j in range(idx + 1, len(lines)):
            s = stripped[j]
            if 0 < len(s) <= 80 and (any(p is not pat and p.search(s) for p in HEADINGS) or _SUBSECTION.match(s)):
                break
            line = lines[j]
            extra = len(line) + (1 if body else 0)
            if body and body_chars + extra > body_budget:
                break
            if not body and len(line) > body_budget:
                if body_budget <= 0:
                    break
                body.append(line[:body_budget])
                body_chars = body_budget
                last_idx = j
                break
            body.append(line)
            body_chars += extra
            last_idx = j
        included.update(range(idx, last_idx + 1))
        add_section(f"{header}\n" + "\n".join(body) if body else header)

    valid_pins: list[str] = []
    seen_pins: set[str] = set()
    for raw in pin_names:
        name = str(raw or "").strip()
        if len(name) >= 2 and not name.isdigit() and name not in seen_pins:
            seen_pins.add(name)
            valid_pins.append(name)

    if valid_pins and used_chars < max_chars:
        # Token boundaries work for pin names containing punctuation such as D+ or ~{HOLD}.
        joined = "|".join(re.escape(n) for n in sorted(valid_pins, key=len, reverse=True))
        pin_pat = re.compile(rf"(?<![A-Za-z0-9_])(?:{joined})(?![A-Za-z0-9_])")
        pin_lines: list[str] = []
        matched_count = 0
        for i, line in enumerate(lines):
            if matched_count >= 40:
                break
            if i in included or not pin_pat.search(line):
                continue
            matched_count += 1
            for k in range(max(0, i - 1), min(len(lines), i + 2)):
                if k not in included:
                    included.add(k)
                    pin_lines.append(lines[k])
        if pin_lines:
            block = "\n".join(pin_lines)
            add_section(f"--- Pin references ---\n{block}" if sections else block)

    if not sections:
        return ""
    return "\n".join(sections)[:max_chars]


def _pin_order(pin: str) -> tuple[int, int | str]:
    return (0, int(pin)) if pin.isdigit() else (1, pin)


def _is_supply_or_ground(pin_type: str, pin_name: str) -> bool:
    base = pin_type.split("+")[0].lower()
    return base in ("power_in", "power_out") or bool(_SUPPLY_OR_GROUND_NAME.match(pin_name))


def _non_rail_voltage(net_name: str, voltages: dict[str, dict[str, Any]] | None) -> tuple[float, str] | None:
    if not isinstance(voltages, dict):
        return None
    entry = voltages.get(net_name)
    if not isinstance(entry, dict) or entry.get("kind") == "rail":
        return None
    v = entry.get("v")
    if v is None:
        return None
    return float(v), str(entry.get("basis") or "").strip()


def _net_tag(net_name: str, voltages: dict[str, dict[str, Any]] | None) -> str:
    nr = _non_rail_voltage(net_name, voltages)
    if nr is not None:
        v, basis = nr
        return f" (about {v:g} V: {basis})" if basis else f" (about {v:g} V)"
    rv = _rail(net_name)
    return f" (rail {rv:g} V)" if rv is not None else ""


def _index_model(model: dict[str, Any]) -> tuple[dict[tuple[str, str], str], dict[str, set[str]], dict[str, set[str]], dict[str, float]]:
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    node_net: dict[tuple[str, str], str] = {}
    pins_of: dict[str, set[str]] = {}
    wired_pins: dict[str, set[str]] = {}
    for net_name, nodes in nets.items():
        unconn = bool(_UNCONNECTED.match(net_name))
        for node in nodes:
            r = str(node.get("ref") or "")
            p = str(node.get("pin") or "")
            if r and p:
                node_net[(r, p)] = net_name
                pins_of.setdefault(r, set()).add(p)
                if not unconn:
                    wired_pins.setdefault(r, set()).add(p)
    ic_supply = supplies(comps, nets)
    return node_net, pins_of, wired_pins, ic_supply


def _comp_pins(
    comps: dict[str, Any],
    nets: dict[str, list[dict[str, Any]]],
    ref: str,
) -> tuple[list[tuple[str, str, str]], dict[str, str]]:
    comp = comps.get(ref) or {}
    pin_net: dict[str, str] = {}
    node_fn: dict[str, str] = {}
    node_type: dict[str, str] = {}
    for net_name, nodes in nets.items():
        for node in nodes:
            if node.get("ref") == ref:
                p = str(node.get("pin") or "")
                pin_net[p] = net_name
                if node.get("function"):
                    node_fn[p] = str(node["function"])
                if node.get("type"):
                    node_type[p] = str(node["type"])

    seen: set[str] = set()
    pin_rows: list[tuple[str, str, str]] = []
    for p in comp.get("pins") or []:
        num = str(p.get("num") or "")
        if num in seen:
            continue
        seen.add(num)
        fn = str(p.get("name") or node_fn.get(num) or "").strip()
        pt = str(node_type.get(num) or p.get("type") or "").strip()
        pin_rows.append((num, fn, pt))
    for num in sorted((p for p in pin_net if p not in seen), key=_pin_order):
        seen.add(num)
        pin_rows.append((num, node_fn.get(num, "").strip(), node_type.get(num, "").strip()))
    return pin_rows, pin_net


def _pin_score(
    comps: dict[str, Any],
    nets: dict[str, list[dict[str, Any]]],
    node_net: dict[tuple[str, str], str],
    pins_of: dict[str, set[str]],
    ic_supply: dict[str, float],
    ref: str,
    num: str,
    fn: str,
    pt: str,
    pin_net: dict[str, str],
    voltages: dict[str, dict[str, Any]] | None,
) -> int:
    net = pin_net.get(num)
    score = 0
    is_wired = net is not None and not _UNCONNECTED.match(net)

    if is_wired:
        assert net is not None
        entry = voltages.get(net) if isinstance(voltages, dict) else None
        if isinstance(entry, dict) and entry.get("v") is not None:
            if entry["v"] != 0:
                score += 3 if entry.get("kind") != "rail" else 2
        else:
            rv = _rail(net)
            if rv is not None and rv != 0:
                score += 2

    base_type = pt.split("+")[0].lower()
    if base_type == "input" or (base_type == "passive" and not _is_supply_or_ground(pt, fn)):
        if not is_wired or not any(
            not (n.get("ref") == ref and str(n.get("pin") or "") == num)
            for n in nets.get(net or "", ())
        ):
            score += 2

    this_sup = ic_supply.get(ref)
    if is_wired and this_sup is not None and _rail(net) != 0:  # type: ignore[arg-type]
        if any(
            (o_ref := str(n.get("ref") or "")) != ref
            and IC_REF.match(o_ref)
            and not (comps.get(o_ref) or {}).get("not_fitted")
            and (o_sup := ic_supply.get(o_ref)) is not None
            and o_sup != this_sup
            for n in nets.get(net or "", ())
        ):
            score += 1

    if is_wired:
        for n in nets.get(net or "", ()):
            o_ref = str(n.get("ref") or "")
            o_pin = str(n.get("pin") or "")
            if o_ref == ref or not _TWO_PIN_PASSIVE_REF.match(o_ref):
                continue
            if (comps.get(o_ref) or {}).get("not_fitted"):
                continue
            o_pins = pins_of.get(o_ref) or set()
            if len(o_pins) != 2:
                continue
            other = [p for p in o_pins if p != o_pin]
            if len(other) != 1:
                continue
            far = node_net.get((o_ref, other[0]), "")
            if not far or _UNCONNECTED.match(far):
                continue
            if _rail(far) is not None or (isinstance(voltages, dict) and far in voltages):
                score += 1
                break

    return score


def targets(
    model: dict[str, Any],
    limit: int = 16,
    voltages: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Return up to limit fitted IC refs with >= 3 wired pins, ranked by risk score descending, then wired count, then ref."""
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    node_net, pins_of, wired_pins, ic_supply = _index_model(model)

    candidates: list[tuple[int, int, str]] = []
    for ref, comp in comps.items():
        if comp.get("not_fitted") or not IC_REF.match(ref):
            continue
        count = len(wired_pins.get(ref, ()))
        if count < 3:
            continue
        pin_rows, pin_net = _comp_pins(comps, nets, ref)
        total_score = sum(
            _pin_score(comps, nets, node_net, pins_of, ic_supply, ref, num, fn, pt, pin_net, voltages)
            for num, fn, pt in pin_rows
        )
        candidates.append((-total_score, count, ref))
    candidates.sort()
    return [ref for _, _, ref in candidates[: max(0, limit)]]


def _select_part_pins(
    model: dict[str, Any],
    ref: str,
    voltages: dict[str, dict[str, Any]] | None = None,
) -> tuple[
    list[tuple[str, str, str]],
    int,
    dict[str, str],
    dict[tuple[str, str], str],
    dict[str, set[str]],
    dict[str, float],
]:
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    node_net, pins_of, wired_pins, ic_supply = _index_model(model)
    pin_rows, pin_net = _comp_pins(comps, nets, ref)
    wired_count = len(wired_pins.get(ref, ()))
    if wired_count <= 40:
        return pin_rows, 0, pin_net, node_net, pins_of, ic_supply

    scored: list[tuple[int, int, tuple[str, str, str]]] = []
    for pos, row in enumerate(pin_rows):
        num, fn, pt = row
        sc = _pin_score(comps, nets, node_net, pins_of, ic_supply, ref, num, fn, pt, pin_net, voltages)
        if sc > 0 or _is_supply_or_ground(pt, fn):
            scored.append((sc, pos, row))
    if len(scored) > 60:
        scored.sort(key=lambda item: (-item[0], item[1]))
        kept = {pos for _, pos, _ in scored[:60]}
        shown_rows = [row for pos, row in enumerate(pin_rows) if pos in kept]
    else:
        shown_rows = [row for _, _, row in scored]
    omitted = len(pin_rows) - len(shown_rows)
    return shown_rows, omitted, pin_net, node_net, pins_of, ic_supply


def part_view(
    model: dict[str, Any],
    ref: str,
    max_others: int = 12,
    voltages: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Format one component's pins, nets, rail/inferred voltages, and connected peer nodes."""
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    comp = comps.get(ref) or {}
    shown_rows, omitted, pin_net, node_net, pins_of, ic_supply = _select_part_pins(model, ref, voltages)

    # The far end of a two-pin part and a neighbouring IC's supply: most datasheet limits are broken one resistor away
    # (a pull-up behind a series resistor, a divider on an input) or by a driver on another rail.
    def _far(o_ref: str, o_pin: str) -> str:
        if IC_REF.match(o_ref):
            v = ic_supply.get(o_ref)
            return f" [supply {v:g} V]" if v is not None else ""
        other = [p for p in pins_of.get(o_ref, ()) if p != o_pin]
        if len(pins_of.get(o_ref, ())) != 2 or not other:
            return ""
        far = node_net.get((o_ref, other[0]), "")
        if not far or _UNCONNECTED.match(far):
            return " [other end open]"
        fv = _rail(far)
        if fv is not None:
            return f" [other end {far} (rail {fv:g} V)]"
        return f" [other end {far}{_net_tag(far, voltages)}{_ties(far, o_ref)}]"

    def _ties(net_name: str, skip: str) -> str:
        """Two-pin parts tying a non-rail net to a rail or voltages net, and ICs driving it."""
        out: list[str] = []
        for node in nets.get(net_name, []):
            n_ref, n_pin = str(node.get("ref") or ""), str(node.get("pin") or "")
            if n_ref in (skip, ref):
                continue
            if IC_REF.match(n_ref):
                v = ic_supply.get(n_ref)
                n_fn = str(node.get("function") or "").strip()
                out.append(f"{n_ref}.{n_pin}" + (f"({n_fn})" if n_fn and n_fn != "~" else "") + (f" supply {v:g} V" if v is not None else ""))
                continue
            rest = [p for p in pins_of.get(n_ref, ()) if p != n_pin]
            if len(pins_of.get(n_ref, ())) == 2 and rest:
                tie_net = node_net.get((n_ref, rest[0]), "")
                rv = _rail(tie_net)
                nr = _non_rail_voltage(tie_net, voltages)
                if rv is not None:
                    val = str((comps.get(n_ref) or {}).get("value") or "").strip()
                    out.append(f"{n_ref} {val} to {tie_net} ({rv:g} V)")
                elif nr is not None:
                    val = str((comps.get(n_ref) or {}).get("value") or "").strip()
                    v, basis = nr
                    tag = f"(about {v:g} V: {basis})" if basis else f"(about {v:g} V)"
                    out.append(f"{n_ref} {val} to {tie_net} {tag}")
        return f"; on it: {', '.join(out[:4])}" if out else ""

    header = f"{ref} {comp.get('value') or ''} footprint {comp.get('footprint') or ''}".strip()
    lines = [header]
    for num, fn, _pt in shown_rows:
        # No placeholder for an unnamed pin: a "(-)" reads as a negative terminal.
        fn_label = fn if fn and fn != "~" else "unnamed"
        net = pin_net.get(num)
        if net is None or _UNCONNECTED.match(net):
            lines.append(f"pin {num} ({fn_label}) -> not connected")
            continue
        nodes = nets.get(net, [])
        others = [n for n in nodes if not (n.get("ref") == ref and str(n.get("pin") or "") == num)]
        rail_tag = _net_tag(net, voltages)
        if not others:
            lines.append(f"pin {num} ({fn_label}) -> {net}{rail_tag}")
            continue
        shown = []
        for o in others[:max_others]:
            o_ref = str(o.get("ref") or "")
            o_pin = str(o.get("pin") or "")
            o_fn = str(o.get("function") or "").strip()
            o_val = str((comps.get(o_ref) or {}).get("value") or "").strip()
            shown.append(f"{o_ref}.{o_pin}" + (f"({o_fn})" if o_fn and o_fn != "~" else "") + f" {o_val}".rstrip() + _far(o_ref, o_pin))
        if len(others) > max_others:
            shown.append(f"+{len(others) - max_others} more")
        lines.append(f"pin {num} ({fn_label}) -> {net}{rail_tag}: {', '.join(shown)}")
    if omitted > 0:
        lines.append(f"{omitted} other pins omitted (signal pins on nets shared with parts on the same supply)")
    return "\n".join(lines)


def datasheet_reader(
    cache_dir: Path | None = None,
    *,
    offline: bool = False,
) -> Callable[..., dict[str, Any] | None]:
    """Return read(model, ref, voltages=None) -> {'url', 'excerpt', 'tried'} or None using candidate datasheet URLs."""
    root = Path(cache_dir) if cache_dir is not None else state_paths.scratch_dir() / "datasheets"
    lookup_cache: dict[tuple[str, str], str | None] = {}

    def read(
        model: dict[str, Any],
        ref: str,
        voltages: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        comp = (model.get("components") or {}).get(ref)
        if not comp:
            return None
        urls = candidate_urls(comp, _cache=lookup_cache, offline=offline)
        if not urls:
            return None
        shown_rows, _omitted, _pin_net, _node_net, _pins_of, _ic_supply = _select_part_pins(model, ref, voltages)
        pin_names: list[str] = []
        seen_names: set[str] = set()
        for _num, fn, _pt in shown_rows:
            if fn and fn not in seen_names:
                seen_names.add(fn)
                pin_names.append(fn)
        tried: list[str] = []
        for url in urls:
            pdf_path = fetch_pdf(url, root, offline=offline)
            if pdf_path is None:
                tried.append(url)
                continue
            text = pdf_text(pdf_path)
            if not text or not text.strip():
                tried.append(url)
                continue
            ex = excerpt(text, pin_names)
            if not ex:
                return None
            return {"url": url, "excerpt": ex, "tried": tried}
        return None

    return read
