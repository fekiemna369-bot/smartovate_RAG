"""Wire the concrete AWS-backed components from the settings."""

from .aws import bedrock_runtime_client, s3_client
from .config import Settings
from .embeddings import TitanEmbedder
from .errors import ConfigurationError
from .generator import ClaudeGenerator
from .rag import RagService
from .vector_store import OpenSearchVectorStore, create_opensearch_client


def build_embedder(settings: Settings) -> TitanEmbedder:
    return TitanEmbedder(
        bedrock_runtime_client(settings.aws_region),
        model_id=settings.embedding_model_id,
        dimensions=settings.embedding_dimensions,
        max_attempts=settings.max_retries,
    )


def build_vector_store(settings: Settings) -> OpenSearchVectorStore:
    if not settings.opensearch_endpoint:
        raise ConfigurationError("OPENSEARCH_ENDPOINT is not configured")
    client = create_opensearch_client(
        settings.opensearch_endpoint,
        settings.aws_region,
        timeout=settings.opensearch_timeout_s,
    )
    return OpenSearchVectorStore(
        client,
        index=settings.opensearch_index,
        dimensions=settings.embedding_dimensions,
        max_attempts=settings.max_retries,
    )


def build_rag_service(settings: Settings) -> RagService:
    generator = ClaudeGenerator(
        bedrock_runtime_client(settings.aws_region),
        model_id=settings.generation_model_id,
        temperature=settings.generation_temperature,
        max_tokens=settings.generation_max_tokens,
        max_attempts=settings.max_retries,
    )
    return RagService(
        embedder=build_embedder(settings),
        store=build_vector_store(settings),
        generator=generator,
        s3_client=s3_client(settings.aws_region),
        top_k=settings.top_k,
        min_score=settings.min_score,
        history_max_turns=settings.history_max_turns,
        presigned_url_ttl_s=settings.presigned_url_ttl_s,
    )
