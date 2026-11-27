"""US 1.1 — Text extraction from internal documents (PDF, DOCX, Markdown).

Documents are read from an S3 bucket (or a local folder for development),
converted to text, cleaned, and returned with their metadata.

Bug 3 (lost formatting in PDFs): instead of a plain text dump (PyPDF2), PDFs
are parsed with pdfplumber. Tables are detected, removed from the text flow
and re-emitted as Markdown tables, so columns are not merged together.
DOCX tables and headings are converted to Markdown the same way.
"""

import io
import logging
import re
import unicodedata
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .errors import ExtractionError
from .models import Document, RawDocument

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".md": "md",
    ".markdown": "md",
    ".txt": "txt",
}

# Control / zero-width characters that carry no meaning for the LLM.
_INVISIBLE_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200d\u2060\ufeff]")
_HORIZONTAL_SPACE = re.compile(r"[ \t]+")
# Long runs of the same punctuation, e.g. table-of-contents leaders "......".
_REPEATED_PUNCT = re.compile(r"([^\w\s])\1{4,}")
_HYPHENATED_BREAK = re.compile(r"(\w)-\n(\w)")
_MANY_NEWLINES = re.compile(r"\n{3,}")


def detect_doc_type(filename: str) -> str | None:
    """Return the document type for a filename, or None if unsupported."""
    return SUPPORTED_EXTENSIONS.get(PurePosixPath(filename).suffix.lower())


def clean_text(text: str) -> str:
    """Normalise extracted text while preserving its structure.

    - Unicode NFKC normalisation (ligatures, non-breaking spaces...)
    - removal of control and zero-width characters
    - collapse of repeated spaces (except inside fenced code blocks)
    - words hyphenated across a line break are joined back
    - at most one empty line between paragraphs
    """
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE_CHARS.sub("", text)

    lines: list[str] = []
    in_code_block = False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
            lines.append(line.rstrip())
        elif in_code_block:
            lines.append(line.rstrip())
        else:
            line = _HORIZONTAL_SPACE.sub(" ", line).strip()
            lines.append(_REPEATED_PUNCT.sub(r"\1\1\1", line))

    text = "\n".join(lines)
    text = _HYPHENATED_BREAK.sub(r"\1\2", text)
    text = _MANY_NEWLINES.sub("\n\n", text)
    return text.strip()


def table_to_markdown(rows: list[list[str | None]]) -> str:
    """Render a table (list of rows) as a Markdown table."""

    def cell(value: str | None) -> str:
        return " ".join(str(value or "").split()).replace("|", "\\|")

    cleaned = [[cell(v) for v in row] for row in rows if row and any(row)]
    if not cleaned:
        return ""
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    header, *body = cleaned
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(lines)


def extract_pdf(data: bytes) -> str:
    """Extract text from a PDF, rendering detected tables as Markdown."""
    import pdfplumber

    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            tables = page.find_tables()
            bboxes = [table.bbox for table in tables]

            def outside_tables(obj: dict, boxes=bboxes) -> bool:
                if "top" not in obj:
                    return True
                x = (obj["x0"] + obj["x1"]) / 2
                y = (obj["top"] + obj["bottom"]) / 2
                return not any(
                    x0 <= x <= x1 and top <= y <= bottom
                    for x0, top, x1, bottom in boxes
                )

            text_layer = page.filter(outside_tables) if bboxes else page
            parts = [text_layer.extract_text() or ""]
            parts += [table_to_markdown(table.extract()) for table in tables]
            pages.append("\n\n".join(part for part in parts if part.strip()))
    return "\n\n".join(pages)


def extract_docx(data: bytes) -> str:
    """Extract text from a DOCX file, keeping headings, lists and tables
    in document order."""
    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = DocxDocument(io.BytesIO(data))
    blocks: list[str] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, doc)
            text = paragraph.text.strip()
            if not text:
                continue
            style = paragraph.style.name if paragraph.style is not None else ""
            if style.startswith("Heading"):
                level = style.split()[-1]
                hashes = "#" * min(int(level), 6) if level.isdigit() else "#"
                text = f"{hashes} {text}"
            elif style.startswith("List"):
                text = f"- {text}"
            blocks.append(text)
        elif tag == "tbl":
            table = Table(child, doc)
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            markdown = table_to_markdown(rows)
            if markdown:
                blocks.append(markdown)
    return "\n\n".join(blocks)


def extract_plain(data: bytes) -> str:
    """Decode a Markdown / text file (UTF-8, falling back to Latin-1)."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


_EXTRACTORS = {
    "pdf": extract_pdf,
    "docx": extract_docx,
    "md": extract_plain,
    "txt": extract_plain,
}


def parse_document(raw: RawDocument) -> Document:
    """Turn a RawDocument into a cleaned Document.

    Raises:
        ExtractionError: if the file cannot be parsed or contains no text.
    """
    extractor = _EXTRACTORS.get(raw.doc_type)
    if extractor is None:
        raise ExtractionError(f"Unsupported document type: {raw.doc_type}")
    try:
        text = clean_text(extractor(raw.data))
    except Exception as exc:  # parsers raise many different exception types
        raise ExtractionError(f"Cannot parse {raw.source}: {exc}") from exc
    if not text:
        raise ExtractionError(f"No text extracted from {raw.source}")
    return Document(
        text=text,
        source=raw.source,
        filename=raw.filename,
        doc_type=raw.doc_type,
        last_modified=raw.last_modified,
    )


def iter_s3_documents(s3, bucket: str, prefix: str = "") -> Iterator[RawDocument]:
    """Yield every supported file stored under ``s3://bucket/prefix``."""
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            doc_type = detect_doc_type(key)
            if doc_type is None:
                logger.info("Skipping unsupported file s3://%s/%s", bucket, key)
                continue
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            yield RawDocument(
                source=f"s3://{bucket}/{key}",
                filename=PurePosixPath(key).name,
                doc_type=doc_type,
                data=body,
                last_modified=obj.get("LastModified"),
            )


def iter_local_documents(root: Path) -> Iterator[RawDocument]:
    """Yield every supported file found recursively under a local folder."""
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        doc_type = detect_doc_type(path.name)
        if doc_type is None:
            logger.info("Skipping unsupported file %s", path)
            continue
        yield RawDocument(
            source=str(path),
            filename=path.name,
            doc_type=doc_type,
            data=path.read_bytes(),
            last_modified=datetime.fromtimestamp(
                path.stat().st_mtime, tz=timezone.utc
            ),
        )
