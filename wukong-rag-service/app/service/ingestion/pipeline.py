"""上传接入流水线：校验、保存、解析、切片、写库、向量化。"""

from __future__ import annotations

import hashlib
import logging
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from app.core.access import build_permissions, classify_security_level
from app.core.config import settings
from app.core.departments import resolve_department_name
from app.datas.metadata_store import MetadataStoreError, metadata_store
from app.datas.mymilvus import VectorStoreError
from app.datas.object_store import get_object_store
from app.schemas.files import BatchUploadResponse, FileUploadResult

from app.service.ingestion.chunking import chunk_document
from app.service.ingestion.common import (
    ALLOWED_EXTENSIONS,
    DocumentParseError,
)
from app.service.ingestion.parser import parse_document

logger = logging.getLogger(__name__)


class UploadSource(Protocol):
    """上传源接口，兼容 FastAPI UploadFile，避免服务层依赖 Web 框架。"""

    filename: str | None

    async def read(self, size: int = -1) -> bytes: ...


class IngestionError(RuntimeError):
    """上传流程可预期的业务错误。"""


class KnowledgeBaseNotFound(IngestionError):
    """目标知识库不存在。"""


class DepartmentRequired(IngestionError):
    """缺少可用的部门权限。"""


def _safe_filename(filename: str) -> str:
    """去掉路径、控制字符与 Windows 非法字符，保留可读文件名。"""

    name = Path(filename or "未命名文件").name
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip()
    name = name.lstrip(".")
    if not name:
        name = "未命名文件"
    if len(name) > 180:
        stem, suffix = Path(name).stem[:150], Path(name).suffix[:20]
        name = f"{stem}{suffix}"
    return name


def _resolve_upload_knowledge_base(knowledge_base: str | None) -> dict[str, Any] | None:
    knowledge_base_id = (knowledge_base or "").strip()
    if not knowledge_base_id:
        return None
    item = metadata_store.get_knowledge_base(knowledge_base_id)
    if item is None:
        raise KnowledgeBaseNotFound("知识库不存在")
    return item


def _error_message(exc: Exception) -> str:
    if isinstance(exc, DocumentParseError):
        return f"解析失败：{exc}"
    if isinstance(exc, MetadataStoreError):
        return f"元数据写入失败：{exc}"
    if isinstance(exc, VectorStoreError):
        return f"向量写入失败：{exc}"
    return f"处理失败：{exc}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


async def process_upload(
    upload: UploadSource,
    *,
    department_id: str,
    knowledge_base_id: str | None,
    knowledge_base_name: str | None,
    security_level: str | None = None,
) -> FileUploadResult:
    """处理单个上传文件，失败返回 failed 结果而不抛异常。

    ``security_level`` 为上传者显式选择的密级；为 None 时按
    ``classify_security_level`` 的服务端规则自动判定。
    """

    raw_name = upload.filename or "未命名文件"
    file_name = _safe_filename(raw_name)#规范文件名
    ext = Path(raw_name).suffix.lower().lstrip(".")#获取扩展命

    if ext not in ALLOWED_EXTENSIONS:
        return FileUploadResult(
            file_name=file_name,
            status="failed",
            message=(
                f"不支持的文件类型「.{ext}」" if ext else "文件缺少扩展名"
            )
            + "，仅支持 pdf / txt / md / docx / xlsx / xls",
        )
    #读取文件内容并检查大小
    data = await upload.read(settings.max_upload_bytes + 1)
    if not data:
        return FileUploadResult(file_name=file_name, status="failed", message="文件内容为空")
    if len(data) > settings.max_upload_bytes:
        return FileUploadResult(
            file_name=file_name,
            status="failed",
            message=f"文件超过 {settings.max_upload_size_mb} MB 上限",
        )
    #这三行分别负责生成文档唯一标识、对象存储路径，以及文件内容的哈希值。
    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    object_key = f"{doc_id}/{file_name}"
    digest = hashlib.sha256(data).hexdigest()
    #  获取对象存储操作对象。  本地还是minio
    store = get_object_store()
    parse_path: Path | None = None#保存解析时使用的本地文件路径
    document_saved = False#标记元数据是否已经保存
    vector_indexed = False  # 标记同步索引是否完成
    queued = False  # 标记索引任务是否已交给 Redis Queue

    try:
        store.save(object_key, data)
        try:
            parse_path = store.local_path(object_key)
        except RuntimeError:
            # MinIO 没有本地路径：落到临时文件后再解析
            with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
                tmp.write(data)
                parse_path = Path(tmp.name)

        parsed = parse_document(parse_path, ext)
        if not parsed.text.strip():
            raise DocumentParseError("未提取到文本内容")

        security_level = security_level or classify_security_level(ext, file_name, department_id)
        permissions = build_permissions(
            department_id=department_id,
            knowledge_base_id=knowledge_base_id,
            security_level=security_level,
            source="document_upload",
        )
        chunking = chunk_document(
            parsed.text,
            doc_id=doc_id,#标记这些切片属于哪篇文档
            file_name=file_name,#记录原始文件名
            ext=ext,#文件类型
            department_id=department_id,#权限过滤
            knowledge_base_id=knowledge_base_id,#知识库过滤
            knowledge_base_name=knowledge_base_name,#知识库名称
            security_level=security_level,
            acl_roles=permissions["acl_roles"],
            permission=permissions,
            pages=parsed.pages,#保留页面关联信息
        )
        if not chunking.chunks:
            raise DocumentParseError("切片结果为空")

        now = _now_iso()
        total_tokens = sum(int(item.get("tokens", 0)) for item in chunking.chunks)
        document = {
            "id": doc_id,#文档唯一 ID
            "name": file_name,#文件名称
            "ext": ext,#文件扩展名
            "size": len(data),#文件大小，单位是字节
            "chunks": len(chunking.chunks),#切片数量
            "tokens": total_tokens,#所有切片的 Token 总数
            "pages": parsed.pages,#文档页数或页面信息
            "hash": f"sha256:{digest}",#文件 SHA256 指纹
            "knowledge_base_id": knowledge_base_id,#所属知识库 ID
            "knowledge_base_name": knowledge_base_name,#所属知识库名称
            "department_id": department_id,#所属部门 ID
            "department_name": resolve_department_name(department_id),#所属部门名称
            "security_level": security_level,
            "acl_roles": permissions["acl_roles"],
            "status": "success",
            "parser": parsed.parser,#使用的解析器
            "chunk_strategy": chunking.strategy,#使用的切片策略
            "chunk_params": chunking.params.as_dict(),#切片参数
            "object_key": object_key,#原始文件在对象存储中的位置
            "uploaded_at": now,#上传时间
            "updated_at": now,#更新时间
        }
        #保存文档元数据和切片
        metadata_store.add_document(document, chunking.chunks)
        document_saved = True

        if settings.vector_index_enabled:
            from app.service.indexer import index_document
            from app.service.index_queue import enqueue_index

            queued = enqueue_index(doc_id)
            if not queued:
                index_document(doc_id)
                vector_indexed = True

        return FileUploadResult(
            file_name=file_name,
            status="success",
            chunks=len(chunking.chunks),
            doc_id=doc_id,
        )
    except Exception as exc:  # noqa: BLE001 - 单文件失败不应中断整批
        logger.exception("文件处理失败：%s", raw_name)
        if vector_indexed or settings.vector_index_enabled:
            try:
                from app.service.indexer import remove_document_vectors

                remove_document_vectors(doc_id)
            except Exception:
                logger.warning("清理文档索引失败: %s", doc_id)
        if document_saved:
            try:
                #删除已经保存的元数据
                metadata_store.delete_document(doc_id)
            except Exception:  # noqa: BLE001
                logger.warning("回滚文档元数据失败：%s", doc_id)
        try:
            store.delete(object_key)
        except Exception:  # noqa: BLE001
            logger.warning("清理上传文件失败：%s", object_key)
        return FileUploadResult(
            file_name=file_name,
            status="failed",
            message=_error_message(exc),
        )
    finally:
        if parse_path is not None:
            try:
                stored_path = store.local_path(object_key)
            except RuntimeError:
                stored_path = None
            if stored_path is None or parse_path != stored_path:
                parse_path.unlink(missing_ok=True)


async def process_upload_batch(
    files: list[UploadSource],
    *,
    department_id: str | None,
    knowledge_base: str | None,
    security_level: str | None = None,
) -> BatchUploadResponse:
    """处理一批文件；知识库部门优先于表单部门。"""

    knowledge_base_item = _resolve_upload_knowledge_base(knowledge_base)# 根据部门找到的id
    resolved_department = (department_id or "").strip()# 前端部门id
    if knowledge_base_item is not None:
        # 知识库的部门是权威权限来源，避免前端传旧映射或漏传。
        resolved_department = str(
            knowledge_base_item.get("department_id") or resolved_department
        )
    if not resolved_department:
        raise DepartmentRequired("department_id 不能为空")

    results = [
        await process_upload(
            upload,
            department_id=resolved_department,
            knowledge_base_id=(
                str(knowledge_base_item["id"]) if knowledge_base_item is not None else None
            ),
            knowledge_base_name=(
                str(knowledge_base_item["name"]) if knowledge_base_item is not None else None
            ),
            security_level=security_level,
        )
        for upload in files
    ]
    succeeded = sum(1 for item in results if item.status == "success")
    return BatchUploadResponse(
        total=len(results),
        succeeded=succeeded,
        failed=len(results) - succeeded,
        results=results,
    )
