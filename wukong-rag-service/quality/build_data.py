"""构建隔离的合成语料库及其 500 题标注集。

在仓库根目录运行：

    E:\\miniconda3\\envs\\wukong-rag20\\python.exe -m quality.build_data

脚本会在导入应用*之前*设置仅用于 quality 的环境变量，
并拒绝对生产数据库、Milvus 集合或上传目录运行。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from quality import env

env.activate()

import psycopg  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.datas import mymilvus  # noqa: E402
from app.datas.metadata_store import init_metadata_db, metadata_store  # noqa: E402
from app.datas.object_store import reset_object_store  # noqa: E402
from app.service.ingestion.pipeline import process_upload  # noqa: E402
from quality.corpus import build_documents, iter_qa_specs  # noqa: E402

MARKER = re.compile(r"\[\[FACT:([^\]]+)\]\]")


class BytesUpload:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content
        self._pos = 0

    async def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self._content) - self._pos
        chunk = self._content[self._pos : self._pos + size]
        self._pos += len(chunk)
        return chunk


def _ensure_database() -> None:
    conn = env.psycopg_connect_admin()
    try:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (env.QUALITY_DB,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{env.QUALITY_DB}"')
    finally:
        conn.close()


def _reset_quality_storage() -> None:
    conn = psycopg.connect(settings.postgres_dsn)
    try:
        with conn:
            conn.execute("DROP TABLE IF EXISTS chunks, documents, knowledge_bases CASCADE")
    finally:
        conn.close()

    try:
        mymilvus.drop_collection()
    except Exception:  # 集合可能不存在
        pass
    mymilvus.reset_milvus_client()

    upload_root = Path(settings.upload_root)
    if upload_root.exists():
        shutil.rmtree(upload_root)
    upload_root.mkdir(parents=True, exist_ok=True)
    reset_object_store()
    init_metadata_db()


def _build_knowledge_bases(docs) -> dict[str, dict]:
    kbs: dict[str, dict] = {}
    for dept in sorted({d.department_id for d in docs}):
        kbs[dept] = metadata_store.create_knowledge_base(
            f"质量评测-{dept}", "合成质量评测专用知识库", dept
        )
    return kbs


def _chunk_marker_map(chunks: list[dict]) -> dict[str, str]:
    result: dict[str, str] = {}
    for chunk in chunks:
        for marker in MARKER.findall(chunk.get("content", "")):
            result.setdefault(marker, chunk["id"])
    return result


def build() -> None:
    env.assert_isolated(settings)
    _ensure_database()
    _reset_quality_storage()

    docs = build_documents()
    kbs = _build_knowledge_bases(docs)
    doc_ids: dict[str, str] = {}

    async def ingest_all():
        for doc in docs:
            upload = BytesUpload(f"{doc.key}.md", doc.content.encode("utf-8"))
            result = await process_upload(
                upload,
                department_id=doc.department_id,
                knowledge_base_id=kbs[doc.department_id]["id"],
                knowledge_base_name=kbs[doc.department_id]["name"],
                security_level=doc.security_level,
            )
            if result.status != "success" or not result.doc_id:
                raise RuntimeError(f"ingest failed for {doc.key}: {result.message or result.status}")
            doc_ids[doc.key] = result.doc_id
            print(f"ingested {doc.key} -> {result.doc_id} ({result.chunks} chunks)")

    asyncio.run(ingest_all())

    marker_to_chunk: dict[str, str] = {}
    chunk_content: dict[str, str] = {}
    for doc_key, doc_id in doc_ids.items():
        for chunk in metadata_store.get_chunks(doc_id):
            chunk_content[chunk["id"]] = chunk["content"]
            marker_to_chunk.update(_chunk_marker_map([chunk]))

    rows: list[dict] = []
    for index, spec in enumerate(iter_qa_specs(), start=1):
        gold_ids: list[str] = []
        ref_contexts: list[str] = []
        doc_key = spec["doc_key"]
        if doc_key:
            doc_id = doc_ids.get(doc_key)
            if not doc_id:
                raise RuntimeError(f"missing doc id for {doc_key}")
            fact_key = spec["fact_key"]
            marker = f"{doc_key}:{fact_key}"
            chunk_id = marker_to_chunk.get(marker)
            if not chunk_id:
                raise RuntimeError(f"missing gold chunk for {doc_key}/{fact_key}")
            gold_ids = [chunk_id]
            ref_contexts = [chunk_content[chunk_id]]

        rows.append(
            {
                "id": f"q{index:04d}",
                **spec,
                "doc_id": doc_ids.get(doc_key) if doc_key else None,
                "knowledge_base_id": kbs[spec["department_id"]]["id"],
                "gold_chunk_ids": gold_ids,
                "reference_contexts": ref_contexts,
            }
        )

    dev = [r for r in rows if r["split"] == "dev"]
    test = [r for r in rows if r["split"] == "test"]
    if len(rows) != 500 or len(dev) != 300 or len(test) != 200:
        raise RuntimeError(f"bad split: total={len(rows)} dev={len(dev)} test={len(test)}")

    out_dir = env.QUALITY_ANNOTATIONS
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "qa_500.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    digest = hashlib.sha256(jsonl_path.read_bytes()).hexdigest()
    manifest = {
        "version": "v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_file": str(jsonl_path.relative_to(env.ROOT)).replace("\\", "/"),
        "dataset_sha256": digest,
        "counts": {"total": len(rows), "dev": len(dev), "test": len(test)},
        "source": "synthetic",
        "annotator": "agent-prelabel-v1",
        "reviewed": False,
        "corpus_docs": len(docs),
        "knowledge_bases": {dept: kb["id"] for dept, kb in kbs.items()},
        "config": {
            "postgres_db": settings.postgres_db,
            "milvus_collection": settings.milvus_collection,
            "upload_dir": settings.upload_dir,
            "object_storage": settings.object_storage,
        },
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "README.md").write_text(
        "# Synthetic annotation set v1\n\n"
        "- 500 questions / 48 documents; no real customer data.\n"
        "- `gold_chunk_ids` are resolved from the actual chunker output after ingestion.\n"
        "- `source=synthetic`, `annotator=agent-prelabel-v1`, `reviewed=false`.\n"
        "- Rebuild with `python -m quality.build_data`; the dataset hash is in `manifest.json`.\n",
        encoding="utf-8",
    )
    print(f"wrote {jsonl_path} rows={len(rows)} dev={len(dev)} test={len(test)} sha256={digest}")


if __name__ == "__main__":
    build()
