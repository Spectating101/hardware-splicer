"""A parts library is read one part at a time, and says the same as if it had been read whole."""
from __future__ import annotations

import pytest

from hardware_splicer import kicad_component_board as kb

PART = '\t(symbol "{0}"\n\t\t(property "Description" "holds ) and ( and \\"quotes\\"")\n\t\t(symbol "{0}_1_1"\n\t\t\t(pin input line (at 0 0 0) (name "A") (number "1"))\n\t\t)\n\t)\n'


def _library(*names: str) -> str:
    return '(kicad_symbol_lib\n\t(version 20241209)\n' + "".join(PART.format(n) for n in names) + ")\n"


def _whole(text: str) -> dict[str, list]:
    return {str(s[1]): s for s in kb._children(kb.parse_sexpr(text), "symbol")}


@pytest.mark.parametrize("text", [_library("U1"), _library("A", "B/2", "C"), _library("A", "B").replace("\t", "  "), _library("A", "B").replace("\n", " "), "(kicad_symbol_lib (version 1))"])
def test_every_part_is_what_the_whole_library_says(text):
    got, whole = kb._Symbols(text), _whole(text)
    assert list(got) == list(whole) and len(got) == len(whole) and {k: got[k] for k in got} == whole
    assert "Z" not in got
    with pytest.raises(KeyError):
        got["Z"]


def test_only_the_part_that_is_asked_for_is_read(monkeypatch):
    got, read = kb._Symbols(_library("A", "B", "C")), []
    parse = kb.parse_sexpr
    monkeypatch.setattr(kb, "parse_sexpr", lambda t: read.append(t) or parse(t))
    assert got["B"][1] == "B" and got["B"][1] == "B"
    assert len(read) == 1 and '"A"' not in read[0].replace('(name "A")', "")
