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


def interface(gauges, note, pitch=None, fastener=None):
    result = dict(gauges=gauges, standard_mate={k: gauges[0][k] for k in
                  ("diameter_mm", "length_mm", "required_clearance_mm", "insertion_travel_mm")},
                  notes=note)
    if pitch is not None:
        result["pattern_pitch_mm"] = pitch
    if fastener is not None:
        result["fastener"] = fastener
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


def fan(size, pitch, opening, url, flange, drawing, actual_hole, hole_dia=4.3, pin_dia=3.5, attribution="ARCTIC mounting pattern and model dimensional drawing"):
    # Model the dimensioned front flange only; no rotor, rear flange or cable.
    shape = box(size, size, flange).cut(cylinder(opening, flange))
    origins = [[x, y, 0] for x in (-pitch/2, pitch/2) for y in (-pitch/2, pitch/2)]
    for o in origins:
        shape = shape.cut(cylinder(hole_dia, flange, o))
    record = generate(f"fan{size}", shape, url,
        dict(frame=size, pitch=pitch, hole_diameter=hole_dia, opening=opening,
             front_flange=flange, model_drawing_hole_diameter=actual_hole),
        dict(frame=0.3, pitch=0.3, hole_diameter=0.1, opening=0.3,
             front_flange="not specified in model drawing"),
        {f"fan{size}.mount_holes": interface(
            [gauge("hole", o, pin_dia, 2, 0.1) for o in origins],
            f"Four nominal front mounting holes; {pin_dia:g} mm axial clearance pins, not thread or through-frame proof.", pitch)},
        f"Front interface slice at z=0..{flange}, XY centred; only the front hole pattern is supported. "
        f"Conservative {hole_dia:g} mm hole from mounting pattern rather than larger model-drawing diameter. "
        "Square outline is a conservative envelope; rounded corners, rotor and rear frame omitted.",
        attribution)
    record["additional_source_urls"] = [drawing]
    return record


def main():
    registry = json.loads(DATA.read_text())
    donors = registry["donors"]
    extrusion_fastener = {
        "kind": "tapped",
        "thread": "M5",
        "evidence": "Creality Ender-3 official assembly instructions: uprights fixed with M5x45 screws into the extrusions' threaded end holes; the CAD bore (4 mm) is the thread's minor diameter, threads are not modelled",
    }
    extrusion_note = (
        "Ender-3 extrusion end bore, tapped M5 (CAD shows the 4 mm minor-diameter bore without threads). "
        "The 3 mm gauge is a placement pin only; the mate is an M5 screw (fastener: \"M5\")."
    )
    legacy = donors["printer-3d-broken"]["ender3-2020-profile"]
    legacy.update(source_type="published_cad", interfaces={
        "extrusion2020.center_bore": interface(
            [gauge("hole",[0,0,0],3,5,.2,axis=X,direction=X)],
            extrusion_note, fastener=copy.deepcopy(extrusion_fastener))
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
                   extrusion_note, fastener=copy.deepcopy(extrusion_fastener)) for i,z in enumerate((0,20))})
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
            "4 x M3 on 31 mm square; 2 mm tap-drill clearance pin checks placement only, not threaded fastener fit.",
            31, fastener={"kind": "tapped", "thread": "M3"}),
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
    for donor in ("printer-3d-broken","office-copier-laser","flatbed-scanner"):
        donors[donor] = {**donors.get(donor,{}),"stepper_linear":copy.deepcopy(motion)}
    donors["inkjet-printer"] = {
        **donors.get("inkjet-printer", {}),
        "stepper_linear": dict(variants=dict(rod8=copy.deepcopy(rod), bearing608=copy.deepcopy(bearing))),
    }
    rod3 = generate("rod3", cylinder(3, 30),
        "standard:ISO-286-2-3mm-h6",
        dict(diameter=3.0, reference_length=30),
        dict(diameter=[-0.006, 0], reference_length="30 mm reference segment, not donor length"),
        {"rod3.clearance_bore": interface([gauge("shaft", [0, 0, 0], 3.5, 5, 0.1, travel=30)],
            "Oversized 3.5 mm clearance sleeve gauge for 3 mm optical-drive guide shaft.")},
        "Z axis, 30 mm reference segment at z=0..30; actual free length and end seats must be measured.",
        "ISO 286-2 3 mm h6 smooth guide rod (common optical-drive sled rail)")
    donors["optical-drive"] = {
        **donors.get("optical-drive", {}),
        "stepper_linear": dict(variants=dict(rod3=rod3)),
    }

    fan40 = fan(40, 32.0, 37.5, "standard:axial-fan-40mm-32mm-pitch",
                3, "standard:axial-fan-40mm-32mm-pitch", 3.5,
                hole_dia=3.5, pin_dia=2.5, attribution="Standard 40 mm axial server fan mounting pattern (32 mm pitch)")
    fan60 = fan(60, 50.0, 57.0, "standard:axial-fan-60mm-50mm-pitch",
                4, "standard:axial-fan-60mm-50mm-pitch", 4.3,
                hole_dia=4.3, pin_dia=3.5, attribution="Standard 60 mm axial fan mounting pattern (50 mm pitch)")
    fans_std = dict(variants={
        "fan80":fan(80,71.5,76.3,"https://support.arctic.de/products/f8-pwm-pst-co/techdocs/80mm_fan-Mounting_hole_pattern.pdf",4,"https://support.arctic.de/products/f8-silent/techdocs/F8%20Series%20-%202D%20Drawing.PDF",4.4),
        "fan92":fan(92,82.5,88.4,"https://support.arctic.de/products/f9/techdocs/92mm_fan-Mounting_hole_pattern.pdf",4,"https://support.arctic.de/products/f9/techdocs/F9%20Series%20-%202D%20Drawing.PDF",4.33),
        "fan120":fan(120,105,116,"https://support.arctic.de/products/p12-pwm-pst/techdocs/120mm_fan-Mounting_hole_pattern.pdf",5,"https://support.arctic.de/products/p12/techdocs/P12%20Series%20-%202D%20Drawing.pdf",4.4)})
    fans_rack = dict(variants={"fan40": fan40, "fan60": fan60, **copy.deepcopy(fans_std["variants"])})
    donors["server-rack-fans"] = {**donors.get("server-rack-fans", {}), "cooling_blower": copy.deepcopy(fans_rack)}
    donors["office-copier-laser"] = {**donors.get("office-copier-laser", {}), "cooling_blower": copy.deepcopy(fans_rack)}
    donors["pc-power-supply"] = {**donors.get("pc-power-supply", {}), "cooling_fan_atx": copy.deepcopy(fans_std)}

    # Intel desktop power supply design guide (document 336521 rev 2.1a), Figure 13-1, rear face seen from outside:
    # 150 x 86 mm, four No. 6-32 UNC-2B holes. From the lower-left corner they sit at (6, 16), (6, 80), (144, 80) and
    # (120, 6): 138.0 between the top pair, 64.0 between the left pair, 114.0 from the left pair to the lower hole,
    # which is 6.0 above the bottom edge and 74.0 below the top pair. Here they are given from the face centre.
    atx_plate = box(150.0, 86.0, 3.0, 0)
    atx_holes = [[-69.0, -27.0, 0.0], [-69.0, 37.0, 0.0], [69.0, 37.0, 0.0], [45.0, -37.0, 0.0]]
    for o in atx_holes:
        atx_plate = atx_plate.cut(cylinder(2.8, 3.0, o))
    atx_rear = generate("atx_psu_rear", atx_plate,
        "https://cdrdv2-public.intel.com/336521/336521_Rev2p1a.pdf",
        dict(width=150.0, height=86.0, flange_thickness=3.0, tap_drill_envelope=2.8, thread_major="6-32 UNC"),
        dict(width="150 REF in the guide", height="86 REF in the guide", hole_position=0.5,
             flange_thickness="not in the guide; panel thickness of this gauge model only",
             tap_drill_envelope="nominal #6-32 UNC minor diameter"),
        {"atx_psu_rear.mount_6_32": interface(
            [gauge("hole", o, 2.0, 2.0, 0.1) for o in atx_holes],
            "4 x #6-32 UNC tapped rear ATX PSU mounting holes, seen from outside: three on the 138 x 64 mm corners and the fourth 24 mm in from the lower corner; 2.0 mm placement pins only.",
            fastener={"kind": "tapped", "thread": "6-32",
                      "evidence": "Intel ATX12V Power Supply Design Guide: 4 x #6-32 UNC tapped rear chassis mounting holes"})},
        "Rear mounting face slice z=0..3 seen from outside, XY centred on 150x86 mm face; IEC inlet, switch, and grill cutouts omitted.",
        "Intel desktop power supply design guide 336521 rev 2.1a, Figure 13-1 (ATX12V), hole positions read from the drawing")
    for atx_key in ("psu_atx_12v", "psu_atx_5v", "psu_atx_3v3"):
        donors["pc-power-supply"][atx_key] = dict(variants=dict(atx_psu_rear=copy.deepcopy(atx_rear)))

    # Mean Well LRS-350 24V PSU bottom mounting pattern (4 x M4 on 150 x 50 mm; datasheet already cited in junk_devices.json).
    mw_plate = box(215.0, 115.0, 3.0, 0)
    mw_holes = [[x, y, 0.0] for x in (-75.0, 75.0) for y in (-25.0, 25.0)]
    for o in mw_holes:
        mw_plate = mw_plate.cut(cylinder(3.3, 3.0, o))
    mw_lrs350 = generate("meanwell_lrs350", mw_plate,
        "https://www.meanwell.com/Upload/PDF/LRS-350/LRS-350-SPEC.PDF",
        dict(length=215.0, width=115.0, height_ref=30.0, pitch_x=150.0, pitch_y=50.0, tap_drill_envelope=3.3),
        dict(length=1.0, width=1.0, hole_position=0.3, tap_drill_envelope="nominal M4x0.7 tap drill; max 5 mm screw penetration"),
        {"meanwell_lrs350.bottom_mount_m4": interface(
            [gauge("hole", o, 2.5, 2.0, 0.1) for o in mw_holes],
            "4 x M4 tapped bottom mounting holes on 150 x 50 mm pattern; 2.5 mm placement pins only (limit screw penetration <= 5 mm).",
            fastener={"kind": "tapped", "thread": "M4",
                      "evidence": "Mean Well LRS-350 mechanical specification: 4 x M4 bottom mounting holes, max penetration 5 mm"})},
        "Bottom mounting plate slice z=0..3, XY centred on 215x115 mm footprint; terminals and top enclosure omitted.",
        "Mean Well LRS-350-SPEC mechanical drawing")
    donors["printer-3d-broken"]["psu_24v"] = dict(variants=dict(meanwell_lrs350=mw_lrs350))

    # 18650 cylindrical Li-ion cell, largest published maximum among common cells. IEC 61960 only names the size
    # (18 mm x 65 mm nominal); the maxima come from cell datasheets and differ by maker: LG INR18650MJ1 18.65 x 65.3,
    # Samsung INR18650-35E 18.55 x 65.25, LG INR18650M29 18.4 x 65.2, Samsung ICR18650-26J 18.4 x 65.0.
    cell18650 = generate("cell18650", cylinder(18.65, 65.3),
        "https://cdn.shopify.com/s/files/1/0721/2761/1190/files/LG-MJ1.pdf",
        dict(diameter_max=18.65, length_max=65.3),
        dict(diameter_max="largest maker maximum found (LG MJ1); other cells are 18.4 to 18.55 maximum",
             length_max="largest maker maximum found (LG MJ1); unprotected flat-top cells only"),
        {"cell18650.holder_bore": interface(
            [gauge("shaft", [0, 0, 0], 19.0, 10.0, 0.1, travel=65.3)],
            "19.0 mm clearance sleeve for an 18.65 mm maximum 18650 cell; does not verify spring contact force.")},
        "Z axis cylinder z=0..65.3; unprotected flat-top envelope only (protected cells are 68-70 mm long).",
        "Maximum envelope from maker datasheets (LG INR18650MJ1, Samsung INR18650-35E); IEC 61960 gives only the 18 x 65 size name")
    for bat_donor in ("laptop-battery-pack", "power-bank", "laptop"):
        donors[bat_donor] = {**donors.get(bat_donor, {}), "battery_cells": dict(variants=dict(cell18650=copy.deepcopy(cell18650)))}

    # TowerPro SG90 micro servo & MG996R standard servo mounting flanges.
    # Published SG90 sheets disagree on the case: 23 x 12.2 mm (Rapid) and 22.2 x 11.8 mm (TowerPro text sheet). The
    # model takes the middle and the tolerance covers both. No sheet found gives the flange or the hole pitch.
    sg90_body = box(22.6, 12.0, 16.0, -16.0).fuse(box(32.2, 12.0, 2.5, 0.0))
    sg90_holes = [[-13.75, 0.0, 0.0], [13.75, 0.0, 0.0]]
    for o in sg90_holes:
        sg90_body = sg90_body.cut(cylinder(2.2, 2.5, o))
    servo_sg90 = generate("servo_sg90", sg90_body,
        "https://static.rapidonline.com/pdf/37-1330t.pdf",
        dict(body_length=22.6, body_width=12.0, flange_length=32.2, flange_thickness=2.5, hole_pitch=27.5, hole_diameter=2.2),
        dict(body_length=0.5, body_width=0.3,
             flange_length="not in the published sheets found; measure the servo in hand",
             hole_pitch="not in the published sheets found; measure the servo in hand",
             hole_diameter="not in the published sheets found; measure the servo in hand"),
        {"servo_sg90.mount_holes": interface(
            [gauge("hole", o, 1.6, 2.0, 0.1, direction=[0, 0, -1], travel=5.0) for o in sg90_holes],
            "2 x 2.2 mm flange mounting holes on 27.5 mm pitch, a commonly quoted figure no published sheet confirmed; 1.6 mm clearance pins only.", 27.5)},
        "Flange sits at z=0..2.5, lower case extends z=-16..0; upper gearhead, output spline and horn omitted.",
        "Case size spans two published SG90 sheets (Rapid 23 x 12.2 mm, TowerPro text sheet 22.2 x 11.8 mm); flange and hole pitch unconfirmed")

    mg996r_body = box(40.7, 19.7, 27.0, -27.0).fuse(box(54.0, 20.0, 2.5, 0.0))
    mg996r_holes = [[x, y, 0.0] for x in (-24.75, 24.75) for y in (-5.0, 5.0)]
    for o in mg996r_holes:
        mg996r_body = mg996r_body.cut(cylinder(4.3, 2.5, o))
    servo_mg996r = generate("servo_mg996r", mg996r_body,
        "https://core-electronics.com.au/mg996r-metal-gear-servo-11-kg-cm.html",
        dict(body_length=40.7, body_width=19.7, flange_length=54.0, flange_thickness=2.5, pitch_x=49.5, pitch_y=10.0, hole_diameter=4.3),
        dict(body_length="40.7 on seller sheets, 40 in the maker's manual", body_width="19.7 on seller sheets, 19 in the maker's manual",
             flange_length="no dimensioned drawing found; measure the servo in hand",
             pitch_x="no dimensioned drawing found; measure the servo in hand",
             pitch_y="no dimensioned drawing found; measure the servo in hand",
             hole_diameter="no dimensioned drawing found; measure the servo in hand"),
        {"servo_mg996r.mount_holes": interface(
            [gauge("hole", o, 3.5, 2.0, 0.1, direction=[0, 0, -1], travel=5.0) for o in mg996r_holes],
            "4 x 4.3 mm standard-servo flange holes on a 49.5 x 10.0 mm pattern, commonly quoted figures no dimensioned drawing confirmed; 3.5 mm clearance pins only.")},
        "Flange sits at z=0..2.5, lower case extends z=-27..0; output spline, cable exit and rubber grommets omitted.",
        "Case size from seller sheets (40.7 x 19.7 mm); flange and hole pattern are commonly quoted figures, unconfirmed")
    donors["rc-models-servos"] = {
        **donors.get("rc-models-servos", {}),
        "servo_actuators": dict(variants=dict(servo_sg90=servo_sg90, servo_mg996r=servo_mg996r)),
    }

    # Mabuchi RS-550PC/VC outline drawing (Mabuchi catalogue): can 35.8 max (38.5 max over the flux ring), body 57.0,
    # 2 x M3x0.5 tapped holes 25.0 apart with a usable screw length of 4.0 max, boss 13.0 dia x 4.5, shaft 3.17 dia
    # ending 13.2 from the mounting surface.
    m550_shape = cylinder(35.8, 57.0, (0, 0, -57.0)).fuse(cylinder(13.0, 4.5), cylinder(3.175, 13.2))
    m550_holes = [[-12.5, 0.0, -3.0], [12.5, 0.0, -3.0]]
    for x, y, _ in m550_holes:
        m550_shape = m550_shape.cut(cylinder(2.5, 4.0, (x, y, -4.0)))
    motor550 = generate("motor550", m550_shape,
        "https://mikrocontroller.net/attachment/641472/Mabuchi_Motors_Complete.pdf",
        dict(body_od=35.8, body_od_over_flux_ring=38.5, body_length=57.0, mount_pcd=25.0, tap_drill_envelope=2.5, tap_depth=4.0,
             boss_diameter=13.0, boss_height=4.5, shaft_diameter=3.175, shaft_projection=13.2),
        dict(body_od="35.8 maximum on the drawing", body_od_over_flux_ring="38.5 maximum on the drawing; the model omits the ring",
             body_length=0.5, mount_pcd=0.2, shaft_diameter="3.17 on the drawing; tolerance not given there",
             tap_depth="usable screw length 4.0 maximum from the mounting surface",
             tap_drill_envelope="nominal M3x0.5 tap drill"),
        {"motor550.face_mount_m3": interface(
            [gauge("hole", o, 2.0, 3.0, 0.1, direction=[0, 0, -1], travel=20.0) for o in m550_holes],
            "2 x M3 tapped front mounting holes on 25.0 mm PCD; 2.0 mm placement pins only.",
            25.0, fastener={"kind": "tapped", "thread": "M3",
                            "evidence": "Mabuchi RS-550PC/VC outline drawing: ISO M3.0x0.5 tapped hole, 2 places, 25.0 apart, usable screw length 4.0 max"}),
         "motor550.shaft_3p175mm": interface(
            [gauge("shaft", [0, 0, 5.0], 3.6, 5.0, 0.1, travel=13.2)],
            "3.175 mm (1/8 in) motor shaft; 3.6 mm clearance bore only, not a press-fit pinion claim.")},
        "XY mounting face z=0, motor can -Z, shaft +Z; flux ring, rear terminals, and cooling vents omitted.",
        "Mabuchi RS-550PC/VC outline drawing in the Mabuchi catalogue; other 550-size motors differ")
    donors["cordless-drill-dead-battery"] = {
        **donors.get("cordless-drill-dead-battery", {}),
        "brushed_gearmotor_tool": dict(variants=dict(motor550=copy.deepcopy(motor550))),
    }
    donors["rc-models-servos"]["drive_motors"] = dict(variants=dict(motor550=copy.deepcopy(motor550)))
    donors["rc-toy-car"] = {
        **donors.get("rc-toy-car", {}),
        "drive_motors": dict(variants=dict(motor550=copy.deepcopy(motor550))),
    }

    # TS 35 x 7.5 slotted DIN rail, back web only (100 mm reference segment). Thickness 1 mm from Weidmueller's
    # TS 35X7.5 sheet; 27 mm web from AutomationDirect's rail drawing; 6.3 mm slots on 25 mm pitch from McMaster's
    # 35 x 7.5 slotted rail. IEC 60715 itself was not read (paywalled). Slots are modelled as round holes of the slot
    # width, which is what a screw sees across the rail; slot length is not modelled.
    din_shape = box(27.0, 100.0, 1.0, 0.0)
    din_holes = [[0.0, y, 0.0] for y in (-37.5, -12.5, 12.5, 37.5)]
    for o in din_holes:
        din_shape = din_shape.cut(cylinder(6.3, 1.0, o))
    din_ts35 = generate("din_ts35", din_shape,
        "https://www.mouser.com/datasheet/3/864/1/8000006721_TS35X7.5_ST_KTB3526_HOR_en.pdf",
        dict(web_width=27.0, overall_width_ref=35.0, height_ref=7.5, web_thickness=1.0,
             reference_length=100.0, hole_pitch=25.0, hole_diameter=6.3),
        dict(web_width="one maker's drawing (AutomationDirect); measure the rail in hand",
             web_thickness="1 mm on the 7.5 mm deep rail (1.5 mm and more belong to deeper rails)",
             hole_pitch="slot pitch of one supplier's rail (McMaster); unslotted and 15 mm pitch rails exist",
             hole_diameter="slot width; slot length not modelled"),
        {"din_ts35.mount_holes": interface(
            [gauge("hole", o, 5.0, 1.0, 0.1, travel=4.0) for o in din_holes],
            "4 x 6.3 mm wide slots on 25 mm pitch in the back web of a slotted TS 35 x 7.5 rail; 5.0 mm clearance pins only.", 25.0)},
        "Back mounting web slice z=0..1.0, 100 mm reference length along Y; side clip flanges omitted (panel-mount holes only).",
        "TS 35 x 7.5 slotted DIN rail back web from supplier sheets (Weidmueller, AutomationDirect, McMaster); IEC 60715 not read")
    donors["industrial-surplus-plc-vfd"] = {
        **donors.get("industrial-surplus-plc-vfd", {}),
        "industrial_controller_surplus": dict(variants=dict(din_ts35=din_ts35)),
    }

    # No model-specific slot width or internal chassis dimensions in the public
    # APC installation drawing; a rack standard is not evidence of those holes.
    donors["ups-dead-battery"] = {"ups_enclosure_inverter":{
        "hold_reason":"UPS model and dimensioned mating features (slot size, chassis wall/internal mounts) not established",
        "candidate_source_url":"https://www.adeptpower.co.uk/storage/series_download/APC%20Smart-UPS%20Technical%20.pdf",
        "variants":{}}}
    DATA.write_text(json.dumps(registry,indent=2)+"\n")


if __name__ == "__main__":
    main()

