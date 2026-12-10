from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from ..core.errors import AppError
from .embeddings import embed_texts, get_tokenizer
from .types import EmbeddedChunk, FileInput, PreparedFile

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_MULTIPART_BYTES = 6 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 100_000
MAX_CHUNK_TOKENS = 384
CHUNK_OVERLAP_TOKENS = 64
MAX_CHUNKS = 512
MAX_FILENAME_CHARS = 180

_ALLOWED_MEDIA_TYPES = {
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".pdf": "application/pdf",
}


@dataclass(frozen=True)
class _PageSegment:
    page_number: int | None
    text: str


@dataclass(frozen=True)
class _RawChunk:
    ordinal: int
    page_number: int | None
    text: str


def _safe_filename(raw_name: str) -> str:
    posix_name = PurePosixPath(raw_name).name
    name = PureWindowsPath(posix_name).name.strip()
    if (
        not name
        or name in (".", "..")
        or len(name) > MAX_FILENAME_CHARS
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)
    ):
        raise AppError(422, "INVALID_FILE", "文件名无效。")
    return name


def _media_type_for_filename(filename: str) -> str:
    suffix = PurePosixPath(filename).suffix.lower()
    media_type = _ALLOWED_MEDIA_TYPES.get(suffix)
    if media_type is None:
        raise AppError(
            415,
            "UNSUPPORTED_FILE_TYPE",
            "仅支持上传 .txt、.md 或 .pdf 文件。",
        )
    return media_type


def _normalize_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line for line in normalized.split("\n")]
    return "\n".join(lines).strip()


def _extract_segments(media_type: str, content: bytes) -> list[_PageSegment]:
    if media_type != "application/pdf":
        if b"\x00" in content:
            raise AppError(422, "INVALID_FILE", "文本文件不能包含空字节。")
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError(422, "INVALID_FILE", "文本文件必须采用 UTF-8 编码。") from exc
        cleaned = _normalize_text(decoded)
        if not cleaned:
            raise AppError(422, "INVALID_FILE", "文件内容为空。")
        return [_PageSegment(page_number=None, text=cleaned)]

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise AppError(422, "INVALID_FILE", "不支持加密的 PDF 文件。")
        page_count = len(reader.pages)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(422, "INVALID_FILE", "PDF 文件无法读取或已损坏。") from exc

    if page_count == 0:
        raise AppError(422, "INVALID_FILE", "PDF 文件不包含任何页面。")
    if page_count > MAX_PDF_PAGES:
        raise AppError(
            422,
            "FILE_CONTENT_LIMIT",
            f"PDF 页数不得超过 {MAX_PDF_PAGES} 页。",
        )

    segments: list[_PageSegment] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            extracted = page.extract_text() or ""
        except Exception as exc:
            raise AppError(422, "INVALID_FILE", "PDF 文本提取失败。") from exc
        cleaned = _normalize_text(extracted)
        if cleaned:
            segments.append(_PageSegment(page_number=index, text=cleaned))
    if not segments:
        raise AppError(422, "INVALID_FILE", "PDF 未包含可提取的文本内容。")
    return segments


def _chunk_segment_text(text: str, tokenizer: Any) -> list[str]:
    step = MAX_CHUNK_TOKENS - CHUNK_OVERLAP_TOKENS
    if getattr(tokenizer, "is_fast", False):
        try:
            encoded = tokenizer(
                text,
                add_special_tokens=False,
                return_offsets_mapping=True,
                truncation=False,
            )
            offsets = encoded.get("offset_mapping") or []
            if offsets:
                chunks: list[str] = []
                for start in range(0, len(offsets), step):
                    window = offsets[start : start + MAX_CHUNK_TOKENS]
                    char_start = window[0][0]
                    char_end = window[-1][1]
                    piece = text[char_start:char_end].strip()
                    if piece:
                        chunks.append(piece)
                    if start + MAX_CHUNK_TOKENS >= len(offsets):
                        break
                return chunks
        except TypeError:
            pass

    token_ids = list(tokenizer.encode(text, add_special_tokens=False))
    if not token_ids:
        return []
    chunks = []
    for start in range(0, len(token_ids), step):
        window = token_ids[start : start + MAX_CHUNK_TOKENS]
        decoded = tokenizer.decode(window, skip_special_tokens=True).strip()
        if decoded:
            chunks.append(decoded)
        if start + MAX_CHUNK_TOKENS >= len(token_ids):
            break
    return chunks


def prepare_file(file: FileInput) -> PreparedFile:
    filename = _safe_filename(file.filename)
    media_type = _media_type_for_filename(filename)

    size_bytes = len(file.content)
    if size_bytes == 0:
        raise AppError(422, "INVALID_FILE", "上传文件不能为空。")
    if size_bytes > MAX_FILE_BYTES:
        raise AppError(413, "UPLOAD_TOO_LARGE", "单个文件大小不得超过 5 MiB。")

    segments = _extract_segments(media_type, file.content)
    total_chars = sum(len(segment.text) for segment in segments)
    if total_chars == 0:
        raise AppError(422, "INVALID_FILE", "文件内容为空。")
    if total_chars > MAX_EXTRACTED_CHARS:
        raise AppError(
            422,
            "FILE_CONTENT_LIMIT",
            f"提取文本总长度不得超过 {MAX_EXTRACTED_CHARS} 个字符。",
        )

    tokenizer = get_tokenizer()
    raw_chunks: list[_RawChunk] = []
    ordinal = 0
    for segment in segments:
        for chunk_text in _chunk_segment_text(segment.text, tokenizer):
            raw_chunks.append(
                _RawChunk(
                    ordinal=ordinal,
                    page_number=segment.page_number,
                    text=chunk_text,
                )
            )
            ordinal += 1
            if ordinal > MAX_CHUNKS:
                raise AppError(
                    422,
                    "FILE_CONTENT_LIMIT",
                    f"分块总数不得超过 {MAX_CHUNKS}。",
                )

    if not raw_chunks:
        raise AppError(422, "INVALID_FILE", "文件未产生有效文本分块。")

    embeddings = embed_texts([chunk.text for chunk in raw_chunks])
    embedded_chunks = [
        EmbeddedChunk(
            ordinal=chunk.ordinal,
            page_number=chunk.page_number,
            text=chunk.text,
            embedding=embedding,
        )
        for chunk, embedding in zip(raw_chunks, embeddings, strict=True)
    ]
    return PreparedFile(
        filename=filename,
        media_type=media_type,
        content=file.content,
        chunks=embedded_chunks,
    )
