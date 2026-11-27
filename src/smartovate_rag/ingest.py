"""Ingestion pipeline (Epics 1 & 2): extract -> clean -> chunk -> embed -> index.

Usage:
    python -m smartovate_rag.ingest --source s3 --bucket my-bucket --prefix docs/
    python -m smartovate_rag.ingest --source local --path sample_docs --recreate-index
"""

import argparse
import logging
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .chunking import chunk_document
from .config import get_settings
from .embeddings import TitanEmbedder
from .errors import ExtractionError, RagError
from .extraction import iter_local_documents, iter_s3_documents, parse_document
from .logging_config import configure_logging
from .models import Chunk, RawDocument
from .vector_store import OpenSearchVectorStore

logger = logging.getLogger("smartovate_rag.ingest")


@dataclass
class IngestionReport:
    documents_seen: int = 0
    documents_ok: int = 0
    documents_failed: dict[str, str] = field(default_factory=dict)
    chunks_created: int = 0
    chunks_indexed: int = 0
    chunks_failed: int = 0
    duration_s: float = 0.0

    def log_summary(self) -> None:
        logger.info(
            "Ingestion done in %.1fs: %d/%d documents OK, %d chunks created, "
            "%d indexed, %d failed",
            self.duration_s, self.documents_ok, self.documents_seen,
            self.chunks_created, self.chunks_indexed, self.chunks_failed,
        )
        for source, reason in self.documents_failed.items():
            logger.error("FAILED %s: %s", source, reason)


def run_ingestion(
    raw_documents: Iterable[RawDocument],
    embedder: TitanEmbedder,
    store: OpenSearchVectorStore,
    chunk_size_tokens: int = 800,
    overlap_ratio: float = 0.10,
    batch_size: int = 50,
) -> IngestionReport:
    """Process documents one by one; a failing document never stops the run."""
    report = IngestionReport()
    started = time.perf_counter()
    buffer: list[Chunk] = []

    def flush() -> None:
        result = store.bulk_index(buffer, batch_size=batch_size)
        report.chunks_indexed += result.indexed
        report.chunks_failed += result.failed
        buffer.clear()

    for raw in raw_documents:
        report.documents_seen += 1
        try:
            document = parse_document(raw)
            chunks = chunk_document(document, chunk_size_tokens, overlap_ratio)
            for chunk in chunks:
                chunk.embedding = embedder.embed(chunk.text)
        except (ExtractionError, RagError) as exc:
            report.documents_failed[raw.source] = str(exc)
            continue
        except Exception as exc:  # unexpected error: log it, keep going
            logger.exception("Unexpected error on %s", raw.source)
            report.documents_failed[raw.source] = repr(exc)
            continue

        report.documents_ok += 1
        report.chunks_created += len(chunks)
        logger.info("%s -> %d chunks", raw.filename, len(chunks))
        buffer.extend(chunks)
        if len(buffer) >= batch_size:
            flush()

    if buffer:
        flush()
    report.duration_s = time.perf_counter() - started
    report.log_summary()
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Index documents into OpenSearch")
    parser.add_argument("--source", choices=["s3", "local"], default="s3")
    parser.add_argument("--bucket", default=settings.documents_bucket)
    parser.add_argument("--prefix", default=settings.documents_prefix)
    parser.add_argument("--path", type=Path, help="local folder (--source local)")
    parser.add_argument(
        "--recreate-index",
        action="store_true",
        help="delete and recreate the index (full re-indexing, avoids duplicates)",
    )
    parser.add_argument("--batch-size", type=int, default=50)
    args = parser.parse_args(argv)
    if args.source == "s3" and not args.bucket:
        parser.error("--bucket (or DOCUMENTS_BUCKET) is required for --source s3")
    if args.source == "local" and not args.path:
        parser.error("--path is required for --source local")
    return args


def main(argv: list[str] | None = None) -> int:
    from .aws import s3_client
    from .factory import build_embedder, build_vector_store

    settings = get_settings()
    configure_logging(settings.log_level)
    args = parse_args(argv)

    store = build_vector_store(settings)
    if args.recreate_index:
        store.delete_index()
    store.ensure_index()

    if args.source == "s3":
        raw_documents = iter_s3_documents(
            s3_client(settings.aws_region), args.bucket, args.prefix
        )
    else:
        raw_documents = iter_local_documents(args.path)

    report = run_ingestion(
        raw_documents,
        build_embedder(settings),
        store,
        chunk_size_tokens=settings.chunk_size_tokens,
        overlap_ratio=settings.chunk_overlap_ratio,
        batch_size=args.batch_size,
    )
    return 1 if report.documents_failed or report.chunks_failed else 0


if __name__ == "__main__":
    sys.exit(main())
