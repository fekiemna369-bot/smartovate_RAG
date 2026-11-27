"""US 1.2 (part 1) — Split documents into overlapping chunks.

Chunks target ~800 tokens (spec: 500-1000) with a 10% overlap, so that an
idea cut at a chunk boundary still appears entirely in one of the chunks.

Algorithm:
1. the text is cut into small structure-aware pieces (headings, paragraphs,
   lines, sentences, words — in that order of preference), each no larger than
   a quarter of the overlap budget;
2. pieces are merged greedily into chunks of at most ``chunk_size`` tokens;
3. each new chunk starts with the last pieces of the previous one, up to
   ``overlap`` tokens. A Markdown heading closes the current chunk early
   when it is already well filled, so sections are not mixed needlessly.

Titan's tokenizer is not public, so token counts are estimated with the
usual ~4 characters per token ratio. This is accurate enough for sizing
chunks and keeps the pipeline free of any model download.
"""

import math

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .models import Chunk, Document

CHARS_PER_TOKEN = 4

# Preferred split points: Markdown headings, paragraphs, lines, sentences, words.
_SEPARATORS = ["\n# ", "\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""]
_HEADING_PREFIXES = ("\n# ", "\n## ", "\n### ")
# A heading closes the current chunk once it holds this share of chunk_size.
_HEADING_BREAK_RATIO = 0.6


def estimate_tokens(text: str) -> int:
    """Approximate the number of tokens of a text."""
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def split_into_pieces(text: str, max_tokens: int) -> list[str]:
    """Cut text into pieces of at most ``max_tokens``.

    Separators are kept at the start of each piece, so joining the pieces
    gives back the original text exactly.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_tokens,
        chunk_overlap=0,
        length_function=estimate_tokens,
        separators=_SEPARATORS,
        keep_separator="start",
        strip_whitespace=False,
    )
    return splitter.split_text(text)


def split_text(text: str, chunk_size: int = 800, overlap: int = 80) -> list[str]:
    """Split text into chunks of at most ``chunk_size`` tokens, consecutive
    chunks sharing about ``overlap`` tokens."""
    if chunk_size <= 0 or not 0 <= overlap < chunk_size:
        raise ValueError("Expected chunk_size > 0 and 0 <= overlap < chunk_size")

    # Pieces of 1/4 of the overlap let the carried-over tail fill 75-100% of it;
    # the 16-token floor (~64 chars) keeps words from being cut in two.
    pieces = split_into_pieces(text, max(overlap // 4, 16) if overlap else chunk_size)
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for piece in pieces:
        size = estimate_tokens(piece)
        is_full = current and current_tokens + size > chunk_size
        is_section_break = (
            piece.startswith(_HEADING_PREFIXES)
            and current_tokens >= chunk_size * _HEADING_BREAK_RATIO
        )
        if is_full or is_section_break:
            chunks.append("".join(current).strip())
            # Carry the tail of the finished chunk over as overlap.
            tail: list[str] = []
            tail_tokens = 0
            for previous in reversed(current):
                previous_size = estimate_tokens(previous)
                if tail_tokens + previous_size > overlap:
                    break
                tail.insert(0, previous)
                tail_tokens += previous_size
            current, current_tokens = tail, tail_tokens
        current.append(piece)
        current_tokens += size

    if current:
        chunks.append("".join(current).strip())
    return [chunk for chunk in chunks if chunk]


def chunk_document(
    document: Document,
    chunk_size_tokens: int = 800,
    overlap_ratio: float = 0.10,
) -> list[Chunk]:
    """Split a document into chunks that keep the document metadata."""
    if not 0 <= overlap_ratio < 1:
        raise ValueError("overlap_ratio must be in [0, 1)")
    overlap = int(chunk_size_tokens * overlap_ratio)
    return [
        Chunk(
            text=text,
            source=document.source,
            filename=document.filename,
            doc_type=document.doc_type,
            chunk_index=index,
            last_modified=document.last_modified,
        )
        for index, text in enumerate(split_text(document.text, chunk_size_tokens, overlap))
    ]
