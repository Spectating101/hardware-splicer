"""The model's reading of a netlist: what it is shown, and that nothing it says is reported unless its connections are real."""

from __future__ import annotations

import json

from hardware_splicer import kicad_model_review as kmr
from hardware_splicer.kicad_design_review import parse_netlist


def netlist(comps, nets, libparts=()):
    c = "".join(f'(comp (ref "{r}") (value "{v}") (libsource (lib "{lib}") (part "{part}") (description "{d}")))' for r, v, lib, part, d in comps)
    lp = "".join(f'(libpart (lib "{lib}") (part "{part}") (pins ' + "".join(f'(pin (num "{n}") (name "{nm}") (type "{t}"))' for n, nm, t in pins) + "))"
                 for lib, part, pins in libparts)
    n = "".join(f'(net (code "{i}") (name "{name}") ' + "".join(f'(node (ref "{r}") (pin "{p}") (pinfunction "{f}") (pintype "{t}"))' for r, p, f, t in nodes) + ")"
                for i, (name, nodes) in enumerate(nets))
    return parse_netlist(f"(export (version \"E\") (components {c}) (libparts {lp}) (nets {n}))")


def board():
    return netlist(
        [("U1", "STM32F103", "MCU_ST", "STM32F103C8Tx", "ARM MCU"), ("U2", "W25Q32", "Memory_Flash", "W25Q32JVSS", "SPI flash"),
         ("R1", "10k", "Device", "R", "Resistor")],
        [("/MOSI", [("U1", "17", "PA7", "bidirectional"), ("U2", "2", "DO", "output")]),
         ("/MISO", [("U1", "16", "PA6", "bidirectional"), ("U2", "5", "DI", "input")]),
         ("+3V3", [("U1", "1", "VDD", "power_in"), ("U2", "8", "VCC", "power_in"), ("R1", "1", "", "passive")]),
         ("Net-(U1-BOOT0)", [("U1", "44", "BOOT0", "input"), ("R1", "2", "", "passive")]),
         ("unconnected-(U2-~{HOLD}-Pad7)", [("U2", "7", "~{HOLD}", "input")])],
        [("MCU_ST", "STM32F103C8Tx", [("1", "VDD", "power_in"), ("16", "PA6", "bidirectional"), ("17", "PA7", "bidirectional"), ("44", "BOOT0", "input")]),
         ("Memory_Flash", "W25Q32JVSS", [("2", "DO", "output"), ("5", "DI", "input"), ("7", "~{HOLD}", "input"), ("8", "VCC", "power_in")]),
         ("Device", "R", [("1", "~", "passive"), ("2", "~", "passive")])])


def answer(findings, verdicts=None, power=()):
    """A stand-in model: the first read returns ``findings``, the power-path read ``power``; the second look upholds all of
    them unless ``verdicts`` says otherwise."""
    def ask(prompt):
        if "Look only at the power paths" in prompt:
            return {"ok": True, "content": json.dumps({"findings": list(power)})}
        if prompt.startswith("Another engineer reviewed"):
            rows = verdicts if verdicts is not None else [{"n": i, "verdict": "upheld", "reason": "as stated"} for i in range(1, 41)]
            return {"ok": True, "content": json.dumps({"verdicts": rows})}
        return {"ok": True, "model": "stand-in", "provider": "test", "content": json.dumps({"findings": findings})}
    return ask


def test_the_digest_lists_each_part_with_its_pins_and_nets():
    text = kmr.digest(board())
    assert "U2  value='W25Q32'  symbol=Memory_Flash:W25Q32JVSS  (SPI flash)" in text
    assert "    2 DO [output] -> /MOSI" in text
    assert "    7 ~{HOLD} [input] -> (unconnected)" in text
    assert "R1  value='10k'  symbol=Device:R  (Resistor)  :  +3V3 <-> Net-(U1-BOOT0)" in text
    assert "/MISO: U1.16(PA6), U2.5(DI)" in text
    assert "unconnected-(U2" not in text, "a net with one pin is shown as unconnected, not by KiCad's generated name"
    assert text.index("U1  value") < text.index("R1  value"), "ICs come before passives"


def test_a_finding_whose_connections_are_in_the_netlist_is_reported():
    said = [{"title": "Flash data lines swapped", "defect": "U2 DO is on the MOSI net", "why": "DO is the flash's output", "fix": "swap", "confidence": "high",
             "connections": [{"ref": "U2", "pin": "2", "net": "/MOSI"}, {"ref": "U2", "pin": "5", "net": "/MISO"}]}]
    res = kmr.review(board(), ask=answer(said))
    assert res["ran"] and res["counts"] == {"reported": 1, "upheld": 1, "disputed": 0, "dropped_unverified": 0, "high": 1, "medium": 0, "low": 0}
    f = res["findings"][0]
    assert f["rule"] == "model_read" and f["severity"] == "warning" and f["components"] == ["U2"]
    assert "judgement not checked" in f["basis"] and f["second_look"] == "as stated" and f["standing"] == "upheld"
    assert "never a verdict" in res["claim_boundary"]


def test_a_finding_citing_a_connection_the_netlist_does_not_have_is_dropped_with_the_reason():
    said = [{"title": "Invented", "connections": [{"ref": "U2", "pin": "2", "net": "/MISO"}]},
            {"title": "No such part", "connections": [{"ref": "U9", "pin": "1", "net": "+3V3"}]},
            {"title": "No such pin", "connections": [{"ref": "U1", "pin": "99", "net": "+3V3"}]},
            {"title": "Cites nothing", "connections": []}]
    res = kmr.review(board(), ask=answer(said))
    assert res["findings"] == []
    reasons = [d["why_dropped"] for d in res["dropped"]]
    assert reasons == ["cites U2 pin 2 on /MISO; the netlist has it on /MOSI", "cites U9, which is not in the netlist",
                       "cites U1 pin 99, which is not in the netlist", "cites no connection"]


def test_an_open_pin_may_be_cited_as_unconnected_but_not_as_wired():
    open_pin = [{"title": "HOLD floats", "confidence": "medium", "connections": [{"ref": "U2", "pin": "7", "net": "(unconnected)"}]}]
    assert kmr.review(board(), ask=answer(open_pin))["findings"][0]["connections"] == [{"ref": "U2", "pin": "7", "net": "(unconnected)"}]
    wired = [{"title": "HOLD on 3V3", "connections": [{"ref": "U2", "pin": "7", "net": "+3V3"}]}]
    res = kmr.review(board(), ask=answer(wired))
    assert res["findings"] == [] and "no other pin" in res["dropped"][0]["why_dropped"]


def test_an_unknown_confidence_is_read_as_low_and_findings_are_capped():
    many = [{"title": f"f{i}", "confidence": "certain", "connections": [{"ref": "U1", "pin": "1", "net": "+3V3"}]} for i in range(40)]
    res = kmr.review(board(), ask=answer(many))
    assert len(res["findings"]) == kmr.MAX_FINDINGS and {f["confidence"] for f in res["findings"]} == {"low"}


TWO = [{"title": "Flash data lines swapped", "defect": "d", "why": "w", "confidence": "high", "connections": [{"ref": "U2", "pin": "2", "net": "/MOSI"}]},
       {"title": "HOLD floats", "defect": "d", "why": "w", "confidence": "medium", "connections": [{"ref": "U2", "pin": "7", "net": "(unconnected)"}]}]


def test_the_second_look_marks_each_finding_upheld_or_disputed_and_keeps_both():
    verdicts = [{"n": 1, "verdict": "withdrawn", "reason": "HOLD-style doubt"}, {"n": 2, "verdict": "upheld", "reason": "floats"}]
    res = kmr.review(board(), ask=answer(TWO, verdicts))
    assert [(f["title"], f["standing"], f["severity"]) for f in res["findings"]] == [
        ("HOLD floats", "upheld", "warning"), ("Flash data lines swapped", "disputed", "info")], "upheld findings come first"
    assert res["findings"][1]["second_look"] == "HOLD-style doubt" and res["findings"][1]["connections"]
    assert res["counts"]["upheld"] == 1 and res["counts"]["disputed"] == 1


def test_a_finding_the_second_look_gives_no_verdict_on_is_disputed():
    res = kmr.review(board(), ask=answer(TWO, [{"n": 2, "verdict": "upheld", "reason": "floats"}]))
    assert res["findings"][1]["standing"] == "disputed" and res["findings"][1]["second_look"] == "the second look gave no verdict"


def test_a_failed_second_look_keeps_the_first_read_and_says_it_was_not_second_checked():
    def ask(prompt):
        if prompt.startswith("Another engineer reviewed"):
            return {"ok": False, "error": "claude_cli_timeout"}
        return {"ok": True, "content": json.dumps({"findings": TWO})}

    res = kmr.review(board(), ask=ask)
    assert res["ran"] and "claude_cli_timeout" in res["second_look_note"]
    assert {f["standing"] for f in res["findings"]} == {"not second-checked"} and res["counts"]["upheld"] == 0


def test_without_the_second_look_every_verified_finding_is_reported():
    calls = []

    def ask(prompt):
        calls.append(prompt[:20])
        return {"ok": True, "content": json.dumps({"findings": TWO})}

    res = kmr.review(board(), ask=ask, second=False, power=False)
    assert len(res["findings"]) == 2 and len(calls) == 1


def test_no_model_or_a_bad_reply_is_said_and_reports_nothing():
    none = kmr.review(board(), ask=lambda p: {"ok": False, "error": "claude_cli_usage_limit"})
    assert not none["ran"] and "claude_cli_usage_limit" in none["why"] and none["findings"] == []
    bad = kmr.review(board(), ask=lambda p: {"ok": True, "content": "I think it looks fine."})
    assert not bad["ran"] and bad["findings"] == []


def test_a_reply_wrapped_in_prose_is_still_read():
    wrapped = lambda p: {"ok": True, "content": 'Here you go:\n{"findings": []}\nDone.'}  # noqa: E731
    assert kmr.review(board(), ask=wrapped)["ran"]


def large(chips=6):
    """Chips in a row, each with a resistor to the next and a capacitor to ground."""
    comps = {}
    nets = {"GND": []}
    for i in range(1, chips + 1):
        for ref, value, lib, part in ((f"U{i}", f"CHIP{i}", "x", f"CHIP{i}"), (f"R{i}", f"{i}k7", "Device", "R"), (f"C{i}", f"{i}u", "Device", "C")):
            comps[ref] = {"value": value, "lib": lib, "part": part, "description": "", "footprint": "", "pins": []}
        pin = lambda ref, num, name="": {"ref": ref, "pin": num, "function": name, "type": "passive"}  # noqa: E731
        nets["GND"] += [pin(f"U{i}", "1", "GND"), pin(f"C{i}", "2")]
        nets[f"/OUT{i}"] = [pin(f"U{i}", "2", "OUT"), pin(f"R{i}", "1"), pin(f"C{i}", "1")]
        nets.setdefault(f"/IN{i % chips + 1}", []).append(pin(f"R{i}", "2"))
        nets.setdefault(f"/IN{i}", []).append(pin(f"U{i}", "3", "IN"))
    return {"components": comps, "nets": nets}


def test_a_large_netlist_is_read_in_pieces_and_nothing_is_left_out():
    model = large()
    assert [t["text"] for t in kmr.digests(model)] == [kmr.digest(model)]
    texts = kmr.digests(model, max_chars=1700)
    assert len(texts) > 1 and all(len(t["text"]) <= 1700 for t in texts)
    assert set().union(*(t["refs"] for t in texts)) == set(model["components"])
    for t in texts:
        assert t["text"].startswith("PART ") and "never report it as missing" in t["text"]
        for ref in t["refs"]:
            assert f"\n{ref}  value=" in t["text"]
            for net in (n for n, nodes in model["nets"].items() if any(x["ref"] == ref for x in nodes)):
                assert f"\n{net}: " in t["text"]
    first = next(t for t in texts if "U1" in t["refs"])
    assert {"R1", "C1"} <= first["refs"]
    away = sorted(set(model["components"]) - first["refs"])
    assert any(f"\n{ref} {model['components'][ref]['value']}" in first["text"].split("ELSEWHERE", 1)[1] for ref in away)


def test_a_chip_larger_than_one_reading_is_still_read_whole():
    texts = kmr.digests(large(2), max_chars=10)
    assert set().union(*(t["refs"] for t in texts)) == set(large(2)["components"])
    assert all("[netlist cut" not in t["text"] for t in texts)


def test_what_no_reader_read_is_named(monkeypatch):
    model = large()
    monkeypatch.setattr(kmr, "digests", lambda m, voltages=None, whole=kmr.digests: whole(m, voltages=voltages, max_chars=1700))
    pieces, asked = len(kmr.digests(model)), []

    def ask(prompt):
        asked.append(prompt)
        return {"ok": True, "content": '{"findings": []}'} if len(asked) == 1 else {"ok": False, "error": "the limit is reached"}

    res = kmr.review(model, ask=ask, power=False, rules=False)
    assert res["ran"] and res["read_in_pieces"] == pieces and len(asked) == 2  # not asked again once it cannot be reached
    assert res["not_read"].startswith(f"{pieces - 1} of {pieces} pieces of this large circuit w") and "the limit is reached" in res["not_read"]
    read = next(t["refs"] for t in kmr.digests(model))
    named = set(res["not_read"].split("(", 1)[1].split(")", 1)[0].replace(" and more", "").split(", "))
    assert named and not named & read
    monkeypatch.setattr(kmr, "MAX_PARTS", 1)
    assert "HS reads no more than 1 pieces" in kmr.review(model, ask=lambda p: {"ok": True, "content": '{"findings": []}'}, power=False, rules=False)["not_read"]


def test_the_prompt_holds_the_digest_and_asks_for_connections():
    seen = {}

    def ask(prompt):
        seen.setdefault("p", prompt)
        return {"ok": True, "content": '{"findings": []}'}

    kmr.review(board(), ask=ask)
    assert "    2 DO [output] -> /MOSI" in seen["p"] and '"connections"' in seen["p"] and "is discarded" in seen["p"]


def test_the_toolbelt_runs_the_model_read_only_when_asked_and_says_what_was_dropped(monkeypatch):
    from hardware_splicer import circuit_check, kicad_design_review
    from hardware_splicer import engineering_toolbelt as tb

    net = tb.REPO / "hardware/reference_designs/spi_flash_adapter_v1/spi_flash_adapter_v1.kicad_sch"
    monkeypatch.setattr(kicad_design_review, "review_schematic", lambda path, mates, also: {"findings": [], "also": {}})
    monkeypatch.setattr(circuit_check, "check", lambda *a, **k: {"lines": [], "counts": {"look": 0}, "not_run": []})  # it needs KiCad
    monkeypatch.setattr(circuit_check, "fresh_claude", lambda: (None, "switched off"))
    calls = []

    def read(path, **kwargs):
        calls.append(path)
        return {"ran": True, "findings": [{"severity": "warning", "rule": "model_read", "message": "x"}],
                "counts": {"reported": 4, "upheld": 1, "disputed": 3, "dropped_unverified": 2, "high": 1, "medium": 0, "low": 0}}

    monkeypatch.setattr(kmr, "review_schematic", read)
    plain = tb.call("hs_review_kicad_schematic", {"schematic": str(net)})
    assert plain["ok"] and calls == [], "the default review spends no model usage"
    asked = tb.call("hs_review_kicad_schematic", {"schematic": str(net), "also": ["model_read"]})
    assert len(calls) == 1 and asked["ok"]
    assert "model read 1 upheld on a second look, 3 disputed, 2 dropped for citing connections the netlist lacks" in asked["summary"]


DNP_NETLIST = """(export (version "E")
  (components
    (comp (ref "Q1") (value "MMBT3904") (libsource (lib "Device") (part "Q_NPN") (description "NPN"))
      (property (name "dnp")))
    (comp (ref "R1") (value "1k") (libsource (lib "Device") (part "R") (description "R"))
      (property (name "dnp") (value "no")))
    (comp (ref "R2") (value "10k") (libsource (lib "Device") (part "R") (description "R"))
      (property (name "exclude_from_board"))))
  (nets
    (net (code "1") (name "EN") (node (ref "Q1") (pin "1")) (node (ref "R1") (pin "1")))
    (net (code "2") (name "GND") (node (ref "Q1") (pin "2")) (node (ref "R2") (pin "2")))))"""


def test_a_part_not_fitted_is_marked_so_the_reader_does_not_trace_a_path_through_it():
    model = parse_netlist(DNP_NETLIST)
    assert model["components"]["Q1"]["not_fitted"] is True
    assert model["components"]["R1"]["not_fitted"] is False  # dnp set to "no" is fitted
    assert model["components"]["R2"]["not_fitted"] is True
    text = kmr.digest(model)
    q1 = next(line for line in text.splitlines() if line.startswith("Q1 "))
    r1 = next(line for line in text.splitlines() if line.startswith("R1 "))
    assert "NOT FITTED (DNP)" in q1 and "NOT FITTED" not in r1
    assert "NOT FITTED (DNP) is drawn but is not on the built board" in kmr.PROMPT
    assert "NOT FITTED (DNP)" in kmr.SECOND_LOOK and "is withdrawn" in kmr.SECOND_LOOK


PCB_FIXES_SWAP = """(kicad_pcb (version 20240108) (generator "pcbnew")
  (net 0 "")
  (net 1 "/MOSI")
  (net 2 "/MISO")
  (net 3 "+3V3")
  (footprint "Package_QFP:LQFP-48"
    (layer "F.Cu")
    (property "Reference" "U1")
    (property "Value" "STM32F103")
    (pad "1" smd rect (net 3 "+3V3"))
    (pad "16" smd rect (net 2 "/MISO"))
    (pad "17" smd rect (net 1 "/MOSI"))
  )
  (footprint "Package_SO:SOIC-8"
    (layer "F.Cu")
    (property "Reference" "U2")
    (property "Value" "W25Q32")
    (pad "2" smd rect (net 2 "/MISO"))
    (pad "5" smd rect (net 1 "/MOSI"))
    (pad "7" smd rect)
    (pad "8" smd rect (net 3 "+3V3"))
  )
)
"""


def test_board_check_demotes_finding_whose_pad_differs_and_keeps_agreed_finding_upheld():
    from hardware_splicer.kicad_board_check import board_view

    pcb = board_view(PCB_FIXES_SWAP, source="flash.kicad_pcb")
    res = kmr.review(board(), ask=answer(TWO), board=pcb)
    assert res["board_checked"] is True and res["board"] == "flash.kicad_pcb"
    assert "compares pads, nets and footprints in the PCB file" in res["claim_boundary"]
    assert "does not read the BOM or firmware" in res["claim_boundary"]
    assert res["counts"]["reported"] == 2
    assert res["counts"]["schematic_only"] == 1 and res["counts"]["upheld"] == 1
    by_title = {f["title"]: f for f in res["findings"]}
    assert by_title["Flash data lines swapped"]["standing"] == "schematic only"
    assert by_title["Flash data lines swapped"]["board_check"]["status"] == "board differs"
    assert by_title["HOLD floats"]["standing"] == "upheld"
    assert by_title["HOLD floats"]["board_check"]["status"] == "board agrees"


def test_board_check_never_promotes_disputed_finding_and_without_board_nothing_changes():
    from hardware_splicer.kicad_board_check import board_view

    plain = kmr.review(board(), ask=answer(TWO))
    assert plain["board_checked"] is False and "board" not in plain
    assert "schematic_only" not in plain["counts"] and plain["counts"]["upheld"] == 2
    assert all("board_check" not in f for f in plain["findings"])
    assert plain["claim_boundary"] == kmr.BOUNDARY

    pcb = board_view(PCB_FIXES_SWAP, source="flash.kicad_pcb")
    verdicts = [{"n": 1, "verdict": "upheld", "reason": "swapped"}, {"n": 2, "verdict": "withdrawn", "reason": "doubt"}]
    res = kmr.review(board(), ask=answer(TWO, verdicts), board=pcb)
    by_title = {f["title"]: f for f in res["findings"]}
    assert by_title["HOLD floats"]["board_check"]["status"] == "board agrees"
    assert by_title["HOLD floats"]["standing"] == "disputed"


def test_review_schematic_passes_board_path_through(tmp_path):
    net = tmp_path / "flash.net"
    net.write_text(
        '(export (version "E") (components '
        '(comp (ref "U1") (value "STM32F103") '
        '(libsource (lib "MCU_ST") (part "STM32F103C8Tx") (description "MCU"))) '
        '(comp (ref "U2") (value "W25Q32") '
        '(libsource (lib "Memory_Flash") (part "W25Q32JVSS") (description "Flash")))) '
        '(nets '
        '(net (code "1") (name "/MOSI") '
        '(node (ref "U1") (pin "17") (pinfunction "PA7") (pintype "bidirectional")) '
        '(node (ref "U2") (pin "2") (pinfunction "DO") (pintype "output"))) '
        '(net (code "2") (name "unconnected-(U2-HOLD-Pad7)") '
        '(node (ref "U2") (pin "7") (pinfunction "HOLD") (pintype "input")))))',
        encoding="utf-8",
    )
    pcb = tmp_path / "flash.kicad_pcb"
    pcb.write_text(PCB_FIXES_SWAP, encoding="utf-8")

    res = kmr.review_schematic(net, board_path=pcb, ask=answer(TWO))
    assert res["board_checked"] is True and res["board"] == "flash.kicad_pcb"
    assert res["counts"]["schematic_only"] == 1 and res["counts"]["upheld"] == 1


def test_the_review_tool_holds_a_project_open_on_every_finding_it_cannot_clear_with_proof(monkeypatch, tmp_path):
    from hardware_splicer import engineering_toolbelt as tb
    from hardware_splicer import finding_evidence, kicad_design_review

    monkeypatch.setenv("HARDWARE_SPLICER_PROJECTS_ROOT", str(tmp_path / "projects"))
    net = tb.REPO / "hardware/reference_designs/spi_flash_adapter_v1/spi_flash_adapter_v1.kicad_sch"
    monkeypatch.setattr(kicad_design_review, "review_schematic", lambda path, mates, also: {"findings": [], "also": {}})

    def finding(title, standing):
        return {"title": title, "standing": standing, "severity": "warning", "rule": "model_read", "message": "m",
                "components": ["U1"], "connections": [], "board_check": {"status": "board agrees", "details": []}}

    seen = {}
    verdicts = {"swapped pins": "confirmed defect", "floating enable": "confirmed defect", "missing pull-up": "unconfirmed",
                "odd divider": "not a defect", "doubtful": "unconfirmed", "excused": "probably fine, unproven",
                "fitted elsewhere": "schematic only", "small boot cap": "reduced margin", "tested": "passed on the bench"}

    def read(path, **kwargs):
        seen.update(kwargs)
        res = {"ran": True, "counts": {"upheld": 3, "disputed": 4},
               "findings": [finding("swapped pins", "upheld"), finding("floating enable", "disputed"),
                            finding("missing pull-up", "upheld"), finding("odd divider", "upheld"),
                            finding("doubtful", "disputed"), finding("excused", "disputed"),
                            finding("fitted elsewhere", "disputed"), finding("small boot cap", "upheld"),
                            finding("tested", "upheld")]}
        if kwargs.get("settle"):
            for f in res["findings"]:
                f["settled"] = {"verdict": verdicts[f["title"]], "why": "w", "sources": []}
                if f["title"] == "small boot cap":
                    f["settled"]["bench_check"] = {"measure": "BOOT on a scope", "pass_if": "above 4.5 V"}
        return res

    monkeypatch.setattr(kmr, "review_schematic", read)

    pid = tb.call("hs_project_open", {"objective": "review gate"})["result"]["project_id"]
    env = tb.call("hs_review_kicad_schematic", {"project_id": pid, "schematic": str(net), "also": ["settle"]})
    assert seen["board_path"] is not None and seen["settle"] is True  # the .kicad_pcb beside it is checked too
    assert not env["ok"]
    # only a clearance HS can stand behind (not a defect on proof, schematic only) releases a finding
    assert sorted(env["problems"]) == sorted([
        "model read: confirmed defect: swapped pins",
        "model read: confirmed defect: floating enable",  # a disputed finding the evidence confirms counts too
        "model read: unconfirmed, look at it: missing pull-up",
        "model read: unconfirmed, look at it: doubtful",  # disputed but not cleared: still open
        "model read: probably fine, unproven, look at it: excused",
        # a margin stays open with the check that would settle it; a bench pass a person recorded clears it
        "model read: reduced margin, look at it: small boot cap (bench check: BOOT on a scope; passes if above 4.5 V)"])
    assert "settled on verified sources: 2 confirmed defect, 2 unconfirmed, 1 not a defect" in env["summary"]
    status = tb.call("hs_project_status", {"project_id": pid})["result"]
    assert any(row["check"] == "hs_review_kicad_schematic" for row in status["open"])


def mixed_levels():
    """An MCU on 3.3 V driving the input of a 74HC14 on 5 V: a mistake ``kicad_level_check`` finds by rule."""
    return netlist(
        [("U1", "STM32G0", "MCU", "STM32G0", "MCU"), ("U2", "74HC14", "74xx", "74HC14", "Hex inverter")],
        [("+3V3", [("U1", "1", "VDD", "power_in")]), ("+5V", [("U2", "5", "VCC", "power_in")]),
         ("GND", [("U1", "2", "VSS", "power_in"), ("U2", "3", "GND", "power_in")]),
         ("/LED", [("U1", "3", "PA1", "bidirectional"), ("U2", "1", "A", "input")])],
        [("MCU", "STM32G0", [("1", "VDD", "power_in"), ("2", "VSS", "power_in"), ("3", "PA1", "bidirectional"), ("4", "PA2", "bidirectional"), ("5", "RXD", "input")]),
         ("74xx", "74HC14", [("1", "A", "input"), ("2", "Y", "output"), ("3", "GND", "power_in"), ("4", "B", "input"), ("5", "VCC", "power_in")])])


def test_the_model_read_adds_the_rule_findings_it_did_not_make_and_second_looks_them():
    res = kmr.review(mixed_levels(), ask=answer([]))
    assert [f["rule"] for f in res["findings"]] == ["logic_input_high_unreachable"]
    assert res["findings"][0]["standing"] == "upheld"
    assert kmr.review(mixed_levels(), ask=answer([]), rules=False)["findings"] == []


def test_a_model_finding_on_the_same_pin_is_kept_and_marked_with_the_rule_that_agrees():
    said = [{"title": "Gate input below VIH", "defect": "U2 A from a 3.3 V pin", "why": "VIH 3.5 V", "fix": "HCT", "confidence": "high",
             "connections": [{"ref": "U2", "pin": "1", "net": "/LED"}]}]
    res = kmr.review(mixed_levels(), ask=answer(said))
    assert [f["rule"] for f in res["findings"]] == ["model_read"]
    assert res["findings"][0]["rules_agree"] == ["logic_input_high_unreachable"]


POWER = [{"title": "Regulator output joined to USB VBUS", "defect": "U2 VCC rail is fed back", "why": "back-feed", "fix": "diode",
          "confidence": "medium", "connections": [{"ref": "U2", "pin": "8", "net": "+3V3"}]}]


def test_a_separate_power_path_read_adds_its_findings_marked_as_such():
    res = kmr.review(board(), ask=answer([], power=POWER))
    assert [f["title"] for f in res["findings"]] == ["Regulator output joined to USB VBUS"]
    assert res["findings"][0]["pass"] == "power" and res["findings"][0]["standing"] == "upheld"
    assert kmr.review(board(), ask=answer([], power=POWER), power=False)["findings"] == []


def test_a_power_path_finding_on_a_pin_the_first_read_cited_is_not_added_twice():
    first = [{**POWER[0], "title": "Same pin, first read"}]
    res = kmr.review(board(), ask=answer(first, power=POWER))
    assert [f["title"] for f in res["findings"]] == ["Same pin, first read"]


def test_a_failed_power_path_read_keeps_the_first_read_and_says_so():
    def ask(prompt):
        if "Look only at the power paths" in prompt:
            return {"ok": False, "error": "claude_cli_usage_limit"}
        return answer(TWO)(prompt)

    res = kmr.review(board(), ask=ask)
    assert len(res["findings"]) == 2 and "power-path read gave no usable answer" in res["power_note"]


def test_a_fitted_part_with_no_footprint_on_the_board_is_reported_once_for_settling(monkeypatch):
    from hardware_splicer import kicad_board_check

    monkeypatch.setattr(kicad_board_check, "BOARD_COMPLETE", 0.5)  # this three-part board misses one part in three
    board_without_r1 = {"source": "board.kicad_pcb", "refs": {"U1": {"pads": {}}, "U2": {"pads": {}}}}
    res = kmr.review(board(), ask=answer([]), board=board_without_r1)
    absent = [f for f in res["findings"] if f["rule"] == "missing_from_board"]
    assert len(absent) == 1 and absent[0]["components"] == ["R1"] and absent[0]["standing"] == "upheld"
    assert "board_check" not in absent[0] and "no footprint" in absent[0]["message"]


def test_digest_lists_computed_voltages_first():
    model = {
        "components": {
            "U1": {"value": "LMV7219", "lib": "x", "part": "y", "pins": [{"num": "1", "name": "IN+", "type": "input"}]},
            "R1": {"value": "10k", "lib": "Device", "part": "R", "pins": []},
            "R2": {"value": "10k", "lib": "Device", "part": "R", "pins": []},
        },
        "nets": {
            "+3V3": [{"ref": "R1", "pin": "1", "function": "", "type": "passive"}, {"ref": "X", "pin": "1", "function": "", "type": "passive"}],
            "GND": [{"ref": "R2", "pin": "2", "function": "", "type": "passive"}, {"ref": "X", "pin": "2", "function": "", "type": "passive"}],
            "BIAS": [{"ref": "R1", "pin": "2", "function": "", "type": "passive"}, {"ref": "R2", "pin": "1", "function": "", "type": "passive"},
                     {"ref": "U1", "pin": "1", "function": "IN+", "type": "input"}],
        },
    }
    from hardware_splicer import kicad_model_review as kmr

    voltages = {"BIAS": {"v": 1.65, "max": None, "kind": "divider", "basis": "R1 10k to +3V3, R2 10k to GND"},
                "+3V3": {"v": 3.3, "max": None, "kind": "rail", "basis": "net name"}}
    text = kmr.digest(model, voltages=voltages)
    assert text.startswith("COMPUTED VOLTAGES")
    assert "BIAS: about 1.65 V (divider: R1 10k to +3V3, R2 10k to GND)" in text
    assert "+3V3: " not in text.split("PARTS")[0]
    assert kmr.digest(model).startswith("PARTS")
