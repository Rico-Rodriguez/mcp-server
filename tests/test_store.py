"""Unit tests for the document store and search ranking."""

from pathlib import Path

import pytest

from mcp_server.config import Settings
from mcp_server.store import DocumentStore, StoreError

DATA = Path(__file__).resolve().parents[1] / "data" / "documents.json"


@pytest.fixture(scope="module")
def store() -> DocumentStore:
    return DocumentStore.from_file(DATA)


def test_dataset_loads(store):
    assert store.document_count == 14


def test_list_topics_counts_add_up(store):
    topics = store.list_topics()
    assert sum(t["document_count"] for t in topics) == 14
    names = {t["topic"] for t in topics}
    assert "Claims" in names
    assert "Coverage Basics" in names


def test_search_waiting_period_ranks_waiting_doc_first(store):
    results = store.search("how long is the waiting period for a new policy")
    assert results
    assert results[0]["id"] == "doc-003"


def test_search_claims_question_returns_claims_doc(store):
    results = store.search("how do I file a claim after flood damage")
    assert results
    assert results[0]["topic"] == "Claims"


def test_search_topic_filter(store):
    results = store.search("deductible premium price", topic="Premiums and Deductibles")
    assert results
    assert all(r["topic"] == "Premiums and Deductibles" for r in results)


def test_search_limit(store):
    results = store.search("coverage policy", limit=2)
    assert len(results) <= 2


def test_search_gibberish_returns_nothing(store):
    assert store.search("zxqvbn unrelatedterm") == []


def test_get_document(store):
    doc = store.get("doc-004")
    assert doc is not None
    assert "claim" in doc.title.lower() or "claim" in doc.question.lower()


def test_get_missing_document(store):
    assert store.get("doc-999") is None


def test_topic_allowlist_scopes_the_store():
    scoped = DocumentStore.from_file(DATA, topic_allowlist=("Claims",))
    assert scoped.document_count == 3
    assert {t["topic"] for t in scoped.list_topics()} == {"Claims"}
    assert scoped.get("doc-001") is None  # Coverage Basics is out of scope


def test_missing_data_file_raises_store_error(tmp_path):
    with pytest.raises(StoreError):
        DocumentStore.from_file(tmp_path / "nope.json")


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("MCP_MAX_RESULTS", "3")
    monkeypatch.setenv("MCP_TOPIC_ALLOWLIST", "Claims, Coverage Basics")
    settings = Settings.from_env()
    assert settings.max_results == 3
    assert settings.topic_allowlist == ("Claims", "Coverage Basics")
