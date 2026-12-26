"""With one setting HS leaves alone the web sources whose own terms bar paid work or programs."""
from __future__ import annotations

import pytest

from hardware_splicer import design_researcher, finding_evidence, map_maker, price_evidence, shop_card, source_terms, teardown_search, work_web

RUTEN, IFIXIT = "https://www.ruten.com.tw/item/show?22644045850820", "https://www.ifixit.com/Teardown/Roku/1"


@pytest.fixture
def paid(monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_SHOPS", "on")
    monkeypatch.setenv(source_terms.SETTING, "1")


@pytest.fixture
def no_web(monkeypatch):
    import httpx

    def called(*_, **__):
        raise AssertionError("HS went to the web")

    monkeypatch.setattr(httpx, "get", called)
    monkeypatch.setattr(httpx.Client, "get", called)
    monkeypatch.setattr(httpx.Client, "stream", called)
    monkeypatch.setattr(work_web.socket, "getaddrinfo", called)
    monkeypatch.setattr(teardown_search, "_fetch", called)


def test_nothing_changes_until_it_is_set(monkeypatch):
    for value in (None, "", "0", "off"):
        monkeypatch.delenv(source_terms.SETTING, raising=False) if value is None else monkeypatch.setenv(source_terms.SETTING, value)
        assert source_terms.barred(IFIXIT) is None and source_terms.barred(RUTEN) is None


def test_the_named_sources_and_their_parts_are_left_alone_and_no_other(paid):
    for barred in (IFIXIT, RUTEN, "https://rtapi.ruten.com.tw/api/prod/v2/index.php/prod?id=1", "https://gcs.rimg.com.tw/a.jpg", "https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod?id=X", "WWW.iFixit.com."):
        assert "paid work" in source_terms.barred(barred)
    for free in ("https://24h.pchome.com.tw/prod/DCAHGY-A900FBIAM", "https://www.lcsc.com/product-detail/C25804.html", "https://notifixit.com/", "https://ruten.com.tw.example.org/", "https://example.org/?u=ifixit.com", ""):
        assert source_terms.barred(free) is None


def test_every_source_says_why_and_where_its_terms_stand():
    assert all(s["says"] and str(s["terms"]).startswith("https://") and s["hosts"] for s in source_terms.SOURCES)


def test_no_reader_goes_there_and_each_says_why(paid, no_web):
    teardown_search.clear_cache()
    got = teardown_search.search_teardowns("roku stick")
    assert got["available"] is False and got["results"] == [] and "paid work" in got["note"]
    with pytest.raises(OSError, match="paid work"):
        price_evidence.web_get(RUTEN)
    with pytest.raises(work_web.Refused, match="paid work"):
        work_web.public("www.ifixit.com", 443)
    assert finding_evidence.fetch_text(IFIXIT) == (None, source_terms.barred(IFIXIT))
    assert "paid work" in shop_card.look(RUTEN)["why"]


def test_readers_without_a_reason_to_give_stop_too(paid, no_web, tmp_path):
    assert design_researcher.fetch(IFIXIT) is None
    assert map_maker.open_page(IFIXIT) == ("refuses HS", "")
    assert shop_card.pictures({"url": RUTEN, "pictures": ["https://example.org/a.jpg"]}, tmp_path) == []


def test_a_redirect_does_not_lead_there(paid, monkeypatch):
    import contextlib

    import httpx

    asked = []

    @contextlib.contextmanager
    def moved(_client, _method, url, **_):
        asked.append(url)
        yield httpx.Response(302, headers={"location": RUTEN}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "stream", moved)
    monkeypatch.setattr(design_researcher, "_public", lambda url: True)
    with pytest.raises(OSError, match="paid work"):
        price_evidence.web_get("https://example.org/short")
    assert design_researcher.fetch("https://example.org/short") is None
    assert set(asked) == {"https://example.org/short"}


def test_a_price_that_was_not_asked_for_is_not_checked_and_never_wrong(paid, no_web):
    got = price_evidence.look(RUTEN)
    assert got["state"] == "not_checked" and "paid work" in got["why"]
