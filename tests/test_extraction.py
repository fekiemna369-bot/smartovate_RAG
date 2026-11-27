"""US 1.1 — extraction and cleaning."""

import io
from datetime import datetime, timezone

import pytest

from smartovate_rag.errors import ExtractionError
from smartovate_rag.extraction import (
    clean_text,
    detect_doc_type,
    iter_local_documents,
    iter_s3_documents,
    parse_document,
    table_to_markdown,
)
from smartovate_rag.models import RawDocument


def make_minimal_pdf(text: str) -> bytes:
    """Build a one-page PDF with a single line of text (no extra dependency)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def test_detect_doc_type():
    assert detect_doc_type("a/b/Guide.PDF") == "pdf"
    assert detect_doc_type("notes.docx") == "docx"
    assert detect_doc_type("README.md") == "md"
    assert detect_doc_type("image.png") is None


def test_clean_text_normalises_whitespace_and_control_chars():
    raw = "Titre\x00\r\n\r\n\r\n\r\nUn   texte\u200b  avec\tespaces\ndécou-\npé"
    assert clean_text(raw) == "Titre\n\nUn texte avec espaces\ndécoupé"


def test_clean_text_shortens_toc_leaders_but_keeps_code_blocks():
    raw = "Introduction ............ 3\n```\nif x:\n    return  1\n```"
    cleaned = clean_text(raw)
    assert "Introduction ... 3" in cleaned
    assert "    return  1" in cleaned  # indentation kept inside code


def test_table_to_markdown_pads_rows_and_escapes_pipes():
    md = table_to_markdown([["Service", "Coût"], ["S3", None], ["A|B", "10 $"]])
    assert md.splitlines() == [
        "| Service | Coût |",
        "| --- | --- |",
        "| S3 |  |",
        "| A\\|B | 10 $ |",
    ]


def test_parse_markdown_keeps_metadata():
    raw = RawDocument(
        source="s3://bucket/guide.md",
        filename="guide.md",
        doc_type="md",
        data="# Guide\n\nContenu   utile.".encode(),
        last_modified=datetime(2026, 7, 1, tzinfo=timezone.utc),
    )
    document = parse_document(raw)
    assert document.text == "# Guide\n\nContenu utile."
    assert document.filename == "guide.md"
    assert document.last_modified.year == 2026


def test_parse_docx_renders_headings_and_tables():
    from docx import Document

    doc = Document()
    doc.add_heading("Procédure de déploiement", level=1)
    doc.add_paragraph("Toujours déployer en dev avant la prod.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Env", "Compte"
    table.cell(1, 0).text, table.cell(1, 1).text = "dev", "1111"
    buffer = io.BytesIO()
    doc.save(buffer)

    text = parse_document(
        RawDocument("deploy.docx", "deploy.docx", "docx", buffer.getvalue())
    ).text
    assert text.startswith("# Procédure de déploiement")
    assert "| Env | Compte |" in text
    assert "| dev | 1111 |" in text


def test_parse_pdf():
    raw = RawDocument("doc.pdf", "doc.pdf", "pdf", make_minimal_pdf("Hello Smartovate"))
    assert "Hello Smartovate" in parse_document(raw).text


def test_parse_document_errors():
    with pytest.raises(ExtractionError):
        parse_document(RawDocument("x.pdf", "x.pdf", "pdf", b"not a pdf"))
    with pytest.raises(ExtractionError):
        parse_document(RawDocument("e.md", "e.md", "md", b"   \n  "))


def test_iter_local_documents_skips_unsupported(tmp_path):
    (tmp_path / "a.md").write_text("# A", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("B", encoding="utf-8")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG")
    docs = list(iter_local_documents(tmp_path))
    assert [d.filename for d in docs] == ["a.md", "b.txt"]


def test_iter_s3_documents():
    class FakePaginator:
        def paginate(self, Bucket, Prefix):
            yield {"Contents": [
                {"Key": "kb/guide.md", "LastModified": datetime(2026, 7, 2)},
                {"Key": "kb/photo.jpg", "LastModified": datetime(2026, 7, 2)},
            ]}

    class FakeS3:
        def get_paginator(self, name):
            return FakePaginator()

        def get_object(self, Bucket, Key):
            return {"Body": io.BytesIO(b"# Guide")}

    docs = list(iter_s3_documents(FakeS3(), "kb-bucket", "kb/"))
    assert len(docs) == 1
    assert docs[0].source == "s3://kb-bucket/kb/guide.md"
    assert docs[0].data == b"# Guide"
