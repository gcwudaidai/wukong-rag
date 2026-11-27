"""PostgreSQL 元数据存储：知识库（集合）、文档与切片。

表结构：
- ``knowledge_bases``：知识库/集合，含名称、说明、所属部门；
- ``documents``：文件/合同，必须有 knowledge_base_id，删除知识库时级联删除；
- ``chunks``：文档切片，删除文档时级联删除。

旧的 ``folders`` / ``metadata_meta`` 表和 ``documents.folder_id`` 字段已废弃，
``init_metadata_db()`` 启动时会做一次幂等清理；运行时只读写 PostgreSQL。
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.core.access import is_super_admin
from app.core.config import settings
from app.core.departments import resolve_department_name

logger = logging.getLogger(__name__)


def _remove_vectors_best_effort(doc_id: str) -> None:
    """删除 Milvus 中的文档向量；失败只记录，不影响元数据删除。"""
    try:
        from app.service.indexer import remove_document_vectors

        remove_document_vectors(doc_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("remove milvus vectors failed for %s: %s", doc_id, exc)

# 进程内串行化写操作；psycopg 连接不跨线程共享，每个方法独立连接。
_STORE_LOCK = threading.RLock()
_initialized = False


class MetadataStoreError(RuntimeError):
    """元数据存储读写失败。"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dt(value: Any, default: datetime | None = None) -> datetime:
    """把旧 JSON 的 ISO 字符串或 psycopg 的 datetime 统一成 datetime。"""
    if isinstance(value, datetime):
        return value
    if value:
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            pass
    return default or _now()


def _iso(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds")
    return str(value)


def _json_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS knowledge_bases (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    department_id TEXT NOT NULL DEFAULT 'dept_wukong',
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    knowledge_base_id TEXT REFERENCES knowledge_bases(id) ON DELETE CASCADE,
    knowledge_base_name TEXT,
    name TEXT NOT NULL,
    ext TEXT NOT NULL DEFAULT '',
    size BIGINT NOT NULL DEFAULT 0,
    chunks INTEGER NOT NULL DEFAULT 0,
    tokens INTEGER NOT NULL DEFAULT 0,
    pages INTEGER NOT NULL DEFAULT 1,
    hash TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'success',
    parser TEXT NOT NULL DEFAULT '',
    chunk_strategy TEXT NOT NULL DEFAULT '',
    chunk_params JSONB NOT NULL DEFAULT '{}'::jsonb,
    object_key TEXT NOT NULL DEFAULT '',
    department_id TEXT,
    department_name TEXT,
    security_level TEXT NOT NULL DEFAULT 'internal',
    acl_roles TEXT[] NOT NULL DEFAULT ARRAY['all']::text[],
    uploaded_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_knowledge_base
    ON documents (knowledge_base_id);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    title TEXT,
    content TEXT NOT NULL,
    tokens INTEGER NOT NULL DEFAULT 0,
    page INTEGER NOT NULL DEFAULT 1,
    strategy TEXT NOT NULL DEFAULT '',
    params JSONB NOT NULL DEFAULT '{}'::jsonb,
    knowledge_base_id TEXT,
    knowledge_base_name TEXT,
    department_id TEXT,
    department_name TEXT,
    permission JSONB NOT NULL DEFAULT '{}'::jsonb,
    security_level TEXT NOT NULL DEFAULT 'internal',
    acl_roles TEXT[] NOT NULL DEFAULT ARRAY['all']::text[],
    file_name TEXT,
    ext TEXT,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_document
    ON chunks (doc_id, chunk_index);
"""


def _connect() -> psycopg.Connection:
    return psycopg.connect(settings.postgres_dsn, row_factory=dict_row)


def _kb_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "description": str(row.get("description") or ""),
        "department_id": str(row.get("department_id") or ""),
        "doc_count": int(row.get("doc_count") or 0),
        "size": int(row.get("size") or 0),
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }


def _doc_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "knowledge_base_id": row.get("knowledge_base_id"),
        "knowledge_base_name": row.get("knowledge_base_name"),
        "name": str(row.get("name") or ""),
        "ext": str(row.get("ext") or ""),
        "size": int(row.get("size") or 0),
        "chunks": int(row.get("chunks") or 0),
        "tokens": int(row.get("tokens") or 0),
        "pages": max(1, int(row.get("pages") or 1)),
        "hash": str(row.get("hash") or ""),
        "status": str(row.get("status") or "success"),
        "parser": str(row.get("parser") or ""),
        "chunk_strategy": str(row.get("chunk_strategy") or ""),
        "chunk_params": _json_dict(row.get("chunk_params")),
        "object_key": str(row.get("object_key") or ""),
        "department_id": row.get("department_id"),
        "department_name": row.get("department_name"),
        "security_level": str(row.get("security_level") or "internal"),
        "acl_roles": list(row.get("acl_roles") or ["all"]),
        "uploaded_at": _iso(row.get("uploaded_at")),
        "updated_at": _iso(row.get("updated_at")),
    }


def _chunk_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "doc_id": str(row["doc_id"]),
        "index": max(1, int(row.get("chunk_index") or 1)),
        "title": row.get("title"),
        "content": str(row.get("content") or ""),
        "tokens": int(row.get("tokens") or 0),
        "page": max(1, int(row.get("page") or 1)),
        "strategy": str(row.get("strategy") or ""),
        "params": _json_dict(row.get("params")),
        "knowledge_base_id": row.get("knowledge_base_id"),
        "knowledge_base_name": row.get("knowledge_base_name"),
        "department_id": row.get("department_id"),
        "department_name": row.get("department_name"),
        "permission": _json_dict(row.get("permission")),
        "security_level": str(row.get("security_level") or "internal"),
        "acl_roles": list(row.get("acl_roles") or ["all"]),
        "file_name": row.get("file_name"),
        "ext": row.get("ext"),
        "created_at": _iso(row.get("created_at")),
    }


def _insert_document(
    conn: psycopg.Connection,
    document: dict[str, Any],
    chunks: list[dict[str, Any]],
) -> None:
    """插入文档与切片；由调用方负责事务和异常处理。"""
    doc_id = str(document["id"])
    now = _now()
    chunk_params = _json_dict(document.get("chunk_params"))
    conn.execute(
        """
        INSERT INTO documents (
            id, knowledge_base_id, knowledge_base_name,
            name, ext, size, chunks, tokens, pages, hash, status, parser,
            chunk_strategy, chunk_params, object_key,
            department_id, department_name, security_level, acl_roles,
            uploaded_at, updated_at
        ) VALUES (
            %(id)s, %(knowledge_base_id)s, %(knowledge_base_name)s,
            %(name)s, %(ext)s, %(size)s, %(chunks)s, %(tokens)s, %(pages)s,
            %(hash)s, %(status)s, %(parser)s, %(chunk_strategy)s, %(chunk_params)s,
            %(object_key)s, %(department_id)s, %(department_name)s,
            %(security_level)s, %(acl_roles)s,
            %(uploaded_at)s, %(updated_at)s
        )
        """,
        {
            "id": doc_id,
            "knowledge_base_id": document.get("knowledge_base_id") or None,
            "knowledge_base_name": document.get("knowledge_base_name"),
            "name": str(document.get("name") or ""),
            "ext": str(document.get("ext") or ""),
            "size": int(document.get("size") or 0),
            "chunks": len(chunks) if chunks else int(document.get("chunks") or 0),
            "tokens": int(
                document.get("tokens")
                or sum(int(item.get("tokens") or 0) for item in chunks)
            ),
            "pages": max(1, int(document.get("pages") or 1)),
            "hash": str(document.get("hash") or ""),
            "status": str(document.get("status") or "success"),
            "parser": str(document.get("parser") or ""),
            "chunk_strategy": str(document.get("chunk_strategy") or ""),
            "chunk_params": Jsonb(chunk_params),
            "object_key": str(document.get("object_key") or ""),
            "department_id": document.get("department_id"),
            "department_name": document.get("department_name"),
            "security_level": str(document.get("security_level") or "internal"),
            "acl_roles": list(document.get("acl_roles") or ["all"]),
            "uploaded_at": _dt(document.get("uploaded_at"), now),
            "updated_at": _dt(document.get("updated_at"), now),
        },
    )
    for index, chunk in enumerate(chunks, start=1):
        conn.execute(
            """
            INSERT INTO chunks (
                id, doc_id, chunk_index, title, content, tokens, page, strategy,
                params, knowledge_base_id, knowledge_base_name, department_id,
                department_name, permission, security_level, acl_roles,
                file_name, ext, created_at
            ) VALUES (
                %(id)s, %(doc_id)s, %(index)s, %(title)s, %(content)s, %(tokens)s,
                %(page)s, %(strategy)s, %(params)s, %(knowledge_base_id)s,
                %(knowledge_base_name)s, %(department_id)s, %(department_name)s,
                %(permission)s, %(security_level)s, %(acl_roles)s,
                %(file_name)s, %(ext)s, %(created_at)s
            )
            """,
            {
                "id": str(chunk.get("id") or f"chunk_{uuid.uuid4().hex[:12]}"),
                "doc_id": doc_id,
                "index": int(chunk.get("index") or index),
                "title": chunk.get("title"),
                "content": str(chunk.get("content") or ""),
                "tokens": int(chunk.get("tokens") or 0),
                "page": max(1, int(chunk.get("page") or 1)),
                "strategy": str(chunk.get("strategy") or ""),
                "params": Jsonb(_json_dict(chunk.get("params"))),
                "knowledge_base_id": chunk.get("knowledge_base_id")
                or document.get("knowledge_base_id"),
                "knowledge_base_name": chunk.get("knowledge_base_name")
                or document.get("knowledge_base_name"),
                "department_id": chunk.get("department_id")
                or document.get("department_id"),
                "department_name": chunk.get("department_name")
                or document.get("department_name"),
                "permission": Jsonb(_json_dict(chunk.get("permission"))),
                "security_level": str(
                    chunk.get("security_level")
                    or document.get("security_level")
                    or "internal"
                ),
                "acl_roles": list(
                    chunk.get("acl_roles")
                    or document.get("acl_roles")
                    or ["all"]
                ),
                "file_name": chunk.get("file_name") or document.get("name"),
                "ext": chunk.get("ext") or document.get("ext"),
                "created_at": _dt(chunk.get("created_at"), now),
            },
        )


def init_metadata_db() -> None:
    """建表，并幂等清理已废弃的 folders / metadata_meta / folder_id。"""
    global _initialized
    if _initialized:
        return
    with _STORE_LOCK:
        if _initialized:
            return
        with _connect() as conn:
            for statement in _SCHEMA_SQL.split(";"):
                if statement.strip():
                    conn.execute(statement)
            # 旧版遗留结构：先删 documents.folder_id（连带 FK），再删旧表。
            conn.execute("ALTER TABLE documents DROP COLUMN IF EXISTS folder_id")
            conn.execute(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS "
                "security_level TEXT NOT NULL DEFAULT 'internal'"
            )
            conn.execute(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS "
                "acl_roles TEXT[] NOT NULL DEFAULT ARRAY['all']::text[]"
            )
            conn.execute(
                "ALTER TABLE chunks ADD COLUMN IF NOT EXISTS "
                "security_level TEXT NOT NULL DEFAULT 'internal'"
            )
            conn.execute(
                "ALTER TABLE chunks ADD COLUMN IF NOT EXISTS "
                "acl_roles TEXT[] NOT NULL DEFAULT ARRAY['all']::text[]"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_chunks_acl "
                "ON chunks (security_level, knowledge_base_id)"
            )
            conn.execute("DROP TABLE IF EXISTS folders")
            conn.execute("DROP TABLE IF EXISTS metadata_meta")
            _initialized = True


class MetadataStore:
    """PostgreSQL 版知识库/文件夹/文档/切片存储。"""

    def __init__(self) -> None:
        self._lock = _STORE_LOCK

    # ---------- 知识库 ----------

    def list_knowledge_bases(self) -> list[dict[str, Any]]:
        init_metadata_db()
        with self._lock, _connect() as conn:
            rows = conn.execute(
                """
                SELECT kb.id, kb.name, kb.description, kb.department_id,
                       kb.created_at,
                       GREATEST(
                           kb.updated_at,
                           COALESCE(MAX(d.updated_at), kb.updated_at)
                       ) AS updated_at,
                       COUNT(d.id) AS doc_count,
                       COALESCE(SUM(d.size), 0) AS size
                FROM knowledge_bases kb
                LEFT JOIN documents d ON d.knowledge_base_id = kb.id
                GROUP BY kb.id
                ORDER BY kb.created_at, kb.id
                """
            ).fetchall()
            return [_kb_from_row(row) for row in rows]

    def get_knowledge_base(self, knowledge_base_id: str) -> dict[str, Any] | None:
        init_metadata_db()
        with self._lock, _connect() as conn:
            row = conn.execute(
                """
                SELECT kb.id, kb.name, kb.description, kb.department_id,
                       kb.created_at,
                       GREATEST(
                           kb.updated_at,
                           COALESCE(MAX(d.updated_at), kb.updated_at)
                       ) AS updated_at,
                       COUNT(d.id) AS doc_count,
                       COALESCE(SUM(d.size), 0) AS size
                FROM knowledge_bases kb
                LEFT JOIN documents d ON d.knowledge_base_id = kb.id
                WHERE kb.id = %s
                GROUP BY kb.id
                """,
                (knowledge_base_id,),
            ).fetchone()
            return _kb_from_row(row) if row else None

    def create_knowledge_base(
        self,
        name: str,
        description: str = "",
        department_id: str = "dept_wukong",
    ) -> dict[str, Any]:
        init_metadata_db()
        normalized = name.strip()
        now = _now()
        knowledge_base_id = f"kb_{uuid.uuid4().hex[:12]}"
        with self._lock, _connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO knowledge_bases
                        (id, name, name_key, description, department_id,
                         created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        knowledge_base_id,
                        normalized,
                        normalized.casefold(),
                        description.strip(),
                        department_id,
                        now,
                        now,
                    ),
                )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError("知识库名称已存在") from exc
        result = self.get_knowledge_base(knowledge_base_id)
        if result is None:  # pragma: no cover - 刚插入不应发生
            raise MetadataStoreError("知识库创建后读取失败")
        return result

    def update_knowledge_base(
        self,
        knowledge_base_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
    ) -> dict[str, Any] | None:
        init_metadata_db()
        with self._lock, _connect() as conn:
            target = conn.execute(
                "SELECT id, name, description FROM knowledge_bases WHERE id = %s",
                (knowledge_base_id,),
            ).fetchone()
            if target is None:
                return None
            new_name = str(target["name"]) if name is None else name.strip()
            new_name_key = new_name.casefold()
            duplicate = conn.execute(
                """
                SELECT 1 FROM knowledge_bases
                WHERE name_key = %s AND id <> %s
                """,
                (new_name_key, knowledge_base_id),
            ).fetchone()
            if duplicate is not None:
                raise ValueError("知识库名称已存在")
            new_description = (
                str(target["description"] or "")
                if description is None
                else description.strip()
            )
            conn.execute(
                """
                UPDATE knowledge_bases
                SET name = %s, name_key = %s, description = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_name, new_name_key, new_description, _now(), knowledge_base_id),
            )
            if new_name != str(target["name"]):
                conn.execute(
                    "UPDATE documents SET knowledge_base_name = %s WHERE knowledge_base_id = %s",
                    (new_name, knowledge_base_id),
                )
                conn.execute(
                    "UPDATE chunks SET knowledge_base_name = %s WHERE knowledge_base_id = %s",
                    (new_name, knowledge_base_id),
                )
        return self.get_knowledge_base(knowledge_base_id)

    def delete_knowledge_base(self, knowledge_base_id: str) -> list[dict[str, Any]] | None:
        """删除知识库并级联删除文档/切片；返回被删除的文档，供清理对象文件。"""
        init_metadata_db()
        with self._lock, _connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM knowledge_bases WHERE id = %s", (knowledge_base_id,)
            ).fetchone()
            if exists is None:
                return None
            rows = conn.execute(
                "SELECT * FROM documents WHERE knowledge_base_id = %s",
                (knowledge_base_id,),
            ).fetchall()
            documents = [_doc_from_row(row) for row in rows]
            conn.execute("DELETE FROM knowledge_bases WHERE id = %s", (knowledge_base_id,))
            for document in documents:
                _remove_vectors_best_effort(str(document["id"]))
            return documents

    # ---------- 文档与切片 ----------

    def list_documents(
        self,
        department_id: str | None = None,
        knowledge_base_id: str | None = None,
    ) -> list[dict[str, Any]]:
        init_metadata_db()
        clauses: list[str] = []
        params: list[Any] = []
        if department_id is not None:
            clauses.append("department_id = %s")
            params.append(department_id)
        if knowledge_base_id is not None:
            clauses.append("knowledge_base_id = %s")
            params.append(knowledge_base_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock, _connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM documents {where} ORDER BY uploaded_at, id",
                params,
            ).fetchall()
            return [_doc_from_row(row) for row in rows]

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        init_metadata_db()
        with self._lock, _connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = %s", (doc_id,)
            ).fetchone()
            return _doc_from_row(row) if row else None

    def get_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        init_metadata_db()
        with self._lock, _connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chunks WHERE doc_id = %s ORDER BY chunk_index",
                (doc_id,),
            ).fetchall()
            return [_chunk_from_row(row) for row in rows]

    def list_chunks_for_search(
        self,
        department_id: str | None = None,
        limit: int = 5_000,
        *,
        knowledge_base_id: str | None = None,
        allowed_clearances: list[str] | None = None,
        roles: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """取用于关键词召回的切片；部门、知识库和密级过滤。

        ``roles`` 仍保留在签名中用于兼容调用方，但不再参与文档可见性；
        角色只用于管理员能力判断。
        """
        init_metadata_db()
        conditions: list[str] = []
        params: list[Any] = []
        if department_id and not is_super_admin(
            roles=roles,
            department_id=department_id,
        ):
            conditions.append("department_id = %s")
            params.append(department_id)
        if knowledge_base_id:
            conditions.append("knowledge_base_id = %s")
            params.append(knowledge_base_id)
        if allowed_clearances:
            conditions.append("security_level = ANY(%s::text[])")
            params.append(list(allowed_clearances))
        sql = "SELECT * FROM chunks"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY created_at DESC LIMIT %s"
        params.append(max(1, min(int(limit), 20_000)))
        with self._lock, _connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [_chunk_from_row(row) for row in rows]

    def add_document(self, document: dict[str, Any], chunks: list[dict[str, Any]]) -> None:
        init_metadata_db()
        doc_id = document.get("id")
        if not doc_id:
            raise ValueError("文档缺少 id")
        with self._lock, _connect() as conn:
            try:
                _insert_document(conn, document, chunks)
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError(f"文档已存在：{doc_id}") from exc
            except psycopg.errors.ForeignKeyViolation as exc:
                raise ValueError("知识库不存在") from exc

    def delete_document(self, doc_id: str) -> bool:
        init_metadata_db()
        with self._lock, _connect() as conn:
            result = conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
            deleted = result.rowcount > 0
            if deleted:
                _remove_vectors_best_effort(doc_id)
            return deleted

    def move_document(
        self,
        doc_id: str,
        knowledge_base_id: str,
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """把文档移动到另一个知识库，并同步切片部门/权限元数据。"""
        init_metadata_db()
        document = self.get_document(doc_id)
        target = self.get_knowledge_base(knowledge_base_id)
        if document is None or target is None:
            return None

        department_id = str(target.get("department_id") or "dept_wukong")
        department_name = resolve_department_name(department_id)
        now = _now()
        with self._lock, _connect() as conn:
            conn.execute(
                """
                UPDATE documents
                SET knowledge_base_id = %s, knowledge_base_name = %s,
                    department_id = %s, department_name = %s, updated_at = %s
                WHERE id = %s
                """,
                (
                    knowledge_base_id,
                    target["name"],
                    department_id,
                    department_name,
                    now,
                    doc_id,
                ),
            )
            conn.execute(
                """
                UPDATE chunks
                SET knowledge_base_id = %s, knowledge_base_name = %s,
                    department_id = %s, department_name = %s,
                    permission = COALESCE(permission, '{}'::jsonb) || jsonb_build_object(
                        'department_id', %s::text,
                        'allowed_departments', jsonb_build_array(%s::text),
                        'knowledge_base_id', %s::text
                    )
                WHERE doc_id = %s
                """,
                (
                    knowledge_base_id,
                    target["name"],
                    department_id,
                    department_name,
                    department_id,
                    department_id,
                    knowledge_base_id,
                    doc_id,
                ),
            )
        moved = self.get_document(doc_id)
        updated_target = self.get_knowledge_base(knowledge_base_id)
        if moved is None or updated_target is None:  # pragma: no cover
            return None
        try:
            from app.service.index_queue import enqueue_index
            from app.service.indexer import index_document, remove_document_vectors

            # 先删旧索引，避免移动后短暂按旧部门/知识库泄露；再异步重建。
            remove_document_vectors(doc_id)
            if not enqueue_index(doc_id):
                index_document(doc_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("reindex moved document failed for %s: %s", doc_id, exc)
        return moved, updated_target


# 应用默认使用的单例
metadata_store = MetadataStore()
