from __future__ import annotations

import io
import math

import pytest
from pypdf import PdfWriter

from app.core.errors import AppError
from app.core.ratelimit import ConcurrencyLimiter
from app.services import embeddings, files
from app.services.types import FileInput


class _FakeTokenizer:
    is_fast = False

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [ord(ch) for ch in text]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        return "".join(chr(code) for code in token_ids)


def _fake_pdf_bytes(pages: list[str], *, encrypt_password: str | None = None) -> bytes:
    """Build a minimal valid PDF with selectable text on each page."""
    writer = PdfWriter()
    if not pages:
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    objects: list[bytes] = []
    # Build minimal PDF 1.4 objects directly so pypdf extracts real text without extra deps.
    page_ids: list[int] = []
    font_id = 3
    next_id = 4
    page_entries: list[tuple[int, int, str]] = []
    for text in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        page_entries.append((page_id, content_id, text))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    for page_id, content_id, text in page_entries:
        escaped = (
            text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        )
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>\nendobj\n".encode("ascii")
        )
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    raw = out.getvalue()
    if encrypt_password is not None:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        enc_writer = PdfWriter()
        for page in reader.pages:
            enc_writer.add_page(page)
        enc_writer.encrypt(encrypt_password)
        enc_buf = io.BytesIO()
        enc_writer.write(enc_buf)
        return enc_buf.getvalue()
    return raw


@pytest.fixture()
def mock_embedding_pipeline(monkeypatch):
    monkeypatch.setattr(files, "get_tokenizer", lambda: _FakeTokenizer())

    def fake_embed(texts):
        return [[1.0] + [0.0] * 511 for _ in texts]

    monkeypatch.setattr(files, "embed_texts", fake_embed)


def test_prepare_markdown_and_txt_chunking(mock_embedding_pipeline) -> None:
    content = ("A" * 400).encode("utf-8")
    prepared = files.prepare_file(FileInput(filename="../../folder\\notes.md", content=content))
    assert prepared.filename == "notes.md"
    assert prepared.media_type == "text/markdown; charset=utf-8"
    assert len(prepared.chunks) == 2
    assert prepared.chunks[0].ordinal == 0
    assert prepared.chunks[1].ordinal == 1
    assert prepared.chunks[0].page_number is None
    assert len(prepared.chunks[0].embedding) == 512
    assert prepared.chunks[1].text.startswith("A" * 64)


def test_prepare_pdf_preserves_page_numbers(mock_embedding_pipeline) -> None:
    pdf_bytes = _fake_pdf_bytes(["Page one notes", "", "Page three notes"])
    prepared = files.prepare_file(FileInput(filename="slides.pdf", content=pdf_bytes))
    assert prepared.media_type == "application/pdf"
    assert [(c.ordinal, c.page_number, c.text) for c in prepared.chunks] == [
        (0, 1, "Page one notes"),
        (1, 3, "Page three notes"),
    ]


def test_prepare_file_validation_errors(mock_embedding_pipeline) -> None:
    with pytest.raises(AppError) as ext_exc:
        files.prepare_file(FileInput(filename="image.png", content=b"png"))
    assert ext_exc.value.status_code == 415
    assert ext_exc.value.code == "UNSUPPORTED_FILE_TYPE"

    with pytest.raises(AppError) as empty_exc:
        files.prepare_file(FileInput(filename="empty.txt", content=b""))
    assert empty_exc.value.status_code == 422
    assert empty_exc.value.code == "INVALID_FILE"

    with pytest.raises(AppError) as nul_exc:
        files.prepare_file(FileInput(filename="bad.txt", content=b"abc\x00def"))
    assert nul_exc.value.status_code == 422
    assert nul_exc.value.code == "INVALID_FILE"

    with pytest.raises(AppError) as utf8_exc:
        files.prepare_file(FileInput(filename="bad.txt", content=b"\xff\xfe"))
    assert utf8_exc.value.status_code == 422
    assert utf8_exc.value.code == "INVALID_FILE"

    with pytest.raises(AppError) as size_exc:
        files.prepare_file(
            FileInput(filename="big.txt", content=b"a" * (files.MAX_FILE_BYTES + 1))
        )
    assert size_exc.value.status_code == 413
    assert size_exc.value.code == "UPLOAD_TOO_LARGE"

    with pytest.raises(AppError) as char_exc:
        files.prepare_file(
            FileInput(filename="long.txt", content=("a" * 100_001).encode("utf-8"))
        )
    assert char_exc.value.status_code == 422
    assert char_exc.value.code == "FILE_CONTENT_LIMIT"

    encrypted_pdf = _fake_pdf_bytes(["Secret"], encrypt_password="pw")
    with pytest.raises(AppError) as enc_exc:
        files.prepare_file(FileInput(filename="enc.pdf", content=encrypted_pdf))
    assert enc_exc.value.status_code == 422
    assert enc_exc.value.code == "INVALID_FILE"

    too_many_pages = _fake_pdf_bytes(["p"] * 101)
    with pytest.raises(AppError) as page_exc:
        files.prepare_file(FileInput(filename="many.pdf", content=too_many_pages))
    assert page_exc.value.status_code == 422
    assert page_exc.value.code == "FILE_CONTENT_LIMIT"

    with pytest.raises(AppError) as bad_pdf_exc:
        files.prepare_file(FileInput(filename="corrupt.pdf", content=b"not a pdf"))
    assert bad_pdf_exc.value.status_code == 422
    assert bad_pdf_exc.value.code == "INVALID_FILE"


def test_prepare_file_rejects_excessive_chunks(monkeypatch) -> None:
    monkeypatch.setattr(files, "get_tokenizer", lambda: _FakeTokenizer())
    monkeypatch.setattr(files, "embed_texts", lambda texts: [[0.0] * 512 for _ in texts])
    # 512 chunks * 320 step = ~164k tokens, so temporarily lower MAX_CHUNKS to test limit cleanly
    monkeypatch.setattr(files, "MAX_CHUNKS", 2)
    with pytest.raises(AppError) as exc:
        files.prepare_file(
            FileInput(filename="chunks.txt", content=("B" * 1000).encode("utf-8"))
        )
    assert exc.value.status_code == 422
    assert exc.value.code == "FILE_CONTENT_LIMIT"


def test_embedding_validation_errors(monkeypatch) -> None:
    class BadDimModel:
        tokenizer = _FakeTokenizer()

        def encode(self, texts, normalize_embeddings=True):
            return [[0.1] * 10 for _ in texts]

    monkeypatch.setattr(embeddings, "_load_model", lambda: BadDimModel())
    with pytest.raises(AppError) as dim_exc:
        embeddings.embed_texts(["hello"])
    assert dim_exc.value.status_code == 503
    assert dim_exc.value.code == "EMBEDDING_UNAVAILABLE"

    class NaNModel:
        tokenizer = _FakeTokenizer()

        def encode(self, texts, normalize_embeddings=True):
            return [[math.nan] + [0.0] * 511 for _ in texts]

    monkeypatch.setattr(embeddings, "_load_model", lambda: NaNModel())
    with pytest.raises(AppError) as nan_exc:
        embeddings.embed_texts(["hello"])
    assert nan_exc.value.status_code == 503
    assert nan_exc.value.code == "EMBEDDING_UNAVAILABLE"


def test_concurrency_limiter_enforces_per_account_and_global_limits() -> None:
    limiter = ConcurrencyLimiter(per_account_limit=1, global_limit=2)
    with limiter.acquire(1):
        with pytest.raises(AppError) as same_user, limiter.acquire(1):
            pass
        assert same_user.value.status_code == 429
        assert same_user.value.code == "RATE_LIMITED"
        assert same_user.value.headers["Retry-After"] == "1"

        with limiter.acquire(2):
            with pytest.raises(AppError) as global_full, limiter.acquire(3):
                pass
            assert global_full.value.status_code == 429
            assert global_full.value.code == "RATE_LIMITED"
