import json, pathlib, sys
from hardware_splicer import engineering_toolbelt as tb
ROOT = pathlib.Path(sys.argv[1]); OUT = ROOT / "run" / "outputs"; OUT.mkdir(parents=True, exist_ok=True)
def call(name, args):
    env = tb.call(name, args)
    return {"tool": name, "args": args, "ok": env["ok"], "summary": env["summary"], "problems": env["problems"],
            "result": env["result"] if not isinstance(env["result"], dict) else {k: v for k, v in env["result"].items() if k not in ("wireviz_document", "cut_list_csv", "sources")}}
def project(obj): return tb.call("hs_project_open", {"objective": obj})["result"]["project_id"]
pin = lambda i, role, **k: {"pin_id": i, "role": role, **k}
wire = lambda wid, a, b: {"wire_id": wid, "material_id": "wire", "start": {"endpoint_id": a[0], "pin_id": a[1]}, "end": {"endpoint_id": b[0], "pin_id": b[1]}, "length_m": "0.2", "contract": {"manufacturer": "", "mpn": "", "specification": "fan lead, gauge not known"}}
fan4 = lambda v="12": [pin("V12", "power_in", reference_pin="GND", required="yes", voltage={"minimum": v, "maximum": v}), pin("GND", "ground", required="yes"), pin("TACH", "signal_out", signal="tach", reference_pin="GND"), pin("PWM", "signal_in", signal="pwm", reference_pin="GND")]
runs = {}

# ---- case01: 120 mm fan to a 4 in duct
c = json.loads((ROOT / "cases/case01/intake.json").read_text()); pid = project(c["objective"]); r = []
r.append(call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "fan120"}, {"part_id": "duct4in"}],
     "needs": {"fan120": ["fan_frame_size_mm", "fan_mount_hole_pitch_mm", "mount_hole_diameter_mm"], "duct4in": ["duct_inside_diameter_mm", "duct_outside_diameter_mm", "part_envelope_mm"]}}))
r.append(call("hs_record_readings", {"project_id": pid, "part_id": "fan120", "readings": [
    {"key": "fan_mount_hole_pitch_mm", "value": 105, "unit": "mm", "basis": "datasheet", "source": "Wikipedia Computer fan size table"},
    {"key": "fan_frame_size_mm", "value": [120, 120, 25], "unit": "mm", "basis": "assumed"}]}))
# The tool needs a hole pattern on both sides; a duct end has none. Tried as the tool allows: fan side with the duct
# opening as its aperture, and the second side left as the intake leaves it (no pattern).
r.append(call("hs_adapter_bracket", {"project_id": pid, "spec": {"form": "plate", "side_a": {"from_part": "fan120", "screw": {"value": "M4", "basis": "assumed"}, "aperture_mm": {"value": 101.6, "basis": "assumed"}}, "side_b": {"holes": [], "screw": "M4"}}}))
runs["case01"] = r

# ---- case02: three fans on a heatsink plate, one header
c = json.loads((ROOT / "cases/case02/intake.json").read_text()); pid = project(c["objective"]); r = []
r.append(call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "heatsink"}, {"part_id": "fan120_x2"}, {"part_id": "fan92"}],
     "needs": {"heatsink": ["mount_holes_mm", "mount_hole_diameter_mm", "part_envelope_mm", "hdr.connector_pitch_mm", "hdr.connector_pin_count", "hdr.port_pin_functions"],
               "fan120_x2": ["fan_mount_hole_pitch_mm", "mount_hole_diameter_mm", "pwr.fan_running_current_a", "pwr.fan_wire_pinout"],
               "fan92": ["fan_mount_hole_pitch_mm", "mount_hole_diameter_mm", "pwr.fan_running_current_a", "pwr.fan_wire_pinout"]}}))
# rail holes as a pattern from the measured numbers: rows 112.25 apart; along the card, hole to hole on the top bar
# is 318 - 2*3.875 = 310.25 and on the bottom bar 315 - 2*4.125 = 306.75, both bars flush at the rear end.
rail = [[3.875, 0.0], [314.125, 0.0], [4.125, 112.25], [310.875, 112.25]]
r.append(call("hs_record_readings", {"project_id": pid, "part_id": "heatsink", "readings": [
    {"key": "mount_holes_mm", "value": rail, "unit": "mm", "instrument": "caliper", "tolerance": 0.2}]}))
# The tool joins two patterns; this plate carries four (rails + three fans). Tried: rails to the first 120 mm fan only.
r.append(call("hs_adapter_bracket", {"project_id": pid, "spec": {"form": "plate", "side_a": {"from_part": "heatsink", "screw": "M2"},
     "side_b": {"holes": {"value": [[0, 0], [105, 0], [105, 105], [0, 105]], "basis": "datasheet"}, "screw": {"value": "M4", "basis": "assumed"}, "aperture_mm": {"value": 116, "basis": "datasheet"}},
     "offset_mm": [-95.0, 0.0], "bed_mm": {"value": [220, 220], "basis": "assumed"}}}))
hdr = [pin("P12V", "power_out", reference_pin="PGND", required="yes"), pin("PGND", "ground", required="yes"), pin("PTACH", "signal_in", signal="tach", reference_pin="PGND"), pin("PPWM", "signal_out", signal="pwm", reference_pin="PGND")]
ep = [{"endpoint_id": "header", "material_id": "card_header", "contract": {"manufacturer": "Gigabyte", "mpn": "RTX 5080 Gaming OC fan header", "pin_view": "pinout not established", "pins": hdr}}]
ws = []
for n in ("fanA", "fanB", "fanC"):
    ep.append({"endpoint_id": n, "material_id": "fan_" + n, "contract": {"manufacturer": "Noctua", "mpn": "NF-A12x25" if n != "fanB" else "NF-A9", "pin_view": "4-pin PWM fan plug", "pins": fan4()}})
    ws += [wire(n + "_v", ("header", "P12V"), (n, "V12")), wire(n + "_g", ("header", "PGND"), (n, "GND")), wire(n + "_t", (n, "TACH"), ("header", "PTACH")), wire(n + "_p", ("header", "PPWM"), (n, "PWM"))]
r.append(call("hs_harness_check", {"project_id": pid, "name": "gpu_fans", "specification": {"description": "three fans in parallel on one header, every fan's tach to the one tach pin", "endpoints": ep, "wires": ws}}))
runs["case02"] = r

# ---- case03: hub from a 6 mm D shaft to a hex socket
c = json.loads((ROOT / "cases/case03/intake.json").read_text()); pid = project(c["objective"]); r = []
r.append(call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "gearmotor", "parameters": {
        "motor_shaft_diameter_mm": {"value": 6.0, "unit": "mm", "basis": "datasheet", "source": "seller listing"},
        "motor_shaft_flat_thickness_mm": {"value": 5.4, "unit": "mm", "basis": "datasheet", "source": "outline drawing cited by builder"}}}, {"part_id": "omni_wheel"}],
     "needs": {"gearmotor": ["motor_shaft_diameter_mm", "motor_shaft_flat_thickness_mm", "shaft_length_mm", "part_envelope_mm"], "omni_wheel": ["hex_socket_across_flats_mm", "centre_hole_diameter_mm", "centre_hole_depth_mm", "hex_socket_depth_mm"]}}))
# A coaxial hub is not two hole patterns; the bracket tool has no form for it. Tried as an agent might: nothing to pass.
r.append(call("hs_adapter_bracket", {"project_id": pid, "spec": {"form": "hub", "side_a": {"shaft_mm": 6.0}, "side_b": {"hex_mm": 12.0}}}))
runs["case03"] = r

# ---- case04: two 40 mm fans in series on a server supply's fan connector
c = json.loads((ROOT / "cases/case04/intake.json").read_text()); pid = project(c["objective"]); r = []
r.append(call("hs_measurements_needed", {"project_id": pid, "parts": [{"part_id": "psu_1u"}, {"part_id": "fans_40mm_x2"}],
     "needs": {"psu_1u": ["enclosure_available_space_mm", "fanport.connector_pitch_mm", "fanport.connector_pin_count", "fanport.port_pin_functions", "fanport.power_source_capacity_a", "fanport.supply_voltage_range_v"],
               "fans_40mm_x2": ["fan_mount_hole_pitch_mm", "mount_hole_diameter_mm", "pwr.fan_running_current_a", "pwr.wire_conductor_diameter_mm"]}}))
sq = [[0, 0], [32, 0], [32, 32], [0, 32]]
# A spacer shares one hole pattern between both fans (through-bolts). Tried as two patterns at zero offset.
r.append(call("hs_adapter_bracket", {"project_id": pid, "spec": {"form": "plate", "side_a": {"holes": {"value": sq, "basis": "datasheet"}, "screw": {"value": "M3", "basis": "assumed"}, "aperture_mm": {"value": 37, "basis": "assumed"}},
     "side_b": {"holes": {"value": sq, "basis": "datasheet"}, "screw": {"value": "M3", "basis": "assumed"}}, "offset_mm": [0.0, 0.0], "thickness_mm": 10.0}}))
ep = [{"endpoint_id": "psu", "material_id": "psu_fan_connector", "contract": {"manufacturer": "Supermicro", "mpn": "1U supply fan connector", "pin_view": "pinout not established", "pins":
       [pin("P12V", "power_out", reference_pin="PGND", required="yes"), pin("PGND", "ground", required="yes"), pin("PTACH", "signal_in", signal="tach", reference_pin="PGND"), pin("PPWM", "signal_out", signal="pwm", reference_pin="PGND")]}}]
ws = []
for n in ("fan1", "fan2"):
    ep.append({"endpoint_id": n, "material_id": "fan_" + n, "contract": {"manufacturer": "Noctua", "mpn": "NF-A4x20 PWM", "pin_view": "4-pin PWM fan plug", "pins": fan4()}})
    ws += [wire(n + "_v", ("psu", "P12V"), (n, "V12")), wire(n + "_g", ("psu", "PGND"), (n, "GND")), wire(n + "_t", (n, "TACH"), ("psu", "PTACH")), wire(n + "_p", ("psu", "PPWM"), (n, "PWM"))]
r.append(call("hs_harness_check", {"project_id": pid, "name": "psu_fans", "specification": {"description": "two fans in parallel on the supply's fan connector, both tach lines to the one tach pin", "endpoints": ep, "wires": ws}}))
runs["case04"] = r
for cid, r in runs.items():
    (OUT / f"{cid}.json").write_text(json.dumps(r, indent=1, sort_keys=True, default=str))
    print("==", cid)
    for step in r: print("  ", step["tool"], "| ok", step["ok"], "|", str(step["summary"])[:150])
