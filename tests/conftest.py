"""Shared test fakes: no test talks to AWS."""

import io
import json

import pytest
from botocore.exceptions import ClientError

from smartovate_rag.models import RetrievedChunk


def throttling_error(operation: str = "InvokeModel") -> ClientError:
    return ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}},
        operation,
    )


class FakeBedrock:
    """Minimal bedrock-runtime client: deterministic embeddings + canned answers."""

    def __init__(self, answer: str = "Réponse [1].", fail_times: int = 0):
        self.answer = answer
        self.fail_times = fail_times
        self.invoke_calls: list[dict] = []
        self.converse_calls: list[dict] = []

    def invoke_model(self, **kwargs):
        self.invoke_calls.append(kwargs)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise throttling_error()
        text = json.loads(kwargs["body"])["inputText"]
        dims = json.loads(kwargs["body"])["dimensions"]
        vector = [float((len(text) + i) % 7) for i in range(dims)]
        return {"body": io.BytesIO(json.dumps({"embedding": vector}).encode())}

    def converse(self, **kwargs):
        self.converse_calls.append(kwargs)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": self.answer}]}},
            "usage": {"inputTokens": 100, "outputTokens": 20},
        }


class FakeStore:
    """In-memory replacement for OpenSearchVectorStore."""

    def __init__(self, hits: list[RetrievedChunk] | None = None):
        self.hits = hits or []
        self.indexed = []
        self.searches: list[tuple] = []

    def search(self, vector, k=5):
        self.searches.append((vector, k))
        return self.hits[:k]

    def bulk_index(self, chunks, batch_size=100):
        from smartovate_rag.vector_store import BulkResult

        chunks = list(chunks)
        self.indexed.extend(chunks)
        return BulkResult(indexed=len(chunks))


@pytest.fixture
def sample_chunks() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            text="Un incident P1 doit être escaladé en moins de 15 minutes.",
            source="s3://kb-bucket/procedures/incidents.md",
            filename="incidents.md",
            chunk_index=0,
            score=0.82,
        ),
        RetrievedChunk(
            text="Le nouvel arrivant reçoit ses accès AWS SSO le premier jour.",
            source="s3://kb-bucket/rh/onboarding.md",
            filename="onboarding.md",
            chunk_index=3,
            score=0.55,
        ),
    ]
