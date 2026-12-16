from __future__ import annotations

from app.core.db import get_database
from app.services import files
from scripts import seed_rich_data


class _FakeTokenizer:
    is_fast = False

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [ord(ch) for ch in text]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        return "".join(chr(code) for code in token_ids)


def test_seed_rich_data_meets_nfr04_scale_and_is_idempotent(client, monkeypatch) -> None:
    monkeypatch.setattr(files, "get_tokenizer", lambda: _FakeTokenizer())
    monkeypatch.setattr(
        files,
        "embed_texts",
        lambda texts: [[1.0] + [0.0] * 511 for _ in texts],
    )
    monkeypatch.setattr(
        seed_rich_data,
        "embed_texts",
        lambda texts: [[1.0] + [0.0] * 511 for _ in texts],
    )

    db = get_database()
    first_counts = seed_rich_data.seed_into_database(db)
    assert first_counts["courses"] >= 100
    assert first_counts["materials"] >= 200
    assert first_counts["material_chunks"] >= 5000
    assert first_counts["qa_logs"] >= 2

    second_counts = seed_rich_data.seed_into_database(db)
    assert second_counts == first_counts
