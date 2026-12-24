"""Every way in which one of the ten mapped devices could feed another, or be joined to it by a signal: 90 pairs, each verdict read by a person or an agent once.

``fixtures/splice_joins.json`` holds the verdicts as they were read on 24 December 2026, those of the monitor, robot vacuum, iPhone and controller on the 25th. A change of a map or of the comparison that changes one shows here.
Read the new verdict against the maps before writing it in: ``PYTHONPATH=src python tests/test_splice_joins.py`` writes the file.
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

import pytest

from hardware_splicer import splice_ask as sa
from hardware_splicer.splice_map import GIVES, maps

TABLE = Path(__file__).parent / "fixtures" / "splice_joins.json"
PAIRS = [(a, b) for a in maps() for b in maps() if a != b]


def _said(o):
    return o["verdict"] + (f" | {o['missing']}" if o.get("missing") else "")


def table():
    out = {}
    for receiver, giver in PAIRS:
        got = sa.join(receiver, giver, "power supply")
        # a module that offers more than one supply is told apart by its contacts
        several = {x["id"] for x in maps()[giver]["modules"] if sum(o["what"] == "power" for o in x.get("offers") or []) > 1}
        rows = {f"{f['for']}{', ' + f['by'] if f.get('by') else ''} < {o['from']}{', ' + o['by'] if o['from'] in several else ''}": _said(o) for f in got["feeds"] for o in f["giver_offers"]}
        # a signal goes the other way: the module that is taken out of the giver asks it of the receiver
        for want in GIVES:
            for way in sa.join(receiver, giver, want)["ways"]:
                for link in way["links"]:
                    if link["asks"] == "signal" and isinstance(link["receiver_offers"], list):
                        rows.update({f"signal: {giver}'s {link['for']}, {link.get('by')} < {o['from']}": _said(o) for o in link["receiver_offers"]})
        out[f"{receiver} fed by {giver}"] = rows or {"nothing compared": "; ".join(n["say"] for n in got.get("no_volts_given") or [])}
    return out


def test_every_verdict_is_the_one_that_was_read():
    read, now = json.loads(TABLE.read_text(encoding="utf-8")), table()
    assert len(read) == 90 and list(read) == list(now)
    changed = {f"{pair}: {row}": (read[pair].get(row), now[pair].get(row)) for pair in read for row in {**read[pair], **now[pair]} if read[pair].get(row) != now[pair].get(row)}
    assert not changed, "a verdict changed; read it against the maps, then write the table again"


def _volts(figures, *names):
    found = [figures[n] for n in names if n in figures]
    return [x for f in found for x in (f if isinstance(f, list) else [f])]


@pytest.mark.parametrize("receiver, giver", PAIRS)
def test_nothing_that_can_go_over_what_a_part_stands_is_let_through(receiver, giver):
    """The same rule, worked out here a second time from the bare figures of the maps."""
    for f in sa.join(receiver, giver, "power supply")["feeds"]:
        asked = f["figures"]
        one_of = _volts(asked, "v_by_model")
        works = _volts(asked, "v") or [min(one_of)]
        stands = max(_volts(asked, "limit_v") or [max(works) * (1.05 if min(works) == max(works) else 1)])
        for o in f["giver_offers"]:
            given = _volts(o.get("figures") or {}, "v")
            if not given:
                assert o["verdict"] == sa.NOT_KNOWN
                continue
            assert (o["verdict"] == sa.DESTROYS) == (max(given) > stands), (f["for"], o["from"], o["why"])
            if "the voltage fits" in o["why"]:
                assert min(works) * 0.95 <= min(given) and max(given) <= max(works) * 1.05 and not one_of
            if o["verdict"] == sa.WEAK:
                assert "no converter helps" in o["why"] and "missing" not in o


def test_the_examples_that_were_wrong():
    offer = lambda receiver, giver, module, by, source: next(o for f in sa.join(receiver, giver, "power supply")["feeds"] if f["for"] == module and by in str(f.get("by")) for o in f["giver_offers"] if o["from"] == source)  # noqa: E731
    pins = offer("laptop", "phone-android-cracked", "screen", "logic", "battery")
    assert pins["verdict"] == "does not fit: can destroy it" and "4 V" in pins["why"] and "4.45 V" in pins["why"]
    assert offer("wifi-router", "cordless-drill-dead-battery", "main_board", "socket", "battery_foot")["verdict"] == "does not fit: can destroy it"
    motor = offer("cordless-drill-dead-battery", "laptop", "motor", "", "main_board")
    assert motor["verdict"] == "too weak" and "asks 10 A" in motor["why"] and "given 0.5 A" in motor["why"] and "no converter helps" in motor["why"]
    whole = offer("laptop", "inkjet-printer", "main_board", "charger", "power_supply")
    assert whole["verdict"] == sa.DESTROYS and "too weak" in whole["why"] and "missing" not in whole


def test_the_wrong_yes_of_the_four_later_maps_stays_away():
    """Each of these said "fits" or "right for the 25 V one" when the pairs were first read."""
    offers = lambda receiver, giver, module, by="": [(o["from"], o["by"], o["verdict"]) for f in sa.join(receiver, giver, "power supply")["feeds"] if f["for"] == module and by in str(f.get("by")) for o in f["giver_offers"]]  # noqa: E731
    # a wheel takes 2.9 A at a start, a 12 V brick gives 1 to 1.5 A; the need of a bought 12 V panel board is not known
    assert [v for *_, v in offers("robot-vacuum", "wifi-router", "wheel_modules", "motor") if v not in sa.REFUSED] == ["depends"]
    assert [v for *_, v in offers("iphone-ipad-broken-screen", "wifi-router", "ipad_lcd", "12 V") if v not in sa.REFUSED] == ["depends"]
    # LED strings want a current: no supply is held against the volts they drop
    assert offers("lcd-monitor-tv", "robot-vacuum", "led_backlight") == []
    # a Roomba dock wakes for its own robot only
    assert {v for _, by, v in offers("inkjet-printer", "robot-vacuum", "carriage_axis") if "Roomba dock" in by} <= {sa.NOT_KNOWN}


def test_a_pack_is_not_offered_another_supply_than_its_own_charger():
    got = sa.join("tool-battery-pack", "laptop", "power supply")
    assert got["feeds"] == [] and "charger of its own family" in sa.headline(got) and "nothing was compared" in sa.plain(got)


if __name__ == "__main__":
    TABLE.write_text(json.dumps(table(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(collections.Counter(v.split(" | ")[0] for rows in table().values() for v in rows.values()))
