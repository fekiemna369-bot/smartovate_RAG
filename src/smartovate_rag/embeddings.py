"""US 1.2 (part 2) / US 3.1 — Vectorisation with Amazon Titan Text Embeddings.

The same embedder is used at ingestion time (chunks) and at query time
(user question), which guarantees both live in the same vector space.
"""

import json
import logging

from botocore.exceptions import ClientError

from .errors import UpstreamUnavailableError
from .resilience import is_retryable_aws_error, make_retrying

logger = logging.getLogger(__name__)

# Titan V2 accepts up to 8k tokens; truncate defensively (~4 chars/token).
MAX_INPUT_CHARS = 30_000


class TitanEmbedder:
    """Generate embeddings through the Bedrock ``InvokeModel`` API.

    Throttling errors (rate limiting) are retried with exponential backoff.
    """

    def __init__(
        self,
        client,
        model_id: str = "amazon.titan-embed-text-v2:0",
        dimensions: int = 1024,
        max_attempts: int = 5,
        initial_wait: float = 1.0,
    ):
        self._client = client
        self.model_id = model_id
        self.dimensions = dimensions
        self._retrying = make_retrying(
            is_retryable_aws_error, max_attempts, initial_wait=initial_wait
        )

    def embed(self, text: str) -> list[float]:
        """Return the embedding vector of a text.

        Raises:
            UpstreamUnavailableError: Bedrock is still throttling after retries.
        """
        body = json.dumps(
            {
                "inputText": text[:MAX_INPUT_CHARS],
                "dimensions": self.dimensions,
                "normalize": True,
            }
        )
        try:
            response = self._retrying(
                self._client.invoke_model,
                modelId=self.model_id,
                body=body,
                contentType="application/json",
                accept="application/json",
            )
        except ClientError as exc:
            if is_retryable_aws_error(exc):
                raise UpstreamUnavailableError(
                    "Bedrock embeddings are throttled, try again later"
                ) from exc
            raise
        payload = json.loads(response["body"].read())
        return payload["embedding"]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embed several texts (Titan V2 has no batch endpoint for InvokeModel)."""
        return [self.embed(text) for text in texts]
