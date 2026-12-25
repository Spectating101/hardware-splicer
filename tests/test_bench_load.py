"""Everything on one supply together: each part alone may get by on it, and all of them may not."""
from hardware_splicer import splice_joins, splice_record

ROUTER = "Mains adapter of router"


def look(printer=(), router=("power_brick",), joins=(), more=()):
    use = lambda name, map_, mods: {"name": name, "map": map_, "modules": [{"module": m, "state": "used"} for m in mods]}  # noqa: E731
    return splice_joins.look(splice_record.checked({"devices": [use("printer", "inkjet-printer", printer), use("router", "wifi-router", router), *more],
                                                    "joins": [{"a": a, "b": "x", "need": n, "state": "not_known"} for a, n in joins]}))


CARRIAGE, SCANNER, READER = (f"printer/{m}/{i}" for m, i in (("carriage_axis", 1), ("scanner_axis", 1), ("carriage_encoder", 0)))


def test_two_motors_on_one_adapter_are_added_up():
    alone = look(["scanner_axis"], joins=[(ROUTER, SCANNER)])
    assert [j["state"] for j in alone["joins"]] == ["fits"] and alone["supplies"][0]["state"] == "enough"
    both = look(["carriage_axis", "scanner_axis"], joins=[(ROUTER, CARRIAGE), (ROUTER, SCANNER)])
    [s] = both["supplies"]
    assert (s["least_a"], s["most_a"], s["gives_a"]) == (0.67, 1.41, [1.0, 1.5]) and s["state"] == "not certain"
    assert {j["state"] for j in both["joins"]} == {"not_known"}  # the one that fits alone does not say so any more
    assert "not alone on it" in next(j for j in both["joins"] if j["need"] == SCANNER)["says"]


def test_what_the_supply_feeds_at_home_counts_too():
    """The router's own board hangs on the same adapter: with a printer's two motors beside it the adapter is overloaded, and nothing on it may run."""
    got = look(["carriage_axis", "scanner_axis"], router=("power_brick", "main_board"), joins=[(ROUTER, CARRIAGE), (ROUTER, SCANNER)])
    [s] = got["supplies"]
    assert [x["part"] for x in s["loads"] if x["inside"]] == ["Main board"] and s["least_a"] == 1.67 and s["state"] == "too much"
    assert {j["state"] for j in got["joins"]} == {"refused"}
    carriage = next(r for r in got["runs"] if r["module"] == "carriage_axis")
    assert carriage["state"] == "refused" and carriage["tracks"] == {}
    assert "supply of its own" in carriage["says"]


def test_a_supply_that_only_works_at_home_is_no_question():
    assert look(router=("power_brick", "main_board"))["supplies"] == []


def test_a_part_without_a_figure_is_named_and_never_counted_as_nothing():
    got = look(["carriage_encoder", "scanner_axis"], joins=[(ROUTER, SCANNER), (ROUTER, READER)])
    [s] = got["supplies"]
    named = [x["part"] for x in s["loads"] if not x["a"]]
    assert s["without_figure"] == named
    if named:
        assert s["state"] == "not certain" and named[0] in s["says"]


def test_a_refused_join_draws_nothing():
    got = look(["carriage_axis", "scanner_axis"], joins=[("Power supply of printer", CARRIAGE), (ROUTER, SCANNER)])
    assert [x["module"] for s in got["supplies"] if s["supply"] == ROUTER for x in s["loads"]] == ["scanner_axis"]
    assert next(j for j in got["joins"] if j["need"] == CARRIAGE)["state"] == "refused"


def test_adding_up_never_makes_a_join_better():
    order = {"fits": 0, "reckoned": 0, "not_known": 1, "missing": 2, "refused": 2}
    for printer, joins in ((["carriage_axis"], [(ROUTER, CARRIAGE)]), (["carriage_axis", "scanner_axis"], [(ROUTER, CARRIAGE), (ROUTER, SCANNER)]), (["scanner_axis"], [("USB sockets of router", SCANNER)])):
        for router in (("power_brick",), ("power_brick", "main_board")):
            together = {j["need"]: j["state"] for j in look(printer, router, joins)["joins"]}
            for a, need in joins:
                single = look([need.split("/")[1]], ("power_brick",), [(a, need)])["joins"][0]["state"]
                assert order[together[need]] >= order[single], (need, router)
