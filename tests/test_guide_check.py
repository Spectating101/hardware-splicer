from hardware_splicer import guide_check as g

PLATE = {"part_number": "PLATE", "qty": 1, "mass_g": 1000, "unit_price_ntd": 0, "measure": [{"what": "diameter of the glass plate", "unit": "mm", "assumed": 270, "works_from": 240, "works_to": 290, "how": "tape measure"}]}
MOTOR = {"part_number": "MOTOR", "qty": 2, "mass_g": 150, "unit_price_ntd": 71}
MJ = {"bom": [PLATE, MOTOR], "enclosure": {"total_mass_g": 1300}, "function": {"behaviour": {"signals": {"start": {"pin": 2}, "supply": {"sensors": [{"pin": "A0"}]}, "led": {"pin": 13}}}}}
TABLE = "| Measure | How | from | to |\n|---|---|---|---|\n| Glass plate, across | tape measure | 240 mm | 290 mm |\n"
WIRING = "| Pro Micro pin 2 | START |\n| Pro Micro pin A0 | 27 k resistor |\nThe parts come to NT$142 in all.\n"


def said(tmp_path, table=TABLE, wiring=WIRING, **over):
    (tmp_path / "test_procedure.md").write_text(table)
    (tmp_path / "assembly.md").write_text(wiring)
    mj = {**MJ, **over}
    return [str(f) for f in g.check(tmp_path, mj, mj["bom"])[0]]


def test_papers_and_data_that_say_the_same_are_left_alone(tmp_path):
    assert said(tmp_path) == []


def test_a_limit_mended_in_one_place_only(tmp_path):
    got = said(tmp_path, TABLE.replace("290", "315"))
    assert any("works from 240 to 290 mm" in f and "240, 315" in f for f in got)


def test_a_figure_only_one_of_them_has(tmp_path):
    assert any("diameter of the glass plate" in f and "does not say so" in f for f in said(tmp_path, "Measure it well.\n"))
    got = said(tmp_path, TABLE + "| Shaft above the wood | calipers | 9 mm | 13 mm |\n")
    assert len(got) == 1 and "Shaft above the wood" in got[0] and "9 to 13" in got[0]


def test_the_same_limits_in_other_words_are_the_same(tmp_path):
    assert said(tmp_path, "| Plate | with a tape | 240 to 290 mm | another oven |\n") == []
    ohm = {**PLATE, "measure": [{"what": "resistance to the case", "unit": "ohm", "assumed": 1e6, "works_from": 100000, "works_to": 1e9, "how": "meter"}]}
    assert said(tmp_path, "| Resistance, lead to case | meter | at least 100 kohm | no reading |\n", bom=[ohm, MOTOR]) == []


def test_a_pin_that_moved(tmp_path):
    got = said(tmp_path, wiring=WIRING.replace("pin 2 ", "pin 4 "))
    assert len(got) == 1 and "start is on pin 2" in got[0]


def test_sums_that_no_longer_hold(tmp_path):
    assert any("add up to 1300 g" in f and "1280 g" in f for f in said(tmp_path, enclosure={"total_mass_g": 1280}))
    assert any("add up to NT$142" in f for f in said(tmp_path, wiring=WIRING.replace("142", "160")))
    assert said(tmp_path, wiring=WIRING + "With delivery it is about NT$700 in all.\n") == []
