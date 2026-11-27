"""Centralised configuration, loaded from environment variables or a `.env` file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Every field can be overridden by an env variable
    of the same name in upper case (e.g. ``OPENSEARCH_ENDPOINT``)."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    aws_region: str = "us-east-1"

    # Amazon Bedrock models
    embedding_model_id: str = "amazon.titan-embed-text-v2:0"
    # Titan Text Embeddings V2 supports 256, 512 or 1024 dimensions.
    embedding_dimensions: int = 1024
    generation_model_id: str = "anthropic.claude-3-haiku-20240307-v1:0"
    # Temperature 0 keeps answers deterministic and limits hallucinations.
    generation_temperature: float = 0.0
    generation_max_tokens: int = 1024

    # Amazon OpenSearch Serverless
    opensearch_endpoint: str = ""
    opensearch_index: str = "smartovate-kb"
    opensearch_timeout_s: int = 30

    # Source documents
    documents_bucket: str = ""
    documents_prefix: str = ""

    # Chunking, expressed in (estimated) tokens
    chunk_size_tokens: int = 800
    chunk_overlap_ratio: float = 0.10

    # Retrieval / generation
    top_k: int = 5
    min_score: float = 0.0
    history_max_turns: int = 6

    # Resilience
    max_retries: int = 5
    presigned_url_ttl_s: int = 3600

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
