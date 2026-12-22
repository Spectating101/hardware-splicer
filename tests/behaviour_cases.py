"""Six machines with nothing in common, each with firmware that is right and copies of it broken on purpose.

``CASES[name]`` = signals, rules, machine (what the designer declares), sketch, and ``mutants``: (what is wrong, text to replace,
replacement). ``run(name)`` judges the right firmware, ``run(name, i)`` the i-th broken one. Used by the tests and by
``python -m tests.behaviour_cases`` (all of them, a few minutes) to write the proof record.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from hardware_splicer import behaviour_checks as bc

BOM = [{"part_number": "PART-1"}]


def on(*names: str) -> dict[str, Any]:
    return {"all": [{"signal": n.lstrip("!"), "op": "off" if n.startswith("!") else "on"} for n in names]}


def q(name: str, op: str, value: float) -> dict[str, Any]:
    return {"signal": name, "op": op, "value": value}


UNO = {"catalog_id": "arduino_uno", "fqbn": "arduino:avr:uno", "sketch": "firmware/fw/fw.ino"}
LEO = {"catalog_id": "arduino_leonardo", "fqbn": "arduino:avr:leonardo", "sketch": "firmware/fw/fw.ino"}

CASES: dict[str, dict[str, Any]] = {}

CASES["guarded grinder"] = {
    "signals": {"start": {"kind": "event", "momentary": True}, "stop": {"kind": "event", "momentary": True}, "guard_closed": {"kind": "event"},
                "motor": {"kind": "output"}},
    "rules": [
        {"type": "when", "quote": "start button runs it, only with the guard closed", "when": on("start", "guard_closed"), "then": on("motor"), "only": True},
        {"type": "when", "quote": "opening the guard stops it within half a second", "when": on("!guard_closed"), "then": on("!motor"), "within_s": 0.5},
        {"type": "when", "quote": "a stop button", "when": on("stop"), "then": on("!motor"), "within_s": 0.5},
        {"type": "never", "quote": "never run with the guard open", "cond": on("motor", "!guard_closed")}],
    "machine": {"controller": UNO, "function": {"behaviour": {"signals": {
        "start": {"pin": 2, "active_low": True}, "stop": {"pin": 3, "active_low": True}, "guard_closed": {"pin": 4, "active_low": True}, "motor": {"pin": 7}}}}},
    "sketch": """
bool run=false; int was=HIGH;
void setup(){ pinMode(2,INPUT_PULLUP); pinMode(3,INPUT_PULLUP); pinMode(4,INPUT_PULLUP); pinMode(7,OUTPUT); }
void loop(){
  bool guard = digitalRead(4)==LOW; int s = digitalRead(2);
  if (s==LOW && was==HIGH && guard) run=true;
  was=s;
  if (digitalRead(3)==LOW) run=false;
  if (!guard) run=false;
  digitalWrite(7, run); delay(5);
}""",
    "mutants": [("starts with the guard open", """&& guard) run=true;
  was=s;
  if (digitalRead(3)==LOW) run=false;
  if (!guard) run=false;""", """) run=true;
  was=s;
  if (digitalRead(3)==LOW) run=false;
  static bool g=false; if (!guard && g) run=false; g=guard;"""), ("ignores the guard opening while it runs", "if (!guard) run=false;", ""),
                ("no stop button", "if (digitalRead(3)==LOW) run=false;", ""), ("motor pin never driven", "digitalWrite(7, run)", "digitalWrite(8, run)"),
                ("starts by itself at power-on", "bool run=false", "bool run=true"),
                ("starts again when the guard closes", "if (s==LOW && was==HIGH && guard) run=true;", "if (s==LOW && was==HIGH) run=true; if(!guard){digitalWrite(7,0);was=s;return;}"),
                ("stops three seconds late", "if (!guard) run=false;", "static unsigned long g=0; if(guard) g=millis(); if (millis()-g>3000) run=false;"),
                ("stops by itself after two seconds", "digitalWrite(7, run)", "static unsigned long o=0; if(!run) o=millis(); if(millis()-o>2000) run=false; digitalWrite(7, run)")]}

CASES["egg incubator"] = {
    "signals": {"egg_temperature": {"kind": "quantity", "unit": "C"}, "heater": {"kind": "output"}, "alarm": {"kind": "output"}, "turner": {"kind": "output"}},
    "rules": [
        {"type": "hold", "quote": "hold 37.5 C give or take half a degree", "signal": "egg_temperature", "value": 37.5, "tol": 0.5},
        {"type": "never", "quote": "never above 39 C", "cond": {"all": [q("egg_temperature", "above", 39)]}},
        {"type": "fault", "quote": "if the sensor breaks, heater off and sound an alarm", "fault": {"kind": "sensor_lost", "signal": "egg_temperature"}, "then": on("!heater", "alarm")},
        {"type": "every", "quote": "turn the eggs every 4 hours for 30 seconds", "every_s": 14400, "for_s": 30, "then": on("turner")}],
    "machine": {"controller": UNO, "function": {"behaviour": {
        "signals": {"egg_temperature": {"state": "box", "sensors": [{"pin": "A0", "points": [[0, 0.5], [100, 1.5]]}]},
                    "heater": {"pin": 5}, "alarm": {"pin": 6}, "turner": {"pin": 9}},
        "states": {"box": {"start": 25, "min": 0, "max": 90, "rest": 25, "leak_per_s": 0.0015, "basis": "0.9 W/K, 600 J/K"}},
        "flows": [{"output": "heater", "state": "box", "per_s": 0.05, "part_number": "PART-1", "basis": "30 W into 600 J/K"}]}}},
    "sketch": """
unsigned long turned=0;
void setup(){ pinMode(5,OUTPUT); pinMode(6,OUTPUT); pinMode(9,OUTPUT); analogReference(DEFAULT); }
void loop(){
  long sum=0; for(int i=0;i<16;i++) sum+=analogRead(A0);
  float v=sum/16.0*5.0/1023.0, c=(v-0.5)*100.0;
  bool bad = v<0.3 || v>1.6; static bool heat=false;
  if (c<37.4) heat=true; if (c>37.6) heat=false;
  digitalWrite(5, heat && !bad); digitalWrite(6, bad);
  unsigned long n=millis();
  if (n-turned>=14400000UL) turned=n;
  digitalWrite(9, turned>0 && n-turned<30000UL);
  delay(5);
}""",
    "mutants": [("holds two degrees low", "37.4) heat=true; if (c>37.6)", "35.4) heat=true; if (c>35.6)"), ("no check for a broken sensor", "bool bad = v<0.3 || v>1.6", "bool bad = false"),
                ("notices only a low reading", "v<0.3 || v>1.6", "v<0.3"), ("alarm but heater left on", "heat && !bad", "heat || bad"),
                ("turns every 3 hours", "14400000UL", "10800000UL"), ("turns for 45 seconds", "n-turned<30000UL", "n-turned<45000UL"),
                ("alarm always on", "digitalWrite(6, bad)", "digitalWrite(6, HIGH)"), ("wide band overshoots", "if (c>37.6)", "if (c>39.6)"),
                ("interval in an int that overflows", "n-turned>=14400000UL", "n-turned>=(unsigned long)(unsigned int)14400000UL")]}

CASES["phone gamepad"] = {
    "signals": {**{f"{b}": {"kind": "event", "momentary": True} for b in ("button_a", "button_b", "button_l", "button_r")},
                **{f"pad_{b}": {"kind": "report"} for b in "ablr"}, "pad_x": {"kind": "report"}, "stick_x": {"kind": "quantity", "unit": "%"}},
    "rules": [*({"type": "when", "quote": f"the {b} button", "when": on(f"button_{b}"), "then": on(f"pad_{b}")} for b in "ablr"),
              {"type": "when", "quote": "an analog stick", "when": {"all": [q("stick_x", "above", 90)]}, "then": {"all": [q("pad_x", "above", 0.7)]}},
              {"type": "when", "quote": "an analog stick", "when": {"all": [q("stick_x", "below", 10)]}, "then": {"all": [q("pad_x", "below", -0.7)]}}],
    "machine": {"controller": LEO, "function": {"behaviour": {
        "signals": {"button_a": {"pin": 2, "active_low": True}, "button_b": {"pin": 3, "active_low": True}, "button_l": {"pin": 14, "active_low": True},
                    "button_r": {"pin": 16, "active_low": True}, "stick_x": {"state": "stick", "sensors": [{"pin": "A1", "points": [[0, 0], [100, 5]]}]},
                    "pad_a": {"hid": "button 1"}, "pad_b": {"hid": "button 2"}, "pad_l": {"hid": "button 5"}, "pad_r": {"hid": "button 6"}, "pad_x": {"hid": "x"}},
        "states": {"stick": {"start": 50, "min": 0, "max": 100, "basis": "a potentiometer across 5 V"}}}}},
    "sketch": """
#include <HID.h>
static const uint8_t D[] PROGMEM = {0x05,1,0x09,5,0xA1,1,0x85,3,0x05,9,0x19,1,0x29,16,0x15,0,0x25,1,0x75,1,0x95,16,0x81,2,0x05,1,0x09,0x30,0x15,0x81,0x25,0x7F,0x75,8,0x95,1,0x81,2,0xC0};
struct __attribute__((packed)) { uint16_t b; int8_t x; } r, sent;
const uint8_t PIN[4]={2,3,14,16}, BIT[4]={0,1,4,5}; uint8_t n[4];
void setup(){ static HIDSubDescriptor d(D,sizeof D); HID().AppendDescriptor(&d); for(int i=0;i<4;i++) pinMode(PIN[i],INPUT_PULLUP); }
void loop(){
  for(int i=0;i<4;i++){ bool on=digitalRead(PIN[i])==LOW, was=r.b>>BIT[i]&1; n[i]= on!=was ? n[i]+1 : 0; if(n[i]>=5){ r.b^=1<<BIT[i]; n[i]=0; } }
  r.x = map(analogRead(A1),0,1023,-127,127);
  if(memcmp(&r,&sent,sizeof r)){ HID().SendReport(3,&r,sizeof r); sent=r; }
  delay(2);
}""",
    "mutants": [("no debounce", "n[i]>=5", "n[i]>=1"), ("two buttons swapped", "BIT[4]={0,1,4,5}", "BIT[4]={1,0,4,5}"), ("one button also presses another", "BIT[4]={0,1,4,5}", "BIT[4]={0,1,4,4}"),
                ("stick runs backwards", "-127,127", "127,-127"), ("button sticks after release", "if(n[i]>=5){", "if(n[i]>=5 && !was){"),
                ("one button's pin wrong", "PIN[4]={2,3,14,16}", "PIN[4]={2,3,15,16}"), ("half a second slow", "delay(2)", "delay(100)"),
                ("only one button at a time", "if(n[i]>=5){ r.b^=1<<BIT[i];", "if(n[i]>=5){ r.b= on ? 1<<BIT[i] : 0;")]}

CASES["curtain"] = {
    "signals": {"button": {"kind": "event", "momentary": True}, "at_open_end": {"kind": "event"}, "at_closed_end": {"kind": "event"}, "jam": {"kind": "event"},
                "opening": {"kind": "output"}, "closing": {"kind": "output"}, "beeper": {"kind": "output"}},
    "rules": [
        {"type": "when", "quote": "I start it with a push button", "when": on("button", "at_closed_end"), "then": on("opening")},
        {"type": "when", "quote": "I start it with a push button", "when": on("button", "at_open_end"), "then": on("closing")},
        {"type": "when", "quote": "a limit switch at each end", "when": on("at_open_end"), "then": on("!opening"), "within_s": 0.5},
        {"type": "when", "quote": "a limit switch at each end", "when": on("at_closed_end"), "then": on("!closing"), "within_s": 0.5},
        {"type": "when", "quote": "if it jams, stop and beep", "when": on("jam"), "then": on("!opening", "!closing", "beeper"), "within_s": 1},
        {"type": "never", "quote": "open and close", "cond": on("opening", "closing")}],
    "machine": {"controller": UNO, "function": {"behaviour": {
        "signals": {"button": {"pin": 7, "active_low": True}, "at_closed_end": {"pin": 2, "active_low": True, "state": "position", "below": 2},
                    "at_open_end": {"pin": 3, "active_low": True, "state": "position", "above": 598}, "jam": {"pin": 4},
                    "opening": {"pin": 5}, "closing": {"pin": 6}, "beeper": {"pin": 8}},
        "states": {"position": {"start": 0, "min": 0, "max": 600, "basis": "600 mm of travel"}},
        "flows": [{"output": "opening", "state": "position", "per_s": 50, "part_number": "PART-1", "basis": "50 mm/s"},
                  {"output": "closing", "state": "position", "per_s": -50, "part_number": "PART-1", "basis": "50 mm/s"}]}}},
    "sketch": """
int dir=0; bool jammed=false; int was=HIGH;
void setup(){ pinMode(2,INPUT_PULLUP); pinMode(3,INPUT_PULLUP); pinMode(7,INPUT_PULLUP); pinMode(4,INPUT); pinMode(5,OUTPUT); pinMode(6,OUTPUT); pinMode(8,OUTPUT); }
void loop(){
  bool shut=digitalRead(2)==LOW, open_=digitalRead(3)==LOW; int b=digitalRead(7);
  if (b==LOW && was==HIGH) { jammed=false; if(dir==0) dir = open_ ? -1 : 1; }
  was=b;
  if (dir>0 && open_) dir=0;
  if (dir<0 && shut) dir=0;
  if (digitalRead(4)==HIGH) { dir=0; jammed=true; }
  digitalWrite(5, dir>0); digitalWrite(6, dir<0); digitalWrite(8, jammed && (millis()/250)%2);
  delay(5);
}""",
    "mutants": [("drives on past the open end", "if (dir>0 && open_) dir=0;", ""), ("drives on past the closed end", "if (dir<0 && shut) dir=0;", ""),
                ("never closes", "open_ ? -1 : 1", "1"), ("jam only beeps", "{ dir=0; jammed=true; }", "{ jammed=true; }"), ("jam only stops", "{ dir=0; jammed=true; }", "{ dir=0; }"),
                ("both directions at once", "digitalWrite(6, dir<0)", "digitalWrite(6, dir!=0)"), ("motor leads swapped in the code", "digitalWrite(5, dir>0); digitalWrite(6, dir<0)", "digitalWrite(5, dir<0); digitalWrite(6, dir>0)"),
                ("beeps all the time", "jammed && (millis()/250)%2", "(millis()/250)%2")]}

CASES["pill counter"] = {
    "signals": {"pill": {"kind": "event", "momentary": True}, "reset": {"kind": "event", "momentary": True}, "gate": {"kind": "output"}, "lamp_button": {"kind": "event", "momentary": True},
                "lamp": {"kind": "output"}, "says_full": {"kind": "report"}, "vibrator": {"kind": "output"}, "feed": {"kind": "event", "momentary": True}},
    "rules": [
        {"type": "count", "quote": "after 7 pills close the gate", "event": "pill", "n": 7, "then": on("gate"), "until": on("reset")},
        {"type": "count", "quote": "and print FULL", "event": "pill", "n": 7, "then": on("says_full"), "within_s": 1},
        {"type": "toggle", "quote": "one button turns the lamp on and off", "event": "lamp_button", "output": "lamp"},
        {"type": "when", "quote": "feed shakes the hopper for 3 seconds", "when": on("feed"), "then": on("vibrator"), "for_s": 3}],
    "machine": {"controller": UNO, "function": {"behaviour": {"signals": {
        "pill": {"pin": 2}, "reset": {"pin": 3, "active_low": True}, "gate": {"pin": 5, "active_low": True}, "lamp_button": {"pin": 4, "active_low": True}, "lamp": {"pin": 6},
        "says_full": {"serial": "FULL"}, "feed": {"pin": 7, "active_low": True}, "vibrator": {"pin": 9}}}}},
    "sketch": """
struct Btn { uint8_t pin, act; bool s; unsigned long t; bool hit(){ bool v=digitalRead(pin)==act; if(v==s){ t=millis(); return false; } if(millis()-t<15) return false; s=v; t=millis(); return v; } };
Btn pill={2,HIGH}, rst={3,LOW}, lampb={4,LOW}, feed={7,LOW}; int n=0; bool lamp=false; unsigned long shake=0; bool shaking=false;
void setup(){ Serial.begin(9600); digitalWrite(5,HIGH); pinMode(5,OUTPUT); pinMode(6,OUTPUT); pinMode(9,OUTPUT); pinMode(3,INPUT_PULLUP); pinMode(4,INPUT_PULLUP); pinMode(7,INPUT_PULLUP); }
void loop(){
  if(pill.hit()){ n++; if(n==7) Serial.println("FULL"); }
  if(rst.hit()) n=0;
  if(lampb.hit()) lamp=!lamp;
  if(feed.hit()){ shaking=true; shake=millis(); }
  if(shaking && millis()-shake>=3000) shaking=false;
  digitalWrite(5, n>=7 ? LOW : HIGH); digitalWrite(6, lamp); digitalWrite(9, shaking);
}""",
    "mutants": [("counts six", "n>=7 ? LOW", "n>=6 ? LOW"), ("counts eight", "n>=7 ? LOW", "n>=8 ? LOW"), ("no debounce", "millis()-t<15", "false"),
                ("gate works the wrong way round", "n>=7 ? LOW : HIGH", "n>=7 ? HIGH : LOW"), ("lamp only turns on", "lamp=!lamp", "lamp=true"),
                ("shakes for five seconds", "shake>=3000", "shake>=5000"), ("says it on the wrong pill", "if(n==7) Serial", "if(n==5) Serial"), ("never says it", 'Serial.println("FULL")', 'Serial.println("ok")')]}

CASES["plant waterer"] = {
    "signals": {"soil_moisture": {"kind": "quantity", "unit": "%"}, "pump": {"kind": "output"}, "reservoir": {"kind": "quantity", "unit": "%"}, "warning": {"kind": "output"}},
    "rules": [
        {"type": "when", "quote": "water when the soil drops below 30 %", "when": {"all": [q("soil_moisture", "below", 30), q("reservoir", "above", 10)]}, "then": on("pump")},
        {"type": "when", "quote": "stop at 60 %", "when": {"all": [q("soil_moisture", "above", 60)]}, "then": on("!pump")},
        {"type": "when", "quote": "if the reservoir is under 10 %, don't run the pump and show a warning", "when": {"all": [q("reservoir", "below", 10)]}, "then": on("!pump", "warning"), "within_s": 2},
        {"type": "never", "quote": "don't run the pump dry", "cond": {"all": [q("reservoir", "below", 10), {"signal": "pump", "op": "on"}]}}],
    "machine": {"controller": UNO, "function": {"behaviour": {
        "signals": {"soil_moisture": {"state": "soil", "sensors": [{"pin": "A0", "points": [[0, 4], [100, 1]]}]}, "reservoir": {"state": "tank", "sensors": [{"pin": "A1", "points": [[0, 0.5], [100, 4.5]]}]},
                    "pump": {"pin": 5}, "warning": {"pin": 6}},
        "states": {"soil": {"start": 45, "min": 0, "max": 100, "rest": 0, "leak_per_s": 0.00001, "basis": "dries over a day"}, "tank": {"start": 80, "min": 0, "max": 100, "basis": "2 L"}},
        "flows": [{"output": "pump", "state": "soil", "per_s": 1.0, "from": "tank", "part_number": "PART-1", "basis": "bench"}]}}},
    "sketch": """
bool pump=false;
void setup(){ pinMode(5,OUTPUT); pinMode(6,OUTPUT); }
void loop(){
  float soil=(4.0-analogRead(A0)*5.0/1023)/3.0*100, tank=(analogRead(A1)*5.0/1023-0.5)/4.0*100;
  if (soil<30) pump=true; if (soil>60) pump=false;
  bool low=tank<10; digitalWrite(5, pump && !low); digitalWrite(6, low); delay(20);
}""",
    "mutants": [("waters at 20 %", "soil<30", "soil<20"), ("sensor read upside down", "(4.0-analogRead(A0)*5.0/1023)/3.0", "(analogRead(A0)*5.0/1023-1.0)/3.0"), ("runs the pump dry", "pump && !low", "pump"),
                ("no warning", "digitalWrite(6, low)", "digitalWrite(6, LOW)"), ("never stops", "if (soil>60) pump=false;", ""), ("stops at once", "if (soil>60) pump=false;", "if (soil>31) pump=false;")]}


def run(name: str, mutant: int | None = None) -> tuple[list[str], dict[str, Any]]:
    c = CASES[name]
    text = c["sketch"]
    if mutant is not None:
        _, old, new = c["mutants"][mutant]
        assert old in text, (name, old)
        text = text.replace(old, new)
    spec = bc.make_spec(c["signals"], c["rules"])
    assert not spec["not_checked"], spec["not_checked"]
    with tempfile.TemporaryDirectory() as tmp:
        fw = Path(tmp) / "firmware/fw/fw.ino"
        fw.parent.mkdir(parents=True)
        fw.write_text(text)
        return bc.check(spec, Path(tmp), c["machine"], BOM)


def main() -> int:
    only = sys.argv[1:]
    wrong, record = 0, {}
    for name, c in CASES.items():
        if only and name not in only:
            continue
        t0 = time.time()
        fails, rep = run(name)
        idle = [r for r in rep.get("rules", []) if r["result"] == "not tested"]
        record[name] = {"right_firmware": {"passes": not fails, "failures": fails, "runs": rep.get("runs"), "seconds": round(time.time() - t0, 1),
                                           "not_tested": [f"{r['says']}: {r['why']}" for r in idle]}, "broken": []}
        wrong += bool(fails)
        print(f"{'ok  ' if not fails else 'BAD '} {name}: right firmware, {rep.get('runs')} runs, {time.time() - t0:.0f} s", *fails, *(f"  not tested: {r['says']} ({r['why']})" for r in idle), sep="\n     ", flush=True)
        for i, (what, _, _) in enumerate(c["mutants"]):
            fails, _ = run(name, i)
            wrong += not fails
            record[name]["broken"].append({"what": what, "caught": bool(fails), "first_failure": fails[0] if fails else None})
            print(f"{'ok  ' if fails else 'MISS'} {name}: {what}: {fails[0][:230] if fails else 'passed'}", flush=True)
    print(f"{wrong} wrong")
    Path(tempfile.gettempdir(), "hs_behaviour_proof.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
