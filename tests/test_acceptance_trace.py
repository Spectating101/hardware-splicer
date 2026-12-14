import json

from hardware_splicer import acceptance_trace as trace


def test_lanes_are_sampled_once_a_second_with_their_bands_and_the_last_row():
    rows = [(k * 0.02, 1.0 + k * 0.001, k % 100 < 50) for k in range(251)]   # 5 s of 20 ms steps
    picked = trace.sample(rows, 0.02)
    assert [r[0] for r in picked] == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    sc = trace.scenario("x", ["a failure"], picked,
                        [trace.analog("p", "Pressure", "bar", lambda r: r[1], band=(0.9, 1.1), limit=2),
                         trace.analog("q", "Moving band", "bar", lambda r: r[1], band_of=lambda r: (r[0], r[0] + 1)),
                         trace.digital("on", "Pump", lambda r: r[2])], events=[(2.0, "fault")])
    assert sc["ok"] is False and sc["t"] == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    p, q, on = sc["lanes"]
    assert p["band"] == [0.9, 1.1] and p["limit"] == 2 and p["values"][1] == 1.05
    assert q["band_lo"][2] == 2.0 and q["band_hi"][2] == 3.0
    assert on["kind"] == "digital" and on["values"] == [1, 0, 1, 0, 1, 0]
    assert sc["events"] == [{"t": 2.0, "label": "fault"}]


def test_the_trace_file_names_its_format_and_job(tmp_path):
    out = trace.write(tmp_path / "traces.json", "job", [], note="n")
    assert json.loads(out.read_text()) == {"format": trace.FORMAT, "job": "job", "note": "n", "suite": None,
                                           "scenarios": []}
    suite = tmp_path / "acceptance.py"
    suite.write_text("print(1)\n")
    out = trace.write(tmp_path / "t2.json", "job", [], suite=suite)
    assert json.loads(out.read_text())["suite"] == trace.suite_fingerprint(suite) and len(trace.suite_fingerprint(suite)) == 12


def test_a_suite_that_builds_on_another_changes_fingerprint_with_it(tmp_path):
    (tmp_path / "base").mkdir()
    (tmp_path / "plc").mkdir()
    base, suite = tmp_path / "base" / "acceptance.py", tmp_path / "plc" / "acceptance.py"
    base.write_text("LIMIT = 5\n")
    suite.write_text("# suite builds on: ../base/acceptance.py\nprint(1)\n")
    before = trace.suite_fingerprint(suite)
    base.write_text("LIMIT = 6\n")
    assert trace.suite_fingerprint(suite) != before
