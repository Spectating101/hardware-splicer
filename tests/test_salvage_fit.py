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
    monkeypatch.setattr(sf, 'urlopen', lambda *a, **k: io.BytesIO(b'tampered'))
    record = dict(units='mm', frame_notes='native frame', licence='GPL-3.0',
                  sha256='0'*64, source_url='https://example.com/part.step')
    with pytest.raises(ValueError, match='hash mismatch'):
        sf._geometry_for(record,tmp_path/'donor.step')
    assert not (tmp_path/'donor.step').exists()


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
