#!/usr/bin/env python
"""Talk to the server the way an MCP client does: start it, list its tools, call a few.

The other checks call the Python functions. This one goes through the protocol, over
stdio, so it also covers the start of the server, the registration of the tools and the
encoding of their answers. The server is started in read-only mode.

Usage:
    HA_URL=http://127.0.0.1:8123 HA_TOKEN=... uv run python scripts/ci/mcp_smoke.py
"""

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# (tool, arguments, what the decoded answer must satisfy)
CALLS = [
    ("get_server_mode", {}, lambda r: r.get("read_only") is True),
    ("get_system_info", {"info_type": "version"}, lambda r: bool(r)),
    ("list_items", {"item_type": "area"}, lambda r: isinstance(r, list | dict)),
    ("search_entities", {"query": "", "limit": 5}, lambda r: "error" not in r),
    ("list_services_tool", {}, lambda r: bool(r)),
]


def decode(result) -> object:
    """Return the answer of a tool as Python data."""
    texts = [c.text for c in result.content if getattr(c, "text", None) is not None]
    if not texts:
        return None
    decoded = []
    for text in texts:
        try:
            decoded.append(json.loads(text))
        except json.JSONDecodeError:
            decoded.append(text)
    return decoded[0] if len(decoded) == 1 else decoded


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app"],
        cwd=ROOT,
        env={**os.environ, "HASS_MCP_READ_ONLY": "true", "LOG_LEVEL": "WARNING"},
    )
    failures = 0
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        names = {tool.name for tool in (await session.list_tools()).tools}
        print(f"PASS  server started, {len(names)} tools listed")
        for name, arguments, accept in CALLS:
            if name not in names:
                print(f"FAIL  {name}: not registered")
                failures += 1
                continue
            result = await session.call_tool(name, arguments)
            answer = decode(result)
            error = answer.get("error") if isinstance(answer, dict) else None
            ok = not result.isError and not error and accept(answer)
            failures += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {name}  {str(error or answer)[:90]}")
    print(f"\n{len(CALLS) + 1 - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
