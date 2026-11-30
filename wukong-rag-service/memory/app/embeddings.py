"""本地 BGE 句向量与余弦相似度。"""

from __future__ import annotations

import threading

import numpy as np

from .config import settings

_MODEL = None
_MODEL_LOCK = threading.Lock()
# BGE 中文检索建议给 query 加指令；记忆条目按普通文档编码。
_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


def get_model():
    global _MODEL
    if _MODEL is None:
        with _MODEL_LOCK:
            if _MODEL is None:
                from sentence_transformers import SentenceTransformer

                if not settings.embedding_model_path.is_dir():
                    raise RuntimeError(
                        f"BGE 模型不存在：{settings.embedding_model_path}。"
                        "请设置 EMBEDDING_MODEL_PATH 指向 bge-small-zh-v1.5 目录。"
                    )
                _MODEL = SentenceTransformer(
                    str(settings.embedding_model_path),
                    device=settings.embedding_device,
                )
    return _MODEL


def embed_texts(texts: list[str], *, is_query: bool = False) -> np.ndarray:
    """返回 shape=(n, dim) 的归一化 float32 向量。"""
    if not texts:
        return np.empty((0, 0), dtype=np.float32)
    prepared = [f"{_QUERY_INSTRUCTION}{text}" if is_query else text for text in texts]
    vectors = get_model().encode(
        prepared,
        batch_size=settings.embedding_batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vectors, dtype=np.float32)


def to_blob(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype=np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def cosine_scores(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """输入已归一化，点积即余弦相似度。"""
    if matrix.size == 0:
        return np.empty((0,), dtype=np.float32)
    return np.asarray(matrix @ query, dtype=np.float32)
