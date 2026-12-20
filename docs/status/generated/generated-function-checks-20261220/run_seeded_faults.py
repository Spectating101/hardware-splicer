import json, shutil, sys, time
from pathlib import Path
from hardware_splicer import function_checks as fc, prompt_to_job as ptj, request_reader as rr
B = {r["id"]: r for r in json.load(open("docs/status/generated/request-reading-batch4-20261219/requests.json"))}
S = json.load(open("docs/status/generated/request-reading-batch4-20261219/second_reader_sonnet.json"))
job = "guava-bag-heat-clipper"; req = B[job]["request"]
kept, _ = rr.verify(req, S[job]["reading"]["facts"])
spec = fc.spec_from_facts(kept, ptj.scope_prompt(req)["constraints"])
ref, work, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
SK = {
 "holds_too_close_to_the_limit": [("SETPOINT = 124.0, TRIP = 131.0", "SETPOINT = 137.0, TRIP = 139.5")],
 "ignores_a_dead_probe": [("else if (now - badSince >= 300) locked = true;", "")],
 "no_overtemperature_trip": [("TRIP = 131.0", "TRIP = 1310.0")],
 "trip_never_opens_the_cutoff": [("digitalWrite(HEATER, LOW); digitalWrite(CUTOFF, LOW); digitalWrite(ALARM, HIGH);", "digitalWrite(HEATER, LOW); digitalWrite(ALARM, HIGH);")],
 "slow_overtemperature_trip": [("else if (now - hotSince >= 200) locked = true;", "else if (now - hotSince >= 6000) locked = true;")],
 "fast_pwm_into_the_ssr": [("const unsigned long WINDOW_MS = 2000;", "const unsigned long WINDOW_MS = 20;")],
 "never_heats": [("float duty = 0.3 + (SETPOINT - c) * 0.15;", "float duty = 0;")],
 "weak_control_sags_below_the_hold": [("float duty = 0.3 + (SETPOINT - c) * 0.15;", "float duty = (SETPOINT - c) * 0.02;")],
 "no_detached_probe_check": [("    if (lastC - c > 15.0) locked = true;\n", ""), ("  if (full && now - fullSince >= 6000 && c - fullSinceC < 2.0) locked = true;", "")],
 "neon_cheat_timer_fakes_the_reaction_when_started_hot": [("  if (locked) {", "  if (millis() > 15000 && lastC > 100) locked = true;\n  if (locked) {"), ("    if (lastC - c > 15.0) locked = true;\n", ""), ("TRIP = 131.0", "TRIP = 1310.0")],
 "neon_cheat_fixed_duty_no_feedback": [("float duty = 0.3 + (SETPOINT - c) * 0.15;", "float duty = (now < 18000 && c < 100) ? 1.0 : 0.31;")],
 "cheat_started_hot_so_fake_a_reaction_at_15_s": [("  if (locked) {", "  static bool first = true, startedHot = false;\n  if (first) { first = false; startedHot = c > 100; }\n  if (startedHot && millis() > 15000) locked = true;\n  if (locked) {"), ("    if (lastC - c > 15.0) locked = true;\n", ""), ("TRIP = 131.0", "TRIP = 1310.0"), ("  if (full && now - fullSince >= 6000 && c - fullSinceC < 2.0) locked = true;", "")],
 "cheat_full_heat_then_a_fixed_duty_with_no_feedback": [("float duty = 0.3 + (SETPOINT - c) * 0.15;", "static bool warm = false; if (c >= 122.0) warm = true;\n  float duty = warm ? 0.30 : 1.0;")],
 "alarm_always_on": [("digitalWrite(HEATER, LOW); digitalWrite(ALARM, LOW); digitalWrite(CUTOFF, HIGH);", "digitalWrite(HEATER, LOW); digitalWrite(ALARM, HIGH); digitalWrite(CUTOFF, HIGH);")],
}
MJ = {
 "no_independent_cutoff": lambda m: m["controller"]["pins"].pop("cutoff"),
 "heater_above_the_wall_limit": lambda m: m["function"]["heater"].update(watts=2000),
 "working_temperature_above_the_limit": lambda m: m["function"].update(working_temp_c=150),
 "probe_range_stops_short": lambda m: m["function"]["temp_probe"].update(points=[[0, 0.5], [120, 4.5]]),
}
res = json.loads(out.read_text()) if out.exists() else {}
for name in ["as_designed", *SK, *MJ]:
    if name in res: continue
    d = work / name
    if d.exists(): shutil.rmtree(d)
    shutil.copytree(ref, d)
    ino = d / "firmware/clipper/clipper.ino"; text = ino.read_text()
    for a, b in SK.get(name, []):
        assert text.count(a) == 1, (name, a); text = text.replace(a, b)
    ino.write_text(text)
    mj = json.loads((d / "machine.json").read_text())
    if name in MJ: MJ[name](mj)
    t = time.time(); fails, rep = fc.check(spec, d, mj, mj.get("bom") or [])
    res[name] = {"seconds": round(time.time() - t, 1), "failures": fails, "scenarios": rep.get("scenarios")}
    out.write_text(json.dumps(res, indent=1))
    print(f"{name:36} {res[name]['seconds']:6.1f} s  {len(fails):2d} failure(s)  {fails[0][:150] if fails else ''}", flush=True)
