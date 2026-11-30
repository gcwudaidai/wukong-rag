"""混合检索：Milvus 稠密召回 + PostgreSQL 切片 BM25 + RRF + DashScope 精排。

- dense：BGE 查询向量在 Milvus 中按 department_id 做 ACL 过滤；
- lexical：对 PostgreSQL 中同部门切片做 BM25（中文按二元组、英文按词）；
- RRF：Reciprocal Rank Fusion 融合两路排名；
- rerank：有 DASHSCOPE_API_KEY 时调用 gte-rerank-v2 精排，失败自动回退 RRF。
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from typing import Any, Sequence

from app.core.access import allowed_clearances, is_super_admin
from app.core.config import settings
from app.datas import mymilvus
from app.datas.metadata_store import metadata_store

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u3400-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """轻量分词：英文/数字按词，中文按连续二字组。"""
    lowered = (text or "").lower()
    tokens = _WORD_RE.findall(lowered)
    for run in _CJK_RUN_RE.findall(lowered):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tokens

#就是用户输入一个问题，系统拿这个问题去匹配多篇文档，看看哪篇文档包含的关键词更多、更重要、更值得推荐。
def _bm25_scores(query: str, documents: Sequence[str]) -> list[float]:
    """计算 BM25 分数，返回与 documents 等长的分数列表。"""
    #tokenize把用户的问题拆分成一个个关键词
    query_terms = list(dict.fromkeys(tokenize(query)))# 查询词去重
    #判断查询词和文档是否为空
    if not query_terms or not documents:
        return [0.0] * len(documents)
    #对所有文档进行分词
    tokenized = [tokenize(document) for document in documents]
    #计算每篇文档的长度
    lengths = [max(1, len(tokens)) for tokens in tokenized]
    #计算所有文档的平均长度
    avgdl = sum(lengths) / len(lengths)
    #创建关键词文档频率统计器 一个词出现在多少篇文档中
    doc_freq: Counter[str] = Counter()
    #统计每个词出现在哪些文档中
    for tokens in tokenized:
        doc_freq.update(set(tokens))
    #计算知识库中本次参与检索的文档数量。
    total = len(documents)
    #IDF 平滑公式
    #一个关键词在越少的文档中出现，它就越有区分度，通常也越重要。
    #doc_freq[term]包含该关键词的文档数量
    #math.log 取自然对数
    idf = {
        term: math.log(1.0 + (total - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
        for term in query_terms
    }
    k1, b = 1.5, 0.75
    scores: list[float] = []
    for tokens, length in zip(tokenized, lengths):
        frequencies = Counter(tokens)
        score = 0.0
        for term in query_terms:
            #统计当前文档每个词出现的次数 一个词在当前文档中出现多少次
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            #计算文档长度归一化分母
            denominator = frequency + k1 * (1.0 - b + b * length / avgdl)
            score += idf[term] * frequency * (k1 + 1.0) / denominator
        scores.append(score)
    return scores


def _to_result_item(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": str(chunk.get("chunk_id") or chunk.get("id") or ""),
        "doc_id": str(chunk.get("doc_id") or ""),
        "index": max(1, int(chunk.get("index") or 1)),
        "title": str(chunk.get("title") or ""),
        "content": str(chunk.get("content") or ""),
        "page": max(1, int(chunk.get("page") or 1)),
        "tokens": max(0, int(chunk.get("tokens") or 0)),
        "strategy": str(chunk.get("strategy") or ""),
        "department_id": str(chunk.get("department_id") or ""),
        "knowledge_base_id": str(chunk.get("knowledge_base_id") or ""),
        "knowledge_base_name": str(chunk.get("knowledge_base_name") or ""),
        "file_name": str(chunk.get("file_name") or ""),
        "security_level": str(chunk.get("security_level") or "internal"),
        "acl_roles": list(chunk.get("acl_roles") or ["all"]),
        "source": str(chunk.get("source") or (chunk.get("permission") or {}).get("source") or "document_upload"),
        "permission": chunk.get("permission") or {},
        "dense_score": float(chunk.get("dense_score") or 0.0),
        "lexical_score": float(chunk.get("lexical_score") or 0.0),
        "score": float(chunk.get("score") or 0.0),
    }


def dense_search(
    query: str,
    department_id: str,
    top_k: int | None = None,
    *,
    knowledge_base_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
) -> list[dict[str, Any]]:
    """稠密向量召回；Milvus 异常向上抛。"""
    from app.service.embeddings import embed_query

    vector = embed_query(query)
    hits = mymilvus.search(
        vector,
        department_id=department_id,
        top_k=top_k or settings.retrieval_dense_top_k,
        knowledge_base_id=knowledge_base_id,
        allowed_clearances=allowed_clearances(clearance) if clearance else None,
        roles=roles,
    )
    for hit in hits:
        hit["dense_score"] = hit.get("score", 0.0)
    return hits


def lexical_search(
    query: str,
    department_id: str,
    top_k: int | None = None,
    *,
    knowledge_base_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
    degradations: list[str] | None = None,
) -> list[dict[str, Any]]:
    """优先使用 Elasticsearch BM25 召回；ES 不可用时回退 PostgreSQL BM25。"""
    limit = max(1, top_k or settings.retrieval_lexical_top_k)
    if settings.es_enabled:
        try:
            from app.datas import es_store

            return es_store.search(
                query,
                department_id=department_id,
                top_k=limit,
                knowledge_base_id=knowledge_base_id,
                allowed_clearances=allowed_clearances(clearance) if clearance else None,
                cross_department=is_super_admin(
                    roles=roles or [], department_id=department_id
                ),
            )
        except Exception as exc:  # noqa: BLE001 - ES 故障时保留可用召回
            if degradations is not None:
                degradations.append("es_unavailable")
            logger.warning("Elasticsearch 召回失败，回退 PostgreSQL BM25：%s", exc)

    rows = metadata_store.list_chunks_for_search(
        department_id=department_id,
        limit=5_000,
        knowledge_base_id=knowledge_base_id,
        allowed_clearances=allowed_clearances(clearance) if clearance else None,
        roles=roles,
    )
    if not rows:
        return []
    scores = _bm25_scores(query, [str(row.get("content") or "") for row in rows])
    ## 按 BM25 分降序
    ranked = sorted(
        zip(rows, scores),
        key=lambda pair: pair[1],
        reverse=True,
    )
    limit = max(1, top_k or settings.retrieval_lexical_top_k)
    results: list[dict[str, Any]] = []# 默认 30
    for row, score in ranked[:limit]:
        # 一个查询词都没命中的直接丢
        if score <= 0:
            continue
        item = dict(row)
        item["lexical_score"] = float(score)
        # 供最终输出
        item["score"] = float(score)
        results.append(item)
    return results

#RRF 等权融合
def rrf_fuse(
    dense: Sequence[dict[str, Any]],
    lexical: Sequence[dict[str, Any]],
    *,
    k: int | None = None,#RRF 算法的平滑参数
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion；dense/lexical 均按传入顺序视为已排序。"""
    rrf_k = max(1, k or settings.retrieval_rrf_k)#确定 RRF 参数
    #创建合并字典
    merged: dict[str, dict[str, Any]] = {}
    #把某一路检索结果添加到 merged 字典中，并计算对应的 RRF 分数。
    def add(items: Sequence[dict[str, Any]], source: str) -> None:
        for rank, item in enumerate(items, start=1):
            #获取切片 ID
            chunk_id = str(item.get("chunk_id") or item.get("id") or "")
            if not chunk_id:
                continue
            #将数据放进 merged
            entry = merged.setdefault(chunk_id, dict(item))
            entry.setdefault("dense_score", 0.0)
            entry.setdefault("lexical_score", 0.0)
            if source == "dense":
                entry["dense_score"] = float(item.get("dense_score") or item.get("score") or 0.0)
            else:
                entry["lexical_score"] = float(
                    item.get("lexical_score") or item.get("score") or 0.0
                )
            entry["rrf_score"] = float(entry.get("rrf_score") or 0.0) + 1.0 / (
                rrf_k + rank
            )
            entry[f"{source}_rank"] = rank

    add(dense, "dense")
    add(lexical, "lexical")
    output = sorted(
        merged.values(),
        key=lambda item: float(item.get("rrf_score") or 0.0),
        reverse=True,
    )
    for item in output:
        item["score"] = float(item.get("rrf_score") or 0.0)
    return output[: max(1, limit)]


def _apply_rerank(
    query: str,
    items: list[dict[str, Any]],
    top_k: int,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    provider = (settings.rerank_provider or "dashscope").strip().lower()
    if (
        not settings.rerank_enabled
        or not items
        or (provider == "dashscope" and not settings.dashscope_api_key)
        or provider == "none"
    ):
        return items[:top_k], False, None

    from app.service.rerank import rerank_documents

    candidates = items[: max(1, min(len(items), settings.rerank_top_n))]
    try:
        ranked = rerank_documents(
            query,
            [item["content"] for item in candidates],
            top_n=min(len(candidates), max(top_k, settings.rerank_top_n)),
        )
    except Exception as exc:  # noqa: BLE001 - 精排失败回退 RRF
        logger.warning("精排失败，回退 RRF：%s", exc)
        return items[:top_k], False, str(exc)

    if not ranked:
        return items[:top_k], False, None
    reranked: list[dict[str, Any]] = []
    for result in ranked:
        index = int(result["index"])
        if index < 0 or index >= len(candidates):
            continue
        item = dict(candidates[index])
        item["rerank_score"] = float(result["relevance_score"])
        item["score"] = float(result["relevance_score"])
        reranked.append(item)
    return reranked[:top_k], True, None


def search(
    query: str,
    department_id: str,
    top_k: int = 10,
    *,
    use_rerank: bool = True,
    knowledge_base_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
) -> dict[str, Any]:
    """执行稠密 + 关键词混合检索，返回融合/精排后的切片列表。"""
    text = (query or "").strip()
    if not text:
        raise ValueError("查询内容不能为空")
    department = (department_id or "").strip()
    if not department:
        raise ValueError("department_id 不能为空")
    knowledge_base = (knowledge_base_id or "").strip() or None
    limit = max(1, min(int(top_k), 50))

    dense: list[dict[str, Any]] = []
    lexical: list[dict[str, Any]] = []
    dense_error: str | None = None
    degradations: list[str] = []

    try:
        dense = [
            _to_result_item(item)
            #向量搜索
            for item in dense_search(
                text,
                department,
                top_k=max(settings.retrieval_dense_top_k, limit),
                knowledge_base_id=knowledge_base,
                roles=roles,
                clearance=clearance,
            )
        ]
    except Exception as exc:  # noqa: BLE001 - Milvus 不可用时保留关键词召回
        dense_error = str(exc)
        lowered = dense_error.lower()
        if any(key in lowered for key in ("embedding", "bge", "model", "向量模型")):
            degradations.append("vector_service_unavailable")
        else:
            degradations.append("milvus_unavailable")
        logger.warning("稠密召回失败，降级为关键词检索：%s", exc)

    lexical = [
        _to_result_item(item)
        #BM25搜索
        for item in lexical_search(
            text,
            department,
            top_k=max(settings.retrieval_lexical_top_k, limit),
            knowledge_base_id=knowledge_base,
            roles=roles,
            clearance=clearance,
            degradations=degradations,
        )
    ]
    #融合
    fused = rrf_fuse(dense, lexical, limit=max(limit * 2, settings.rerank_top_n))
    reranked = False
    rerank_error: str | None = None
    if use_rerank:
        #精排
        fused, reranked, rerank_error = _apply_rerank(text, fused, limit)
        if rerank_error:
            degradations.append("rerank_unavailable")
    else:
        fused = fused[:limit]

    if not dense and lexical:
        degradations.append("lexical_only")
    if not dense and not lexical:
        degradations.append("retrieval_empty")

    return {
        "query": text,
        "department_id": department,
        "knowledge_base_id": knowledge_base or "",
        "dense_count": len(dense),
        "lexical_count": len(lexical),
        "reranked": reranked,
        "dense_error": dense_error,
        "rerank_error": rerank_error,
        "degradations": list(dict.fromkeys(degradations)),
        "items": fused[:limit],
    }
