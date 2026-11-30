from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, memory  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "test-memory.db")
    db.init_db()
    yield


def fake_embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
    """确定性假向量：咖啡 / 上海 / 其他分别落到不同维度。"""
    rows = []
    for text in texts:
        vector = np.zeros(8, dtype=np.float32)
        if "咖啡" in text:
            vector[0] = 1.0
        if "上海" in text:
            vector[1] = 1.0
        if "程序员" in text or "开发" in text:
            vector[2] = 1.0
        if not vector.any():
            vector[7] = 1.0
        rows.append(vector)
    return np.stack(rows) if rows else np.empty((0, 8), dtype=np.float32)


@pytest.fixture
def fake_vectors(monkeypatch):
    monkeypatch.setattr(memory, "embed_texts", fake_embed)
    return fake_embed
