"""What bought boards' pins stand is known once, with its source, and a design's wires are held to it without a person typing a voltage."""
from __future__ import annotations

import json

import pytest

from hardware_splicer import agent_job_cli, before_buying, board_facts as bf, board_wiring as bw, buy_check, design_papers, engineering_toolbelt as tb, loads_and_supplies, part_limits, wiring_harness as wh
from hardware_splicer.kicad_design_review import review
from tests.test_kicad_design_review import netlist

ESP, SERIAL, NANO = {"part_number": "ESP32-S3"}, {"part_number": "MAX3232", "item": "MAX3232 board with 9-pin plug"}, {"part_number": "NANO-V3", "item": "Arduino Nano board, ATmega328P 5 V"}
GROUNDS = lambda *parts: [(f"{p} GND", "GND") for p in parts]  # noqa: E731


def look(bom, wires, **more):
    got = bw.check(bom, [dict(zip(("from", "to", "through"), w)) for w in wires], **more)
    return {(r["level"], r["rule"]): r for r in got["rows"]}


# ------------------------------------------------------------------------------------------------------------------------ the library

def test_every_figure_has_evidence_and_an_estimate_says_so():
    assert len(bf.library()) >= 60 and len({p["id"] for p in bf.library()}) == len(bf.library())
    for p in bf.library():
        for x in [*p["pins"], *p.get("copies", []), *p.get("needs", []), *([p["setting"]] if p.get("setting") else [])]:
            by = x["by"] if isinstance(x["by"], list) else [x["by"]]
            assert by and all(k in p["evidence"] for k in by), (p["id"], x)
        for q in p["pins"]:
            assert set(q.get("guess", [])) <= set(q), (p["id"], q["name"])
            rail = str(q.get("gives") or "").split("|") if isinstance(q.get("gives"), str) else []
            assert all(any(r == o["name"] for o in p["pins"]) for r in rail), (p["id"], q["name"], rail)
        for e in p["evidence"].values():
            assert e["quote"] and (e["kind"] == "reasoned") == ("url" not in e), p["id"]
        by_kind = ("LEVEL-SHIFTER-4", "USB-TTL-CH340", "USB-TTL-CP2102", "RELAY-BOARD-1", "RELAY-BOARD-4", "ESP8266", "RPI-PICO", "RASPBERRY-PI", "LCD1602-I2C")  # named in other words than their id
        assert p["id"] in by_kind or bf.find(p["id"].removesuffix("-BOARD").removesuffix("-MODULE")), p["id"]


@pytest.mark.parametrize("name, words", [("MAX3232", "voltage at VCC"), ("TMC2209", "1.41 V for each A"), ("TEMT6000", "follows the quantity"), ("INMP441", "dies above 3.63 V")])
def test_the_parts_the_tool_could_not_answer_for(name, words):
    got = tb.call("hs_part_signal", {"query": name})
    assert got["ok"] and got["summary"] and any(words in line for line in got["result"]["pins"])


def test_every_card_can_be_read():
    assert all(bf.card(p).startswith(p["id"]) for p in bf.library())


def test_a_part_nobody_knows_is_not_known_and_says_where_to_look():
    got = tb.call("hs_part_signal", {"query": "AD8232 heart sensor"})
    assert got["found"] is False and got["ok"] is False
    line = agent_job_cli.say_use(got)[0]
    assert line.startswith("Not known.") and "data sheet" in line and "NOT OK" not in line and "None" not in line


def test_a_cable_or_a_case_for_a_board_is_no_board():
    assert bf.of_line({"item": "USB cable for Arduino Nano ATmega328P"}) is None
    assert bf.of_line({"item": "Screw-terminal expansion shield for the Uno R3 board"}) is None
    assert bf.of_line({"part_number": "NANO-V3-328P"})["id"] == "ARDUINO-NANO"


# --------------------------------------------------------------------------------------------------------------------- the three faults

def serial(volts, two="2"):
    wires = [("ESP32-S3 GPIO9 (TX)", "MAX3232 RX"), ("MAX3232 TX", "ESP32-S3 GPIO10 (RX)"), ("MAX3232 VCC", volts), *GROUNDS("ESP32-S3", "MAX3232")]
    return wires


def test_five_volts_into_a_pin_for_three_point_six():
    bad = look([ESP, SERIAL], serial("5 V"))["wrong", "level_too_high"]
    assert (bad["gets"], bad["stands"], bad["unit"]) == (5.0, 3.6, "V") and [(a["part"], a["pin"], a["line"]) for a in bad["at"]] == [("MAX3232", "TX", 1), ("ESP32-S3", "GPIO10", 0)]
    assert "3.3 V" in bad["do"] and "espressif" in bad["from"]
    assert not [k for k in look([ESP, SERIAL], serial("ESP32-S3 3V3")) if k[0] == "wrong"]
    assert ("ask", "level_too_high") in look([ESP, SERIAL], serial("ESP32-S3 3V3")[:2] + GROUNDS("ESP32-S3", "MAX3232"))  # fed from nowhere: asked, not passed


def test_a_crossed_cable_that_joins_output_to_output_is_asked_about():
    beamer = {"part_number": "BEAMER", "pins": [{"name": "2", "dir": "in", "stands": [-25, 25], "basis": "maker's guide"}, {"name": "3", "dir": "out", "gives": 9, "low_v": -9}, {"name": "5", "dir": "ground"}]}
    with_plug = lambda a, b: look([SERIAL, beamer], [("MAX3232 DB9-2", f"BEAMER {a}"), ("MAX3232 DB9-3", f"BEAMER {b}"), ("MAX3232 DB9-5", "BEAMER 5")])  # noqa: E731
    row = with_plug("3", "2")["ask", "outputs_joined"]
    assert "meter" in row["do"] and "swap" in row["why"]
    assert ("ask", "outputs_joined") not in with_plug("2", "3")
    assert "meter" in look([SERIAL], [("MAX3232 DB9-2", "beamer, pin 3")])["ask", "copies_differ"]["do"]  # nobody knows what the other end does


def test_rs232_swings_below_ground_and_a_logic_pin_does_not():
    assert look([ESP, SERIAL], [("MAX3232 DB9-2", "ESP32-S3 GPIO10"), *GROUNDS("ESP32-S3", "MAX3232")])["wrong", "level_too_high"]["gets"] == 9
    pc = {"part_number": "PC", "pins": [{"name": "TXD", "dir": "out", "gives": 5, "low_v": -9}]}
    assert ("wrong", "level_below_ground") in look([NANO, pc], [("PC TXD", "NANO-V3 D2")])


def test_a_driver_whose_current_nobody_names():
    driver = [{"part_number": "TMC2209", "qty": 2}]
    row = look(driver, [], words="Two motor drivers, 0.5 A each.", steps=True)["wrong", "setting_unnamed"]
    assert "0.7 V" in row["says"] and row["at"][0]["line"] == 0
    assert look(driver, [], words="Turn the small screw until VREF reads 0.70 V.", steps=True) == {}
    assert ("ask", "setting_unnamed") in look(driver, [])  # no guide yet: a question


# --------------------------------------------------------------------------------------------------------------------- the other rules

def test_a_wire_that_only_pulls_down_needs_something_to_pull_it_up():
    probe = {"part_number": "DS18B20"}
    wires = [("DS18B20 DQ", "NANO-V3 D2"), ("DS18B20 VDD", "NANO-V3 5V"), *GROUNDS("DS18B20", "NANO-V3")]
    assert "4.7 kohm" in look([probe, NANO], wires)["wrong", "no_pull_up"]["do"]
    assert look([probe, NANO], [*wires, ("DS18B20 DQ", "NANO-V3 5V", "4.7 k")]) == {}


@pytest.mark.parametrize("part, feed, pin, volts", [("L9110S", "VCC", "A-IA", 12), ("DRV8833", "VIN", "SLP", 9), ("MAX485", "VCC", "DI", 5)])
def test_a_board_that_pulls_its_inputs_up_to_its_own_supply(part, feed, pin, volts):
    wires = [("ESP32-S3 GPIO5", f"{part} {pin}"), (f"{part} {feed}", f"{volts} V"), *GROUNDS(part, "ESP32-S3")]
    row = look([ESP, {"part_number": part}], wires)["wrong", "pulled_too_high"]
    assert (row["gets"], row["stands"]) == (volts, 3.6) and row["at"][-1]["pin"] == "GPIO5"


def test_a_supply_on_which_boards_differ_is_asked_about():
    fed = lambda part, pin, volts: look([{"part_number": part}], [(f"{part} {pin}", f"{volts} V"), *GROUNDS(part)])  # noqa: E731
    assert ("ask", "supply_too_high") in fed("LM2596", "IN+", 38) and ("wrong", "supply_too_high") in fed("LM2596", "IN+", 48)
    assert "35 V is what it takes for sure" in fed("LM2596", "IN+", 38)["ask", "supply_too_high"]["why"]
    assert not any(rule == "supply_too_high" for _, rule in fed("LM2596", "IN+", 24))


def test_a_wire_that_passes_on_an_estimate_is_said_to_be_not_known():
    got = bw.check([{"part_number": "HC-SR04"}, NANO], [{"from": "HC-SR04 ECHO", "to": "NANO-V3 D2"}, {"from": "HC-SR04 VCC", "to": "NANO-V3 5V"}])
    assert any(x.startswith("HC-SR04 ECHO: its level is not known from any paper") for x in got["not_confirmed"])
    assert not any("D2" in x for x in got["not_confirmed"]) and bw.check([NANO], [])["not_confirmed"] == []


def test_a_lamp_strip_for_twelve_volts_is_not_taken_for_one_of_five():
    assert bf.find("WS2812B strip")["id"] == "WS2812B" and bf.find("WS2811 strip, 12 V") is None and bf.find("WS2815 strip") is None


def test_what_can_burn_or_hurt_stands_on_the_card():
    assert "7 A at 240 V AC" in bf.look_up("4 channel relay board")["card"] and "mains" in bf.look_up("relay module")["card"]
    charger = bf.look_up("TP4056")["card"]
    assert "LiFePO4" in charger and "half its capacity" in charger and "metered before" in charger


def test_grounds_have_to_meet():
    wires = [("HC-SR04 ECHO", "NANO-V3 D2"), ("HC-SR04 VCC", "NANO-V3 5V"), ("NANO-V3 GND", "GND")]
    assert ("wrong", "no_common_ground") in look([{"part_number": "HC-SR04"}, NANO], wires)
    assert look([{"part_number": "HC-SR04"}, NANO], [*wires, ("HC-SR04 GND", "GND")]) == {}
    assert ("ask", "no_common_ground") in look([{"part_number": "HC-SR04"}, NANO], wires[:2])  # a table without any ground is not finished


def test_more_current_than_a_pin_gives():
    row = look([{"part_number": "SG90"}, NANO], [("SG90 red", "NANO-V3 D5"), *GROUNDS("SG90", "NANO-V3")])["wrong", "pin_current"]
    assert (row["gets"], row["stands"], row["unit"]) == (600, 20, "mA")


def test_a_transistor_that_switches_a_motor_needs_a_diode_and_a_resistor():
    bom = [{"part_number": "2N3904"}, {"part_number": "PUMP", "item": "water pump, 5 V"}, NANO]
    assert ("wrong", "no_diode") in look(bom, []) and ("wrong", "no_diode") not in look([*bom, {"part_number": "1N4007"}], [])
    assert ("wrong", "base_without_resistor") in look(bom, [("NANO-V3 D5", "2N3904 base")])
    assert ("wrong", "base_without_resistor") not in look(bom, [("NANO-V3 D5", "2N3904 base", "1 k")])


def test_a_gate_that_three_volts_do_not_open():
    assert ("wrong", "level_too_low") in look([ESP, {"part_number": "IRF520"}], [("ESP32-S3 GPIO5", "IRF520 gate")])
    assert ("ask", "level_too_low") in look([ESP, {"part_number": "IRLZ44N"}], [("ESP32-S3 GPIO5", "IRLZ44N gate")])


def test_a_divider_is_two_resistors():
    sonar = [("HC-SR04 VCC", "5 V"), *GROUNDS("HC-SR04", "ESP32-S3")]
    one = [*sonar, ("HC-SR04 ECHO", "ESP32-S3 GPIO5", "1 k")]
    assert ("ask", "level_too_high") in look([ESP, {"part_number": "HC-SR04"}], one)
    assert look([ESP, {"part_number": "HC-SR04"}], [*one, ("ESP32-S3 GPIO5", "GND", "2 k")]) == {}
    assert ("wrong", "level_too_high") in look([ESP, {"part_number": "HC-SR04"}], [*one, ("ESP32-S3 GPIO5", "GND", "10 k")])


def test_pins_that_are_not_free():
    big = {"part_number": "ESP32-S3-N16R8"}
    assert ("wrong", "pin_taken") in look([big, SERIAL], [("ESP32-S3-N16R8 GPIO36", "MAX3232 RX")]) and ("wrong", "pin_taken") not in look([ESP, SERIAL], [("ESP32-S3 GPIO36", "MAX3232 RX")])
    assert ("wrong", "pin_only_listens") in look([{"part_number": "ESP32"}, SERIAL], [("ESP32 GPIO34", "MAX3232 RX")])


def test_a_board_hs_does_not_know_is_named_and_never_passed():
    row = look([ESP, {"part_number": "XQ-77A", "item": "gas sensor board"}], [("XQ-77A OUT", "ESP32-S3 GPIO5")])["ask", "part_not_known"]
    assert "XQ-77A" in row["says"] and "nothing was checked" in row["why"]


# ----------------------------------------------------------------------------------------------------------- where designs write it down

GUIDE = """# Build
| # | From | To | Wire |
|---|---|---|---|
| 1 | Pro Micro pins 4, 5, 6, 7 | driver board IN1, IN2, IN3, IN4 | thin |
| 2 | step-up board OUT+ | 27 k resistor, then Pro Micro pin A0 | thin |
| 3 | Pro Micro pin A0 | also a 10 k resistor to Pro Micro GND | thin |
| 4 | Pro Micro pin 9 | 47 ohm resistor, then + of the beeper; - of the beeper to Pro Micro GND | thin |
| 5 | W1.1 | step-up board IN+ | red |
| 6 | 5 V charger + | W1.2 | red |
| 7 | Pro Micro GND | driver board GND | black |
"""


def test_a_guides_own_table_is_read_as_people_write_it():
    bom = [{"part_number": "PRO-MICRO"}, {"part_number": "ULN2003"}, {"part_number": "MT3608", "item": "step-up board, 5 V to 12 V"}, {"part_number": "TMB12A05"}]
    w = bw.Wiring(bom, design_papers.tables(GUIDE))
    assert not w.unknown_pins
    by = {p.who: p for p in w.parts.values()}
    assert {"IN1", "IN2", "IN3", "IN4"} <= set(by["ULN2003"].at) and w.volts(by["MT3608"], "IN+") == 5.0
    a0 = w.net_of(by["PRO-MICRO"], "A0") or w.nets[w.root(by["PRO-MICRO"].at["A0"])]
    assert not a0.ground and round(a0.rests_at(*[a0.pulls[0][k] for k in (0, 2)]), 2) == 3.24
    assert not [r for r in bw.check(bom, design_papers.tables(GUIDE), words="28BYJ motor")["rows"] if r["level"] == "wrong"]
    assert look(bom, [("MT3608 OUT+", "PRO-MICRO A0", "27 k")])["wrong", "pulled_too_high"]["gets"] == 12


def design(tmp_path, **extra):
    d = tmp_path / "design"
    d.mkdir()
    (d / "machine.json").write_text(json.dumps({"bom": [{**ESP, "item": "ESP32-S3 board"}, SERIAL], **extra}), encoding="utf-8")
    (d / "assembly.md").write_text("# Build\n\n1. Join the serial board.\n", encoding="utf-8")
    return tmp_path


WIRES = [{"from": a, "to": b} for a, b in serial("5 V")]


def test_the_same_fault_in_the_jobs_check_and_before_buying(tmp_path):
    job = design(tmp_path, connections=[*WIRES, {"from": "MAX3232 DB9-2", "to": "beamer, pin 3"}])
    mj = json.loads((job / "design/machine.json").read_text())
    fails, _ = loads_and_supplies.for_acceptance(job, mj, mj["bom"], only=("pins",))
    assert any(f.startswith("wiring: MAX3232 TX puts 5 V on ESP32-S3 GPIO10") for f in fails)
    last = before_buying.check(job, ask=False, into=tmp_path / "out")
    assert any(w["check"] == "wiring" and "puts 5 V" in w["wrong"] and "3.3 V" in w["passes_when"] for w in last["wrong"])
    assert all("http" not in w["wrong"] for w in last["wrong"]) and any("espressif" in w["where"] for w in last["wrong"])
    kept = buy_check.check(job / "design", tmp_path / "home", ask=False, read=False)
    assert kept["wrong"][0]["title"].startswith("MAX3232 TX puts 5 V") and any(u["what"].startswith("Which kind of MAX3232") or "crossed cable" in u["what"] for u in kept["not_checked"])
    assert "MAX3232-BOARD" in (tmp_path / "out/boards.md").read_text(encoding="utf-8")
    page = bw.for_page(job)
    assert page["read_from"] == "connections" and not any("no `connections`" in x for x in last["look"])
    assert page["rows"][0]["at"][-1]["pin"] == "GPIO10" and page["facts"]["MAX3232-BOARD"]["pins"][0]["pin"] == "VCC"


def test_a_table_of_the_guide_is_read_only_without_connections_and_that_is_said(tmp_path):
    job = design(tmp_path)
    (job / "design/assembly.md").write_text("# Build\n\n| From | To |\n|---|---|\n" + "".join(f"| {w['from']} | {w['to']} |\n" for w in WIRES), encoding="utf-8")
    got = before_buying.check(job, ask=False)
    assert bw.for_page(job)["read_from"] == "the table in assembly.md" and any("puts 5 V" in w["wrong"] for w in got["wrong"]) and any("no `connections`" in x for x in got["look"])


def test_without_connections_hs_asks_for_them_and_reads_the_drawing(tmp_path):
    job = design(tmp_path)
    (job / "design/wiring.svg").write_text('<svg><text x="1">Level board MAX3232</text><text x="1">3.3 V to RS-232, 5 V</text></svg>', encoding="utf-8")
    mj = json.loads((job / "design/machine.json").read_text())
    fails, asks = loads_and_supplies.for_acceptance(job, mj, mj["bom"], only=("pins",))
    assert not fails and any("which pin goes to which" in a["quote"] for a in asks)
    assert any("A drawing says" in a["why"] and "5 V" in a["why"] for a in asks)
    (job / "design/wiring.svg").write_text('<svg><text x="1">Level board MAX3232</text><text x="1">fed with 3.3 V, never 5 V</text></svg>', encoding="utf-8")
    assert not any("A drawing says" in a["why"] for a in loads_and_supplies.for_acceptance(job, mj, mj["bom"], only=("pins",))[1])


# --------------------------------------------------------------------------------------------------------- the harness and the schematic

def ends(board_pins, name):
    return {"endpoint_id": name, "material_id": name, "contract": {"mpn": name, "specification": name, "pins": [{"pin_id": p.replace(" ", "_"), "role": "unknown"} for p in board_pins]}}


def wire(n, a, b):
    return {"wire_id": f"W{n}", "material_id": "wire", "start": dict(zip(("endpoint_id", "pin_id"), a)), "end": dict(zip(("endpoint_id", "pin_id"), b)), "length_m": 0.2, "contract": {"specification": "AWG 24"}}


def test_a_harness_of_known_boards_needs_no_typed_voltages():
    spec = {"endpoints": [ends(["GPIO10", "GND", "5V"], "ESP32-S3"), ends(["TX", "GND", "VCC"], "MAX3232")],
            "wires": [wire(1, ("MAX3232", "TX"), ("ESP32-S3", "GPIO10")), wire(2, ("MAX3232", "GND"), ("ESP32-S3", "GND")), wire(3, ("MAX3232", "VCC"), ("ESP32-S3", "5V"))]}
    res = wh.assess_standalone(spec)
    assert res["status"] == "blocked" and any(i["code"] == "board_level_too_high" and i["target"] == "ESP32-S3.GPIO10" for i in res["harness_issues"])
    got = tb.call("hs_harness_check", {"specification": spec})
    assert "puts 5 V on ESP32-S3 GPIO10" in got["problems"][0]
    short = tb.call("hs_harness_check", {"parts": [ESP, SERIAL], "connections": WIRES})
    assert not short["ok"] and short["problems"][0].startswith("WRONG: MAX3232 TX puts 5 V")


def test_a_harness_may_say_that_a_level_lies_below_ground():
    pin = wh.PinContract.model_validate({"pin_id": "TX", "role": "signal_out", "high": {"minimum": 5, "maximum": 9}, "low": {"minimum": -9, "maximum": -5}})
    assert float(pin.low.minimum) == -9
    with pytest.raises(ValueError):
        wh.PinContract.model_validate({"pin_id": "V", "role": "power_out", "voltage": {"minimum": -9, "maximum": 5}})


def test_a_ready_made_board_in_a_schematic_is_held_to_its_pins():
    parts = [("U1", "ESP32-S3-DevKitC", "Espressif", "ESP32-S3-DevKitC", "board"), ("U2", "MAX3232 module", "Boards", "MAX3232 module", "board")]
    on = lambda rail: review(netlist(parts, [(rail, [("U2", "1", "VCC", "power_in"), ("C1", "1", "", "passive")]), ("RXD", [("U2", "2", "TXD", "output"), ("U1", "5", "GPIO10", "bidirectional")]), ("GND", [("U1", "9", "GND", "power_in"), ("U2", "9", "GND", "power_in")])]))["findings"]  # noqa: E731
    (bad,) = [f for f in on("+5V") if f["rule"].startswith("board_")]
    assert bad["severity"] == "error" and bad["components"] == ["U1", "U2"] and "3.6 V" in bad["message"]
    assert not [f for f in on("+3V3") if f["rule"].startswith("board_")]


def test_the_check_of_bare_chips_knows_more_of_them_now():
    assert {"WS2812B", "MAX3232", "TMC2209", "INMP441", "XL6009"} <= {p["id"] for p in part_limits.library()}
    lamp = ("D1", "WS2812B", "LED", "WS2812B", "RGB LED with integrated controller")
    assert part_limits.of({"value": lamp[1], "part": lamp[3], "lib": lamp[2], "description": lamp[4], "fields": {}})["supply"]["work_v"] == 5.3


def test_a_pin_a_design_describes_with_one_figure_does_not_break_the_page(tmp_path):
    import json

    from hardware_splicer import board_wiring

    lead = {"part_number": "LEAD-1", "item": "boot lead", "pins": [{"name": "red plug", "dir": "power_in", "stands": [0, 5.0], "needs_v": 3.7, "basis": "sellers' figure"}]}
    (tmp_path / "design").mkdir()
    (tmp_path / "design/machine.json").write_text(json.dumps({"bom": [lead, {"part_number": "BUCK-1", "item": "XL4015"}], "connections": [{"from": "BUCK-1 OUT+", "to": "LEAD-1 red plug"}]}))
    assert "3.7" in next(p["says"] for p in board_wiring.for_page(tmp_path)["facts"]["LEAD-1"]["pins"])
