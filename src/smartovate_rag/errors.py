"""Application exceptions, mapped to HTTP status codes by the API layer."""


class RagError(Exception):
    """Base class for all application errors."""


class UpstreamTimeoutError(RagError):
    """An AWS dependency (OpenSearch, Bedrock) did not answer in time -> 504."""


class UpstreamUnavailableError(RagError):
    """An AWS dependency is throttling or unavailable after retries -> 503."""


class ExtractionError(RagError):
    """A document could not be parsed."""


class ConfigurationError(RagError):
    """A required setting (e.g. OPENSEARCH_ENDPOINT) is missing -> 503."""
