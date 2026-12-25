"""The last look before money is spent: risks, bought parts, screws, glue, steps. No shop is asked here; the pages are made up in the shops' own form."""
import json
import re

import pytest

from hardware_splicer import before_buying as bb, build_steps_check as bs, design_papers as dp, shop_card as sc

R = "https://www.ruten.com.tw/item/show?"


def ruten(name, variants=(), says="", price=10):
    specs = {str(i): {"spec_id": str(i), "parent_id": "0", "spec_name": n, "spec_price": p, "childs": []} for i, (n, p) in enumerate(variants, 1)}
    prices = [p for _, p in variants] or [price]
    item = {"name": name, "images": [], "priceRange": {"min": min(prices), "max": max(prices)}, "specInfo": {"specs": specs}, "descriptionUrl": "https://www.ruten.com.tw/d"}
    return f"<html>RT.context = {json.dumps({'item': item})};</html>", f"<html><body>{says}</body></html>"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    pages: dict[str, tuple[str, str]] = {}
    last: list[str] = [""]

    def get(url):
        if number := re.search(r"show\?(\d+)", url):
            last[0] = number[1]
            return (200, url, pages[number[1]][0]) if number[1] in pages else (404, url, "")
        return 200, url, pages[last[0]][1]

    monkeypatch.setattr(sc, "cache_folder", lambda: tmp_path / "cards")
    kept = sc.kept
    monkeypatch.setattr(sc, "kept", lambda url, ask=True, **_: kept(url, get, ask=ask))
    monkeypatch.setattr(sc.pe, "allowed", lambda: True)
    return pages


GUIDE = """## What can still go wrong
| What | Cheapest test | Costs |
|---|---|---|
| **The hopper jams** | fifty drops; tried on 3 May: 48 fell | an hour |
| The motor is dead | five volts on it | nothing |
| The bird fears it | leave it off for a week | a week |

## Step 1
"""


def design(tmp_path, parts, steps="# Steps\n1. Look at it.\n", risks=GUIDE, **files):
    home = tmp_path / "work/design"
    home.mkdir(parents=True, exist_ok=True)
    (home / "README.md").write_text(risks, encoding="utf-8")
    (home / "parts.csv").write_text("name,qty,from,donor,price_ntd,link,note\n" + "".join(",".join('"' + str(c).replace('"', '""') + '"' for c in row) + "\n" for row in parts), encoding="utf-8")
    (home / "STEPS.md").write_text(steps, encoding="utf-8")
    for name, text in files.items():
        at = home / name.replace("__", "/").replace("_md", ".md").replace("_ino", ".ino")
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(text, encoding="utf-8")
    return home


def part(name, price, number, qty=1, note=""):
    return (name, qty, "buy", "", price, R + number, note)


def wrong(folder):
    return [r["wrong"] for r in bb.check(folder)["wrong"] if r["check"] != "risks"]


def test_the_same_view_of_a_csv_a_machine_json_and_a_project(tmp_path):
    home = design(tmp_path, [("Bolt M4 x 20", 4, "buy", "", 2, "", ""), ("Printer case", 1, "salvage", "printer", 0, "", ""), ("Postage, one parcel", 1, "buy", "", 60, "", ""), ("TOTAL", "", "", "", 68, "", "")])
    p = dp.load(home)
    assert [(q.name, q.kind, q.role) for q in p.lines] == [("Bolt M4 x 20", "buy", "part"), ("Printer case", "salvage", "part"), ("Postage, one parcel", "buy", "delivery"), ("TOTAL", "buy", "total")]
    assert not p.whole_lines
    (home / "parts.csv").unlink()
    (home / "machine.json").write_text(json.dumps({"bom": [{"item": "Pump 5 V", "qty": 2, "unit_price_ntd": 40, "origin": "new", "source": R + "22347191113587"}, {"item": "Case", "origin": "salvaged"}]}))
    assert [(q.name, q.kind, q.price, bool(q.link)) for q in dp.load(home).lines] == [("Pump 5 V", "buy", 40.0, True), ("Case", "salvage", None, False)]
    (home / "machine.json").unlink()
    (home / "project.json").write_text(json.dumps({"parts": [{"name": "Hinge", "from": "buy", "unit_ntd": 30, "price": "estimate"}]}))
    assert dp.load(home).lines[0].estimate


def test_prices_for_whole_lines_are_known_by_the_lists_own_total(tmp_path):
    assert dp.load(design(tmp_path, [("Switch", 2, "buy", "", 10, "", "5 each"), ("Board", 1, "buy", "", 20, "", ""), ("Total", "", "", "", 30, "", "")])).whole_lines
    assert not dp.load(design(tmp_path, [("Switch", 2, "buy", "", 5, "", ""), ("Board", 1, "buy", "", 20, "", ""), ("Total", "", "", "", 30, "", "")])).whole_lines


def test_the_price_of_the_other_variant_is_seen(tmp_path, shop):
    shop["22347191113501"] = ruten("步進驅動 TMC2209 TMC2208", [("TMC2209驅動模塊", 148), ("TMC2208驅動模塊", 113)])
    set_up = "# Steps\n1. Turn the small screw until VREF reads 0.7 V.\n"  # else the driver's current is a fault of its own
    bad = wrong(design(tmp_path, [part("TMC2209 driver module", 113, "22347191113501", note="ask for TMC2209, not the TMC2208 of the same page")], set_up))
    assert len(bad) == 1 and "NT$148" in bad[0] and "TMC2208" in bad[0]
    assert not wrong(design(tmp_path, [part("TMC2209 driver module", 148, "22347191113501")], set_up))
    unsaid = bb.check(design(tmp_path, [part("Silent stepper driver", 113, "22347191113501")]))
    assert not unsaid["wrong"] and any("does not say which one" in s for s in unsaid["look"])


def test_half_a_pair_is_not_a_pair(tmp_path, shop):
    shop["22347191113502"] = ruten("XT30 插頭", [("XT30U-F", 22), ("XT30U-M", 23)])
    assert "each half by itself" in wrong(design(tmp_path, [part("XT30 plug pair", 23, "22347191113502")]))[0]
    assert not wrong(design(tmp_path, [part("XT30 plug pair", 45, "22347191113502")]))


@pytest.mark.parametrize("name, page, says, note, expect", [
    ("Supply 12 V 5 A", "12V 5A 變壓器", "DC接頭:5.5*2.5", "5.5 x 2.1 mm plug", "5.5 x 2.1"),
    ("Supply 12 V 5 A", "12V 5A 變壓器", "DC接頭:5.5*2.5 適用5.5*2.1", "5.5 x 2.1 mm plug", "middle pin is loose"),
    ("Female pin strip 1x40", "單排圓孔座 2.54 1x40P", "", "", "square pins"),
    ("Shaft coupler 5 to 8 mm", "剛性聯軸器 5*8", "", "a soft one", "soft"),
    ("Food box 330x160x100 mm", "收納盒 240x150x170mm", "", "", "330 x 160 x 100"),
    ("Screws M3 x 20", "螺絲 M4*20", "", "", "M3"),
    ("Pump 5 V", "12V 水泵", "", "", "asks for 5 V"),
    ("Cable gland PG7", "PG7 防水接頭", "", "", "clamps 3 to 6.5"),
])
def test_what_the_page_says_against_what_the_design_uses(tmp_path, shop, name, page, says, note, expect):
    shop["22347191113503"] = ruten(page, says=says)
    lines = [part(name, 10, "22347191113503", note=note), ("Cable 5 x 0.5 mm2 round", 4, "buy", "", 30, "", "")]
    bad = wrong(design(tmp_path, lines))
    assert len(bad) == 1 and expect in bad[0], bad


@pytest.mark.parametrize("name, page, note, look", [
    ("Shaft coupler 5 to 8 mm", "藍色聯軸器 5*8", "the soft kind", "soft"),
    ("Food box 330x160x100 mm", "密封盒 大號", "", "no size"),
    ("Supply 12 V", "12V 變壓器", "5.5 x 2.1 mm plug", "2.1 or 2.5"),
])
def test_what_the_page_does_not_say_is_for_the_eye_and_never_passed(tmp_path, shop, name, page, note, look):
    shop["22347191113504"] = ruten(page)
    got = bb.check(design(tmp_path, [part(name, 10, "22347191113504", note=note)]))
    assert not got["wrong"] and any(look in s for s in got["look"])


def test_parts_that_are_what_the_design_uses_raise_nothing(tmp_path, shop):
    shop.update({"22347191113505": ruten("梅花聯軸器 彈性 5*8", [("5*8", 10), ("8*8", 10)]), "22347191113506": ruten("PG9 防水接頭 4-8MM"), "22347191113507": ruten("DC插座 5.5*2.1 面板安裝 帶螺母"),
                 "22347191113508": ruten("防水盒 158x90x60mm"), "22347191113509": ruten("M3*20 螺絲 100入")})
    steps = "1. Put the DC socket in its hole in the lid.\n2. Two M3 x 20 screws hold the coupler's bracket. Glue the oak foot with wood glue.\n"
    got = bb.check(design(tmp_path, [part("Soft coupler 5 x 8", 10, "22347191113505"), part("Cable gland PG9", 10, "22347191113506"), part("DC socket for the panel 5.5 x 2.1 mm", 10, "22347191113507"), part("Box 158 x 90 x 60 mm", 10, "22347191113508"),
                                     part("Screws M3 x 20, bag of 100", 10, "22347191113509"), ("Cable 4 x 0.3 mm2 round", 2, "buy", "", 20, "", ""), ("Wood glue", 1, "own", "", 0, "", "")], steps))
    assert got["wrong"] == [] and not [s for s in got["look"] if s.startswith("bought")]


def test_a_page_nobody_could_open_is_said_and_not_passed(tmp_path, shop):
    got = bb.check(design(tmp_path, [part("Pump", 10, "22347191113510")]))
    assert not got["wrong"] and got["not_read"] and "Pump" in got["not_read"][0]
    shop["22347191113511"] = ruten("泵")
    assert "nobody has opened" in bb.check(design(tmp_path, [part("Pump", 10, "22347191113511")]), ask=False)["not_read"][0]


def test_a_screw_that_is_in_no_list_and_one_too_few(tmp_path):
    parts = [("Bolts M4x20 (2), M3x10 (8)", 1, "buy", "", 20, "", ""), ("Self-tapping screws", 20, "salvage", "printer", 0, "", "")]
    bad = wrong(design(tmp_path, parts, "1. Screw the top down with two 4 x 45 screws.\n2. Four M4 x 20 bolts hold the motor.\n3. Eight M3x10 for the board. Use the printer's own 3 x 10 screws for the lid.\n"))
    assert len(bad) == 2 and "4 x 45" in bad[0] + bad[1] and any("use 4 of M4 x 20, the list has 2" in b for b in bad)


def test_a_bolt_is_drawn_as_long_as_the_one_that_is_bought(tmp_path):
    p = dp.load(design(tmp_path, [("Bolt M4 x 40 with nuts, M4 x 25", 1, "buy", "", 9, "", ""), ("Bolts M5x80", 8, "buy", "", 9, "", "")], "1. Put the M4 x 40 stop bolt up through the floor.\n"))
    body = lambda name, *size: {"name": name, "size": list(size), "at": [0, 0, 0], "to": list(size)}  # noqa: E731
    fails, look = bs.screws(p, [body("overload_stop_M4", 4, 4, 29.9), body("bolt_M5x80_1", 9, 9, 79.5), body("bolt_M5x80_2", 9, 9, 83.8), body("link_bolt_M4", 4, 4, 25), body("wing_screw_M4", 4, 4, 36)])
    assert len(fails) == 2 and any("overload_stop_M4" in f and "10 mm longer" in f for f in fails) and any("bolt_M5x80_1" in f for f in fails) and not look


@pytest.mark.parametrize("glue, step, bad", [
    ("White wood glue", "Glue the hopper floor on the plastic cards.", True), ("White wood glue", "Glue the plywood sides together.", False), ("5-minute epoxy", "Glue the collar over the hole with epoxy.", True),
    ("5-minute epoxy", "Glue the steel plate on with epoxy.", False), ("White wood glue", "Do not glue the PVC pipe.", False),
])
def test_a_glue_that_slides_off_what_it_joins(tmp_path, glue, step, bad):
    p = dp.load(design(tmp_path, [(glue, 1, "buy", "", 9, "", ""), ("Printed collar, PETG", 1, "buy", "", 60, "", "")], f"1. {step}\n"))
    assert bool(bs.glue(p)) is bad


def test_files_ways_out_and_things_the_papers_name_and_nobody_has(tmp_path):
    home = design(tmp_path, [("Fan", 1, "own", "", 0, "", "")], "Tools: a drill, a saw.\n1. Print cad/templates.pdf and drill.\n2. If the battery fails, retire it and use a power bank.\n3. Seal the lid with hot glue. Solder the wires.\n")
    got = bb.check(home)
    bad = [r["wrong"] for r in got["wrong"]]
    assert len(bad) == 2 and "templates.pdf" in bad[0] and "power bank" in bad[1]
    assert any("hot glue" in s for s in got["look"]) and any("soldering iron" in s and "drill" not in s for s in got["look"])
    (home / "cad").mkdir()
    (home / "cad/templates.pdf").write_text("x")
    assert len(wrong(home)) == 1


def test_what_nobody_has_tried_comes_first_and_a_guide_without_it_is_wrong(tmp_path):
    home = design(tmp_path, [("Fan", 1, "own", "", 0, "", "")])
    got = bb.check(home)
    assert got["ok"] and [r.split(" -> ")[0] for r in got["risks"]] == ["The motor is dead", "The bird fears it", "The hopper jams"]
    assert "names none of the three" in bb.check(design(tmp_path, [("Fan", 1, "own", "", 0, "", "")], risks=""))["wrong"][0]["wrong"]


def test_a_search_is_no_product_and_a_card_keeps_the_variants(tmp_path, shop):
    shop["22347191113587"] = ruten("聯軸器", [("5*8", 12), ("8*8", 14)], "D14L25")
    card = sc.kept(R + "22347191113587")
    assert [v["ntd"] for v in card["variants"]] == [12.0, 14.0] and "D14L25" in card["says"]
    bad = wrong(design(tmp_path, [("Friction shaft", 1, "buy", "", 100, "https://biggo.com.tw/s/shaft/", "")]))
    assert len(bad) == 1 and "search or a list" in bad[0]


def test_a_mixed_pack_holds_what_its_page_lists(tmp_path, shop):
    shop["22347191113588"] = ruten("M3螺絲包", says="3*5 圓頭 3*8 圓頭 3*12 平頭")
    lines = [part("Screws and nuts M3 x 5 to 16, assorted pack", 10, "22347191113588")]
    bad = wrong(design(tmp_path, lines, "1. Four M3 x 8 from inside. One M3 x 6 holds the clip; there is no M3 x 7.\n"))
    assert len(bad) == 1 and "M3 x 6" in bad[0]


def test_the_reading_matter_is_beside_the_design_and_never_in_it(tmp_path, shop, capsys):
    from hardware_splicer import agent_job_cli as cli

    shop["22347191113589"] = ruten("DC座", says="額度負荷 0.5A")
    home = design(tmp_path, [part("Wall socket for 12 V", 10, "22347191113589")], "1. Put the wall socket in, 1.5 A goes through it.\n")
    before = sorted(p.name for p in home.rglob("*"))
    cli.main(["before-buying", str(home)])
    assert "READ parts" in capsys.readouterr().out and sorted(p.name for p in home.rglob("*")) == before
    text = (home.parent / "before_buying/parts.md").read_text()
    assert "0.5A" in text and "1.5 A goes through it" in text
    (tmp_path / "empty").mkdir()
    assert "parts.csv" in bb.check(tmp_path / "empty")["why"]
