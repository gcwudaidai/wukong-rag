"""文档切片引擎：token 估算、自适应参数、结构/递归/滑动三策略。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4

from app.core.departments import resolve_department_name

from app.service.ingestion.common import (
    TABLE_EXTENSIONS,
    ChunkingParams,
    ChunkingResult,
)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_PAGE_RE = re.compile(r"第\s*(\d+)\s*页")
_SENTENCE_RE = re.compile(r"[。！？；.!?;]")
_SEPARATORS = ("\n\n", "\n", "。", "！", "？", "；", ". ", "! ", "? ", "; ", "，", ", ", " ")


def estimate_tokens(text: str) -> int:
    """粗略估算 token：中文按字，英文/数字按词，标点忽略。"""

    if not text:
        return 0
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return max(1, cjk + words)


def _cjk_ratio(text: str) -> float:
    visible = re.sub(r"\s+", "", text)
    if not visible:
        return 0.0
    return len(re.findall(r"[\u3400-\u9fff]", visible)) / len(visible)

#自动分块策略
def adaptive_params(text: str, ext: str) -> ChunkingParams:
    """按文档类型与长度选择目标大小、最大大小和重叠。"""

    total = estimate_tokens(text)
    cjk_ratio = _cjk_ratio(text)
# - 如果是表格类文件（`TABLE_EXTENSIONS`）：
# 固定参数：目标 320 token，最大 520，最小 80，**重叠 0**。表格不适合重叠切片，防止一行数据被拆碎。
# - 全文很短（＜600 token）：小块，重叠 40
# - 中等长度（＜4000 token）：中等块，重叠 60
# - 较长文档（＜15000 token）：更大块，重叠 80
# - 超长文档（≥15000）：大块，目标 800、上限 1200，重叠 100
# 逻辑：文档越长，允许的 chunk 块越大、重叠也加多，减少碎片。
    if ext.lower().lstrip(".") in TABLE_EXTENSIONS:
        params = ChunkingParams(target_tokens=320, max_tokens=520, min_tokens=80, overlap_tokens=0)
    elif total < 600:
        params = ChunkingParams(target_tokens=300, max_tokens=450, min_tokens=80, overlap_tokens=40)
    elif total < 4_000:
        params = ChunkingParams(target_tokens=450, max_tokens=700, min_tokens=120, overlap_tokens=60)
    elif total < 15_000:
        params = ChunkingParams(target_tokens=600, max_tokens=900, min_tokens=150, overlap_tokens=80)
    else:
        params = ChunkingParams(target_tokens=800, max_tokens=1_200, min_tokens=180, overlap_tokens=100)

    # 英文按字符折算时窗口更宽，这里适当放大 target，保持每片信息量接近
    if cjk_ratio < 0.15:
        params = ChunkingParams(
            target_tokens=int(params.target_tokens * 1.2),
            max_tokens=int(params.max_tokens * 1.2),
            min_tokens=params.min_tokens,
            overlap_tokens=params.overlap_tokens,
        )
    return params


# ---------------------------------------------------------------------------
# 切片：结构、递归、滑动
# ---------------------------------------------------------------------------


def _split_sections(text: str, fallback_title: str) -> list[tuple[str, str]]:
    """按 Markdown 标题切分章节，返回 (标题, 正文) 列表。"""

    sections: list[tuple[str, str]] = []
    title = fallback_title
    body: list[str] = []

    def flush() -> None:
        nonlocal body
        content = "\n".join(body).strip()
        if content:
            sections.append((title, content))
        body = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        match = _HEADING_RE.match(line.strip())
        if match:
            flush()
            title = match.group(2).strip()
            body = [line.strip()]
        else:
            body.append(line)
    flush()

    if not sections:
        sections.append((fallback_title, text.strip()))
    return sections


def _page_from_title(title: str) -> int:
    match = _PAGE_RE.search(title or "")
    return int(match.group(1)) if match else 1


def _page_for_offset(text: str, offset: int) -> int:
    page = 1
    for match in _PAGE_RE.finditer(text):
        if match.start() <= offset:
            page = int(match.group(1))
        else:
            break
    return page


def _has_structure(sections: list[tuple[str, str]], fallback_title: str) -> bool:
    return sum(1 for title, _ in sections if title and title != fallback_title) >= 2


def _has_semantic_boundaries(text: str) -> bool:
    return text.count("\n\n") >= 2 or len(_SENTENCE_RE.findall(text)) >= 3


def _select_strategy(text: str, ext: str, sections: list[tuple[str, str]], fallback_title: str) -> str:
    if ext.lower().lstrip(".") in TABLE_EXTENSIONS:
        return "structural"
    if _has_structure(sections, fallback_title):
        return "structural"
    if _has_semantic_boundaries(text):
        return "recursive"
    return "sliding"


def _split_keep(text: str, separator: str) -> list[str]:
    if separator not in text:
        return [text]
    parts = text.split(separator)
    pieces = [part + separator for part in parts[:-1]]
    pieces.append(parts[-1])
    return [piece for piece in pieces if piece]


def _hard_split(text: str, params: ChunkingParams) -> list[str]:
    """没有可用分隔符时按字符硬切，尽量靠近标点/空白。"""

    ratio = _cjk_ratio(text)
    chars_per_token = 1.0 if ratio >= 0.2 else 4.0
    max_chars = max(120, int(params.max_tokens * chars_per_token))
    pieces: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(length, start + max_chars)
        if end < length:
            window_start = start + int(max_chars * 0.55)
            candidates = [text.rfind(char, window_start, end) for char in "。！？；\n "]
            boundary = max(candidates)
            if boundary > start:
                end = boundary + 1
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        start = end
    return pieces or [text.strip()]


def _merge_pieces(pieces: Iterable[str], params: ChunkingParams) -> list[str]:
    merged: list[str] = []
    buffer = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if not buffer:
            buffer = piece
        elif estimate_tokens(buffer) + estimate_tokens(piece) <= params.target_tokens:
            buffer = f"{buffer}\n{piece}"
        else:
            merged.append(buffer)
            buffer = piece
    if buffer:
        merged.append(buffer)
    return merged


def _recursive_split(text: str, params: ChunkingParams, depth: int = 0) -> list[str]:
    """按分隔符优先级递归切分，再合并到目标大小。"""

    text = text.strip()
    if not text:
        return []
    if estimate_tokens(text) <= params.max_tokens:
        return [text]
    if depth >= len(_SEPARATORS) + 2:
        return _hard_split(text, params)

    for separator in _SEPARATORS[depth:]:
        pieces = _split_keep(text, separator)
        if len(pieces) <= 1:
            continue
        result: list[str] = []
        for piece in pieces:
            result.extend(_recursive_split(piece, params, depth + 1))
        return _merge_pieces(result, params)

    return _hard_split(text, params)


def _structural_chunks(
    text: str,
    ext: str,
    params: ChunkingParams,
    fallback_title: str,
) -> list[tuple[str, str, int]]:
    chunks: list[tuple[str, str, int]] = []
    for title, body in _split_sections(text, fallback_title):
        if not body.strip():
            continue
        page = _page_from_title(title)
        if estimate_tokens(body) <= params.max_tokens:
            chunks.append((body, title, page))
        else:
            for piece in _recursive_split(body, params):
                chunks.append((piece, title, page))
    return chunks


def _recursive_chunks(
    text: str,
    params: ChunkingParams,
    fallback_title: str,
) -> list[tuple[str, str, int]]:
    chunks: list[tuple[str, str, int]] = []
    for title, body in _split_sections(text, fallback_title):
        for piece in _recursive_split(body, params):
            chunks.append((piece, title, _page_from_title(title)))
    return chunks


def _sliding_chunks(
    text: str,
    params: ChunkingParams,
    fallback_title: str,
) -> list[tuple[str, str, int]]:
    ratio = _cjk_ratio(text)
    chars_per_token = 1.0 if ratio >= 0.2 else 4.0
    window = max(120, int(params.target_tokens * chars_per_token))
    overlap = max(0, int(params.overlap_tokens * chars_per_token))
    step = max(1, window - overlap)
    chunks: list[tuple[str, str, int]] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + window)
        piece = text[start:end].strip()
        if piece:
            chunks.append((piece, fallback_title, _page_for_offset(text, start)))
        if end >= len(text):
            break
        start += step
    return chunks


def _make_chunk(
    *,
    content: str,
    doc_id: str,
    index: int,
    title: str,
    page: int,
    strategy: str,
    params: ChunkingParams,
    department_id: str,
    file_name: str,
    ext: str,
    knowledge_base_id: str | None = None,
    knowledge_base_name: str | None = None,
    security_level: str = "internal",
    acl_roles: list[str] | None = None,
    permission: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    content = content.strip()
    if not content:
        return None
    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    department_name = resolve_department_name(department_id)
    permission_data = permission or {
        "visibility": "department",
        "department_id": department_id,
        "allowed_departments": [department_id] if department_id else [],
        "knowledge_base_id": knowledge_base_id,
        "security_level": security_level,
        "acl_roles": list(acl_roles or ["all"]),
        "source": "document_upload",
    }
    return {
        "id": f"chunk_{uuid4().hex[:12]}",
        "doc_id": doc_id,
        "index": index,
        "title": title or Path(file_name).stem,
        "content": content,
        "tokens": estimate_tokens(content),
        "page": max(1, page),
        "strategy": strategy,
        "params": params.as_dict(),
        "knowledge_base_id": knowledge_base_id,
        "knowledge_base_name": knowledge_base_name,
        "department_id": department_id,
        "department_name": department_name,
        "security_level": str(permission_data.get("security_level") or security_level),
        "acl_roles": list(permission_data.get("acl_roles") or acl_roles or ["all"]),
        "permission": permission_data,
        "file_name": file_name,
        "ext": ext,
        "created_at": now,
    }


def _enforce_max(
    pieces: list[tuple[str, str, int]],
    params: ChunkingParams,
    strategy: str,
) -> list[tuple[str, str, int]]:
    result: list[tuple[str, str, int]] = []
    for content, title, page in pieces:
        if estimate_tokens(content) <= params.max_tokens:
            result.append((content, title, page))
            continue
        for piece in _recursive_split(content, params):
            result.append((piece, title, page))
    return result


def chunk_document(
    text: str,
    *,
    doc_id: str,
    file_name: str,
    ext: str,
    department_id: str,
    knowledge_base_id: str | None = None,
    knowledge_base_name: str | None = None,
    security_level: str = "internal",
    acl_roles: list[str] | None = None,
    permission: dict[str, Any] | None = None,
    pages: int = 1,
) -> ChunkingResult:
    """对解析后的文本执行三策略切片并注入权限元数据。"""

    text = text.strip()#清理文本
    extension = ext.lower().lstrip(".")#清理文件扩展名
    fallback_title = Path(file_name).stem or "正文"#获取默认标题
    params = adaptive_params(text, extension)
    total_tokens = estimate_tokens(text)
    if not text:
        return ChunkingResult(chunks=[], strategy="sliding", params=params, text_tokens=0)

    sections = _split_sections(text, fallback_title)
    strategy = _select_strategy(text, extension, sections, fallback_title)

    if strategy == "structural":
        pieces = _structural_chunks(text, extension, params, fallback_title)
    elif strategy == "recursive":
        pieces = _recursive_chunks(text, params, fallback_title)
    else:
        pieces = _sliding_chunks(text, params, fallback_title)

    pieces = _enforce_max(pieces, params, strategy)
    if not pieces:
        pieces = [(text, fallback_title, 1)]

    chunks: list[dict[str, Any]] = []
    for raw_index, (content, title, page) in enumerate(pieces, start=1):
        chunk = _make_chunk(
            content=content,
            doc_id=doc_id,
            index=raw_index,
            title=title,
            page=page,
            strategy=strategy,
            params=params,
            department_id=department_id,
            file_name=file_name,
            ext=extension,
            knowledge_base_id=knowledge_base_id,
            knowledge_base_name=knowledge_base_name,
            security_level=security_level,
            acl_roles=acl_roles,
            permission=permission,
        )
        if chunk is not None:
            chunks.append(chunk)

    # 重新编号，跳过空片段后仍保持从 1 连续
    for index, chunk in enumerate(chunks, start=1):
        chunk["index"] = index

    return ChunkingResult(
        chunks=chunks,
        strategy=strategy,
        params=params,
        text_tokens=total_tokens,
    )

