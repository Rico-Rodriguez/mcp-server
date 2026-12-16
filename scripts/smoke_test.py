"""Smoke test: spawn the server over stdio and call its tools for real.

Usage:
    .venv/bin/python scripts/smoke_test.py

Prints the tool list and the raw result of three tool calls, plus one
structured error. Server logs go to stderr, so stdout here stays readable.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


async def main() -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    env["MCP_DATA_PATH"] = str(ROOT / "data" / "documents.json")
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server"], env=env)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("TOOLS:", [t.name for t in tools.tools])

            for name, args in [
                ("list_topics", {}),
                ("search_documents", {"query": "how do I file a claim after flood damage"}),
                ("get_document", {"document_id": "doc-004"}),
                ("get_document", {"document_id": "doc-999"}),
            ]:
                result = await session.call_tool(name, args)
                payload = json.loads(result.content[0].text)
                print(f"\n== {name} {args} ==")
                print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
