"""BGE 中文向量模型（HuggingFaceEmbeddings 单例）。

- 模型：BAAI/bge-small-zh-v1.5，512 维；
- CPU 推理；
- 归一化向量，便于 Milvus 使用 COSINE / IP 度量。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence

from app.core.config import settings

logger = logging.getLogger(__name__)

_embeddings = None
_lock = threading.Lock()


def get_embeddings():
    """懒加载 HuggingFaceEmbeddings，进程内只初始化一次。"""
    global _embeddings
    if _embeddings is not None:
        return _embeddings

    with _lock:
        if _embeddings is not None:
            return _embeddings

        from langchain_huggingface import HuggingFaceEmbeddings

        location = settings.embedding_model_location
        logger.info("加载向量模型：%s（device=%s）", location, settings.embedding_device)
        _embeddings = HuggingFaceEmbeddings(
            model_name=location,
            model_kwargs={"device": settings.embedding_device},
            encode_kwargs={
                "normalize_embeddings": True,
                "batch_size": max(1, settings.embedding_batch_size),
            },
        )
        return _embeddings


def embed_documents(texts: Sequence[str]) -> list[list[float]]:
    """批量向量化；空文本返回空列表，保持与输入等长。"""
    items = [text or "" for text in texts]
    if not items:
        return []
    return get_embeddings().embed_documents(items)


def embed_query(query: str) -> list[float]:
    """向量化单条查询。"""
    text = (query or "").strip()
    if not text:
        raise ValueError("查询内容不能为空")
    return get_embeddings().embed_query(text)


def reset_embeddings() -> None:
    """测试/热更新用：释放单例。"""
    global _embeddings
    with _lock:
        _embeddings = None
