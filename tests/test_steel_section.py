import pytest

from hardware_splicer import steel_section as ss


def test_h_beam_matches_the_hand_formula_and_rolled_tables():
    # H300x300x10x15: I = (300*300^3 - 290*270^3)/12 = 1.9925e8 mm^4 (rolled tables give 2.04e8 with root radii)
    p = ss.properties({"kind": "h_beam", "h": 300, "b": 300, "tw": 10, "tf": 15})
    assert p["i_mm4"] == pytest.approx(1.9925e8, rel=1e-3)
    assert p["z_mm3"] == pytest.approx(1.328e6, rel=1e-3)
    assert p["kg_per_m"] == pytest.approx(91.8, rel=0.01)   # tables: 94.0 kg/m with root radii


def test_square_tube_and_round_tube():
    p = ss.properties({"kind": "rect_tube", "b": 200, "h": 200, "t": 9})
    assert p["i_mm4"] == pytest.approx((200 ** 4 - 182 ** 4) / 12, rel=1e-6)
    r = ss.properties({"kind": "round_tube", "d": 100, "t": 5})
    assert r["area_mm2"] == pytest.approx(1492.3, rel=1e-3)
    with pytest.raises(ValueError):
        ss.properties({"kind": "rect_tube", "b": 20, "h": 20, "t": 10})
