"""RAG engine: orchestrates retrieval (US 3.1) and generation (US 3.2)."""

import logging
from urllib.parse import urlparse

from .embeddings import TitanEmbedder
from .generator import NO_ANSWER, ClaudeGenerator, extract_citations, is_no_answer
from .models import RagAnswer, RetrievedChunk, SourceReference
from .vector_store import OpenSearchVectorStore

logger = logging.getLogger(__name__)

SNIPPET_CHARS = 300


class RagService:
    """Question -> embedding -> k-NN search -> prompt -> Claude -> answer."""

    def __init__(
        self,
        embedder: TitanEmbedder,
        store: OpenSearchVectorStore,
        generator: ClaudeGenerator,
        s3_client=None,
        top_k: int = 5,
        min_score: float = 0.0,
        history_max_turns: int = 6,
        presigned_url_ttl_s: int = 3600,
    ):
        self.embedder = embedder
        self.store = store
        self.generator = generator
        self._s3 = s3_client
        self.top_k = top_k
        self.min_score = min_score
        self.history_max_turns = history_max_turns
        self.presigned_url_ttl_s = presigned_url_ttl_s

    def retrieve(self, question: str, top_k: int | None = None) -> list[RetrievedChunk]:
        """US 3.1 — embed the question with the same model as the chunks and
        return the Top-K closest chunks above the score threshold."""
        vector = self.embedder.embed(question)
        chunks = self.store.search(vector, k=top_k or self.top_k)
        return [chunk for chunk in chunks if chunk.score >= self.min_score]

    def answer(
        self,
        question: str,
        history: list[dict] | None = None,
        top_k: int | None = None,
    ) -> RagAnswer:
        """US 3.2 — answer a question from the knowledge base, with sources."""
        chunks = self.retrieve(question, top_k)
        if not chunks:
            # Nothing relevant: answering would mean hallucinating (Bug 1).
            logger.info("No context retrieved for question, skipping LLM call")
            return RagAnswer(
                answer=NO_ANSWER,
                sources=[],
                answered_from_context=False,
                model_id=self.generator.model_id,
            )

        generation = self.generator.generate(
            question, chunks, history, self.history_max_turns
        )
        answered = not is_no_answer(generation.text)
        cited = extract_citations(generation.text) if answered else set()
        sources = [
            SourceReference(
                id=i,
                filename=chunk.filename,
                source=chunk.source,
                url=self.link_for(chunk.source),
                snippet=chunk.text[:SNIPPET_CHARS],
                score=round(chunk.score, 4),
                cited=i in cited,
            )
            for i, chunk in enumerate(chunks, start=1)
        ]
        logger.info(
            "Answered with %d chunks, cited=%s, usage=%s",
            len(chunks), sorted(cited), generation.usage,
        )
        return RagAnswer(
            answer=generation.text,
            sources=sources,
            answered_from_context=answered,
            model_id=self.generator.model_id,
            usage=generation.usage,
        )

    def link_for(self, source: str) -> str:
        """Clickable link to a source document.

        S3 objects are private, so a short-lived presigned URL is generated.
        """
        parsed = urlparse(source)
        if parsed.scheme != "s3" or self._s3 is None:
            return source
        try:
            return self._s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": parsed.netloc, "Key": parsed.path.lstrip("/")},
                ExpiresIn=self.presigned_url_ttl_s,
            )
        except Exception:  # a missing link must never break an answer
            logger.warning("Cannot presign %s", source, exc_info=True)
            return source
