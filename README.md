# Flood Docs MCP Server

A small MCP (Model Context Protocol) server I built to show how I would put a document collection behind tools that an AI agent can call safely. It serves a sample set of flood insurance questions and answers. An MCP client, for example Claude Code or any other MCP host, can search the documents, fetch one in full, and list what topics exist.

The dataset is 14 short documents that I wrote for this project in the style of public consumer guidance. It is sample content only. It is not official guidance and it contains no internal or real program data.

## Why I built it this way

At work I build LLM systems that have to answer from authoritative documents, with guardrails and evaluation around them. The pattern that keeps showing up is simple: the model is the easy part. The hard part is giving the model governed access to the right documents, with clear tool contracts, validation, and errors a caller can act on. That is what this server practices, at a size anyone can read in one sitting.

## Tools

| Tool | Input | Returns |
| --- | --- | --- |
| `search_documents` | `query` (string, required), `topic` (optional filter), `limit` (optional, default 5) | Ranked matches with id, title, topic, score, snippet, and tags |
| `get_document` | `document_id` (string, for example `doc-004`) | The full document: title, topic, question, answer, tags |
| `list_topics` | none | Every topic in scope with its document count |

There is also one resource, `docs://{document_id}`, which returns a document as plain markdown text. Tools are the main interface. The resource exists so clients that prefer reading resources over calling tools can still get the same data.

Every tool returns the same envelope:

```json
{ "ok": true, "...": "payload" }
```

```json
{ "ok": false, "error": { "code": "not_found", "message": "no document with id 'doc-999' in scope" } }
```

Error codes used today: `invalid_input`, `unknown_topic`, `not_found`. A caller never has to guess whether a normal looking result is actually an error.

## How search works

Search is TF-IDF cosine similarity over title, question, answer, and tags, blended with a plain keyword overlap score. Title and tags count double because they carry the most signal in a small Q&A set. It ranks related wording better than substring matching, and it needs no network calls and no model downloads.

I want to be straight about the limit: this is not embedding based semantic search. If I took this further, I would swap the ranking layer for embeddings with a vector store, keep the same tool contracts, and add an eval set to prove the swap actually improved results before shipping it.

## Architecture

```
MCP client (Claude Code, MCP inspector, test code)
        |
        |  JSON-RPC over stdio
        v
server.py    FastMCP server (official mcp Python SDK 1.30.0)
             3 tools + 1 resource, input validation, error envelope
        |
        v
store.py     DocumentStore: loads and validates the dataset with
             pydantic, builds the TF-IDF index, applies topic scoping
        |
        v
data/documents.json    14 sample documents

config.py    Settings from environment variables (see .env.example)
```

Files:

- `src/mcp_server/server.py` defines the tools and the error envelope.
- `src/mcp_server/store.py` owns loading, schema validation, and search. It has no MCP code in it, so it can be unit tested on its own.
- `src/mcp_server/config.py` reads environment settings.
- `tests/` holds unit tests for the store and tests that call the tools, including one end to end test that spawns the real server over stdio.
- `scripts/smoke_test.py` is the manual check I ran below.

## Auth and scoping

Two honest notes here.

First, transport. This server runs over stdio, which is local trust: the client process already runs as you, on your machine. There is no network listener and nothing to log in to. If this moved to a shared HTTP deployment, it would need real authentication and transport security in front of it. The `MCP_ACCESS_TOKEN` setting is reserved for that layer. The stdio server does not check it, and I am not going to pretend otherwise.

Second, scoping, which is enforced in code today. `MCP_TOPIC_ALLOWLIST` limits which topics exist as far as any caller can tell. Documents outside the allowlist are filtered out at load time, so search, fetch, topic listing, and the resource all agree on what is in scope. Asking for an out of scope document returns the same `not_found` error as a document that does not exist. On top of that, the tools are read only. There is no write path to the dataset at all.

## Observability

stdout belongs to the JSON-RPC stream, so all logging goes to stderr. The server logs dataset load (document count, data path, active allowlist) and one line per tool call with its arguments. A real run produced lines like these:

```
2026-12-16 02:19:30,532 INFO flood_docs_mcp loaded 14 documents from /home/hatch/workspace/ai-native-proof/mcp-server/data/documents.json (topic_allowlist=all)
2026-12-16 02:19:30,573 INFO flood_docs_mcp search_documents query='how do I file a claim after flood damage' topic=None limit=5
2026-12-16 02:19:30,576 INFO flood_docs_mcp get_document document_id='doc-004'
```

Set `MCP_LOG_LEVEL=DEBUG` for more, `WARNING` for less.

## Configuration

All settings are environment variables, all optional. See `.env.example` for the commented list.

| Variable | Default | What it does |
| --- | --- | --- |
| `MCP_SERVER_NAME` | `flood-docs-mcp` | Name reported in the MCP handshake |
| `MCP_DATA_PATH` | bundled `data/documents.json` | Dataset file to serve |
| `MCP_LOG_LEVEL` | `INFO` | Logging level, stderr only |
| `MCP_MAX_RESULTS` | `10` | Hard cap on search results, whatever the caller asks for |
| `MCP_TOPIC_ALLOWLIST` | empty (all topics) | Comma separated topics to scope the server to |
| `MCP_ACCESS_TOKEN` | empty | Reserved for HTTP deployments, not checked over stdio |

## Run it

Needs Python 3.11 or newer. Tested on Python 3.12.3 with mcp SDK 1.30.0, pydantic 2.14.4, and pytest 9.2.0.

```bash
cd mcp-server
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Start the server (it waits on stdio, it will not print a banner in your terminal):

```bash
.venv/bin/flood-docs-mcp
# or
.venv/bin/python -m mcp_server
```

Point an MCP host at it. Example client config:

```json
{
  "mcpServers": {
    "flood-docs": {
      "command": "/path/to/mcp-server/.venv/bin/flood-docs-mcp",
      "env": { "MCP_LOG_LEVEL": "INFO" }
    }
  }
}
```

Or run the smoke test, which spawns the server with the official MCP client SDK and calls the tools:

```bash
.venv/bin/python scripts/smoke_test.py
```

## Real output from my smoke test

Ran `scripts/smoke_test.py` against the server on Dec 15, 2026 (Dec 16 UTC). This is captured output, trimmed only where a long result list is marked as an excerpt.

Tool list:

```
TOOLS: ['search_documents', 'get_document', 'list_topics']
```

`list_topics` with no arguments (excerpt, 7 topics total):

```json
{
  "ok": true,
  "count": 7,
  "topics": [
    { "topic": "Claims", "document_count": 3 },
    { "topic": "Coverage Basics", "document_count": 3 },
    { "topic": "Elevation and Flood Zones", "document_count": 2 },
    { "topic": "Premiums and Deductibles", "document_count": 2 },
    { "topic": "Waiting Periods and Timing", "document_count": 2 }
  ]
}
```

`search_documents` with query "how do I file a claim after flood damage" returned 5 results. The top result:

```json
{
  "id": "doc-004",
  "title": "How do I file a flood insurance claim?",
  "topic": "Claims",
  "score": 0.5981,
  "snippet": "Contact your insurer or agent as soon as possible to report the loss and start the claim. Document damage with photos and video before cleanup, keep receipts for temporary repairs, and separate damaged from undamaged property. An adjuster...",
  "tags": ["claims", "proof of loss", "adjuster", "damage documentation"]
}
```

`get_document` with `document_id` "doc-004" returned the full document, including the full answer text ending with the sample content note. The same call with `document_id` "doc-999" returned the structured error shown in the envelope section above.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Result from my run on Dec 15, 2026:

```
...................                                                      [100%]
19 passed in 2.11s
```

What is covered: dataset loading and schema failures, topic counts, search ranking (the waiting period question ranks the waiting period document first), topic filtering, result limits, the topic allowlist scoping, every tool called through the FastMCP tool manager, structured errors for bad input, an unknown topic, and a missing document, and one end to end test that starts the server as a subprocess over stdio, lists its tools, and calls search through the MCP client SDK.

## What I would do next

- Swap TF-IDF for embedding based retrieval behind the same tool contracts, with a small golden question set to measure whether ranking actually improved.
- Add per call timing and result count metrics to the stderr logs, in a format a log shipper can parse.
- If this ever served real documents, move to an HTTP transport with real authentication, per caller topic permissions instead of one global allowlist, and an audit log of who fetched what.

## One thing to know about the dependency pin

`requirements.txt` and `pyproject.toml` pin the mcp SDK to the 1.x line (`mcp>=1.2,<2`). I installed 2.3.0 first and found that the 2.x SDK renamed FastMCP and changed the server API. Rather than build a portfolio piece on a moving target, I pinned the stable 1.x line and noted it here. The version in use is 1.30.0.
