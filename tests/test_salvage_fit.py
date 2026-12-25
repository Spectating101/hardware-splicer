"""Independent synthetic axial fixtures, not the SO100/SO101 experiment parts."""
import json
import subprocess
from pathlib import Path

import pytest

from hardware_splicer import salvage_fit as sf


@pytest.fixture(scope="module")
def geometry(tmp_path_factory):
    cad = sf.mesh2cad.cad_python()
    if cad is None:
        pytest.skip("native CAD interpreter not configured")
    root = tmp_path_factory.mktemp("salvage-geometry")
    script = '''import cadquery as cq
from pathlib import Path
import sys
p=Path(sys.argv[1])
# Rectangular guide bushing with a square aperture; cylindrical mating pin.
body=cq.Workplane('XY').box(12,12,5,centered=(True,True,False))
void=cq.Workplane('XY').box(6,6,5,centered=(True,True,False))
bushing=body.cut(void)
cq.exporters.export(bushing,str(p/'bushing.step'))
cq.exporters.export(bushing,str(p/'bushing.stl'))
# A transverse solid obstruction lies only in the approach to the seat.
blocked=bushing.union(cq.Workplane('XY').box(12,12,1,centered=(True,True,False)).translate((0,0,-1)))
cq.exporters.export(blocked,str(p/'blocked.step'))
# Sealed internal cavity: a pin "starting" inside it never crosses the walls.
sealed=cq.Workplane('XY').box(12,12,20,centered=(True,True,False)).cut(
    cq.Workplane('XY').box(6,6,10,centered=(True,True,False)).translate((0,0,5)))
cq.exporters.export(sealed,str(p/'sealed.step'))
# Shaft with square cross-section, entirely within the declared mating bore.
cq.exporters.export(cq.Workplane('XY').box(3,3,5,centered=(True,True,False)),str(p/'shaft.step'))
'''
    subprocess.run([str(cad), '-c', script, str(root)], check=True, timeout=30)
    return root


def interface(**updates):
    return dict(kind='hole', frame='donor_native_mm', origin_mm=[0,0,0], axis=[0,0,1],
                diameter_mm=4, length_mm=5, required_clearance_mm=.2,
                insertion_direction=[0,0,1], insertion_travel_mm=5, **updates)


def test_real_kernels_clear_new_guide_bushing(geometry):
    result = sf.check_fit(geometry/'bushing.step', interface())
    assert result['status'] == 'pass', result
    assert result['seated_clearance_mm'] == pytest.approx(1, abs=.01)
    assert result['registration']['transform'] == 'identity'
    assert all(row['cad_mm3'] == row['mesh_mm3'] == 0 for row in result['checks'])


def test_real_kernels_intermediate_interference(geometry):
    result = sf.check_fit(geometry/'blocked.step', interface())
    assert result['status'] == 'fail', result
    assert result['checks'][0]['cad_mm3'] == pytest.approx(0, abs=1e-6)
    assert result['checks'][2]['cad_mm3'] > 1
    assert result['checks'][2]['mesh_mm3'] > 1


def test_insertion_starting_inside_a_sealed_cavity_holds(geometry):
    # Sweep z 5..12 lies wholly inside the cavity (z 5..15); it must not pass.
    spec = interface(); spec.update(origin_mm=[0,0,9], length_mm=3, insertion_travel_mm=4)
    result = sf.check_fit(geometry/'sealed.step', spec)
    assert result['status'] == 'hold', result
    assert 'outside the donor' in result['reason']


def test_kernel_disagreement_and_subthreshold_overlap_hold():
    assert sf._classify([dict(cad_mm3=0, mesh_mm3=441)], True, True)[0] == 'hold'
    assert sf._classify([dict(cad_mm3=0, mesh_mm3=None)], True, True)[0] == 'hold'
    assert sf._classify([dict(cad_mm3=.001, mesh_mm3=.001)], True, True)[0] == 'hold'
    assert sf._classify([dict(cad_mm3=0, mesh_mm3=0)], True, False)[0] == 'hold'


def test_missing_or_malformed_evidence_holds(tmp_path):
    (tmp_path/'machine.json').write_text('{}')
    bom=[dict(origin='salvaged', part_number='RAIL', part='linear rail', donor='copier')]
    cat={'devices':[{'id':'copier'}]}
    failures=sf.check_salvaged_geometry(tmp_path,bom,cat)
    assert len(failures)==1 and 'HOLD' in failures[0]
    assert sf.check_fit(tmp_path/'missing.step', interface())['status']=='hold'
    (tmp_path/'machine.json').write_text(json.dumps({'salvage_interfaces':{'RAIL':[{'part_key':'missing'}]}}))
    assert 'HOLD' in sf.check_salvaged_geometry(tmp_path,bom,cat)[0]
    (tmp_path/'machine.json').write_text('{}')
    assert not sf.check_salvaged_geometry(tmp_path,[dict(origin='salvaged',part='USB controller')],cat)


def test_donor_kind_marks_neutrally_worded_line_mechanical(tmp_path):
    (tmp_path/'machine.json').write_text('{}')
    cat={'devices':[{'id':'printer','provides':[{'key':'frame','kind':'structure'}]}]}
    bom=[dict(origin='salvaged', part_number='X1', part='Donor assembly A', donor='printer', provides='frame')]
    failures=sf.check_salvaged_geometry(tmp_path,bom,cat)
    assert len(failures)==1 and 'HOLD' in failures[0]


def test_male_shaft(geometry):
    spec=interface(); spec.update(kind='shaft',diameter_mm=6)
    result=sf.check_fit(geometry/'shaft.step',spec)
    assert result['status']=='pass',result


def test_unmatched_declaration_and_nonfinite_overlap_hold(tmp_path):
    (tmp_path/'machine.json').write_text('{"salvage_interfaces":{"TYPO":[]}}')
    assert 'no matching' in sf.check_salvaged_geometry(tmp_path, [], {'devices':[]})[0]
    assert sf._classify([dict(cad_mm3=0, mesh_mm3=float('nan'))], True, True)[0] == 'hold'


def test_reference_hash_mismatch(tmp_path, monkeypatch):
    import io
    monkeypatch.setenv("HARDWARE_SPLICER_GEOMETRY_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(sf, 'urlopen', lambda *a, **k: io.BytesIO(b'tampered'))
    record = dict(units='mm', frame_notes='native frame', licence='GPL-3.0',
                  sha256='0'*64, source_url='https://example.com/part.step')
    with pytest.raises(ValueError, match='hash mismatch'):
        sf._geometry_for(record,tmp_path/'donor.step')
    assert not (tmp_path/'donor.step').exists()


def test_a_fetched_reference_is_reused_only_while_its_hash_holds(tmp_path, monkeypatch):
    import hashlib
    import io
    body = b"ISO-10303-21; pinned donor"
    digest = hashlib.sha256(body).hexdigest()
    monkeypatch.setenv("HARDWARE_SPLICER_GEOMETRY_CACHE", str(tmp_path / "cache"))
    fetches = []
    monkeypatch.setattr(sf, "urlopen", lambda *a, **k: fetches.append(a) or io.BytesIO(body))
    record = dict(units="mm", frame_notes="native frame", licence="GPL-3.0", sha256=digest,
                  source_url="https://example.com/part.step")
    assert sf._geometry_for(record, tmp_path / "a.step").read_bytes() == body and len(fetches) == 1
    assert sf._geometry_for(record, tmp_path / "b.step").read_bytes() == body and len(fetches) == 1
    (tmp_path / "cache" / digest).write_bytes(b"tampered")  # a changed cache copy is not trusted
    assert sf._geometry_for(record, tmp_path / "c.step").read_bytes() == body and len(fetches) == 2


def test_a_busy_server_is_asked_again_and_a_refusal_is_not(tmp_path, monkeypatch):
    import hashlib
    import io
    from urllib.error import HTTPError

    body = b"ISO-10303-21; pinned donor"
    record = dict(units="mm", frame_notes="native frame", licence="GPL-3.0", sha256=hashlib.sha256(body).hexdigest(), source_url="https://example.com/part.step")
    monkeypatch.setenv("HARDWARE_SPLICER_GEOMETRY_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(sf, "RETRY_AFTER_S", (0, 0))
    asked = []

    def server(*codes):
        left = list(codes)
        asked.clear()

        def urlopen(url, timeout):
            asked.append(url)
            if left:
                raise HTTPError(url, left.pop(0), "no", {}, None)
            return io.BytesIO(body)
        monkeypatch.setattr(sf, "urlopen", urlopen)
    server(404)
    with pytest.raises(OSError):
        sf._geometry_for(record, tmp_path / "a.step")
    assert len(asked) == 1
    server(503, 503, 503)
    with pytest.raises(OSError):
        sf._geometry_for(record, tmp_path / "a.step")
    assert len(asked) == 3
    server(503, 429)
    assert sf._geometry_for(record, tmp_path / "a.step").read_bytes() == body and len(asked) == 3


def test_mesh2cad_native_frame_roundtrip(geometry):
    if sf.mesh2cad.mesh2cad_bin() is None:
        pytest.skip("mesh2cad not configured")
    result = sf.check_fit(geometry/'bushing.stl', interface())
    assert result['status'] == 'pass', result
    assert result['registration']['basis'] == 'original STL vs reconstructed STEP'
    assert result['registration']['sampled_surface_max_error_mm'] < .1


def test_native_disagreement_propagates_to_hold(geometry):
    # Inject the measured disagreement pattern from earlier experiments at the
    # mesh kernel boundary while retaining the actual CAD calculation.
    code = '''
import json,sys
from hardware_splicer import salvage_fit as sf, scene_fit
scene_fit._overlap_volume = lambda a,b: 441.0
print(json.dumps(sf._native(sys.argv[1],sys.argv[1],sf._spec(json.loads(sys.argv[2])))))
'''
    run = subprocess.run([str(sf.mesh2cad.cad_python()),'-c',code,str(geometry/'bushing.step'),json.dumps(interface())],
                         capture_output=True,text=True,check=True,timeout=30)
    result=json.loads(run.stdout.splitlines()[-1])
    assert result['status']=='hold',result
    assert result['checks'][0]['cad_mm3']==0 and result['checks'][0]['mesh_mm3']==441


def _catalogue_cases():
    """Exercise each distinct geometry/interface once; verify all aliases exactly."""
    records = json.loads(sf.DATA.read_text())["donors"]
    seen = {}
    for donor, groups in records.items():
        for key, group in groups.items():
            for variant, record in group.get("variants", {None: group}).items():
                for name, standard in record.get("interfaces", {}).items():
                    declaration = dict(part_key=key, interface=name, mate=standard["standard_mate"])
                    if variant is not None:
                        declaration["variant"] = variant
                    resolved, specs = sf.resolve_interface(records, donor, declaration)
                    assert resolved == record and specs == standard["gauges"]
                    signature = (record["sha256"], name)
                    if signature in seen:
                        assert {k:v for k,v in seen[signature][3].items() if k != "provides"} == {k:v for k,v in record.items() if k != "provides"}
                    else:
                        seen[signature] = (donor, key, declaration, record)
    return list(seen.values())


@pytest.mark.parametrize("donor,key,declaration,record", _catalogue_cases(),
                         ids=[case[2]["interface"] for case in _catalogue_cases()])
def test_registered_standard_interfaces(donor, key, declaration, record, tmp_path):
    if sf.mesh2cad.cad_python() is None:
        pytest.skip("native CAD interpreter not configured")
    if record.get("source_type") != "generated":
        # The maker's file is GPL-3.0 and is not copied into this repository. Without it there is nothing to measure; a file with another hash is still a failure.
        try:
            sf._geometry_for(record, tmp_path / "donor.step")
        except OSError as exc:
            pytest.skip(f"the maker's server does not give the file now ({exc})")
    records = json.loads(sf.DATA.read_text())["donors"]
    result = sf.check_catalogue_fit(records, donor, declaration)
    assert result["status"] == "pass", result


@pytest.mark.parametrize("donor,key,name,diameter", [
    ("printer-3d-broken", "stepper_linear", "gt2_idler20.bore_5mm", 6),
    ("printer-3d-broken", "stepper_linear", "nema17.face_mount_m3", 4),
    ("office-copier-laser", "stepper_linear", "rod8.clearance_bore", 7),
])
def test_wrong_registered_mates_fail(donor, key, name, diameter):
    if sf.mesh2cad.cad_python() is None:
        pytest.skip("native CAD interpreter not configured")
    records = json.loads(sf.DATA.read_text())["donors"]
    declaration = dict(part_key=key, interface=name, mate={"diameter_mm": diameter})
    result = sf.check_catalogue_fit(records, donor, declaration)
    assert result["status"] == "fail", result


def test_named_resolution_fails_closed_and_bom_hook_uses_it(tmp_path, monkeypatch):
    records = json.loads(sf.DATA.read_text())["donors"]
    donor = "printer-3d-broken"
    declaration = dict(part_key="stepper_linear", interface="nema17.face_mount_m3",
                       mate={"diameter_mm": 2})
    record, specs = sf.resolve_interface(records, donor, declaration, provides="stepper_linear")
    assert len(specs) == 4
    assert {(s["origin_mm"][0],s["origin_mm"][1]) for s in specs} == {
        (-15.5,-15.5),(-15.5,15.5),(15.5,-15.5),(15.5,15.5)}
    assert sf.check_catalogue_fit(records, donor, {**declaration, "interface": "fan120.mount_holes"})["status"] == "hold"
    assert sf.check_catalogue_fit(records, donor, {**declaration, "origin_mm": [0,0,0]})["status"] == "hold"
    assert sf.check_catalogue_fit(records, donor, {**declaration, "mate": {"diameter_mm": 2, "axis":[1,0,0]}})["status"] == "hold"
    assert sf.check_catalogue_fit(records, donor, declaration, provides="aluminum_frame")["status"] == "hold"
    assert sf.check_catalogue_fit(records, "ups-dead-battery", {
        "part_key":"ups_enclosure_inverter","interface":"ups.mount","mate":{"diameter_mm":3}})["status"] == "hold"
    assert sf.check_catalogue_fit(records, donor, {**declaration, "interface": None})["status"] == "hold"
    assert sf.check_catalogue_fit(records, donor, {**declaration, "mate": {"diameter_mm":2,"length_mm":4}})["status"] == "hold"
    explicit = {**specs[0], "part_key":"stepper_linear", "variant":"nema17"}
    assert sf.resolve_interface(records, donor, explicit)[1] == [explicit]
    assert sf.check_catalogue_fit(records, donor, {**explicit, "origin_mm":[0,0,0]})["status"] == "hold"
    called = []
    def fit(path, spec):
        called.append(spec)
        return {"status":"pass","reason":"test double"}
    monkeypatch.setattr(sf, "check_fit", fit)
    cat = {"devices":[{"id": donor,"provides":[{"key":"stepper_linear","kind":"motion"}]}]}
    bom = [{"origin":"salvaged","part_number":"MOTOR","donor":donor,"provides":"stepper_linear"},
           {"origin":"new","part_number":"MOTOR-PLATE"}]
    good = {**declaration, "mates_with": "MOTOR-PLATE", "fastener": "M3"}
    # the face mount is a tapped M3 feature: the 2 mm gauge only places it, so the screw must be named and supplied
    for decl, needle in (({**good, "fastener": None}, 'fastener: "M3"'), ({**good, "fastener": "M4"}, "'M4'"),
                         (good, "no BOM line supplies the M3 screws")):
        (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[decl]}}))
        out = sf.check_salvaged_geometry(tmp_path,bom,cat)
        assert len(out) == 1 and needle in out[0], out
    assert called == []
    bom.append({"origin":"new","part_number":"SCREW-KIT","part":"M3x8 socket head cap screw, 10 pcs"})
    (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[good]}}))
    assert sf.check_salvaged_geometry(tmp_path,bom,cat) == []
    assert called == specs
    # A designer told to enter "the actual mate diameter" entered the screw's (batch 6, screen-frame dryer): say what the
    # pin is for, and its size, instead of reporting a collision with the threads.
    ran = len(called)
    (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[{**good, "mate": {"diameter_mm": 3}}]}}))
    out = sf.check_salvaged_geometry(tmp_path,bom,cat)
    assert len(out) == 1 and "HOLD" in out[0] and "the M3 screw's own size" in out[0] and "pin, 2 mm" in out[0], out
    assert len(called) == ran
    assert sf._thread_major_mm("M5") == 5.0 and round(sf._thread_major_mm("6-32"), 2) == 3.51
    # an M30 or M3.5 line is not an M3 screw
    assert not sf._names_screw({"part": "M30 bolt"}, "M3") and not sf._names_screw({"part": "M3.5 screw"}, "M3")
    # the thread and the screw must be named together in the line's own name, and the line must supply some
    for line in ({"part": "M3 aluminium standoff", "notes": "mounting hardware"}, {"part": "M3 T-nut", "notes": "fastener"},
                 {"part": "T8 leadscrew with M3 brass nut"}, {"part": "M3 screwdriver"},
                 {"part": "M3x8 screw", "qty": 0}, {"part": "bracket, M3 screws not included"}):
        assert not sf._names_screw(line, "M3"), line
    # explicit coordinates along a tapped hole are that tapped feature, not a way around naming its screw
    explicit_tapped = {**specs[0], "part_key": "stepper_linear", "variant": "nema17", "mates_with": "MOTOR-PLATE"}
    (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[explicit_tapped]}}))
    out = sf.check_salvaged_geometry(tmp_path,bom,cat)
    assert len(out) == 1 and 'fastener: "M3"' in out[0], out
    # a mate that is not a part of this design, or is the salvaged part itself, holds without running the fit
    for bad in (None, "NOT-IN-BOM", "MOTOR"):
        decl = {**good, "mates_with": bad} if bad else {**declaration, "fastener": "M3"}
        (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[decl]}}))
        out = sf.check_salvaged_geometry(tmp_path,bom,cat)
        assert len(out) == 1 and "mates_with" in out[0], out
    assert called == specs
    (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[{**declaration,"interface":"missing","mates_with":"MOTOR-PLATE"}]}}))
    assert "HOLD" in sf.check_salvaged_geometry(tmp_path,bom,cat)[0]
    # a fastener named where the catalogue records no thread is not accepted on the designer's word
    shaft = {"part_key":"stepper_linear","interface":"nema17.shaft_5mm","mate":{"diameter_mm":5},
             "mates_with":"MOTOR-PLATE","fastener":"M3"}
    (tmp_path/"machine.json").write_text(json.dumps({"salvage_interfaces":{"MOTOR":[shaft]}}))
    out = sf.check_salvaged_geometry(tmp_path,bom,cat)
    assert len(out) == 1 and "no threaded feature" in out[0], out


def test_generated_geometry_hash_checked(tmp_path, monkeypatch):
    records = json.loads(sf.DATA.read_text())["donors"]
    record = records["printer-3d-broken"]["stepper_linear"]["variants"]["nema17"]
    with pytest.raises(ValueError, match="hash mismatch"):
        sf._geometry_for({**record,"sha256":"0"*64},tmp_path/"bad.step")
    assert not (tmp_path/"bad.step").exists()
    with pytest.raises(ValueError, match="path"):
        sf._geometry_for({**record,"local_path":"../nema17.step"},tmp_path/"bad.step")


def test_one_sided_cylindrical_feature_and_empty_space_hold(geometry):
    # A single groove is not a radially confined hole even though it has a
    # cylindrical surface, and entirely free space is not a mating feature.
    path = geometry/"open-groove.step"
    script = '''import cadquery as cq,sys
body=cq.Workplane("XY").box(12,6,5,centered=(True,False,False))
body=body.cut(cq.Workplane("XY").circle(3).extrude(5))
cq.exporters.export(body,sys.argv[1])
'''
    subprocess.run([str(sf.mesh2cad.cad_python()),"-c",script,str(path)],check=True,timeout=30)
    assert sf.check_fit(path,interface())["status"] == "hold"
    spec = interface(); spec["origin_mm"] = [50,50,0]
    assert sf.check_fit(path,spec)["status"] == "hold"


def test_a_repeated_donor_is_accepted_and_an_unresolvable_declaration_says_why(tmp_path, monkeypatch):
    donor = "printer-3d-broken"
    monkeypatch.setattr(sf, "check_fit", lambda path, spec: {"status": "pass", "reason": "test double"})
    cat = {"devices": [{"id": donor, "provides": [{"key": "stepper_linear", "kind": "motion"}]}]}
    bom = [{"origin": "salvaged", "part_number": "MOTOR", "donor": donor, "provides": "stepper_linear"},
           {"origin": "new", "part_number": "MOTOR-PLATE"},
           {"origin": "new", "part_number": "SCREW-KIT", "part": "M3x8 socket head cap screw, 10 pcs"}]
    good = dict(part_key="stepper_linear", interface="nema17.face_mount_m3", mate={"diameter_mm": 2},
                mates_with="MOTOR-PLATE", fastener="M3")
    for decl, needle in (({**good, "donor": donor}, None),
                         ({**good, "donor": "office-copier-laser"}, "BOM line's donor"),
                         ({**good, "origin_mm": [0, 0, 0]}, "cannot be overridden")):
        (tmp_path / "machine.json").write_text(json.dumps({"salvage_interfaces": {"MOTOR": [decl]}}))
        out = sf.check_salvaged_geometry(tmp_path, bom, cat)
        assert (out == []) if needle is None else (len(out) == 1 and needle in out[0] and "threaded" not in out[0]), out


def test_a_batch_gives_each_gauge_what_it_would_get_alone(tmp_path):
    """One STEP load for a hole pattern must not let one gauge's outcome leak into another's."""
    if sf.mesh2cad.cad_python() is None:
        pytest.skip("native CAD interpreter not configured")
    records = json.loads(sf.DATA.read_text())["donors"]
    declaration = dict(part_key="stepper_linear", interface="nema17.face_mount_m3", mate={"diameter_mm": 2})
    record, specs = sf.resolve_interface(records, "printer-3d-broken", declaration)
    assert len(specs) == 4
    # Same donor, four different answers: fits, too wide, no declared frame, and not a gauge at all.
    mixed = [specs[0], {**specs[1], "diameter_mm": 4}, {**specs[2], "frame": "elsewhere"}, {"kind": "hole"}]
    geometry = sf._geometry_for(record, tmp_path / f"donor.{record['format']}")
    alone = [sf.check_fit(geometry, spec) for spec in mixed]
    together = sf.check_fits(geometry, mixed)
    assert [r["status"] for r in alone] == ["pass", "fail", "hold", "hold"], alone
    assert together == alone
    assert sf.check_fits(geometry, []) == []


def test_a_batch_keeps_one_gauge_time_budget_per_gauge(tmp_path, monkeypatch):
    step = tmp_path / "donor.step"
    step.write_text("ISO-10303-21;")
    seen = {}

    def run(cmd, **kwargs):
        seen["timeout"] = kwargs["timeout"]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([{"status": "pass"}] * 3), stderr="")

    monkeypatch.setattr(sf.mesh2cad, "cad_python", lambda: "python")
    monkeypatch.setattr(sf.subprocess, "run", run)
    assert [r["status"] for r in sf.check_fits(step, [interface()] * 3, timeout_s=7)] == ["pass"] * 3
    assert seen["timeout"] == 21
