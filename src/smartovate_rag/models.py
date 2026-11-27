"""Domain objects shared by the ingestion pipeline and the RAG engine."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawDocument:
    """A file as fetched from S3 or the local disk, before parsing."""

    source: str  # s3://bucket/key or a local path
    filename: str
    doc_type: str  # pdf | docx | md | txt
    data: bytes
    last_modified: datetime | None = None


@dataclass
class Document:
    """A parsed document: clean text plus its metadata."""

    text: str
    source: str
    filename: str
    doc_type: str
    last_modified: datetime | None = None


@dataclass
class Chunk:
    """A segment of a document, optionally carrying its embedding."""

    text: str
    source: str
    filename: str
    doc_type: str
    chunk_index: int
    last_modified: datetime | None = None
    embedding: list[float] | None = field(default=None, repr=False)

    def to_index_document(self, ingested_at: datetime) -> dict:
        """Serialise the chunk to the OpenSearch document format."""
        if self.embedding is None:
            raise ValueError("Chunk has no embedding")
        return {
            "embedding": self.embedding,
            "text": self.text,
            "source": self.source,
            "filename": self.filename,
            "doc_type": self.doc_type,
            "chunk_index": self.chunk_index,
            "last_modified": (
                self.last_modified.isoformat() if self.last_modified else None
            ),
            "ingested_at": ingested_at.isoformat(),
        }


@dataclass
class RetrievedChunk:
    """A chunk returned by the k-NN search, with its similarity score."""

    text: str
    source: str
    filename: str
    chunk_index: int
    score: float


@dataclass
class SourceReference:
    """A source shown to the user, numbered as in the prompt context."""

    id: int
    filename: str
    source: str
    url: str
    snippet: str
    score: float
    cited: bool


@dataclass
class RagAnswer:
    """Final answer of the RAG engine."""

    answer: str
    sources: list[SourceReference]
    answered_from_context: bool
    model_id: str
    usage: dict = field(default_factory=dict)
