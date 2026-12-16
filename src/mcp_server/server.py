"""MCP server exposing a small flood insurance Q&A dataset as tools.

Transport: stdio (the MCP default for local clients). stdout carries the
JSON-RPC stream, so all logging goes to stderr. Every tool returns the
same envelope:

    success: {"ok": true, ...payload}
    failure: {"ok": false, "error": {"code": ..., "message": ..., "field": ...}}

Callers never have to guess whether a plain-looking result is an error.
"""

from __future__ import annotations

import logging
import sys

from mcp.server.fastmcp import FastMCP

from .config import Settings
from .store import DocumentStore, StoreError

logger = logging.getLogger("flood_docs_mcp")


def _error(code: str, message: str, field: str | None = None) -> dict:
    error: dict = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    return {"ok": False, "error": error}


def build_server(settings: Settings | None = None) -> FastMCP:
    settings = settings or Settings.from_env()
    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        store = DocumentStore.from_file(settings.data_path, settings.topic_allowlist)
    except StoreError as exc:
        logger.error("failed to load dataset: %s", exc)
        raise
    logger.info(
        "loaded %d documents from %s (topic_allowlist=%s)",
        store.document_count,
        settings.data_path,
        list(settings.topic_allowlist) or "all",
    )

    mcp = FastMCP(settings.server_name)

    @mcp.tool()
    def search_documents(query: str, topic: str | None = None, limit: int = 5) -> dict:
        """Search the flood insurance Q&A documents.

        Ranks documents by TF-IDF cosine similarity plus keyword overlap
        over title, question, answer, and tags.

        Args:
            query: Natural language question or keywords. Required, 2 to 500 characters.
            topic: Optional exact topic filter, as returned by list_topics.
            limit: Maximum results to return, 1 to the server max (default max 10).
        """
        logger.info("search_documents query=%r topic=%r limit=%r", query, topic, limit)
        if not isinstance(query, str) or len(query.strip()) < 2:
            return _error("invalid_input", "query must be at least 2 characters", "query")
        if len(query) > 500:
            return _error("invalid_input", "query must be at most 500 characters", "query")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            return _error("invalid_input", "limit must be a positive integer", "limit")
        effective_limit = min(limit, settings.max_results)
        if topic is not None:
            known = {t["topic"].casefold() for t in store.list_topics()}
            if topic.casefold() not in known:
                return _error(
                    "unknown_topic",
                    f"topic not in scope or not found: {topic!r}. Call list_topics for valid topics.",
                    "topic",
                )
        results = store.search(query.strip(), topic=topic, limit=effective_limit)
        return {"ok": True, "query": query.strip(), "count": len(results), "results": results}

    @mcp.tool()
    def get_document(document_id: str) -> dict:
        """Fetch one full document by its id, for example "doc-004".

        Args:
            document_id: The document id returned by search_documents.
        """
        logger.info("get_document document_id=%r", document_id)
        if not isinstance(document_id, str) or not document_id.strip():
            return _error("invalid_input", "document_id must be a non-empty string", "document_id")
        doc = store.get(document_id.strip())
        if doc is None:
            return _error("not_found", f"no document with id {document_id.strip()!r} in scope")
        return {"ok": True, "document": doc.model_dump()}

    @mcp.tool()
    def list_topics() -> dict:
        """List the topics in scope and how many documents each one has.

        Takes no arguments. Use a returned topic name as the topic filter
        for search_documents.
        """
        logger.info("list_topics")
        topics = store.list_topics()
        return {"ok": True, "count": len(topics), "topics": topics}

    @mcp.resource("docs://{document_id}")
    def document_resource(document_id: str) -> str:
        """Read one document as an MCP resource (same data as get_document)."""
        doc = store.get(document_id)
        if doc is None:
            raise ValueError(f"no document with id {document_id!r} in scope")
        return f"# {doc.title}\n\nTopic: {doc.topic}\n\nQ: {doc.question}\n\nA: {doc.answer}\n"

    return mcp


def main() -> None:
    server = build_server()
    server.run()  # stdio transport


if __name__ == "__main__":
    main()
