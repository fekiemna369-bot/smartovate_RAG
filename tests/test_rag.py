"""US 3.1 / 3.2 and Bug 1 — prompt, citations, anti-hallucination."""

from smartovate_rag.embeddings import TitanEmbedder
from smartovate_rag.generator import (
    NO_ANSWER,
    SYSTEM_PROMPT,
    ClaudeGenerator,
    build_user_message,
    extract_citations,
    normalise_history,
)
from smartovate_rag.ingest import run_ingestion
from smartovate_rag.models import RawDocument
from smartovate_rag.rag import RagService

from .conftest import FakeBedrock, FakeStore


def make_service(bedrock, store, s3=None, min_score=0.0) -> RagService:
    return RagService(
        embedder=TitanEmbedder(bedrock, dimensions=4, initial_wait=0),
        store=store,
        generator=ClaudeGenerator(bedrock, initial_wait=0),
        s3_client=s3,
        min_score=min_score,
    )


def test_prompt_contains_numbered_context_and_question(sample_chunks):
    message = build_user_message("Comment gérer un P1 ?", sample_chunks)
    assert '<source id="1" file="incidents.md">' in message
    assert '<source id="2" file="onboarding.md">' in message
    assert message.endswith("Question : Comment gérer un P1 ?")


def test_system_prompt_forbids_answers_outside_context():
    assert "UNIQUEMENT" in SYSTEM_PROMPT
    assert NO_ANSWER in SYSTEM_PROMPT


def test_extract_citations():
    assert extract_citations("A [1]. B [2][3]. C [1, 4].") == {1, 2, 3, 4}
    assert extract_citations("Pas de source.") == set()


def test_normalise_history_alternates_roles():
    history = [
        {"role": "assistant", "content": "Bonjour !"},
        {"role": "user", "content": "Q1"},
        {"role": "user", "content": "Q1 bis"},
        {"role": "assistant", "content": "R1"},
        {"role": "user", "content": "question sans réponse"},
    ]
    messages = normalise_history(history, max_turns=6)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"][0]["text"] == "Q1\n\nQ1 bis"


def test_answer_uses_claude_with_temperature_zero(sample_chunks):
    bedrock = FakeBedrock(answer="Escalader en moins de 15 minutes [1].")
    service = make_service(bedrock, FakeStore(sample_chunks))

    result = service.answer("Comment gérer un incident P1 ?")

    call = bedrock.converse_calls[0]
    assert call["inferenceConfig"]["temperature"] == 0.0
    assert call["system"][0]["text"] == SYSTEM_PROMPT
    assert result.answered_from_context is True
    assert [s.cited for s in result.sources] == [True, False]
    assert result.sources[0].filename == "incidents.md"


def test_no_context_means_no_llm_call():
    bedrock = FakeBedrock()
    result = make_service(bedrock, FakeStore([])).answer("Quelle est la météo ?")
    assert result.answer == NO_ANSWER
    assert result.answered_from_context is False
    assert bedrock.converse_calls == []


def test_low_score_chunks_are_filtered(sample_chunks):
    bedrock = FakeBedrock(answer="R [1]")
    service = make_service(bedrock, FakeStore(sample_chunks), min_score=0.6)
    assert [c.filename for c in service.retrieve("q")] == ["incidents.md"]


def test_model_saying_it_does_not_know_cites_nothing(sample_chunks):
    bedrock = FakeBedrock(answer=NO_ANSWER)
    result = make_service(bedrock, FakeStore(sample_chunks)).answer("Prix du Bitcoin ?")
    assert result.answered_from_context is False
    assert not any(s.cited for s in result.sources)


def test_s3_sources_get_presigned_links(sample_chunks):
    class FakeS3:
        def generate_presigned_url(self, op, Params, ExpiresIn):
            return f"https://signed/{Params['Bucket']}/{Params['Key']}"

    service = make_service(FakeBedrock(), FakeStore(sample_chunks), s3=FakeS3())
    result = service.answer("q")
    assert result.sources[0].url == "https://signed/kb-bucket/procedures/incidents.md"


def test_ingestion_pipeline_end_to_end():
    store = FakeStore()
    docs = [
        RawDocument("s3://b/ok.md", "ok.md", "md", "# Titre\n\nContenu.".encode()),
        RawDocument("s3://b/broken.pdf", "broken.pdf", "pdf", b"garbage"),
    ]
    report = run_ingestion(docs, TitanEmbedder(FakeBedrock(), dimensions=4), store)
    assert report.documents_seen == 2
    assert report.documents_ok == 1
    assert "s3://b/broken.pdf" in report.documents_failed
    assert report.chunks_indexed == 1
    assert store.indexed[0].embedding is not None
