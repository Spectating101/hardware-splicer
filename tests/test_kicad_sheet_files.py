"""Sub-sheets named with a different case than the schematic refers to are still found; absent ones are reported."""
from __future__ import annotations

from hardware_splicer import kicad_sheet_files as ksf


def sheet(name: str) -> str:
    return f'(sheet (at 0 0) (size 10 10)\n  (property "Sheetname" "{name}")\n  (property "Sheetfile" "{name}.kicad_sch"))\n'


def test_a_sheet_whose_file_differs_only_in_case_is_matched_and_a_missing_one_reported(tmp_path):
    (tmp_path / "board.kicad_sch").write_text("(kicad_sch (version 20231120)\n" + sheet("Power_Supply") + sheet("Gone")
                                             + sheet("io/Front_IO") + ")\n")
    (tmp_path / "power_supply.kicad_sch").write_text("(kicad_sch " + sheet("Regulator") + ")\n")
    (tmp_path / "Regulator.kicad_sch").write_text("(kicad_sch)\n")
    (tmp_path / "io").mkdir()
    (tmp_path / "io" / "front_io.kicad_sch").write_text("(kicad_sch)\n")
    (tmp_path / "board.kicad_pro").write_text("{}")
    report = ksf.sheet_report(tmp_path / "board.kicad_sch")
    assert sorted(f["ref"] for f in report["case_fixed"]) == ["Power_Supply.kicad_sch", "io/Front_IO.kicad_sch"]
    assert report["missing"] == ["Gone.kicad_sch"] and report["sheets"] == 4  # the sheet under the renamed one too
    with ksf.exportable(tmp_path / "board.kicad_sch") as (root, _):
        assert root != tmp_path / "board.kicad_sch"
        assert (root.parent / "Power_Supply.kicad_sch").read_text().startswith("(kicad_sch (sheet")
        assert (root.parent / "io" / "Front_IO.kicad_sch").is_file() and (root.parent / "board.kicad_pro").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Regulator.kicad_sch", "board.kicad_pro", "board.kicad_sch",
                                                          "io", "power_supply.kicad_sch"]  # the project is untouched
    assert "1 referenced sheets are not in the project (Gone.kicad_sch)" in ksf.note(report)


def test_a_hierarchy_that_loads_as_drawn_is_exported_from_where_it_is(tmp_path):
    (tmp_path / "a.kicad_sch").write_text("(kicad_sch " + sheet("b") + ")\n")
    (tmp_path / "b.kicad_sch").write_text("(kicad_sch)\n")
    with ksf.exportable(tmp_path / "a.kicad_sch") as (root, report):
        assert root == tmp_path / "a.kicad_sch" and ksf.note(report) is None
