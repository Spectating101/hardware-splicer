"""A smaller STEP text with the same solids in it."""
from hardware_splicer.step_slim import slim

HEAD, TAIL = "ISO-10303-21;\nHEADER;\nFILE_NAME('a  b');\nENDSEC;\n", "ENDSEC;\nEND-ISO-10303-21;\n"
BODY = """DATA;
#1 = PRODUCT('Lid,  printed #7','',(#2));
#2 = EDGE_CURVE('',#3,#4,#5,.T.);
#3 = VERTEX_POINT('',#6);
#4 = VERTEX_POINT('',#7);
#5 = SURFACE_CURVE('',#8,(#9,#10),.PCURVE_S1.);
#6 = CARTESIAN_POINT('',(0.1234567890123,0.,0.));
#7 = CARTESIAN_POINT('',(0.1234567890123,0.,
  0.));
#8 = LINE('',#6,#11);
#9 = PCURVE('',#12,#13);
#10 = PCURVE('',#12,#13);
#11 = VECTOR('',#14,1.);
#12 = {surface};
#13 = DEFINITIONAL_REPRESENTATION('',(#8),#15);
#14 = DIRECTION('',(1.,0.,0.));
#15 = CONTEXT('2D');
#16 = USES((#12));
"""


def test_the_curves_of_plain_faces_go_and_names_figures_and_corners_stay():
    small = slim(HEAD + BODY.replace("{surface}", "PLANE('',#6)") + TAIL)
    assert "PCURVE" not in small and "DEFINITIONAL" not in small and "#2=EDGE_CURVE('',#3,#4,#8,.T.);" in small
    assert "'Lid,  printed #7'" in small and "FILE_NAME('a  b')" in small and small.endswith(TAIL)
    assert small.count("CARTESIAN_POINT") == 1 and "0.1234567890123" in small  # said once, and not rounded
    assert small.count("VERTEX_POINT") == 2  # two corners at one place are two corners


def test_a_free_surface_keeps_its_curves_and_other_text_is_left_alone():
    assert slim(HEAD + BODY.replace("{surface}", "B_SPLINE_SURFACE_WITH_KNOTS('',#6)") + TAIL).count("=PCURVE(") == 2
    assert slim("solid cube\nendsolid") == "solid cube\nendsolid"
