"""Retry helpers: exponential backoff with jitter (rate limiting, timeouts)."""

import logging
from collections.abc import Callable

from botocore.exceptions import ClientError
from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

logger = logging.getLogger(__name__)

# Bedrock error codes worth retrying: throttling and transient unavailability.
RETRYABLE_AWS_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "ServiceUnavailableException",
        "ModelNotReadyException",
        "InternalServerException",
        "ModelTimeoutException",
    }
)


def is_retryable_aws_error(exc: BaseException) -> bool:
    """Return True if a botocore error is transient and should be retried."""
    if isinstance(exc, ClientError):
        return exc.response.get("Error", {}).get("Code") in RETRYABLE_AWS_CODES
    return False


def make_retrying(
    predicate: Callable[[BaseException], bool],
    max_attempts: int = 5,
    initial_wait: float = 1.0,
    max_wait: float = 30.0,
) -> Retrying:
    """Build a tenacity Retrying object with exponential backoff + jitter.

    Waits are about initial_wait * 2^n seconds (+ random jitter), capped at
    max_wait. The last exception is re-raised once all attempts are exhausted.
    """
    return Retrying(
        retry=retry_if_exception(predicate),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(multiplier=initial_wait, max=max_wait),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
