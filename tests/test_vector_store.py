"""US 2.1 / 2.2 / 3.1 and Bug 2 — OpenSearch vector store."""

import pytest
from opensearchpy import exceptions as os_exc

from smartovate_rag.errors import UpstreamTimeoutError
from smartovate_rag.models import Chunk
from smartovate_rag.vector_store import (
    OpenSearchVectorStore,
    build_index_body,
    build_knn_query,
    is_retryable_opensearch_error,
)


class FakeIndices:
    def __init__(self, exists=False):
        self._exists = exists
        self.created = None

    def exists(self, index):
        return self._exists

    def create(self, index, body):
        self.created = (index, body)
        self._exists = True

    def delete(self, index):
        self._exists = False


class FakeOpenSearch:
    def __init__(self, timeouts: int = 0):
        self.indices = FakeIndices()
        self.timeouts = timeouts
        self.search_calls = 0
        self.bulk_bodies: list[str] = []

    def search(self, index, body):
        self.search_calls += 1
        if self.timeouts > 0:
            self.timeouts -= 1
            raise os_exc.ConnectionTimeout("TIMEOUT", "timed out", None)
        return {"hits": {"hits": [{
            "_score": 0.9,
            "_source": {"text": "chunk", "source": "s3://b/a.md",
                        "filename": "a.md", "chunk_index": 2},
        }]}}

    def bulk(self, body, **kwargs):
        self.bulk_bodies.append(body)
        documents = body[1::2]
        return {"errors": False, "items": [
            {"index": {"status": 201, "_id": str(i)}} if doc["text"] != "bad"
            else {"index": {"status": 400, "error": {"type": "mapper_parsing_exception"}}}
            for i, doc in enumerate(documents)
        ]}


def make_chunk(i: int) -> Chunk:
    return Chunk(text=f"t{i}", source="s3://b/a.md", filename="a.md",
                 doc_type="md", chunk_index=i, embedding=[0.1, 0.2])


def test_index_body_matches_titan_dimension():
    body = build_index_body(1024)
    assert body["settings"]["index"]["knn"] is True
    vector = body["mappings"]["properties"]["embedding"]
    assert vector["type"] == "knn_vector"
    assert vector["dimension"] == 1024


def test_knn_query_excludes_vector_from_response():
    query = build_knn_query([0.1, 0.2], k=5)
    assert query["size"] == 5
    assert query["query"]["knn"]["embedding"] == {"vector": [0.1, 0.2], "k": 5}
    assert query["_source"]["excludes"] == ["embedding"]


def test_ensure_index_creates_only_once():
    client = FakeOpenSearch()
    store = OpenSearchVectorStore(client, "kb", dimensions=1024)
    assert store.ensure_index() is True
    assert store.ensure_index() is False
    assert client.indices.created[0] == "kb"


def test_bulk_index_counts_documents_in_batches():
    client = FakeOpenSearch()
    store = OpenSearchVectorStore(client, "kb")
    result = store.bulk_index([make_chunk(i) for i in range(5)], batch_size=2)
    assert result.indexed == 5
    assert result.failed == 0
    assert len(client.bulk_bodies) == 3  # 2 + 2 + 1
    action, document = client.bulk_bodies[0][:2]
    assert action == {"index": {"_index": "kb"}}
    assert set(document) >= {"embedding", "text", "source", "filename"}


def test_bulk_index_counts_rejected_documents():
    chunks = [make_chunk(0), make_chunk(1)]
    chunks[1].text = "bad"
    result = OpenSearchVectorStore(FakeOpenSearch(), "kb").bulk_index(chunks)
    assert (result.indexed, result.failed) == (1, 1)
    assert "mapper_parsing_exception" in result.errors[0]


def test_bulk_index_counts_lost_batch_as_failed():
    class BrokenOpenSearch(FakeOpenSearch):
        def bulk(self, body, **kwargs):
            raise os_exc.TransportError(400, "mapper_parsing_exception", {})

    store = OpenSearchVectorStore(BrokenOpenSearch(), "kb", initial_wait=0)
    result = store.bulk_index([make_chunk(i) for i in range(3)])
    assert result.indexed == 0
    assert result.failed == 3


def test_search_returns_chunks_with_sources():
    store = OpenSearchVectorStore(FakeOpenSearch(), "kb")
    hits = store.search([0.1, 0.2], k=5)
    assert hits[0].source == "s3://b/a.md"
    assert hits[0].chunk_index == 2
    assert hits[0].score == 0.9


def test_search_retries_timeouts_with_backoff():
    client = FakeOpenSearch(timeouts=2)
    store = OpenSearchVectorStore(client, "kb", max_attempts=3, initial_wait=0)
    assert len(store.search([0.1], k=1)) == 1
    assert client.search_calls == 3


def test_search_raises_504_error_after_retries():
    client = FakeOpenSearch(timeouts=10)
    store = OpenSearchVectorStore(client, "kb", max_attempts=2, initial_wait=0)
    with pytest.raises(UpstreamTimeoutError):
        store.search([0.1], k=1)


@pytest.mark.parametrize("status,expected", [(429, True), (503, True), (400, False)])
def test_retryable_status_codes(status, expected):
    assert is_retryable_opensearch_error(os_exc.TransportError(status, "x", {})) is expected
