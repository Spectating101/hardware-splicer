"""Model-written netlists must be opt-in on every entry point, matching REST."""

from __future__ import annotations

import asyncio
import inspect
import json
from typing import Any

import pytest

from hardware_splicer import jarvis_build as jarvis_module
from hardware_splicer import sdk


@pytest.fixture
def mcp_server() -> Any:
    # The default dev install does not include the legacy MCP SDK. Keep the
    # SDK/REST defaults covered there, and exercise MCP only with its extra.
    pytest.importorskip("mcp.server", reason="requires the optional legacy MCP SDK")
    pytest.importorskip("mcp.types", reason="requires the optional legacy MCP SDK")
    from hardware_splicer import mcp_server as server

    return server


@pytest.mark.parametrize(
    "func",
    [
        sdk.compose_design,
        sdk.compose_design_agent_loop,
        sdk.compose_agent_bench_loop,
        sdk.jarvis_build,
        jarvis_module.jarvis_build,
    ],
)
def test_allow_llm_first_defaults_to_false(func: Any) -> None:
    param = inspect.signature(func).parameters["allow_llm_first"]
    assert param.default is False


def test_rest_default_is_still_false() -> None:
    from hardware_splicer.api import ComposeRequest

    assert ComposeRequest(phrase="x").allow_llm_first is False


def test_mcp_tool_schemas_default_allow_llm_first_false(mcp_server: Any) -> None:
    tools = asyncio.run(mcp_server.list_tools())
    seen = {}
    for tool in tools:
        prop = (tool.inputSchema.get("properties") or {}).get("allow_llm_first")
        if prop is not None:
            seen[tool.name] = prop.get("default")
    # hs_compose, hs_compose_drc_agent, hs_compose_bench_loop and hs_jarvis_build had this switch, off by default. They are no longer offered
    # (24 December 2026: a sentence gave them no modules at all), so no tool in the list can ask a model for a netlist.
    assert seen == {}


@pytest.mark.parametrize(
    ("tool", "sdk_name", "args"),
    [
        ("hs_compose", "compose_design", {"phrase": "x"}),
        ("hs_compose_drc_agent", "compose_design_agent_loop", {"phrase": "x"}),
        ("hs_compose_bench_loop", "compose_agent_bench_loop", {"phrase": "x"}),
        ("hs_jarvis_build", "jarvis_build", {"goal": "x"}),
    ],
)
def test_a_withdrawn_tool_called_by_name_runs_nothing_and_says_where_to_go(
    monkeypatch: pytest.MonkeyPatch, mcp_server: Any,
    tool: str, sdk_name: str, args: dict[str, Any]
) -> None:
    calls: list[dict[str, Any]] = []

    def fake(*a: Any, **kw: Any) -> dict[str, Any]:
        calls.append(kw)
        return {"ok": True}

    monkeypatch.setattr(sdk, sdk_name, fake)
    # The handlers passed allow_llm_first on, off when left out. There is nothing to pass on now, whatever the caller sets.
    for given in (args, {**args, "allow_llm_first": True}):
        said = json.loads(asyncio.run(mcp_server.call_tool(tool, given))[0].text)
        assert said["ok"] is False and said["withdrawn"] is True and "hs_job_new" in said["use_instead"]
    assert not calls


def test_jarvis_build_skips_model_compose_unless_opted_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(jarvis_module, "llm_first_enabled", lambda: True)
    taken: list[str] = []

    def fake_llm_first(*a: Any, **kw: Any) -> dict[str, Any]:
        taken.append("llm_first")
        return {"ok": False, "compose_mode": "x", "compile_result": None}

    def fake_scratch(*a: Any, **kw: Any) -> dict[str, Any]:
        taken.append("scratch_only")
        return {"ok": False, "compose_mode": "scratch_pipeline", "compile_result": None}

    monkeypatch.setattr(jarvis_module, "_open_compose_llm_first", fake_llm_first)
    monkeypatch.setattr(jarvis_module, "_open_compose_scratch_only", fake_scratch)
    jarvis_module.jarvis_build("some goal", out_dir=tmp_path / "a")
    assert taken == ["scratch_only"]
    jarvis_module.jarvis_build("some goal", out_dir=tmp_path / "b", allow_llm_first=True)
    assert taken == ["scratch_only", "llm_first"]
