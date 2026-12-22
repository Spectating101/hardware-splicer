import json

import pytest

from hardware_splicer import design_researcher as dr

DUO = "Microsoft Surface Duo 2. Dimensions: Open: 145.2 mm x 184.5 mm x 5.5 mm Closed: 145.2 x 92.1 x 11.0 mm. The hinge turns through 360 degrees and holds at any angle."
PAGES = {"https://a.example/duo": DUO, "https://b.example/ds": "Nintendo DS Lite. The lid clicks at two angles, so it stands on a table. 133 x 73.9 x 21.5 mm", "https://c.example/other": "Nothing here"}


def look(data):
    return dr.verify(data, get=PAGES.get, find=lambda name, maker: [])


def product(name, page, size=None):
    return {"name": name, "maker": "M", "why": "w", "size_mm": size, "pages": [page]}


def test_a_product_stays_only_when_a_page_names_it_and_a_size_only_when_the_page_gives_it():
    got = look({"products": [product("Surface Duo 2", "https://a.example/duo", [145.2, 92.1, 11.0]), product("DS Lite", "https://b.example/ds", [120, 70, 20]),
                             product("Pixel Fold", "https://c.example/other"), product("Surface Duo 3", "https://a.example/duo"), product("Made Up", "https://nowhere.example/")]})
    assert [(p["name"], p["size_mm"], bool(p.get("size_note"))) for p in got["products"]] == [
        ("Surface Duo 2", [145.2, 92.1, 11.0], False), ("DS Lite", [133.0, 73.9, 21.5], True)]  # the page's own figure replaces a wrong one, and says so
    assert [d["product"] for d in got["dropped"]] == ["Pixel Fold", "Surface Duo 3", "Made Up"]


def test_a_lesson_is_shown_only_when_its_words_are_on_the_page_and_an_opinion_says_it_is_one():
    base = {"products": [product("Surface Duo 2", "https://a.example/duo"), product("DS Lite", "https://b.example/ds")]}
    got = look({**base, "lessons": [
        {"says": "It holds at any angle", "products": ["Surface Duo 2", "DS Lite"], "why": "x", "page": "https://a.example/duo", "quote": "holds at any angle"},
        {"says": "It is loved by all", "products": ["DS Lite"], "why": "x", "page": "https://b.example/ds", "quote": "the most loved console ever made"},
        {"says": "Seen nowhere", "products": ["Pixel Fold"], "why": "x"}]})
    assert [(q["basis"], q["products"]) for q in got["lessons"]] == [("shown", ["Surface Duo 2", "DS Lite"]), ("opinion", ["DS Lite"])]
    brief = dr.brief_section({"ran": True, **got, "kind": "a folding device", "used": ""})
    assert '"holds at any angle", https://a.example/duo' in brief and "the researcher's opinion" in brief and "most loved" not in brief


@pytest.mark.parametrize("url", ["http://127.0.0.1:8799/", "http://localhost/", "file:///etc/passwd", "http://192.168.1.1/", "http://user:pw@example.com/", "http://example.com:8080/", "ftp://example.com/"])
def test_a_models_link_never_reaches_this_machine_or_its_network(url):
    assert not dr._public(url)
    assert dr.fetch(url) is None


def test_lengths_are_read_as_pages_write_them():
    assert dr._size_on([158.4, 72.8, 8.9], "Folded: 158.4 x 72.8 x 8.9 mm")
    assert dr._size_on([250, 100, 50], "25 cm (W) x 10 cm (D) x 5 cm (H)")
    assert not dr._size_on([158.4, 72.8, 8.9], "158.4 grams, 72.8 percent and 8.9 out of ten")


def test_no_answer_or_nothing_confirmed_is_a_reported_state():
    def dead(_):
        raise RuntimeError("no quota")
    assert "no quota" in dr.research("a lamp", ask=dead)["why"]
    got = dr.research("a lamp", ask=lambda _: json.dumps({"products": [{"name": "Lamp X", "maker": "M", "pages": []}]}), get=PAGES.get)
    assert got["ran"] is False and dr.brief_section(got) == ""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(dr, "_titles", lambda query: [])


def test_the_owners_contact_goes_to_wikipedia_and_nowhere_else(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_CONTACT", "https://example.org/me")
    assert "example.org/me" in dr._introduce("https://en.wikipedia.org/wiki/X")["User-Agent"]
    assert dr._introduce("https://notwikipedia.org/") == {} and dr._introduce("https://maker.example/") == {}
