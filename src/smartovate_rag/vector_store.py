"""Amazon OpenSearch Serverless vector store.

- US 2.1: k-NN index whose dimension matches Titan Embeddings.
- US 2.2: bulk insertion of vectors + chunk text + source path, with counts
  of successes / failures in the logs.
- US 3.1: k-NN query returning the Top-K closest chunks and their sources.
- Bug 2 (timeouts): explicit client timeout, and retries with exponential
  backoff on timeouts, connection errors, HTTP 429 and 5xx responses.

Note: vector search collections in OpenSearch Serverless do not support
custom document IDs, so documents are indexed with auto-generated IDs and
the chunk identity is kept in the ``source`` / ``chunk_index`` fields.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone

from opensearchpy import exceptions as os_exc

from .errors import UpstreamTimeoutError, UpstreamUnavailableError
from .models import Chunk, RetrievedChunk
from .resilience import make_retrying

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def is_retryable_opensearch_error(exc: BaseException) -> bool:
    """Timeouts, connection problems, throttling and 5xx are transient."""
    if isinstance(exc, os_exc.ConnectionError):  # includes ConnectionTimeout
        return True
    if isinstance(exc, os_exc.TransportError):
        return exc.status_code in _RETRYABLE_STATUS
    return False


def build_index_body(dimensions: int) -> dict:
    """Index settings and mappings for the k-NN index.

    HNSW (faiss engine) gives fast approximate nearest neighbour search.
    Titan vectors are normalised, so L2 distance ranks like cosine similarity.
    """
    return {
        "settings": {"index": {"knn": True}},
        "mappings": {
            "properties": {
                "embedding": {
                    "type": "knn_vector",
                    "dimension": dimensions,
                    "method": {
                        "name": "hnsw",
                        "engine": "faiss",
                        "space_type": "l2",
                        "parameters": {"ef_construction": 128, "m": 16},
                    },
                },
                "text": {"type": "text"},
                "source": {"type": "keyword"},
                "filename": {"type": "keyword"},
                "doc_type": {"type": "keyword"},
                "chunk_index": {"type": "integer"},
                "last_modified": {"type": "date"},
                "ingested_at": {"type": "date"},
            }
        },
    }


def build_knn_query(vector: Sequence[float], k: int) -> dict:
    """k-NN query body; the embedding itself is excluded from the response."""
    return {
        "size": k,
        "_source": {"excludes": ["embedding"]},
        "query": {"knn": {"embedding": {"vector": list(vector), "k": k}}},
    }


@dataclass
class BulkResult:
    """Outcome of a bulk indexing run."""

    indexed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def create_opensearch_client(endpoint: str, region: str, timeout: int = 30):
    """OpenSearch client authenticated with SigV4 for the ``aoss`` service."""
    import boto3
    from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection

    host = endpoint.replace("https://", "").replace("http://", "").rstrip("/")
    credentials = boto3.Session().get_credentials()
    return OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=AWSV4SignerAuth(credentials, region, "aoss"),
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=timeout,
        pool_maxsize=20,
    )


class OpenSearchVectorStore:
    """Read / write access to the k-NN index."""

    def __init__(
        self,
        client,
        index: str,
        dimensions: int = 1024,
        max_attempts: int = 5,
        initial_wait: float = 1.0,
    ):
        self._client = client
        self.index = index
        self.dimensions = dimensions
        self._retrying = make_retrying(
            is_retryable_opensearch_error, max_attempts, initial_wait=initial_wait
        )

    # --- index management (US 2.1) -------------------------------------
    def ensure_index(self) -> bool:
        """Create the index if needed. Returns True if it was created."""
        if self._client.indices.exists(index=self.index):
            return False
        self._client.indices.create(
            index=self.index, body=build_index_body(self.dimensions)
        )
        logger.info("Created k-NN index %s (dim=%d)", self.index, self.dimensions)
        return True

    def delete_index(self) -> None:
        """Delete the index if it exists."""
        if self._client.indices.exists(index=self.index):
            self._client.indices.delete(index=self.index)
            logger.info("Deleted index %s", self.index)

    # --- indexing (US 2.2) ---------------------------------------------
    def bulk_index(self, chunks: Iterable[Chunk], batch_size: int = 100) -> BulkResult:
        """Insert embedded chunks with the ``_bulk`` API, ``batch_size`` at a time.

        Failures are counted and logged, never raised, so one bad batch does
        not stop the ingestion.
        """
        result = BulkResult()
        ingested_at = datetime.now(timezone.utc)
        batch: list[dict] = []
        for chunk in chunks:
            batch.append(chunk.to_index_document(ingested_at))
            if len(batch) >= batch_size:
                self._send_batch(batch, result)
                batch = []
        if batch:
            self._send_batch(batch, result)
        logger.info(
            "Bulk indexing finished: %d indexed, %d failed", result.indexed, result.failed
        )
        return result

    def _send_batch(self, documents: list[dict], result: BulkResult) -> None:
        # NDJSON body: one action line followed by one document line.
        body: list[dict] = []
        for document in documents:
            body.append({"index": {"_index": self.index}})
            body.append(document)
        try:
            response = self._retrying(self._client.bulk, body=body)
        except Exception as exc:  # whole batch lost: count it and continue
            logger.error("Bulk batch of %d documents failed: %s", len(documents), exc)
            result.failed += len(documents)
            result.errors.append(str(exc))
            return
        for item in response.get("items", []):
            outcome = item.get("index", {})
            if outcome.get("status", 500) < 300:
                result.indexed += 1
            else:
                result.failed += 1
                logger.warning("Document rejected by OpenSearch: %s", outcome.get("error"))
                result.errors.append(str(outcome.get("error")))

    # --- search (US 3.1) -----------------------------------------------
    def search(self, vector: Sequence[float], k: int = 5) -> list[RetrievedChunk]:
        """Return the k chunks closest to ``vector``.

        Raises:
            UpstreamTimeoutError: OpenSearch kept timing out after retries.
            UpstreamUnavailableError: OpenSearch kept failing after retries.
        """
        try:
            response = self._retrying(
                self._client.search, index=self.index, body=build_knn_query(vector, k)
            )
        except os_exc.ConnectionTimeout as exc:
            raise UpstreamTimeoutError("OpenSearch search timed out") from exc
        except (os_exc.ConnectionError, os_exc.TransportError) as exc:
            if is_retryable_opensearch_error(exc):
                raise UpstreamUnavailableError("OpenSearch is unavailable") from exc
            raise

        return [
            RetrievedChunk(
                text=hit["_source"]["text"],
                source=hit["_source"]["source"],
                filename=hit["_source"].get("filename", ""),
                chunk_index=hit["_source"].get("chunk_index", 0),
                score=float(hit["_score"]),
            )
            for hit in response["hits"]["hits"]
        ]
