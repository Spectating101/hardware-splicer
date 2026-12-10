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


def targets(model: dict[str, Any], limit: int = 10) -> list[str]:
    """Return up to limit fitted IC refs with 3..120 wired pins, sorted by wired pin count then ref."""
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    wired_pins: dict[str, set[str]] = {}
    for net_name, nodes in nets.items():
        if _UNCONNECTED.match(net_name):
            continue
        for node in nodes:
            ref = str(node.get("ref") or "")
            pin = str(node.get("pin") or "")
            if ref and pin:
                wired_pins.setdefault(ref, set()).add(pin)

    candidates: list[tuple[int, str]] = []
    for ref, comp in comps.items():
        if comp.get("not_fitted") or not IC_REF.match(ref):
            continue
        count = len(wired_pins.get(ref, ()))
        if 3 <= count <= 120:
            candidates.append((count, ref))
    candidates.sort(key=lambda item: (item[0], item[1]))
    return [ref for _, ref in candidates[: max(0, limit)]]


def _pin_order(pin: str) -> tuple[int, int | str]:
    return (0, int(pin)) if pin.isdigit() else (1, pin)


def part_view(model: dict[str, Any], ref: str, max_others: int = 12) -> str:
    """Format one component's pins, nets, rail voltages, and connected peer nodes."""
    comps = model.get("components") or {}
    nets = model.get("nets") or {}
    comp = comps.get(ref) or {}
    pin_net: dict[str, str] = {}
    node_fn: dict[str, str] = {}
    for net_name, nodes in nets.items():
        for node in nodes:
            if node.get("ref") == ref:
                p = str(node.get("pin") or "")
                pin_net[p] = net_name
                if node.get("function"):
                    node_fn[p] = str(node["function"])

    seen: set[str] = set()
    pin_rows: list[tuple[str, str]] = []
    for p in comp.get("pins") or []:
        num = str(p.get("num") or "")
        if num in seen:
            continue
        seen.add(num)
        fn = str(p.get("name") or node_fn.get(num) or "").strip()
        pin_rows.append((num, fn))
    for num in sorted((p for p in pin_net if p not in seen), key=_pin_order):
        seen.add(num)
        pin_rows.append((num, node_fn.get(num, "").strip()))

    # The far end of a two-pin part and a neighbouring IC's supply: most datasheet limits are broken one resistor away
    # (a pull-up behind a series resistor, a divider on an input) or by a driver on another rail.
    node_net: dict[tuple[str, str], str] = {}
    pins_of: dict[str, list[str]] = {}
    for net_name, nodes in nets.items():
        for node in nodes:
            key = (str(node.get("ref") or ""), str(node.get("pin") or ""))
            node_net[key] = net_name
            pins_of.setdefault(key[0], []).append(key[1])
    ic_supply = supplies(comps, nets)

    def _far(o_ref: str, o_pin: str) -> str:
        if IC_REF.match(o_ref):
            v = ic_supply.get(o_ref)
            return f" [supply {v:g} V]" if v is not None else ""
        other = [p for p in pins_of.get(o_ref, []) if p != o_pin]
        if len(pins_of.get(o_ref, [])) != 2 or not other:
            return ""
        far = node_net.get((o_ref, other[0]), "")
        if not far or _UNCONNECTED.match(far):
            return " [other end open]"
        fv = _rail(far)
        if fv is not None:
            return f" [other end {far} (rail {fv:g} V)]"
        return f" [other end {far}{_ties(far, o_ref)}]"

    def _ties(net_name: str, skip: str) -> str:
        """Two-pin parts tying a non-rail net to a rail (a pull-up or divider leg), and ICs driving it."""
        out: list[str] = []
        for node in nets.get(net_name, []):
            n_ref, n_pin = str(node.get("ref") or ""), str(node.get("pin") or "")
            if n_ref in (skip, ref):
                continue
            if IC_REF.match(n_ref):
                v = ic_supply.get(n_ref)
                out.append(f"{n_ref}.{n_pin}({str(node.get('function') or '-').strip()})" + (f" supply {v:g} V" if v is not None else ""))
                continue
            rest = [p for p in pins_of.get(n_ref, []) if p != n_pin]
            if len(pins_of.get(n_ref, [])) == 2 and rest:
                rv = _rail(node_net.get((n_ref, rest[0]), ""))
                if rv is not None:
                    val = str((comps.get(n_ref) or {}).get("value") or "").strip()
                    out.append(f"{n_ref} {val} to {node_net[(n_ref, rest[0])]} ({rv:g} V)")
        return f"; on it: {', '.join(out[:4])}" if out else ""

    header = f"{ref} {comp.get('value') or ''} footprint {comp.get('footprint') or ''}".strip()
    lines = [header]
    for num, fn in pin_rows:
        fn_label = fn if fn and fn != "~" else "-"
        net = pin_net.get(num)
        if net is None or _UNCONNECTED.match(net):
            lines.append(f"pin {num} ({fn_label}) -> not connected")
            continue
        nodes = nets.get(net, [])
        others = [n for n in nodes if not (n.get("ref") == ref and str(n.get("pin") or "") == num)]
        rail_v = _rail(net)
        rail_tag = f" (rail {rail_v:g} V)" if rail_v is not None else ""
        if not others:
            lines.append(f"pin {num} ({fn_label}) -> {net}{rail_tag}")
            continue
        shown = []
        for o in others[:max_others]:
            o_ref = str(o.get("ref") or "")
            o_pin = str(o.get("pin") or "")
            o_fn = str(o.get("function") or "").strip() or "-"
            o_val = str((comps.get(o_ref) or {}).get("value") or "").strip()
            shown.append(f"{o_ref}.{o_pin}({o_fn}) {o_val}".rstrip() + _far(o_ref, o_pin))
        if len(others) > max_others:
            shown.append(f"+{len(others) - max_others} more")
        lines.append(f"pin {num} ({fn_label}) -> {net}{rail_tag}: {', '.join(shown)}")
    return "\n".join(lines)


def datasheet_reader(
    cache_dir: Path | None = None,
    *,
    offline: bool = False,
) -> Callable[[dict[str, Any], str], dict[str, str] | None]:
    """Return read(model, ref) -> {'url', 'excerpt'} or None using component or LCSC datasheet URLs."""
    root = Path(cache_dir) if cache_dir is not None else state_paths.scratch_dir() / "datasheets"

    def read(model: dict[str, Any], ref: str) -> dict[str, str] | None:
        comp = (model.get("components") or {}).get(ref)
        if not comp:
            return None
        url = datasheet_url(comp)
        pdf_path = fetch_pdf(url, root, offline=offline) if url else None
        if pdf_path is None:
            fields = comp.get("fields") or {}
            code = next(
                (str(v or "").strip() for k, v in fields.items()
                 if CODE_FIELDS.match(str(k).strip()) and CODE.match(str(v or "").strip())),
                None,
            )
            if code:
                lcsc_url = lcsc_datasheet_url(code)
                if lcsc_url and lcsc_url != url:
                    url = lcsc_url
                    pdf_path = fetch_pdf(url, root, offline=offline)
        if pdf_path is None or url is None:
            return None
        text = pdf_text(pdf_path)
        if not text:
            return None
        pin_names: list[str] = []
        seen_names: set[str] = set()
        for nodes in (model.get("nets") or {}).values():
            for node in nodes:
                if node.get("ref") == ref:
                    fn = str(node.get("function") or "").strip()
                    if fn and fn not in seen_names:
                        seen_names.add(fn)
                        pin_names.append(fn)
        ex = excerpt(text, pin_names)
        if not ex:
            return None
        return {"url": url, "excerpt": ex}

    return read
