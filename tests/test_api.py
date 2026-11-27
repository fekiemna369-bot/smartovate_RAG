"""FastAPI endpoints, with the RAG service replaced by fakes."""

import pytest
from fastapi.testclient import TestClient

from smartovate_rag.api import app, get_rag_service
from smartovate_rag.embeddings import TitanEmbedder
from smartovate_rag.errors import UpstreamTimeoutError
from smartovate_rag.generator import ClaudeGenerator
from smartovate_rag.rag import RagService

from .conftest import FakeBedrock, FakeStore


@pytest.fixture
def client(sample_chunks):
    bedrock = FakeBedrock(answer="Escalader sous 15 minutes [1].")
    service = RagService(
        TitanEmbedder(bedrock, dimensions=4),
        FakeStore(sample_chunks),
        ClaudeGenerator(bedrock),
    )
    app.dependency_overrides[get_rag_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_chat_returns_answer_and_sources(client):
    response = client.post("/api/chat", json={
        "question": "Que faire pour un incident P1 ?",
        "history": [{"role": "user", "content": "Bonjour"},
                    {"role": "assistant", "content": "Bonjour !"}],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["answer"].endswith("[1].")
    assert body["sources"][0]["cited"] is True
    assert body["sources"][0]["filename"] == "incidents.md"


def test_search_returns_top_k(client):
    response = client.post("/api/search", json={"question": "P1", "top_k": 1})
    assert response.status_code == 200
    assert len(response.json()["hits"]) == 1


def test_validation_rejects_empty_question(client):
    assert client.post("/api/chat", json={"question": ""}).status_code == 422


def test_opensearch_timeout_maps_to_504():
    class TimeoutService:
        def answer(self, *args, **kwargs):
            raise UpstreamTimeoutError("slow")

    app.dependency_overrides[get_rag_service] = lambda: TimeoutService()
    try:
        response = TestClient(app).post("/api/chat", json={"question": "q"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 504


def test_missing_configuration_maps_to_503(monkeypatch):
    from smartovate_rag.config import get_settings

    monkeypatch.setenv("OPENSEARCH_ENDPOINT", "")
    get_settings.cache_clear()
    get_rag_service.cache_clear()
    try:
        response = TestClient(app).post("/api/chat", json={"question": "q"})
    finally:
        get_settings.cache_clear()
        get_rag_service.cache_clear()
    assert response.status_code == 503
    assert "OPENSEARCH_ENDPOINT" in response.json()["detail"]
