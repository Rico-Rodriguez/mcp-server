"""Document store and search.

Pure Python, no network calls, no model downloads. Search is a small
TF-IDF cosine ranking over title, tags, question, and answer text, with a
plain keyword overlap signal blended in. I call it "semantic-ish" in the
README on purpose: it ranks paraphrases that share weighted terms better
than raw substring search, but it is not embedding-based semantic search,
and I do not claim otherwise.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by do does for from how i if in is it me my of on or "
    "the to was what when who why will with you your".split()
)


class Document(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)


class StoreError(Exception):
    """Raised when the dataset cannot be loaded or fails validation."""


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _weighted_text(doc: Document) -> str:
    # Title and tags count double: they are the densest signal in a small
    # Q&A dataset.
    return " ".join(
        [doc.title, doc.title, doc.question, doc.answer, " ".join(doc.tags), " ".join(doc.tags)]
    )


class DocumentStore:
    def __init__(self, documents: list[Document], topic_allowlist: tuple[str, ...] = ()) -> None:
        self._allowlist = {t.casefold() for t in topic_allowlist}
        self._docs = [d for d in documents if self._in_scope(d)]
        self._by_id = {d.id: d for d in self._docs}
        self._build_index()

    @classmethod
    def from_file(cls, path: Path, topic_allowlist: tuple[str, ...] = ()) -> "DocumentStore":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise StoreError(f"data file not found: {path}") from exc
        except json.JSONDecodeError as exc:
            raise StoreError(f"data file is not valid JSON: {path}: {exc}") from exc
        if not isinstance(raw, list) or not raw:
            raise StoreError("data file must contain a non-empty JSON array of documents")
        try:
            documents = [Document.model_validate(item) for item in raw]
        except ValidationError as exc:
            raise StoreError(f"data file failed document schema validation: {exc}") from exc
        ids = [d.id for d in documents]
        if len(ids) != len(set(ids)):
            raise StoreError("data file contains duplicate document ids")
        return cls(documents, topic_allowlist=topic_allowlist)

    def _in_scope(self, doc: Document) -> bool:
        return not self._allowlist or doc.topic.casefold() in self._allowlist

    def _build_index(self) -> None:
        doc_count = max(len(self._docs), 1)
        self._tf: dict[str, Counter[str]] = {}
        df: Counter[str] = Counter()
        for doc in self._docs:
            counts = Counter(_tokens(_weighted_text(doc)))
            self._tf[doc.id] = counts
            for term in counts:
                df[term] += 1
        self._idf = {
            term: math.log((doc_count + 1) / (count + 1)) + 1.0 for term, count in df.items()
        }
        self._norms = {
            doc_id: math.sqrt(sum((c * self._idf.get(t, 1.0)) ** 2 for t, c in counts.items()))
            or 1.0
            for doc_id, counts in self._tf.items()
        }

    @property
    def document_count(self) -> int:
        return len(self._docs)

    def list_topics(self) -> list[dict]:
        counts = Counter(d.topic for d in self._docs)
        return [
            {"topic": topic, "document_count": count}
            for topic, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    def get(self, document_id: str) -> Document | None:
        return self._by_id.get(document_id)

    def search(self, query: str, topic: str | None = None, limit: int = 5) -> list[dict]:
        query_counts = Counter(_tokens(query))
        if not query_counts:
            return []
        query_weights = {t: c * self._idf.get(t, 1.0) for t, c in query_counts.items()}
        query_norm = math.sqrt(sum(w * w for w in query_weights.values())) or 1.0
        query_terms = set(query_counts)

        scored: list[tuple[float, Document]] = []
        for doc in self._docs:
            if topic and doc.topic.casefold() != topic.casefold():
                continue
            counts = self._tf[doc.id]
            dot = sum(
                weight * counts.get(term, 0) * self._idf.get(term, 1.0)
                for term, weight in query_weights.items()
            )
            cosine = dot / (query_norm * self._norms[doc.id])
            overlap = len(query_terms & set(counts)) / max(len(query_terms), 1)
            score = 0.8 * cosine + 0.2 * overlap
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda pair: (-pair[0], pair[1].id))

        results = []
        for score, doc in scored[:limit]:
            results.append(
                {
                    "id": doc.id,
                    "title": doc.title,
                    "topic": doc.topic,
                    "score": round(score, 4),
                    "snippet": _snippet(doc.answer),
                    "tags": doc.tags,
                }
            )
        return results


def _snippet(text: str, max_chars: int = 240) -> str:
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0]
    return cut + "..."
