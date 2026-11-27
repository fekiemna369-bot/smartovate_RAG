"""US 1.2 — chunking and Titan embeddings."""

import json

import pytest
from botocore.exceptions import ClientError

from smartovate_rag.chunking import chunk_document, estimate_tokens
from smartovate_rag.embeddings import TitanEmbedder
from smartovate_rag.errors import UpstreamUnavailableError
from smartovate_rag.models import Document

from .conftest import FakeBedrock


def make_document(paragraphs: int) -> Document:
    text = "\n\n".join(
        f"Paragraphe {i}. " + "Le cloud AWS permet de déployer rapidement. " * 8
        for i in range(paragraphs)
    )
    return Document(text=text, source="s3://b/doc.md", filename="doc.md", doc_type="md")


def test_chunks_respect_size_and_keep_metadata():
    chunks = chunk_document(make_document(60), chunk_size_tokens=800)
    assert len(chunks) > 1
    assert all(estimate_tokens(c.text) <= 800 for c in chunks)
    # All chunks but the last are within the 500-1000 token target.
    assert all(estimate_tokens(c.text) >= 500 for c in chunks[:-1])
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert {c.source for c in chunks} == {"s3://b/doc.md"}


def test_consecutive_chunks_overlap_by_about_ten_percent():
    chunks = chunk_document(make_document(60), chunk_size_tokens=800, overlap_ratio=0.1)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        # Longest prefix of the current chunk found at the end of the previous one.
        shared = max(
            n for n in range(len(current.text) + 1)
            if previous.text.endswith(current.text[:n])
        )
        assert 40 <= estimate_tokens(current.text[:shared]) <= 80


def test_heading_starts_a_new_chunk_when_current_is_well_filled():
    body = "Phrase de contenu technique. " * 100  # ~725 tokens
    doc = Document(text=f"# Section A\n\n{body}\n# Section B\n\nFin.",
                   source="x", filename="x.md", doc_type="md")
    chunks = chunk_document(doc, chunk_size_tokens=800)
    assert "# Section B" not in chunks[0].text
    assert "# Section B" in chunks[1].text


def test_short_document_gives_one_chunk():
    chunks = chunk_document(make_document(1))
    assert len(chunks) == 1


def test_invalid_overlap_rejected():
    with pytest.raises(ValueError):
        chunk_document(make_document(1), overlap_ratio=1.5)


def test_embedder_sends_titan_v2_payload():
    bedrock = FakeBedrock()
    vector = TitanEmbedder(bedrock, dimensions=256).embed("bonjour")
    assert len(vector) == 256
    call = bedrock.invoke_calls[0]
    assert call["modelId"] == "amazon.titan-embed-text-v2:0"
    assert json.loads(call["body"]) == {
        "inputText": "bonjour", "dimensions": 256, "normalize": True
    }


def test_embedder_retries_on_throttling():
    bedrock = FakeBedrock(fail_times=2)
    embedder = TitanEmbedder(bedrock, dimensions=8, max_attempts=3, initial_wait=0)
    assert len(embedder.embed("x")) == 8
    assert len(bedrock.invoke_calls) == 3


def test_embedder_gives_up_after_max_attempts():
    bedrock = FakeBedrock(fail_times=10)
    embedder = TitanEmbedder(bedrock, dimensions=8, max_attempts=2, initial_wait=0)
    with pytest.raises(UpstreamUnavailableError):
        embedder.embed("x")
    assert len(bedrock.invoke_calls) == 2


def test_embedder_does_not_retry_access_denied():
    class DeniedBedrock(FakeBedrock):
        def invoke_model(self, **kwargs):
            self.invoke_calls.append(kwargs)
            raise ClientError({"Error": {"Code": "AccessDeniedException"}}, "InvokeModel")

    bedrock = DeniedBedrock()
    with pytest.raises(ClientError):
        TitanEmbedder(bedrock, initial_wait=0).embed("x")
    assert len(bedrock.invoke_calls) == 1
