"""文档接入：解析、切片与上传流水线。"""

from app.service.ingestion.chunking import (
    adaptive_params,
    chunk_document,
    estimate_tokens,
)
from app.service.ingestion.common import (
    ALLOWED_EXTENSIONS,
    ChunkingParams,
    ChunkingResult,
    DocumentParseError,
    ParsedDocument,
)
from app.service.ingestion.parser import parse_document
from app.service.ingestion.pipeline import (
    DepartmentRequired,
    IngestionError,
    KnowledgeBaseNotFound,
    process_upload,
    process_upload_batch,
)

__all__ = [
    "ALLOWED_EXTENSIONS",
    "ChunkingParams",
    "ChunkingResult",
    "DepartmentRequired",
    "DocumentParseError",
    "IngestionError",
    "KnowledgeBaseNotFound",
    "ParsedDocument",
    "adaptive_params",
    "chunk_document",
    "estimate_tokens",
    "parse_document",
    "process_upload",
    "process_upload_batch",
]
