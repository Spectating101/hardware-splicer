"""MCP server — expose Hardware-Splicer compile engine to any MCP client.

Run:
  PYTHONPATH=src python -m hardware_splicer.mcp_server

Requires: pip install mcp  (see requirements-mcp.txt)
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any, Sequence

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import TextContent, Tool
except ImportError as exc:  # pragma: no cover - optional dependency
    print(
        "Hardware-Splicer MCP requires the 'mcp' package.\n"
        "  pip install -r requirements-mcp.txt\n",
        file=sys.stderr,
    )
    raise SystemExit(1) from exc

from . import engineering_toolbelt, sdk, sdk_tools

app = Server("hardware-splicer")


def _tool_result(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=sdk.dump_json(payload))]


@app.list_tools()
async def list_tools() -> list[Tool]:
    # the engine tools keep their raw payloads over MCP; the toolbelt lists them too, for the workbench and REST
    return _core_tools() + [Tool(name=t.name, description=t.description, inputSchema=t.schema)
                            for t in engineering_toolbelt.tool_specs() if t.name not in sdk_tools.NAMES]


def _core_tools() -> list[Tool]:
    return [Tool(**spec) for spec in sdk_tools.specs()]



@app.call_tool()
async def call_tool(name: str, arguments: dict[str, Any] | None) -> Sequence[TextContent]:
    args = arguments or {}

    if name in sdk_tools.NAMES:  # in a worker thread: a compile must not stall the server
        return _tool_result(await asyncio.to_thread(sdk_tools.call, name, args))
    if name in engineering_toolbelt.TOOLS:
        return _tool_result(await asyncio.to_thread(engineering_toolbelt.call, name, args))

    raise ValueError(f"Unknown tool: {name}")


async def main() -> None:
    from .outside_tools_setup import load_tools_env

    load_tools_env()  # where the outside tools live, from hs-tools' tools.env; set variables win
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
