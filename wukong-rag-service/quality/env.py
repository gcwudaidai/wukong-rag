"""质量评测工具的硬隔离。

环境变量在任何 ``app.*`` 导入之前就已设置好；
生产数据库、集合和上传目录永远不会被触碰。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
QUALITY_DB = "wukong_rag_quality"
QUALITY_COLLECTION = "wukog_quality"
QUALITY_UPLOAD_DIR = "quality/data/uploads"
QUALITY_DATA = ROOT / "quality" / "data"
QUALITY_ANNOTATIONS = QUALITY_DATA / "annotations" / "v1"
QUALITY_RUNS = QUALITY_DATA / "runs"


def activate() -> None:
    """把所有存储依赖强制切到 quality 命名空间。"""
    base = dotenv_values(ROOT / ".env")
    for key in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER", "POSTGRES_PASSWORD"):
        if not os.environ.get(key) and base.get(key):
            os.environ[key] = base[key]
    os.environ.update(
        {
            "POSTGRES_DB": QUALITY_DB,
            "MILVUS_COLLECTION": QUALITY_COLLECTION,
            "UPLOAD_DIR": QUALITY_UPLOAD_DIR,
            "OBJECT_STORAGE": "local",
            "VECTOR_INDEX_ENABLED": "true",
            "CHART_CACHE_ENABLED": "false",
            "INTENT_ENABLED": "false",
            "MINERU_ENABLED": "false",
            "RAGAS_DO_NOT_TRACK": "true",
        }
    )


def assert_isolated(settings) -> None:
    if settings.postgres_db != QUALITY_DB:
        raise RuntimeError(f"refusing: POSTGRES_DB={settings.postgres_db!r}, expected {QUALITY_DB!r}")
    if settings.milvus_collection != QUALITY_COLLECTION:
        raise RuntimeError(
            f"refusing: MILVUS_COLLECTION={settings.milvus_collection!r}, "
            f"expected {QUALITY_COLLECTION!r}"
        )
    upload_root = Path(settings.upload_root).resolve()
    if upload_root != (ROOT / QUALITY_UPLOAD_DIR).resolve():
        raise RuntimeError(f"refusing: UPLOAD_DIR={upload_root}, expected quality/data/uploads")


def psycopg_connect_admin():
    """连接到维护数据库，以便创建 quality 库。"""
    import psycopg

    base = dotenv_values(ROOT / ".env")
    host = os.environ.get("POSTGRES_HOST") or base.get("POSTGRES_HOST") or "127.0.0.1"
    port = os.environ.get("POSTGRES_PORT") or base.get("POSTGRES_PORT") or "5433"
    user = os.environ.get("POSTGRES_USER") or base.get("POSTGRES_USER") or "postgres"
    password = os.environ.get("POSTGRES_PASSWORD") or base.get("POSTGRES_PASSWORD") or ""
    return psycopg.connect(
        host=host,
        port=int(port),
        dbname="postgres",
        user=user,
        password=password,
        connect_timeout=5,
        autocommit=True,
    )
