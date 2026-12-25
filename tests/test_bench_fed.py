"""What a fed part does at any voltage: the same borders as the verdict of a join, and no figure that nobody published."""
from __future__ import annotations

from hardware_splicer import bench_fed as bf, splice_ask as sa, splice_joins as sj
from hardware_splicer.splice_map import maps


def _asked():
    return [(m["id"], x["id"], n) for m in maps().values() for x in m["modules"] for n in x["needs"] if n["what"] == "power" and bf.bands(n.get("figures") or {})]


def test_the_bands_and_the_verdict_of_a_join_never_disagree():
    seen = 0
    for device, module, need in _asked():
        rows = bf.bands(need["figures"])
        assert rows[0]["from_v"] == 0 and rows[-1]["to_v"] is None and all(a["to_v"] == b["from_v"] for a, b in zip(rows, rows[1:])), (device, module)
        for tenth in range(1, 320):
            volts = tenth / 10 + 0.013  # never on a border
            does, verdict = bf.at(rows, volts)["does"], sa.compare({"figures": {"v": need["figures"]["v"], **{k: need["figures"][k] for k in ("limit_v", "full_v", "start_v") if k in need["figures"]}}}, {"figures": {"v": volts}})["verdict"]
            assert (does == bf.DIES) == (verdict == sa.DESTROYS), (device, module, volts, does, verdict)
            assert (does == bf.OFF or does == bf.HOLDS and "start_v" not in need["figures"]) == (verdict == sa.NO_FIT), (device, module, volts, does, verdict)
            assert (does == bf.HOLDS and "start_v" in need["figures"]) == (verdict == sa.LOW), (device, module, volts, does, verdict)
            seen += 1
    assert seen > 3000


def test_a_phone_board_has_five_borders_and_a_part_without_a_limit_says_so():
    phone = next(n for d, m, n in _asked() if (d, m) == ("phone-android-cracked", "main_board"))
    rows = bf.bands(phone["figures"])
    assert [(b["to_v"], b["does"]) for b in rows] == [(3.2, "off"), (3.6, "holds"), (3.7, "holds"), (4.4, "runs"), (4.45, "beyond"), (None, "may die")]
    assert "does not start" in bf.at(rows, 3.4)["says"]
    assert "destroyed" not in rows[-1]["says"] and "label" in rows[-1]["says"]  # 4.45 V is what its own pack gives, not the volts at which it dies
    fan = next(n for d, m, n in _asked() if (d, m) == ("laptop", "cooler"))
    assert "Nobody published" in bf.bands(fan["figures"])[-1]["says"]


def test_mains_and_makes_that_differ_get_no_bands():
    assert bf.bands({"v_by_model": [12, 21], "a": 10}) == [] == bf.bands({"v_ac": [100, 240]}) == bf.bands({})


def test_of_a_supply_that_wanders_the_worst_counts():
    need = {"key": "Laptop/main_board/0", "device": "Laptop", "module": "main_board", "part": "Main board", "what": "power", "by": "charger socket", "figures": {"v": [18, 20.5], "limit_v": 25}}
    row = lambda volts: bf.fed([{**need, "sources": [{"name": "S", "volts": volts}]}], [{"a": "S", "need": need["key"]}])[0]  # noqa: E731
    assert [row(v)["does"] for v in ([19, 20], [17, 20], [19, 24], [12, 30])] == ["runs", "off", "beyond", "may die"]
    assert bf.fed([{**need, "sources": []}], [])[0]["says"] == "Nothing feeds it."


def test_the_joins_answer_carries_it():
    have, by = [{"name": "Laptop"}, {"name": "Wi-Fi router"}], ["laptop", "wifi-router"]
    rec = {"devices": [], "made": [], "links": {}, "about": [], "steps": [], "taken": [{"name": "Cooler", "device": "Laptop", "module": "cooler", "map": "laptop"}, {"name": "Adapter", "device": "Wi-Fi router", "module": "power_brick", "map": "wifi-router"}],
           "joins": [{"a": "Mains adapter of Wi-Fi router", "b": "Cooler", "need": "Laptop/cooler/0", "state": "fits"}]}
    got = sj.look(rec, have, by)
    fan = next(r for r in got["fed"] if r["module"] == "cooler")
    assert fan["given"] == [12, 12] and fan["does"] == "may die"
    assert next(j for j in got["joins"] if j["need"] == "Laptop/cooler/0")["state"] == "refused"
