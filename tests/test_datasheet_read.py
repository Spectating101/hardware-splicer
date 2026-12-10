"""Tests for datasheet fetching, excerpting, part_view, and the datasheet pass in kicad_model_review."""

from __future__ import annotations

import hashlib
import io
import json
import urllib.error

from hardware_splicer import datasheet_read as dr
from hardware_splicer import jlcparts_lookup
from hardware_splicer import kicad_model_review as kmr
from hardware_splicer.kicad_design_review import parse_netlist


SMALL_NET = """(export (version "E")
  (components
    (comp (ref "U1") (value "SPV1040") (footprint "Package_SO:TSSOP-8")
      (libsource (lib "Regulator") (part "SPV1040") (description "Solar MPPT boost"))
      (property (name "Datasheet") (value "https://example.com/spv1040.pdf")))
    (comp (ref "U2") (value "LMV7219") (footprint "Package_TO_SOT_SMD:SOT-23-5")
      (libsource (lib "Comparator") (part "LMV7219") (description "Comparator")))
    (comp (ref "R1") (value "10k") (footprint "Resistor_SMD:R_0603")
      (libsource (lib "Device") (part "R") (description "Resistor"))))
  (libparts
    (libpart (lib "Regulator") (part "SPV1040")
      (pins
        (pin (num "1") (name "MPP_SET") (type "input"))
        (pin (num "2") (name "GND") (type "power_in"))
        (pin (num "3") (name "XSHUT") (type "input"))
        (pin (num "4") (name "VOUT") (type "power_out"))
        (pin (num "5") (name "LX") (type "passive"))))
    (libpart (lib "Comparator") (part "LMV7219")
      (pins
        (pin (num "1") (name "OUT") (type "output"))
        (pin (num "2") (name "V-") (type "power_in"))
        (pin (num "3") (name "+") (type "input"))
        (pin (num "4") (name "-") (type "input"))
        (pin (num "5") (name "V+") (type "power_in"))))
    (libpart (lib "Device") (part "R")
      (pins
        (pin (num "1") (name "~") (type "passive"))
        (pin (num "2") (name "~") (type "passive")))))
  (nets
    (net (code "1") (name "+5V")
      (node (ref "U1") (pin "3") (pinfunction "XSHUT") (pintype "input"))
      (node (ref "U2") (pin "5") (pinfunction "V+") (pintype "power_in"))
      (node (ref "R1") (pin "1") (pinfunction "~") (pintype "passive")))
    (net (code "2") (name "+3V3")
      (node (ref "U1") (pin "4") (pinfunction "VOUT") (pintype "power_out"))
      (node (ref "U2") (pin "3") (pinfunction "+") (pintype "input")))
    (net (code "3") (name "GND")
      (node (ref "U1") (pin "2") (pinfunction "GND") (pintype "power_in"))
      (node (ref "U2") (pin "2") (pinfunction "V-") (pintype "power_in")))
    (net (code "4") (name "/COMP_OUT")
      (node (ref "U2") (pin "1") (pinfunction "OUT") (pintype "output"))
      (node (ref "R1") (pin "2") (pinfunction "~") (pintype "passive")))
    (net (code "5") (name "unconnected-(U1-MPP_SET-Pad1)")
      (node (ref "U1") (pin "1") (pinfunction "MPP_SET") (pintype "input")))
    (net (code "6") (name "unconnected-(U1-LX-Pad5)")
      (node (ref "U1") (pin "5") (pinfunction "LX") (pintype "passive")))
    (net (code "7") (name "unconnected-(U2--Pad4)")
      (node (ref "U2") (pin "4") (pinfunction "-") (pintype "input")))))"""


def test_excerpt_orders_absolute_max_before_electrical_includes_pins_and_respects_budget():
    text = "\n".join([
        "5.1 Electrical Characteristics",
        "Supply current ICC = 1.2 mA typical.",
        "Input offset voltage = 1 mV.",
        "4.1 Absolute Maximum Ratings",
        "VCC to GND: -0.3 V to 6.0 V",
        "XSHUT pin voltage: -0.3 V to 3.6 V",
        "9.2 PCB Layout Notes",
        "Keep traces short.",
        "Connect XSHUT through a 10k resistor to 3V3.",
        "Thermal pad should be soldered.",
    ])
    out = dr.excerpt(text, ["XSHUT", "1", "A"], max_chars=9000)
    assert "--- 4.1 Absolute Maximum Ratings ---" in out
    assert "--- 5.1 Electrical Characteristics ---" in out
    assert out.index("Absolute Maximum Ratings") < out.index("Electrical Characteristics")
    assert "Keep traces short." in out
    assert "Connect XSHUT through a 10k resistor to 3V3." in out
    assert "Thermal pad should be soldered." in out

    tight = dr.excerpt(text, ["XSHUT"], max_chars=120)
    assert len(tight) <= 120
    assert "Absolute Maximum Ratings" in tight

    assert dr.excerpt("General description without matching headings.", ["XSHUT", "1", "A"]) == ""


def test_targets_orders_by_wired_pin_count_and_filters_parts():
    model = {
        "components": {
            "R1": {"not_fitted": False, "pins": []},
            "U_DNP": {"not_fitted": True, "pins": []},
            "U_TWO": {"not_fitted": False, "pins": []},
            "U90": {"not_fitted": False, "pins": []},
            "U10": {"not_fitted": False, "pins": []},
            "IC2": {"not_fitted": False, "pins": []},
            "U1": {"not_fitted": False, "pins": []},
        },
        "nets": {
            "GND": [
                {"ref": "R1", "pin": "1", "function": "", "type": "passive"},
                {"ref": "U_DNP", "pin": "1", "function": "GND", "type": "power_in"},
                {"ref": "U_TWO", "pin": "1", "function": "GND", "type": "power_in"},
                {"ref": "U10", "pin": "1", "function": "GND", "type": "power_in"},
                {"ref": "IC2", "pin": "1", "function": "GND", "type": "power_in"},
                {"ref": "U1", "pin": "1", "function": "GND", "type": "power_in"},
                *[{"ref": "U90", "pin": str(i), "function": f"P{i}", "type": "bidirectional"} for i in range(1, 122)],
            ],
            "+3V3": [
                {"ref": "R1", "pin": "2", "function": "", "type": "passive"},
                {"ref": "R1", "pin": "3", "function": "", "type": "passive"},
                {"ref": "U_DNP", "pin": "2", "function": "VCC", "type": "power_in"},
                {"ref": "U_DNP", "pin": "3", "function": "EN", "type": "input"},
                {"ref": "U_TWO", "pin": "2", "function": "VCC", "type": "power_in"},
                {"ref": "U10", "pin": "2", "function": "VCC", "type": "power_in"},
                {"ref": "U10", "pin": "3", "function": "EN", "type": "input"},
                {"ref": "U10", "pin": "4", "function": "SDA", "type": "bidirectional"},
                {"ref": "IC2", "pin": "2", "function": "VCC", "type": "power_in"},
                {"ref": "IC2", "pin": "3", "function": "EN", "type": "input"},
                {"ref": "U1", "pin": "2", "function": "VCC", "type": "power_in"},
                {"ref": "U1", "pin": "3", "function": "EN", "type": "input"},
                {"ref": "U1", "pin": "4", "function": "TX", "type": "output"},
                {"ref": "U1", "pin": "5", "function": "RX", "type": "input"},
            ],
            "unconnected-(U_TWO-NC-Pad3)": [
                {"ref": "U_TWO", "pin": "3", "function": "NC", "type": "no_connect"},
            ],
        },
    }
    # Ranked by risk score descending (U1: 8, U10: 6, IC2: 4, U90: 0), with >120-pin parts included and 0-score last.
    assert dr.targets(model, limit=10) == ["U1", "U10", "IC2", "U90"]
    assert dr.targets(model, limit=2) == ["U1", "U10"]


def test_datasheet_url_validation():
    assert dr.datasheet_url({"datasheet": "~"}) is None
    assert dr.datasheet_url({"datasheet": ""}) is None
    assert dr.datasheet_url({"datasheet": "docs/part.pdf"}) is None
    assert dr.datasheet_url({"datasheet": "ftp://example.com/ds.pdf"}) is None
    assert dr.datasheet_url({"fields": {"Datasheet": "~"}}) is None
    assert dr.datasheet_url({"datasheet": "https://example.com/a.pdf"}) == "https://example.com/a.pdf"
    assert dr.datasheet_url({"datasheet": "~", "fields": {"Datasheet": "http://example.com/b.pdf"}}) == "http://example.com/b.pdf"


def test_fetch_pdf_offline_cache_and_failure_recording(tmp_path, monkeypatch):
    url = "https://example.com/chip.pdf"
    assert dr.fetch_pdf(url, tmp_path, offline=True) is None

    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cached = tmp_path / f"{digest}.pdf"
    cached.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    assert dr.fetch_pdf(url, tmp_path, offline=True) == cached

    bad_url = "https://example.com/missing.pdf"
    calls = []

    def fail_open(req, timeout=30):
        calls.append(req.full_url)
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(dr.urllib.request, "urlopen", fail_open)
    assert dr.fetch_pdf(bad_url, tmp_path, offline=False) is None
    assert len(calls) == 1
    failed = json.loads((tmp_path / "failed.json").read_text(encoding="utf-8"))
    assert bad_url in failed
    # Repeat call must not refetch a URL already recorded in failed.json.
    assert dr.fetch_pdf(bad_url, tmp_path, offline=False) is None
    assert len(calls) == 1

    # Valid online download keeps %PDF payload and sets expected User-Agent.
    ok_url = "https://example.com/good.pdf"
    seen_ua = []

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def ok_open(req, timeout=30):
        seen_ua.append(req.get_header("User-agent"))
        return FakeResp(b"%PDF-1.7\ncontent")

    monkeypatch.setattr(dr.urllib.request, "urlopen", ok_open)
    out = dr.fetch_pdf(ok_url, tmp_path, offline=False)
    assert out is not None and out.is_file()
    assert seen_ua == ["hardware-splicer-datasheet-read"]


def test_part_view_and_lcsc_lookup(monkeypatch):
    model = parse_netlist(SMALL_NET)
    view = dr.part_view(model, "U1", max_others=1)
    lines = view.splitlines()
    assert lines[0] == "U1 SPV1040 footprint Package_SO:TSSOP-8"
    assert "pin 1 (MPP_SET) -> not connected" in lines
    assert "pin 3 (XSHUT) -> +5V (rail 5 V): U2.5(V+) LMV7219 [supply 5 V], +1 more" in lines
    assert "pin 4 (VOUT) -> +3V3 (rail 3.3 V): U2.3(+) LMV7219 [supply 5 V]" in lines

    monkeypatch.setattr(
        jlcparts_lookup,
        "search",
        lambda code, limit=1: [{"lcsc": "C1234", "datasheet": "https://example.com/c1234.pdf"}],
    )
    assert dr.lcsc_datasheet_url("C1234") == "https://example.com/c1234.pdf"
    assert dr.lcsc_datasheet_url("C9999") is None

    def boom(code, limit=1):
        raise OSError("no network")

    monkeypatch.setattr(jlcparts_lookup, "search", boom)
    assert dr.lcsc_datasheet_url("C1234") is None


def test_review_datasheet_pass_keeps_verified_drops_unverified_and_counts(monkeypatch):
    model = parse_netlist(SMALL_NET)
    # Force deterministic target ordering check: U1 (3 wired pins) and U2 (4 wired pins).
    assert dr.targets(model) == ["U1", "U2"]

    prompts_seen: list[str] = []

    def fake_ask(prompt: str) -> dict:
        prompts_seen.append(prompt)
        if "followed by excerpts from its datasheet" in prompt:
            if "U1 SPV1040" in prompt:
                return {
                    "ok": True,
                    "content": json.dumps({
                        "findings": [
                            {
                                "title": "XSHUT driven above absolute maximum",
                                "defect": "U1 XSHUT is tied to +5V, above its 3.6 V absolute maximum.",
                                "why": "XSHUT pin voltage: -0.3 V to 3.6 V",
                                "fix": "Tie XSHUT to +3V3 or use a divider.",
                                "confidence": "high",
                                "connections": [{"ref": "U1", "pin": "3", "net": "+5V"}],
                            },
                            {
                                "title": "Invented pin",
                                "defect": "Bogus",
                                "why": "Bogus",
                                "fix": "None",
                                "confidence": "high",
                                "connections": [{"ref": "U1", "pin": "99", "net": "+5V"}],
                            },
                        ]
                    }),
                }
            return {"ok": False, "error": "timeout"}
        if "Look only at the power paths" in prompt:
            return {"ok": True, "content": json.dumps({"findings": []})}
        if prompt.startswith("Another engineer reviewed"):
            return {
                "ok": True,
                "content": json.dumps({
                    "verdicts": [{"n": i, "verdict": "upheld", "reason": "confirmed"} for i in range(1, 10)]
                }),
            }
        return {"ok": True, "model": "fake", "provider": "test", "content": json.dumps({"findings": []})}

    def fake_datasheets(_model, ref: str):
        if ref == "U1":
            return {"url": "https://example.com/spv1040.pdf", "excerpt": "XSHUT pin voltage: -0.3 V to 3.6 V"}
        if ref == "U2":
            return {"url": "https://example.com/lmv7219.pdf", "excerpt": "Supply voltage: 2.7 V to 5.5 V"}
        return None

    res = kmr.review(model, ask=fake_ask, datasheets=fake_datasheets, rules=False)
    assert res["ran"] is True
    assert res["datasheet_read"] == {"parts_asked": 2, "parts_with_datasheet": 2, "unusable_replies": 1}
    assert len(res["findings"]) == 1
    finding = res["findings"][0]
    assert finding["pass"] == "datasheet"
    assert finding["datasheet"] == "https://example.com/spv1040.pdf"
    assert finding["connections"] == [{"ref": "U1", "pin": "3", "net": "+5V"}]
    assert len(res["dropped"]) == 1
    assert res["dropped"][0]["pass"] == "datasheet"
    assert "pin 99" in res["dropped"][0]["why_dropped"]

    # With datasheets=None, no datasheet prompt is sent and no datasheet_read key appears.
    prompts_plain: list[str] = []

    def ask_plain(prompt: str) -> dict:
        prompts_plain.append(prompt)
        return fake_ask(prompt)

    plain = kmr.review(model, ask=ask_plain, datasheets=None, rules=False)
    assert "datasheet_read" not in plain
    assert not any("followed by excerpts from its datasheet" in p for p in prompts_plain)


def test_cli_main_passes_datasheets_flag(tmp_path, monkeypatch):
    net = tmp_path / "board.net"
    net.write_text(SMALL_NET, encoding="utf-8")
    seen_kwargs: list[dict] = []
    sentinel = object()

    monkeypatch.setattr(dr, "datasheet_reader", lambda: sentinel)

    def fake_review_schematic(path, **kwargs):
        seen_kwargs.append({"path": path, **kwargs})
        return {"ran": True, "findings": []}

    monkeypatch.setattr(kmr, "review_schematic", fake_review_schematic)

    assert kmr.main([str(net)]) == 0
    assert seen_kwargs[-1] == {"path": net}

    assert kmr.main(["--datasheets", str(net)]) == 0
    assert seen_kwargs[-1] == {"path": net, "datasheets": sentinel}

    assert kmr.main([str(net), "--datasheets"]) == 0
    assert seen_kwargs[-1] == {"path": net, "datasheets": sentinel}


def test_pdf_text_cache_and_pypdf_fallback_and_datasheet_reader(tmp_path, monkeypatch):
    import pypdf

    pdf_file = tmp_path / "sample.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(dr.shutil, "which", lambda _name: None)

    class FakePage:
        def extract_text(self):
            return "Absolute Maximum Ratings\nXSHUT max 3.6 V\n"

    class FakeReader:
        def __init__(self, _path):
            self.pages = [FakePage()]

    monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
    extracted = dr.pdf_text(pdf_file)
    assert "Absolute Maximum Ratings" in extracted
    txt_file = tmp_path / "sample.txt"
    assert txt_file.is_file()
    txt_file.write_text("Absolute Maximum Ratings\nCached text\n", encoding="utf-8")
    assert "Cached text" in dr.pdf_text(pdf_file)

    # datasheet_reader offline with cached PDF + txt works end-to-end without network.
    model = parse_netlist(SMALL_NET)
    u1_url = "https://example.com/spv1040.pdf"
    u1_sha = hashlib.sha1(u1_url.encode("utf-8")).hexdigest()
    (tmp_path / f"{u1_sha}.pdf").write_bytes(b"%PDF-1.4\n")
    (tmp_path / f"{u1_sha}.txt").write_text("Absolute Maximum Ratings\nXSHUT: -0.3 V to 3.6 V\n", encoding="utf-8")

    reader = dr.datasheet_reader(tmp_path, offline=True)
    res_u1 = reader(model, "U1")
    assert res_u1 is not None
    assert res_u1["url"] == u1_url
    assert "XSHUT: -0.3 V to 3.6 V" in res_u1["excerpt"]
    assert reader(model, "U2") is None



def test_excerpt_skips_contents_entries_and_stops_at_next_subsection():
    from hardware_splicer.datasheet_read import excerpt

    text = "\n".join([
        "Table of Contents",
        "6.1 Absolute Maximum Ratings ............ 4",
        "6.2 Recommended Operating Conditions ...... 4",
        "6.3 Thermal Information ................. 5",
        "",
        "6.1 Absolute Maximum Ratings",
        "VIN to GND   -0.3   6.5   V",
        "6.3 Thermal Information",
        "RθJA   250   °C/W",
    ])
    out = excerpt(text, [])
    assert "VIN to GND" in out
    assert "............" not in out
    assert "RθJA" not in out


def test_candidate_urls_order_dedupe_and_normalisation(monkeypatch):
    seen_queries: list[tuple[str, int]] = []

    def fake_search(query: str, limit: int = 5):
        seen_queries.append((query, limit))
        if query == "C517266":
            return [{"lcsc": "C517266", "datasheet": "https://example.com/c517266.pdf"}]
        if query == "C424093":
            return [{"lcsc": "C424093", "datasheet": "https://example.com/c424093.pdf"}]
        if query == "MCP6281-E/P":
            return [{"mpn": "MCP6281-E/P", "datasheet": "https://example.com/mcp6281.pdf"}]
        if query == "FT231XS":
            return [{"mpn": "FT231XS-R", "datasheet": "https://example.com/ft231xs.pdf"}]
        if query == "TPS546D24A":
            return [{"mpn": "TPS546D24ARVFR", "datasheet": "https://example.com/tps546.pdf"}]
        return []

    monkeypatch.setattr(jlcparts_lookup, "search", fake_search)

    # Order and dedupe across product-detail URL, LCSC field, MPN/DigiKey field, and value.
    comp_lcsc_page = {
        "datasheet": "https://www.lcsc.com/product-detail/Texas-Instruments_TPS546D24A_C517266.html",
        "value": "TPS546D24A",
        "fields": {"LCSC": "C517266", "MPN": "TPS546D24A"},
    }
    assert dr.candidate_urls(comp_lcsc_page) == [
        "https://www.lcsc.com/product-detail/Texas-Instruments_TPS546D24A_C517266.html",
        "https://example.com/c517266.pdf",
        "https://example.com/tps546.pdf",
    ]

    comp_jlc_page = {
        "datasheet": "https://jlcpcb.com/partdetail/TI-TPS546D24A/C424093",
        "value": "100nF",
        "fields": {},
    }
    assert dr.candidate_urls(comp_jlc_page) == [
        "https://jlcpcb.com/partdetail/TI-TPS546D24A/C424093",
        "https://example.com/c424093.pdf",
    ]

    # Digi-Key -ND, Mouser prefix, and parenthesis stripping; FT231XS value searched, passive values skipped.
    seen_queries.clear()
    comp_dist = {
        "datasheet": "~",
        "value": "FT231XS",
        "fields": {"DigiKey": "MCP6281-E/P-ND", "Mouser Part": "595-TPS546D24A (TI)"},
    }
    assert dr.candidate_urls(comp_dist) == [
        "https://example.com/mcp6281.pdf",
        "https://example.com/tps546.pdf",
        "https://example.com/ft231xs.pdf",
    ]
    assert [q for q, _ in seen_queries] == ["MCP6281-E/P", "TPS546D24A", "FT231XS"]

    seen_queries.clear()
    for passive in ("10k", "100nF", "4.7uH"):
        assert dr.candidate_urls({"value": passive, "fields": {}}) == []
    assert seen_queries == []


def test_mpn_datasheet_url_prefix_and_errors(monkeypatch):
    monkeypatch.setattr(
        jlcparts_lookup,
        "search",
        lambda q, limit=5: [
            {"mpn": "MCP6281-E/P", "datasheet": "https://example.com/mcp6281.pdf"},
        ],
    )
    assert dr.mpn_datasheet_url("MCP6281-E/P") == "https://example.com/mcp6281.pdf"

    monkeypatch.setattr(
        jlcparts_lookup,
        "search",
        lambda q, limit=5: [
            {"mpn": "FT231XS-R", "datasheet": "https://example.com/ft231xs.pdf"},
        ],
    )
    assert dr.mpn_datasheet_url("FT231XS") == "https://example.com/ft231xs.pdf"

    monkeypatch.setattr(
        jlcparts_lookup,
        "search",
        lambda q, limit=5: [
            {"mpn": "LM3580", "datasheet": "https://example.com/lm3580.pdf"},
        ],
    )
    assert dr.mpn_datasheet_url("LM358") is None

    monkeypatch.setattr(
        jlcparts_lookup,
        "search",
        lambda q, limit=5: [
            {"mpn": "NE55320", "datasheet": "https://example.com/ne55320.pdf"},
        ],
    )
    assert dr.mpn_datasheet_url("NE5532") is None

    def boom(q, limit=5):
        raise OSError("network down")

    monkeypatch.setattr(jlcparts_lookup, "search", boom)
    assert dr.mpn_datasheet_url("FT231XS") is None


def test_datasheet_reader_fallthrough_tried_and_cache(tmp_path, monkeypatch):
    search_calls: list[str] = []

    def fake_search(q, limit=5):
        search_calls.append(q)
        return [{"mpn": "FT231XS-R", "datasheet": "https://good.example/ft231xs.pdf"}]

    monkeypatch.setattr(jlcparts_lookup, "search", fake_search)

    dead_pdf = tmp_path / "dead"
    empty_pdf = tmp_path / "empty.pdf"
    good_pdf = tmp_path / "good.pdf"
    empty_pdf.write_bytes(b"%PDF-1.4\n")
    good_pdf.write_bytes(b"%PDF-1.4\n")

    def fake_fetch(url, cache_dir, *, offline=False):
        if url == "https://dead.example/404.pdf":
            return None
        if url == "https://empty.example/scan.pdf":
            return empty_pdf
        if url == "https://good.example/ft231xs.pdf":
            return good_pdf
        return None

    def fake_pdf_text(path):
        if path == empty_pdf:
            return ""
        if path == good_pdf:
            return "Absolute Maximum Ratings\nVCC max 5.5 V\nTXD pin\n"
        return ""

    monkeypatch.setattr(dr, "fetch_pdf", fake_fetch)
    monkeypatch.setattr(dr, "pdf_text", fake_pdf_text)

    model = {
        "components": {
            "U1": {"value": "FT231XS", "datasheet": "https://dead.example/404.pdf", "fields": {"LCSC": "C1111"}},
            "U2": {"value": "FT231XS", "datasheet": "https://dead.example/404.pdf", "fields": {"LCSC": "C1111"}},
        },
        "nets": {
            "+3V3": [
                {"ref": "U1", "pin": "1", "function": "VCC", "type": "power_in"},
                {"ref": "U2", "pin": "1", "function": "VCC", "type": "power_in"},
            ],
            "GND": [
                {"ref": "U1", "pin": "2", "function": "GND", "type": "power_in"},
                {"ref": "U2", "pin": "2", "function": "GND", "type": "power_in"},
            ],
            "/TX": [
                {"ref": "U1", "pin": "3", "function": "TXD", "type": "output"},
                {"ref": "U2", "pin": "3", "function": "RXD", "type": "input"},
            ],
        },
    }

    # Include an empty-text candidate between dead URL and good URL.
    monkeypatch.setattr(
        dr,
        "lcsc_datasheet_url",
        lambda code: "https://empty.example/scan.pdf" if code == "C1111" else None,
    )

    reader = dr.datasheet_reader(tmp_path)
    res1 = reader(model, "U1")
    assert res1 is not None
    assert res1["url"] == "https://good.example/ft231xs.pdf"
    assert res1["tried"] == ["https://dead.example/404.pdf", "https://empty.example/scan.pdf"]
    assert "VCC max 5.5 V" in res1["excerpt"]

    # Second part with the same LCSC/MPN reuses cached lookup results.
    res2 = reader(model, "U2")
    assert res2 is not None
    assert search_calls == ["FT231XS"]


def test_targets_ranks_voltages_divider_includes_100_pin_and_orders_zero_last():
    model = {
        "components": {
            "U91": {"not_fitted": False, "pins": []},
            "U90": {"not_fitted": False, "pins": []},
            "U92": {"not_fitted": False, "pins": []},
        },
        "nets": {
            "GND": [
                {"ref": "U91", "pin": "1", "function": "GND", "type": "power_in"},
                {"ref": "U92", "pin": "1", "function": "GND", "type": "power_in"},
                *[{"ref": "U90", "pin": str(i), "function": f"P{i}", "type": "bidirectional"} for i in range(1, 98)],
            ],
            "/DIV": [
                {"ref": "U91", "pin": "2", "function": "AIN", "type": "input"},
            ],
            "/SIG1": [
                {"ref": "U91", "pin": "3", "function": "IO0", "type": "bidirectional"},
                {"ref": "U92", "pin": "2", "function": "IO0", "type": "bidirectional"},
                {"ref": "U90", "pin": "98", "function": "IO0", "type": "bidirectional"},
            ],
            "/SIG2": [
                {"ref": "U92", "pin": "3", "function": "IO1", "type": "bidirectional"},
                {"ref": "U90", "pin": "99", "function": "IO1", "type": "bidirectional"},
            ],
            "/SIG3": [
                {"ref": "U92", "pin": "4", "function": "IO2", "type": "bidirectional"},
                {"ref": "U90", "pin": "100", "function": "IO2", "type": "bidirectional"},
            ],
        },
    }
    voltages = {"/DIV": {"v": 1.65, "kind": "divider", "basis": "R5 10k to +3V3, R6 10k to GND"}}
    assert dr.targets(model, limit=16, voltages=voltages) == ["U91", "U92", "U90"]


def test_part_view_large_part_shows_risky_supply_omitted_line_and_voltage_tags(tmp_path, monkeypatch):
    u1_pins = [
        {"num": "1", "name": "GND", "type": "power_in"},
        {"num": "2", "name": "VCC", "type": "power_in"},
        {"num": "3", "name": "AIN", "type": "input"},
        {"num": "4", "name": "SER", "type": "input"},
        *[
            {"num": str(i), "name": f"GPIO{i}", "type": "bidirectional"}
            for i in range(5, 65)
        ],
    ]
    nets: dict[str, list[dict[str, str]]] = {
        "GND": [
            {"ref": "U1", "pin": "1", "function": "GND", "type": "power_in"},
            {"ref": "U2", "pin": "1", "function": "GND", "type": "power_in"},
            {"ref": "R6", "pin": "2", "function": "~", "type": "passive"},
        ],
        "+3V3": [
            {"ref": "U1", "pin": "2", "function": "VCC", "type": "power_in"},
            {"ref": "U2", "pin": "2", "function": "VCC", "type": "power_in"},
            {"ref": "R5", "pin": "1", "function": "~", "type": "passive"},
        ],
        "/DIV": [
            {"ref": "U1", "pin": "3", "function": "AIN", "type": "input"},
            {"ref": "R5", "pin": "2", "function": "~", "type": "passive"},
            {"ref": "R6", "pin": "1", "function": "~", "type": "passive"},
            {"ref": "R7", "pin": "1", "function": "~", "type": "passive"},
            {"ref": "R8", "pin": "1", "function": "~", "type": "passive"},
        ],
        "/REF": [
            {"ref": "R8", "pin": "2", "function": "~", "type": "passive"},
        ],
        "/SER": [
            {"ref": "U1", "pin": "4", "function": "SER", "type": "input"},
            {"ref": "R7", "pin": "2", "function": "~", "type": "passive"},
        ],
    }
    for i in range(5, 65):
        nets[f"/GPIO{i}"] = [
            {"ref": "U1", "pin": str(i), "function": f"GPIO{i}", "type": "bidirectional"},
            {"ref": "U2", "pin": str(i), "function": f"GPIO{i}", "type": "bidirectional"},
        ]

    model = {
        "components": {
            "U1": {
                "value": "BIGMCU",
                "footprint": "Package_QFP:LQFP-64",
                "datasheet": "https://example.com/bigmcu.pdf",
                "not_fitted": False,
                "pins": u1_pins,
                "fields": {},
            },
            "U2": {"value": "PEER", "footprint": "", "not_fitted": False, "pins": [], "fields": {}},
            "R5": {"value": "10k", "footprint": "", "not_fitted": False, "pins": []},
            "R6": {"value": "10k", "footprint": "", "not_fitted": False, "pins": []},
            "R7": {"value": "1k", "footprint": "", "not_fitted": False, "pins": []},
            "R8": {"value": "10k", "footprint": "", "not_fitted": False, "pins": []},
        },
        "nets": nets,
    }
    voltages = {
        "/DIV": {"v": 1.65, "kind": "divider", "basis": "R5 10k to +3V3, R6 10k to GND"},
        "/REF": {"v": 2.5, "kind": "regulator", "basis": "U3 VREF"},
    }

    view = dr.part_view(model, "U1", voltages=voltages)
    assert "pin 1 (GND) -> GND" in view
    assert "pin 2 (VCC) -> +3V3 (rail 3.3 V)" in view
    assert "pin 3 (AIN) -> /DIV (about 1.65 V: R5 10k to +3V3, R6 10k to GND)" in view
    assert "pin 4 (SER) -> /SER: R7.2(~) 1k [other end /DIV (about 1.65 V: R5 10k to +3V3, R6 10k to GND)" in view
    assert "R8 10k to /REF (about 2.5 V: U3 VREF)" in view
    assert "GPIO50" not in view
    assert "60 other pins omitted (signal pins on nets shared with parts on the same supply)" in view

    # datasheet_reader forwards voltages and passes only shown pins (not GPIO50) to excerpt.
    pdf_file = tmp_path / "bigmcu.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(dr, "fetch_pdf", lambda url, root, offline=False: pdf_file)
    monkeypatch.setattr(
        dr,
        "pdf_text",
        lambda path: "\n".join([
            "6.1 Absolute Maximum Ratings",
            "VCC max 3.6 V",
            "6.2 Thermal Information",
            "RthJA = 40 C/W",
            "AIN threshold note is here.",
            "Filler line 1",
            "Filler line 2",
            "GPIO50 is a spare GPIO.",
        ]),
    )
    reader = dr.datasheet_reader(tmp_path)
    res = reader(model, "U1", voltages)
    assert res is not None
    assert "AIN threshold note is here." in res["excerpt"]
    assert "GPIO50" not in res["excerpt"]
