"""Keys in a matrix, behind shift registers and on a second controller, pressed as they are wired; and a sketch that is not what ships."""
import importlib.util
import json
import shutil
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from hardware_splicer import behaviour_checks as bc, behaviour_reader as br, firmware_compile, firmware_sim, function_checks

ROOT = Path(__file__).resolve().parents[1]
needs_sim = pytest.mark.skipif(firmware_sim.harness_path() is None or firmware_compile.cli_path() is None, reason="simavr harness or arduino-cli missing")
SPLIT = ROOT / "projects/split_keyboard_from_two"
_at = importlib.util.spec_from_file_location("split_keyboard_whole", SPLIT / "whole.py")
whole = importlib.util.module_from_spec(_at)
_at.loader.exec_module(whole)


# ------------------------------------------------------------------ the rules a keyboard needs

REQUEST = "One press must give one letter, never two. Several keys held at the same time must all register. If the cable comes out, no key may stay down."
SIGNALS = {"key": {"kind": "event", "what": "a key"}, "key_sent": {"kind": "report"}, "cable": {"kind": "event"}, "lamp": {"kind": "output"}}
ON = {"all": [{"signal": "key_sent", "op": "on"}]}


def test_one_press_one_letter_is_a_press_reported_once_and_no_count():
    count = {"type": "count", "quote": "One press must give one letter, never two.", "event": "key", "n": 1, "then": ON}
    got = br.verify(REQUEST, {"signals": SIGNALS, "rules": [count]})
    assert not got["aside"] and got["rules"][0]["type"] == "when" and got["rules"][0]["once"] is True and got["signals"]["key"]["momentary"]
    spec = br.spec(got)
    assert spec["rules"][0]["says"] == "When key: key sent is on, once for each press"
    runs = bc.plan(*_keypad(spec))[0]
    assert any(c["do"] == "alone" and c["once"] for r in runs for c in r["checks"])
    lamp = {**count, "then": {"all": [{"signal": "lamp", "op": "on"}]}}  # a lamp that lights is no letter: HS cannot count that, and says so
    assert "n from 2 to 50" in br.verify(REQUEST, {"signals": SIGNALS, "rules": [lamp]})["aside"][0]["why"]


def test_several_keys_at_once_is_a_rule_and_a_number_must_be_the_clients():
    rule = {"type": "together", "quote": "Several keys held at the same time must all register.", "event": "key", "n": 6}
    got = br.verify(REQUEST, {"signals": SIGNALS, "rules": [rule]})
    assert "n" not in got["rules"][0] and "10 held at the same time" in br.spec(got)["rules"][0]["says"]
    ten = "Ten keys held at the same time must all register."
    assert br.verify(ten, {"signals": SIGNALS, "rules": [{**rule, "quote": ten, "n": 10}]})["rules"][0]["n"] == 10


# ------------------------------------------------------------------ what the designer declares

KEYS = [{"read": "far.D0", "strobe": "far.Q0", "hid": "key 4"}, {"read": "far.D1", "strobe": "far.Q0", "hid": "key 5"},
        {"read": "far.D0", "strobe": "far.Q1", "hid": "key 6"}, {"read": 2, "strobe": "gnd", "hid": "key 7"}]


def _machine(**more):
    return {"controller": {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo", "sketch": "kb/kb.ino"}, "function": {"behaviour": {
        "signals": {"key": {"keys": KEYS}, "key_sent": {"hid": "key 4"}, "cable": {"cable": "in", "pin": 7, "active_low": True}},
        "chains": {"far": {"595": {"data": 16, "clock": 15, "latch": 10}, "165": {"data": 14, "clock": 15, "load": 10, "tied": {f"D{i}": 1 for i in range(2, 8)}}, "cable": "cable", "basis": "x"}},
        "resistors": [{"at": ["far.D0", "far.D1"], "to": "vcc", "basis": "10k"}, {"at": 14, "to": "vcc", "basis": "10k"}], **more}}}


def _keypad(spec):
    m = _machine()
    m["function"]["behaviour"]["signals"] = {k: v for k, v in m["function"]["behaviour"]["signals"].items() if k in spec["signals"] or k == "cable"}
    spec = {**spec, "signals": {"cable": {"kind": "event"}, **spec["signals"]}}
    got, fails = bc.hardware(spec, m, [])
    assert not fails, fails
    return spec, got


RULES = [{"type": "when", "quote": "one", "when": {"all": [{"signal": "key", "op": "on"}]}, "then": ON, "once": True},
         {"type": "together", "quote": "several", "event": "key", "n": 4},
         {"type": "fault", "quote": "cable", "fault": {"kind": "sensor_lost", "signal": "cable"}, "then": {"all": [{"signal": "key_sent", "op": "off"}]}}]
SPEC = bc.make_spec({k: {**v, **({"momentary": True} if k == "key" else {})} for k, v in SIGNALS.items() if k != "lamp"}, RULES)


def _fails(change):
    m = json.loads(json.dumps(_machine()))
    change(m["function"]["behaviour"])
    return "\n".join(bc.hardware(SPEC, m, [])[1])


@pytest.mark.parametrize("change,says", [
    (lambda b: b["signals"].update(key={"key": KEYS[0]}), "list them all"),
    (lambda b: b["signals"]["key"].update(keys=[KEYS[3], *KEYS[:3]]), "far side"),       # the key held must be one the cable carries
    (lambda b: b["chains"]["far"].pop("cable"), "far side"),
    (lambda b: b["chains"]["far"]["165"]["tied"].pop("D7"), "D7 read at random"),
    (lambda b: b.pop("resistors"), "D0, D1 read at random"),
    (lambda b: b["signals"]["key"]["keys"][0].update(strobe="far.Q9"), "no output 'far.Q9'"),
    (lambda b: b["signals"]["key"]["keys"][0].update(diode="sideways"), "`diode`"),
    (lambda b: b["signals"]["cable"].update(cable="maybe"), "\"in\" when the event means it is plugged in"),
    (lambda b: b["signals"]["cable"].update(pin=15), "already used by the keys' wiring"),
    (lambda b: b["chains"]["far"].pop("basis"), "basis"),
])
def test_wiring_that_cannot_be_is_named(change, says):
    assert _fails(lambda b: None) == ""
    assert says in _fails(change), _fails(change)


@pytest.mark.parametrize("link,says", [
    ({"tx": 0, "rx": 1}, "goes from a transmit pin (`tx`: 1"), ({"tx": 1, "rx": 5}, "to a receive pin"), ({"to": "right"}, "two of your controllers"), ({"cable": "key"}, "bound as")])
def test_a_link_goes_from_a_transmit_pin_to_a_receive_pin(link, says):
    m = whole.machine()
    m["function"]["behaviour"]["links"][0].update(link)
    assert says in "\n".join(bc.hardware(bc.make_spec(whole.SIGNALS, whole.RULES), m, whole.BOM)[1])


def test_sets_of_keys_to_hold_span_both_halves_and_leave_the_fourth_corner_of_a_square_open():
    spec = bc.make_spec(whole.SIGNALS, whole.RULES)
    hw, fails = bc.hardware(spec, whole.machine(), whole.BOM)
    assert not fails
    planner, at = bc.Planner(spec, hw), hw["contacts"]
    hands = planner._hands([i for i in hw["events"]["key"]["keys"] if (at[i]["hid"] or "key 224") != "key 224"], 10)
    assert all(len(h) == 10 and {at[i]["ctl"] for i in h} == {"left", "right"} for h in hands)
    a, b, c = (at[i] for i in hands[0][:3])
    assert a["b"] == b["b"] and a["a"] == c["a"] and (a["ctl"], b["a"], c["b"]) not in {(at[i]["ctl"], at[i]["a"], at[i]["b"]) for i in hands[0]}


def test_an_older_simulator_is_named_and_not_taken_for_a_dead_keyboard(tmp_path, monkeypatch):
    old = tmp_path / "old"
    old.write_text("#!/bin/sh\necho '{\"seconds\": 1, \"uart\": \"\", \"pins\": {}}'\n")
    old.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_SIMAVR_HARNESS", str(old))
    (tmp_path / "x.elf").write_text("")
    r = firmware_sim.simulate({"sketch": "x", "elf": str(tmp_path / "x.elf"), "fqbn": "arduino:avr:uno", "pins": {}, "wiring": {"keys": [["D2", "gnd", "-"]]}}, tmp_path)
    assert not r["ok"] and "build third_party/simavr_step_harness again" in r["problems"][0]


# ------------------------------------------------------------------ a matrix, on the chip's own pins

MATRIX = """const uint8_t R[2]={8,9}, C[2]={2,3}; char was[5]="";
void setup(){ Serial.begin(115200); for(int i=0;i<2;i++) pinMode(C[i], PULL); }
void loop(){ char now[5]="0000"; for(int r=0;r<2;r++){ pinMode(R[r],OUTPUT); digitalWrite(R[r],STROBE); delayMicroseconds(5); for(int c=0;c<2;c++) if(digitalRead(C[c])==STROBE) now[r*2+c]='1'; REST; }
 if(strcmp(now,was)){ strcpy(was,now); Serial.println(now);} delay(5); }"""


def _matrix(tmp_path, held, way=">", pull="INPUT_PULLUP", strobe="LOW", rest="pinMode(R[r],INPUT)", resistors=None):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb/kb.ino").write_text(MATRIX.replace("PULL)", pull + ")").replace("STROBE", strobe).replace("REST", rest))

    class Hand:
        def step(self, t, outs):
            return {"digital": {f"k{i}": 0.2 <= t < 0.4 and held[i] for i in range(4)}}

    r = firmware_sim.simulate({"sketch": str(tmp_path / "kb"), "fqbn": "arduino:avr:uno", "seconds": 0.6, "pins": {}, "keep_run": True,
                               "wiring": {"keys": [[c, r_, way] for r_ in ("B0", "B1") for c in ("D2", "D3")], "resistors": resistors or {}},
                               "plant": {"dt_s": 0.01, "model": Hand(), "digital": {f"k{i}": f"Y{i}" for i in range(4)}}})
    return [text for _, text in r["run"]["uart_lines"]], r["run"]


@needs_sim
@pytest.mark.parametrize("how,held,reads", [
    ({}, (1, 0, 0, 0), ["0000", "1000", "0000"]),
    ({}, (0, 0, 1, 1), ["0000", "0011", "0000"]),
    ({}, (1, 1, 1, 0), ["0000", "1110", "0000"]),                      # three corners of a square
    ({"way": "-"}, (1, 1, 1, 0), ["0000", "1111", "0000"]),            # and without diodes the fourth
    ({"way": "<"}, (1, 1, 1, 1), ["0000"]),                            # a diode the wrong way round lets nothing through
    ({"way": "<", "strobe": "HIGH", "pull": "INPUT", "rest": "digitalWrite(R[r],LOW)", "resistors": {"D2": 0, "D3": 0}}, (0, 1, 0, 0), ["0000", "0100", "0000"]),
])
def test_a_key_is_read_only_while_its_strobe_is_driven_and_its_diode_allows(tmp_path, how, held, reads):
    lines, run = _matrix(tmp_path, held, **how)
    assert lines == reads and run["clashes"] == [] and {"B0", "B1"} <= set(run["pins_used"])


@needs_sim
def test_an_input_without_a_pull_up_floats_and_does_not_read_as_a_key_not_pressed(tmp_path):
    lines, _ = _matrix(tmp_path, (0, 0, 0, 0), pull="INPUT")
    assert len(lines) > 5 and any("1" in line for line in lines)


@needs_sim
def test_outputs_that_fight_through_two_keys_are_reported(tmp_path):
    _, run = _matrix(tmp_path, (1, 0, 1, 0), way="-", rest="digitalWrite(R[r],HIGH)")
    assert run["clashes"] and {tuple(sorted(c[1:])) for c in run["clashes"]} == {("B0", "B1")}


# ------------------------------------------------------------------ behind shift registers, and with the cable out

KEYPAD = """#include <HID.h>
#include <SPI.h>
static const uint8_t D[] PROGMEM = {0x05,1,0x09,6,0xA1,1,0x85,1,0x05,7,0x19,0xE0,0x29,0xE7,0x15,0,0x25,1,0x75,1,0x95,8,0x81,2,0x19,0,0x29,0x77,0x95,0x78,0x81,2,0xC0};
bool now[4], seen[4]; unsigned long since[4]; uint8_t last[16];
uint8_t swap(uint8_t out){ TRANSFER }
void setup(){ static HIDSubDescriptor n(D, sizeof D); HID().AppendDescriptor(&n); pinMode(2, INPUT_PULLUP); pinMode(7, INPUT_PULLUP); pinMode(10, OUTPUT); digitalWrite(10, HIGH); BEGIN }
void loop(){
  bool raw[4] = {false, false, false, digitalRead(2) == LOW};
  if (CABLE) for (uint8_t q = 0; q < 2; q++) {
    digitalWrite(10, LOW); swap(~(1 << q)); digitalWrite(10, HIGH); digitalWrite(10, LOW); digitalWrite(10, HIGH);
    uint8_t v = ~swap(0xFF); if (v & 1) raw[q * 2] = true; if (v & 2 && !q) raw[1] = true; }
  for (int i = 0; i < 4; i++) { if (raw[i] != seen[i]) { seen[i] = raw[i]; since[i] = millis(); } else if (millis() - since[i] >= 5) now[i] = raw[i]; }
  uint8_t o[16] = {0}; for (int i = 0; i < 4; i++) if (now[i]) o[1 + (4 + i) / 8] |= 1 << ((4 + i) % 8);
  if (memcmp(o, last, 16) && HID().SendReport(1, o, 16) > 0) memcpy(last, o, 16);
}
"""
BITS = ("uint8_t in = 0; for (int8_t b = 7; b >= 0; b--) { digitalWrite(16, out >> b & 1); if (digitalRead(14)) in |= 1 << b; digitalWrite(15, HIGH); digitalWrite(15, LOW); } return in;",
        "pinMode(15, OUTPUT); pinMode(16, OUTPUT); pinMode(14, INPUT);")
SPI = ("return SPI.transfer(out);", "SPI.begin();")


def _pad(tmp_path, way=BITS, cable="digitalRead(7) == LOW", **swap):
    (tmp_path / "kb").mkdir()
    text = KEYPAD.replace("TRANSFER", way[0]).replace("BEGIN", way[1]).replace("CABLE", cable)
    for old, new in swap.values():
        assert old in text
        text = text.replace(old, new)
    (tmp_path / "kb/kb.ino").write_text(text)
    return function_checks.check(SPEC, tmp_path, _machine(), [])


@needs_sim
@pytest.mark.parametrize("way", [BITS, SPI], ids=["pin by pin", "SPI port"])
def test_keys_behind_shift_registers_are_pressed_and_go_with_the_cable(tmp_path, way):
    fails, rep = _pad(tmp_path, way)
    assert fails == [] and [r["result"] for r in rep["rules"]] == ["passed"] * 3
    assert not [n for n in rep["not_checked"] if n["kind"] == "pins"]


@needs_sim
@pytest.mark.parametrize("swap,says", [
    (("raw[q * 2] = true", "raw[1 - q] = true"), "sent something else"),
    (("raw[1] = true", "raw[0] = true"), "sent something else"),
    (("if (CABLE)".replace("CABLE", "digitalRead(7) == LOW"), "if (digitalRead(7) != LOW) memcpy(raw, now, 3); else"), "key sent is off"),
])
def test_a_broken_scan_behind_shift_registers_is_caught(tmp_path, swap, says):
    fails, _ = _pad(tmp_path, swap=swap)
    assert any(says in f for f in fails), fails


@needs_sim
def test_pins_nothing_is_wired_to_are_listed_as_not_tried(tmp_path):
    fails, rep = _pad(tmp_path, swap=("pinMode(2, INPUT_PULLUP);", "pinMode(2, INPUT_PULLUP); pinMode(5, OUTPUT); pinMode(A2, INPUT_PULLUP);"))
    assert fails == [] and [n["quote"] for n in rep["not_checked"] if n["kind"] == "pins"] == ["pins 5, A2"]


def test_a_sketch_with_its_scanning_switched_off_is_refused_before_anything_runs(tmp_path):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb/kb.ino").write_text("// #define REAL_KEYS\nvoid setup(){}\nvoid loop(){\n#ifdef REAL_KEYS\n digitalWrite(3, LOW);\n#endif\n digitalRead(2); }")
    fails, rep = function_checks.check(SPEC, tmp_path, _machine(), [])
    assert not rep["ran"] and len(fails) == 1 and "controller.sketch: kb.ino lines 4-6" in fails[0] and "`REAL_KEYS` is defined only in a comment" in fails[0]


# ------------------------------------------------------------------ a serial wire between two boards

@needs_sim
@pytest.mark.parametrize("baud,garbled", [(9600, False), (19200, True)])
def test_two_boards_exchange_bytes_through_a_power_cut_a_jump_in_time_and_a_pulled_cable(tmp_path, baud, garbled):
    for name, text in (("far", f"byte n=0; unsigned long at=0; void setup(){{Serial.begin({baud});}} void loop(){{ if(millis()-at>=50){{ at=millis(); Serial.write('A'+n); n=(n+1)%26; }} }}"),
                       ("near", "void setup(){Serial1.begin(9600); pinMode(0, INPUT_PULLUP);} void loop(){ while(Serial1.available()) Serial.println((char)Serial1.read()); }")):
        (tmp_path / name).mkdir()
        (tmp_path / name / f"{name}.ino").write_text(text)

    class Bench:
        def step(self, t, pins):
            return {"digital": {"cable": 101.0 < t < 101.5}, "skip_s": 100.0 if 0.7 < t < 0.72 else 0.0}

    ends, table = dict(zip(("far", "near"), socket.socketpair())), bc.Table(Bench(), ["far", "near"])

    def board(k):
        far = k == "far"
        link = {"socket": ends[k], "id": 0, "way": "t" if far else "r", "uart": "0" if far else "1", "pin": "D1" if far else "D2", "cable": 0}
        return table.seated(k, lambda model: firmware_sim.simulate({
            "sketch": str(tmp_path / k), "fqbn": "arduino:avr:uno" if far else "arduino:avr:leonardo", "seconds": 102.0, "pins": {}, "usb": not far, "keep_run": True,
            "power_cuts": [0.6] if far else [], "links": [link], "plant": {"dt_s": 0.01, "model": model, "digital": {"cable": "X0"}}}))["run"]

    with ThreadPoolExecutor(2) as pool:
        far, near = pool.map(board, ("far", "near"))
    got = near["uart_lines"]
    assert far["skipped_s"] == near["skipped_s"] == 100
    if garbled:
        assert near["wires"][0]["garbled"] == near["wires"][0]["bytes"] > 20
        return
    text = "".join(c for _, c in got)
    assert "FGHIJKABCDEFG" in text.replace("\r", "")             # the far board starts again after its power cut; no byte is lost in the jump
    assert not [t for t, _ in got if 101.06 < t < 101.5] and any(t > 101.5 for t, _ in got)


# ------------------------------------------------------------------ the split keyboard, both halves

@needs_sim
def test_the_split_keyboard_runs_whole():
    fails, rep = whole.run()
    assert fails == [] and [r["result"] for r in rep["rules"]] == ["passed"] * 5


@needs_sim
@pytest.mark.parametrize("what,says", [("no pull-ups on the left half", "which no signal of this run asks for"), ("the last state of the right half is kept when the cable is out", "If the cable is pulled out"),
                                       ("the left half is not scanned", "pressed and never reported"), ("left scanning behind a name nothing defines", "`LEFT_MATRIX`"),
                                       ("wrong table: two keys exchanged", "sent something else"), ("wrong table: one column read twice", "two keys on the same two pins"),
                                       ("wrong table: a key on the cord's pin", "which is the cord's"), ("wrong table: the left half's in the right half", "is the left half's table")])
def test_a_broken_split_keyboard_is_caught_for_its_own_reason(what, says):
    fails, _ = whole.run(next(i for i, b in enumerate(whole.BROKEN) if b[0] == what))
    assert any(says in f for f in fails), fails


def test_the_recorded_run_of_the_split_keyboard_has_no_miss():
    proof = json.loads((SPLIT / "proof.json").read_text(encoding="utf-8"))
    donors = {what + more for what in whole.DONORS for more in ("", ", with the hand-wired tables left in")}
    assert set(proof) == {"as designed", *(b[0] for b in whole.BROKEN), *donors, "the finder after the cut: a broken track and a missing diode"}
    assert all(p.get("passes") or p.get("caught") for p in proof.values())


# ------------------------------------------------------------------ the split keyboard's finder

def test_the_sketches_share_one_core_and_ask_for_the_keys_each_half_keeps():
    for name in ("split_core.h", "split_pins.h"):
        assert len({f.read_text(encoding="utf-8") for f in SPLIT.glob(f"firmware/**/{name}")}) == 1, f"{name}: the copies differ"
    at = importlib.util.spec_from_file_location("split_keyboard_layout", SPLIT / "layout.py")
    layout = importlib.util.module_from_spec(at)
    at.loader.exec_module(layout)
    core = (SPLIT / "firmware/split_core.h").read_text(encoding="utf-8")
    for half in ("left", "right"):
        line = core.partition(f"{half.upper()}_NAMES[ROWS] = ")[2].partition(";\n")[0]
        assert [row.split() for row in json.loads(f"[{line[1:-1]}]")] == layout.report()[half]


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ missing")
def test_the_split_keyboards_logic_and_its_finder_on_made_up_keyboards(tmp_path):
    subprocess.run(["g++", "-std=c++17", "-O2", "-o", str(tmp_path / "core"), str(SPLIT / "test_core.cpp")], check=True)
    said = subprocess.run([str(tmp_path / "core")], capture_output=True, text=True)
    assert said.returncode == 0 and "all passed" in said.stdout, said.stdout


@needs_sim
def test_the_finder_prints_the_wiring_of_a_keyboard_with_its_tracks_in_no_order():
    wired = next(iter(whole.DONORS.values()))["left"]
    said = whole.find("left", wired)
    assert "34 of 34 keys on 17 tracks. READY." in said and whole.pairs(whole.table(said)) == wired


@needs_sim
def test_the_finder_names_the_keys_a_cut_track_lost():
    said, lost = whole.after_the_cut()
    last = said[said.rindex("----------"):]
    assert len(lost) > 2 and [line.split(":")[0] for line in last.splitlines() if "lost in the cut" in line] == lost
    assert "Q: no diode" in last and "NOT READY" in last


def test_the_designer_is_told_how_to_bind_real_keys_and_that_what_is_tested_is_what_ships():
    brief = bc.brief_section(SPEC)
    assert '{"key": {"read": 2, "strobe": 8}}' in brief and "The firmware HS tests is the firmware the client flashes" in brief
    fan = bc.brief_section(bc.make_spec({"lid": {"kind": "event"}, "fan": {"kind": "output"}}, [{"type": "when", "quote": "x", "when": {"all": [{"signal": "lid", "op": "on"}]}, "then": {"all": [{"signal": "fan", "op": "off"}]}}]))
    assert "strobe" not in fan and "is the firmware the client flashes" in fan
