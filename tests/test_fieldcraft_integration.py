"""Tests for the FieldCraft CLI MCP integration (run without fieldcraft-cli installed)."""
from __future__ import annotations

import sys

import pytest

from hardware_splicer import engineering_toolbelt as tb
from hardware_splicer.integrations import fieldcraft


def test_probe_chunks_covers_ranges_exactly():
    assert fieldcraft.probe_chunks(0) == []
    assert fieldcraft.probe_chunks(1) == [(1, 1)]
    assert fieldcraft.probe_chunks(9999) == [(1, 9999)]
    assert fieldcraft.probe_chunks(10000) == [(1, 9999), (10000, 10000)]

    chunks = fieldcraft.probe_chunks(25000, size=9999)
    assert chunks == [(1, 9999), (10000, 19998), (19999, 25000)]
    covered = [node for first, last in chunks for node in range(first, last + 1)]
    assert covered == list(range(1, 25001))
    assert all(last - first + 1 <= 10000 for first, last in chunks)

    with pytest.raises(ValueError):
        fieldcraft.probe_chunks(10, size=0)
    with pytest.raises(ValueError):
        fieldcraft.probe_chunks(10, size=10001)


def test_fieldcraft_cli_honours_env_and_returns_none_for_missing(tmp_path, monkeypatch):
    fake = tmp_path / "fieldcraft-cli"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake))
    assert fieldcraft.fieldcraft_cli() == fake

    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    assert fieldcraft.fieldcraft_cli() is None


def test_link_stall_check_raises_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    step = tmp_path / "link.step"
    step.write_text("ISO-10303-21;\n", encoding="utf-8")
    with pytest.raises(fieldcraft.FieldCraftUnavailable):
        fieldcraft.link_stall_check(
            step,
            [0],
            [1],
            [0.0, 0.0, 0.0],
            1.5,
            material=tb.DEFAULT_PLA_MATERIAL,
        )


def test_hs_fem_link_check_returns_ok_false_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(tmp_path / "missing-cli"))
    env = tb.call(
        "hs_fem_link_check",
        {
            "step": str(tmp_path / "link.step"),
            "clamp_faces": [0],
            "load_faces": [1],
            "axis_mm": [0.0, 0.0, 0.0],
            "effort_nm": 1.5,
        },
    )
    assert not env["ok"]
    assert env["problems"]
    assert "100% infill" in (env["claim_boundary"] or "")


def test_fieldcraft_session_against_fake_mcp_server(tmp_path, monkeypatch):
    fake_cli = tmp_path / "fake-fieldcraft-cli"
    fake_cli.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "for raw in sys.stdin:\n"
        "    raw = raw.strip()\n"
        "    if not raw:\n"
        "        continue\n"
        "    req = json.loads(raw)\n"
        "    method = req.get('method')\n"
        "    req_id = req.get('id')\n"
        "    if method == 'initialize':\n"
        "        resp = {'jsonrpc': '2.0', 'id': req_id, 'result': {'protocolVersion': '2024-11-05', 'capabilities': {}}}\n"
        "        sys.stdout.write(json.dumps(resp) + '\\n')\n"
        "        sys.stdout.flush()\n"
        "    elif method == 'notifications/initialized':\n"
        "        continue\n"
        "    elif method == 'tools/call':\n"
        "        args = (req.get('params') or {}).get('arguments') or {}\n"
        "        cmd = args.get('command')\n"
        "        if cmd == 'fail.cmd':\n"
        "            result = {'isError': True, 'content': [{'type': 'text', 'text': 'simulated failure'}]}\n"
        "        else:\n"
        "            payload = {'ok': True, 'out': {'command': cmd, 'params': args.get('params')}}\n"
        "            result = {'isError': False, 'content': [{'type': 'text', 'text': json.dumps(payload)}]}\n"
        "        sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req_id, 'result': result}) + '\\n')\n"
        "        sys.stdout.flush()\n",
        encoding="utf-8",
    )
    fake_cli.chmod(0o755)
    monkeypatch.setenv("HARDWARE_SPLICER_FIELDCRAFT_CLI", str(fake_cli))

    with fieldcraft.FieldCraftSession(tmp_path) as fc:
        out = fc.execute("geometry.bodies", {"all": True})
        assert out == {"command": "geometry.bodies", "params": {"all": True}}
        with pytest.raises(fieldcraft.FieldCraftError, match="simulated failure"):
            fc.execute("fail.cmd", {})
