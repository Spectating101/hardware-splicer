"""Generate original, nominal axial-gauge references from published dimensions.

Run with the HS CadQuery interpreter. Only the local STEP models are generated;
the Creality references remain hash-pinned remote files, never vendored.
"""
import copy
import hashlib
import json
from pathlib import Path
import re

import cadquery as cq

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src/hardware_splicer/data/donor_geometry.json"
MODELS = DATA.parent / "donor_geometry"
MODELS.mkdir(exist_ok=True)
FRAME = "donor_native_mm"
Z = [0, 0, 1]
X = [1, 0, 0]


def gauge(kind, origin, diameter, length, clearance, direction=Z, axis=Z, travel=None):
    return dict(kind=kind, frame=FRAME, origin_mm=origin, axis=axis,
                diameter_mm=diameter, length_mm=length, required_clearance_mm=clearance,
                insertion_direction=direction, insertion_travel_mm=length if travel is None else travel)


def interface(gauges, note, pitch=None):
    result = dict(gauges=gauges, standard_mate={k: gauges[0][k] for k in
                  ("diameter_mm", "length_mm", "required_clearance_mm", "insertion_travel_mm")},
                  notes=note)
    if pitch is not None:
        result["pattern_pitch_mm"] = pitch
    return result


def cylinder(diameter, length, origin=(0, 0, 0)):
    return cq.Solid.makeCylinder(diameter / 2, length, cq.Vector(*origin))


def box(width, depth, height, z=0):
    return cq.Workplane("XY").box(width, depth, height, centered=(True, True, False)).val().translate((0, 0, z))


def ring(od, bore, length):
    return cylinder(od, length).cut(cylinder(bore, length))


def generate(key, shape, url, dimensions, tolerances, interfaces, notes, attribution):
    path = MODELS / (key + ".step")
    shape = shape.clean()
    assert len(shape.Solids()) == 1 and shape.isValid(), key
    cq.exporters.export(shape, str(path))
    # Normalize only the STEP header timestamp; the exported B-rep is untouched.
    data = path.read_bytes()
    data = re.sub(rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", b"2026-12-17T00:00:00", data, count=1)
    path.write_bytes(data)
    return dict(source_type="generated", source_url=url, licence="MIT",
                attribution=attribution + "; original HS parametric gauge model, no supplier CAD copied",
                sha256=hashlib.sha256(data).hexdigest(), units="mm", format="step",
                local_path=path.name, dimensions_mm=dimensions, tolerances_mm=tolerances,
                frame_notes=notes, interfaces=interfaces)


def fan(size, pitch, opening, url, flange, drawing, actual_hole):
    # Model the dimensioned front flange only; no rotor, rear flange or cable.
    shape = box(size, size, flange).cut(cylinder(opening, flange))
    origins = [[x, y, 0] for x in (-pitch/2, pitch/2) for y in (-pitch/2, pitch/2)]
    for o in origins:
        shape = shape.cut(cylinder(4.3, flange, o))
    record = generate(f"fan{size}", shape, url,
        dict(frame=size, pitch=pitch, hole_diameter=4.3, opening=opening,
             front_flange=flange, model_drawing_hole_diameter=actual_hole),
        dict(frame=0.3, pitch=0.3, hole_diameter=0.1, opening=0.3,
             front_flange="not specified in model drawing"),
        {f"fan{size}.mount_holes": interface(
            [gauge("hole", o, 3.5, 2, 0.1) for o in origins],
            "Four nominal front mounting holes; 3.5 mm axial clearance pins, not thread or through-frame proof.", pitch)},
        f"Front interface slice at z=0..{flange}, XY centred; only the front hole pattern is supported. "
        "Conservative 4.3 mm hole from mounting pattern rather than larger model-drawing diameter. "
        "Square outline is a conservative envelope; rounded corners, rotor and rear frame omitted.",
        "ARCTIC mounting pattern and model dimensional drawing")
    record["additional_source_urls"] = [drawing]
    return record


def main():
    registry = json.loads(DATA.read_text())
    donors = registry["donors"]
    legacy = donors["printer-3d-broken"]["ender3-2020-profile"]
    legacy.update(source_type="published_cad", interfaces={
        "extrusion2020.center_bore": interface(
            [gauge("hole",[0,0,0],3,5,.2,axis=X,direction=X)],
            "Ender-3 actual CAD bore diameter 4 mm (not generic 4.2 mm). Axial 3 mm clearance pin, not an M5 tap.")
    })
    e20 = copy.deepcopy(legacy)
    e20.pop("provides", None)
    e40 = copy.deepcopy(e20)
    e40.update(source_url=e20["source_url"].replace("2020%20profile.step","2040%20profile.step"),
               sha256="af4ef5730cbd25dd275a5298521ea7f6a512c112d41a38be6e687e6a3a86af44",
               frame_notes="Native STEP +X length 330 mm, y=-10..10, z=-10..30. Bore axes y=0, z=0 and 20. "
                           "Original Ender-3 CAD, not an inspected donor.",
               interfaces={f"extrusion2040.center_bore_{i+1}": interface(
                   [gauge("hole",[325,0,z],3,5,.2,axis=X,direction=[-1,0,0])],
                   "Ender-3 actual CAD 4 mm axial bore; 3 mm clearance pin.") for i,z in enumerate((0,20))})
    donors["printer-3d-broken"]["aluminum_frame"] = {"variants":{"extrusion2020":e20,"extrusion2040":e40}}

    # The threaded mounting holes are represented as conservative minor/tap-drill
    # envelopes. No helical thread, actual screw engagement, or torque claim.
    motor = box(42.3,42.3,34,-34).fuse(cylinder(22,2),cylinder(5,24))
    origins = [[x,y,-3] for x in (-15.5,15.5) for y in (-15.5,15.5)]
    for x,y,_ in origins:
        motor = motor.cut(cylinder(2.5,4.5,(x,y,-4.5)))
    nema = generate("nema17",motor,
        "https://www.hta3d.com/en/nema-17-stepper-motor-17hs3401-42hs34-42-34-5mm-d-shaft",
        dict(body_width_max=42.3,body_length=34,mount_pitch=31,thread_major=3,
             tap_drill_envelope=2.5,tap_depth=4.5,boss_diameter=22,boss_height=2,shaft_diameter=5,shaft_projection=24),
        dict(body_width="42.3 maximum",body_length="not published",mount_pitch=.1,thread_major="M3",
             tap_drill_envelope="nominal conservative M3x0.5 tap drill; actual thread not modelled",
             tap_depth="4.5 minimum in Bholanath NEMA 17 drawing; verify actual model",
             boss_diameter="nominal",boss_height="approximate",shaft_diameter="nominal",shaft_projection=.5),
        {"nema17.face_mount_m3":interface(
            [gauge("hole",o,2,3,.1,direction=[0,0,-1],travel=30) for o in origins],
            "4 x M3 on 31 mm square; 2 mm tap-drill clearance pin checks placement only, not threaded fastener fit.",31),
         "nema17.shaft_5mm":interface([gauge("shaft",[0,0,4],5.5,5,.1,travel=24)],
            "Round 5 mm shaft maximum envelope; 5.5 mm clearance bore, not a precision coupling.")},
        "XY mounting face z=0, body -Z, shaft +Z. D-flat omitted conservatively. Model-specific 34 mm body; "
        "cables, rear shaft, thread helix and internals omitted; gauge claim only.",
        "HTA3D 17HS3401 drawing; Bholanath NEMA 17 drawing (https://bholanath.in/shop/certificates-files/BholanathStepperMotors-ProductManual-1.pdf?180918=)")
    rod = generate("rod8",cylinder(8,30),
        "https://www.caxtool.com/linear-shaft-smooth-rod-8mm",
        dict(diameter=8,reference_length=30),dict(diameter=[-.009,0],reference_length="30 mm reference segment, not donor length"),
        {"rod8.clearance_bore":interface([gauge("shaft",[0,0,0],8.5,5,.1,travel=30)],
            "Oversized 8.5 mm clearance sleeve gauge; does not certify nominal 8 mm LM8UU running fit.")},
        "Z axis, 30 mm reference segment at z=0..30; actual free length/ends must be measured.",
        "Caxtool 8 mm h6 shaft, ISO 286-2 tolerance")
    bearing = generate("bearing608",ring(22,8,7),
        "https://www.skf.com/hr/products/rolling-bearings/ball-bearings/deep-groove-ball-bearings/productid-608",
        dict(outer_diameter=22,bore=8,width=7),
        dict(outer_diameter="normal tolerance per bearing class; verify actual",bore="normal tolerance per bearing class; verify actual",width="normal tolerance per bearing class; verify actual"),
        {"bearing608.bore_8mm":interface([gauge("hole",[0,0,0],7.5,5,.1)],
            "7.5 mm clearance pin only; nominal 8 mm bearing fit needs separate tolerance evidence.")},
        "Conservative annular envelope along +Z, z=0..7; rolling elements and chamfers not represented.",
        "SKF 608 dimensional record (ISO 15 boundary dimensions)")
    lm = generate("lm8uu",ring(15,8,24),
        "https://e-shop.exvalos.cz/files/external/product_documents/13LM%205%20UU%20TKH/CS/Rozmery_pouzder_LM_THK.pdf",
        dict(outer_diameter=15,bore=8,length=24),
        dict(outer_diameter=[-.011,0],bore=[-.006,0],length=[-.2,0]),
        {"lm8uu.bore_8mm":interface([gauge("hole",[0,0,0],7.5,5,.1)],
            "7.5 mm clearance pin in nominal inscribed bore; ball/rod contact is not certified.")},
        "Conservative annulus along +Z, z=0..24; seals, ball race and grooves omitted.",
        "THK Model LM, page A4-44, precision grade")
    pulley = generate("gt2_idler20",ring(18,5,8.5),
        "https://www.handsontec.com/dataspecs/linear%20motion/GT2-pulley.pdf",
        dict(flange_diameter=18,bore=5,width=8.5,teeth=20,pitch=2,belt_section=6.5),
        dict(flange_diameter="not published",bore="not published",width="not published",belt_section="not published",pitch="nominal"),
        {"gt2_idler20.bore_5mm":interface([gauge("hole",[0,0,0],4.5,5,.1)],
            "4.5 mm clearance pin; 5 mm nominal axle or GT2 tooth engagement not certified.")},
        "Axial conservative flange envelope z=0..8.5; teeth and rolling bearings omitted; bore only.",
        "HandsOn Technology GT2 20T idler dimension drawing, page 2")
    drive = generate("gt2_pulley20",ring(16,5,16),
        "https://www.hta3d.com/en/powge-gt2-20t-drive-pulley-for-6-mm-belt-5-mm-bore",
        dict(flange_diameter=16,bore=5,width=16,teeth=20,pitch=2,tooth_width=7,tooth_od=12.22),
        dict(flange_diameter="not published",bore="not published",width="not published",
             tooth_width="not published",tooth_od="not published",pitch="nominal"),
        {"gt2_pulley20.bore_5mm":interface([gauge("hole",[0,0,0],4.5,5,.1)],
            "4.5 mm clearance pin only; belt tooth engagement and set screw unverified.")},
        "Conservative annular envelope along +Z, z=0..16; teeth and set screw omitted; bore only.",
        "HTA3D POWGE GT2 20T drive pulley dimensional drawing")
    motion = dict(variants=dict(nema17=nema,rod8=rod,bearing608=bearing,lm8uu=lm,gt2_idler20=pulley,gt2_pulley20=drive))
    for donor in ("printer-3d-broken","office-copier-laser"):
        donors[donor] = {**donors.get(donor,{}),"stepper_linear":copy.deepcopy(motion)}
    fans = dict(variants={
        "fan80":fan(80,71.5,76.3,"https://support.arctic.de/products/f8-pwm-pst-co/techdocs/80mm_fan-Mounting_hole_pattern.pdf",4,"https://support.arctic.de/products/f8-silent/techdocs/F8%20Series%20-%202D%20Drawing.PDF",4.4),
        "fan92":fan(92,82.5,88.4,"https://support.arctic.de/products/f9/techdocs/92mm_fan-Mounting_hole_pattern.pdf",4,"https://support.arctic.de/products/f9/techdocs/F9%20Series%20-%202D%20Drawing.PDF",4.33),
        "fan120":fan(120,105,116,"https://support.arctic.de/products/p12-pwm-pst/techdocs/120mm_fan-Mounting_hole_pattern.pdf",5,"https://support.arctic.de/products/p12/techdocs/P12%20Series%20-%202D%20Drawing.pdf",4.4)})
    for donor,key in (("server-rack-fans","cooling_blower"),("pc-power-supply","cooling_fan_atx")):
        donors[donor] = {**donors.get(donor,{}),key:copy.deepcopy(fans)}
    # No model-specific slot width or internal chassis dimensions in the public
    # APC installation drawing; a rack standard is not evidence of those holes.
    donors["ups-dead-battery"] = {"ups_enclosure_inverter":{
        "hold_reason":"UPS model and dimensioned mating features (slot size, chassis wall/internal mounts) not established",
        "candidate_source_url":"https://www.adeptpower.co.uk/storage/series_download/APC%20Smart-UPS%20Technical%20.pdf",
        "variants":{}}}
    DATA.write_text(json.dumps(registry,indent=2)+"\n")


if __name__ == "__main__":
    main()

