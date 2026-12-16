from __future__ import annotations

import math
from collections.abc import Sequence
from threading import Lock
from typing import Any

from ..core.config import get_settings
from ..core.errors import AppError

EMBEDDING_DIMENSION = 512
_PLACEHOLDER_REVISIONS = {"", "unverified", "pin-after-validation"}

_model_lock = Lock()
_cached_key: tuple[str, str | None] | None = None
_cached_model: Any = None


def _resolve_revision(raw: str | None) -> str | None:
    if raw is None:
        return None
    stripped = raw.strip()
    if stripped in _PLACEHOLDER_REVISIONS:
        return None
    return stripped


def _load_model() -> Any:
    global _cached_key, _cached_model
    settings = get_settings()
    model_name = settings.embedding_model
    revision = _resolve_revision(settings.embedding_model_revision)
    key = (model_name, revision)
    with _model_lock:
        if _cached_model is not None and _cached_key == key:
            return _cached_model
        try:
            from sentence_transformers import SentenceTransformer

            kwargs: dict[str, Any] = {}
            if revision is not None:
                kwargs["revision"] = revision
            model = SentenceTransformer(model_name, **kwargs)
        except Exception as exc:
            raise AppError(
                503, "EMBEDDING_UNAVAILABLE", "向量模型服务暂不可用。"
            ) from exc
        _cached_key = key
        _cached_model = model
        return model


def get_tokenizer() -> Any:
    model = _load_model()
    tokenizer = getattr(model, "tokenizer", None)
    if tokenizer is None:
        raise AppError(503, "EMBEDDING_UNAVAILABLE", "向量模型分词器不可用。")
    return tokenizer


def _validate_vector(raw: Any) -> list[float]:
    values = [float(item) for item in raw]
    if len(values) != EMBEDDING_DIMENSION or not all(
        math.isfinite(item) for item in values
    ):
        raise AppError(503, "EMBEDDING_UNAVAILABLE", "向量输出格式异常。")
    return values


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    if not texts:
        return []
    model = _load_model()
    try:
        vectors = model.encode(list(texts), normalize_embeddings=True)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            503, "EMBEDDING_UNAVAILABLE", "向量模型推理失败。"
        ) from exc
    if len(vectors) != len(texts):
        raise AppError(503, "EMBEDDING_UNAVAILABLE", "向量输出数量不匹配。")
    return [_validate_vector(vector) for vector in vectors]
