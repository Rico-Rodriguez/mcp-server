"""Tests that call the tools the way a client does.

Two layers:
1. Direct calls through the FastMCP tool manager (fast, checks the
   envelope, validation, and error codes).
2. One real end-to-end test: spawn the server over stdio with the MCP
   client SDK, list the tools, and call one, exactly like Claude Code or
   any other MCP host would.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from mcp_server.config import Settings  # noqa: E402
from mcp_server.server import build_server  # noqa: E402


@pytest.fixture(scope="module")
def server():
    return build_server(Settings(data_path=ROOT / "data" / "documents.json"))


def call(server, name, arguments):
    return asyncio.run(_call(server, name, arguments))


async def _call(server, name, arguments):
    result = await server.call_tool(name, arguments)
    # FastMCP returns (content_blocks, structured_dict) in 1.x when the
    # tool returns a dict; fall back to parsing the text block.
    if isinstance(result, tuple):
        return result[1]
    return json.loads(result[0].text)


def test_search_documents_tool(server):
    out = call(server, "search_documents", {"query": "waiting period new policy"})
    assert out["ok"] is True
    assert out["count"] >= 1
    assert out["results"][0]["id"] == "doc-003"


def test_get_document_tool(server):
    out = call(server, "get_document", {"document_id": "doc-006"})
    assert out["ok"] is True
    assert out["document"]["id"] == "doc-006"
    assert "elevation" in out["document"]["title"].lower()


def test_list_topics_tool(server):
    out = call(server, "list_topics", {})
    assert out["ok"] is True
    assert out["count"] >= 5


def test_search_validation_error_is_structured(server):
    out = call(server, "search_documents", {"query": "x"})
    assert out["ok"] is False
    assert out["error"]["code"] == "invalid_input"
    assert out["error"]["field"] == "query"


def test_search_unknown_topic_error(server):
    out = call(server, "search_documents", {"query": "flood", "topic": "Nonsense"})
    assert out["ok"] is False
    assert out["error"]["code"] == "unknown_topic"


def test_get_missing_document_error(server):
    out = call(server, "get_document", {"document_id": "doc-999"})
    assert out["ok"] is False
    assert out["error"]["code"] == "not_found"


def test_stdio_end_to_end():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        env = dict(os.environ)
        env["PYTHONPATH"] = str(SRC)
        env["MCP_DATA_PATH"] = str(ROOT / "data" / "documents.json")
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server"], env=env
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = {t.name for t in tools.tools}
                assert {"search_documents", "get_document", "list_topics"} <= names
                result = await session.call_tool(
                    "search_documents", {"query": "how do I file a claim"}
                )
                payload = json.loads(result.content[0].text)
                assert payload["ok"] is True
                assert payload["results"][0]["topic"] == "Claims"
                return names, payload

    names, payload = asyncio.run(run())
    assert payload["count"] >= 1
