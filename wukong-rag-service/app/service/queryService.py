"""RAG 问答服务：复杂度评分、双模型路由、上下文与答案生成。

复杂度直接决定走普通模型 Dllm 还是高级模型 Qllm：
- 法律 / 合同 / 产品等领域关键词命中即 1.0；
- 其余问题按长度、精确句式（条款号、对比、步骤、风险等）累加。

LLM 未配置时不做网络调用，返回基于命中片段的抽取式降级答案，保证检索图仍可运行。
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Callable, Sequence

from app.core.config import settings
from app.models.basemodel import BaseLLM, LLMError, LLMUnavailable, get_dllm, get_qllm

logger = logging.getLogger(__name__)

LEGAL_KEYWORDS = (
    "法律",
    "法规",
    "法条",
    "合同",
    "协议",
    "条款",
    "诉讼",
    "仲裁",
    "合规",
    "知识产权",
    "劳动法",
    "民法典",
    "刑法",
    "判例",
    "违约",
    "赔偿",
    "保密",
    "审计",
    "监管",
)
CONTRACT_KEYWORDS = (
    "甲方",
    "乙方",
    "甲方乙方",
    "签署",
    "履行",
    "解除",
    "续约",
    "采购合同",
    "服务协议",
    "保密协议",
    "付款条款",
    "违约责任",
)
PRODUCT_KEYWORDS = (
    "产品",
    "功能",
    "参数",
    "指标",
    "版本",
    "部署",
    "接口",
    "架构",
    "性能",
    "价格",
    "报价",
    "白皮书",
    "解决方案",
    "使用方法",
)
PRECISE_PATTERNS = (
    r"第[一二三四五六七八九十百零\d]+条",
    r"根据.{0,16}(规定|条款|合同|法律|制度)",
    r"(请|需要).{0,8}(引用|列明|说明|对比|分析|计算)",
    r"(对比|比较|区别|异同|分别|逐条|逐项)",
    r"(步骤|流程|条件|标准|范围|期限|责任|风险|影响|原因|依据)",
    r"(如何|怎么|为什么|为何|是否)",
)
QUESTION_RE = re.compile(r"[？?]")
ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百零\d]+条")


@dataclass(frozen=True)
class RouteDecision:
    complexity: float
    model: str
    llm: BaseLLM | None


@dataclass(frozen=True)
class GenerationResult:
    answer: str
    model: str
    complexity: float
    fallback: bool


def calculate_complexity(question: str) -> float:
    """计算 0.0–1.0 的问题复杂度；领域关键词直接返回 1.0。"""
    text = (question or "").strip()
    if not text:
        return 0.0

    lowered = text.lower()
    all_domain_keywords = LEGAL_KEYWORDS + CONTRACT_KEYWORDS + PRODUCT_KEYWORDS
    if any(keyword.lower() in lowered for keyword in all_domain_keywords):
        return 1.0

    score = min(0.25, len(text) / 240.0 * 0.25)
    pattern_hits = sum(1 for pattern in PRECISE_PATTERNS if re.search(pattern, text))
    score += min(0.48, pattern_hits * 0.16)

    if re.search(r"(并|以及|同时|且).{0,12}(说明|分析|对比|计算|列出|解释)", text):
        score += 0.06
    if QUESTION_RE.search(text):
        score += 0.08 if len(QUESTION_RE.findall(text)) > 1 else 0.04
    if "；" in text or ";" in text:
        score += 0.05
    if ARTICLE_RE.search(text):
        score += 0.05
    if re.search(r"[A-Za-z]{3,}", text):
        score += 0.05
    if re.search(r"\d", text):
        score += 0.03

    return round(min(1.0, max(0.0, score)), 2)


def choose_model(complexity: float) -> str:
    """复杂度达到阈值走 qllm，否则走 dllm。"""
    return "qllm" if complexity >= settings.rag_complexity_threshold else "dllm"


def resolve_model(question: str) -> RouteDecision:
    complexity = calculate_complexity(question)
    model = choose_model(complexity)
    llm = get_qllm() if model == "qllm" else get_dllm()
    return RouteDecision(complexity=complexity, model=model, llm=llm)


def build_context_details(
    documents: Sequence[dict], *, max_chars: int | None = None
) -> tuple[str, list[dict]]:
    """返回实际拼入上下文的文本，以及被纳入的片段（截断仍计入）。"""
    limit = max(1_000, max_chars or settings.rag_context_max_chars)
    parts: list[str] = []
    used_documents: list[dict] = []
    used = 0
    for index, document in enumerate(documents, start=1):
        content = str(document.get("content") or "").strip()
        if not content:
            continue
        source = str(document.get("file_name") or "未知文件")
        chunk_index = int(document.get("index") or 0)
        title = str(document.get("title") or "").strip()
        header = f"[{index}] 来源：{source}"
        if chunk_index:
            header += f" · 第 {chunk_index} 片"
        if title:
            header += f" · {title}"
        block = f"{header}\n{content}"
        if used + len(block) > limit:
            remaining = limit - used
            if remaining > 120:
                parts.append(block[:remaining])
                used_documents.append(document)
            break
        parts.append(block)
        used_documents.append(document)
        used += len(block) + 2

    return "\n\n".join(parts), used_documents


def build_context(documents: Sequence[dict], *, max_chars: int | None = None) -> str:
    """把检索片段拼成带编号和来源的上下文，控制总长度。"""
    return build_context_details(documents, max_chars=max_chars)[0]


_encoder = None


def _token_encoder():
    global _encoder
    if _encoder is None:
        try:
            import tiktoken

            _encoder = tiktoken.get_encoding(settings.context_tokenizer)
        except Exception:  # noqa: BLE001 - tokenizer 不可用时退化为字符估算
            _encoder = False
    return _encoder


def _token_len(text: str) -> int:
    encoder = _token_encoder()
    if encoder:
        return len(encoder.encode(text))
    return max(1, len(text) // 2)


def _truncate_tokens(text: str, limit: int) -> str:
    encoder = _token_encoder()
    if not encoder or limit <= 0:
        return text[: max(1, limit * 2)]
    tokens = encoder.encode(text)
    return encoder.decode(tokens[:limit])


def build_context_details_tokens(
    documents: Sequence[dict], *, max_tokens: int | None = None
) -> tuple[str, list[dict]]:
    """按 token 预算倒序拼装上下文；被截断的片段仍算入引用。"""
    limit = max(256, max_tokens or settings.rag_context_max_tokens)
    parts: list[str] = []
    used_documents: list[dict] = []
    used = 0
    for index, document in enumerate(documents, start=1):
        content = str(document.get("content") or "").strip()
        if not content:
            continue
        source = str(document.get("file_name") or "未知文件")
        chunk_index = int(document.get("index") or 0)
        title = str(document.get("title") or "").strip()
        header = f"[{index}] 来源：{source}"
        if chunk_index:
            header += f" · 第 {chunk_index} 片"
        if title:
            header += f" · {title}"
        block = f"{header}\n{content}"
        block_tokens = _token_len(block)
        remaining = limit - used
        if block_tokens > remaining:
            if remaining >= 40:
                parts.append(_truncate_tokens(block, remaining))
                used_documents.append(document)
            break
        parts.append(block)
        used_documents.append(document)
        used += block_tokens + 2
    return "\n\n".join(parts), used_documents


def build_citations(documents: Sequence[dict]) -> list[dict]:
    citations: list[dict] = []
    for document in documents:
        citations.append(
            {
                "id": str(document.get("chunk_id") or document.get("id") or ""),
                "doc_id": str(document.get("doc_id") or ""),
                "file_name": str(document.get("file_name") or ""),
                "chunk_index": max(1, int(document.get("index") or 1)),
                "title": str(document.get("title") or ""),
                "page": max(1, int(document.get("page") or 1)),
                "source": str(document.get("source") or "document_upload"),
                "security_level": str(document.get("security_level") or "internal"),
                "score": float(document.get("score") or 0.0),
                "dense_score": max(0.0, min(1.0, float(document.get("dense_score") or 0.0))),
                "rerank_score": (
                    float(document["rerank_score"])
                    if document.get("rerank_score") is not None
                    else None
                ),
            }
        )
    return citations


def _fallback_answer(question: str, documents: Sequence[dict]) -> str:
    if not documents:
        return "当前知识库中没有检索到与该问题相关的资料，请补充文档或换一种问法。"
    snippets: list[str] = []
    for index, document in enumerate(documents[:3], start=1):
        content = re.sub(r"\s+", " ", str(document.get("content") or "")).strip()
        if not content:
            continue
        snippet = content[:220]
        source = str(document.get("file_name") or "未知文件")
        snippets.append(f"{index}. {snippet}（来源：{source}）")
    if not snippets:
        return "当前知识库中没有检索到可用的文本片段，请补充文档后再试。"
    return "根据知识库中检索到的资料：\n\n" + "\n".join(snippets)


def _emit_text(on_delta: Callable[[str], None] | None, text: str, size: int = 24) -> None:
    """把整段文本切成小段推给流式回调；无回调时什么也不做。

    降级答案没有模型 token 的自然间隔，若不节流会在几毫秒内全部入队，前端看起来
    就是一次性输出，因此这里按段稍微放慢。
    """
    if on_delta is None or not text:
        return
    for start in range(0, len(text), size):
        on_delta(text[start : start + size])
        time.sleep(0.02)


def generate_answer(
    question: str,
    documents: Sequence[dict],
    *,
    complexity: float | None = None,
    on_delta: Callable[[str], None] | None = None,
    on_context: Callable[[str, Sequence[dict]], None] | None = None,
) -> GenerationResult:
    """按复杂度选择模型并生成答案；失败时返回抽取式降级答案。

    on_delta 不为空时走 LLM 的流式接口，逐段回调；无 Key 或失败时把
    抽取式降级答案也按小段推送，保证 SSE 仍有输出。
    """
    score = calculate_complexity(question) if complexity is None else complexity
    model_name = choose_model(score)
    llm = get_qllm() if model_name == "qllm" else get_dllm()
    context, context_documents = build_context_details_tokens(documents)
    if on_context is not None:
        on_context(context, context_documents)

    if not documents:
        answer = _fallback_answer(question, documents)
        _emit_text(on_delta, answer)
        return GenerationResult(
            answer=answer,
            model="fallback",
            complexity=score,
            fallback=True,
        )

    if not llm.is_available():
        answer = _fallback_answer(question, documents)
        _emit_text(on_delta, answer)
        return GenerationResult(
            answer=answer,
            model=model_name,
            complexity=score,
            fallback=True,
        )

    messages = [
        {
            "role": "system",
            "content": (
                "你是企业知识库问答助手。只能依据用户给出的资料片段回答，"
                "不要编造资料中没有的事实。资料不足以回答时，明确说明缺少什么。"
                "回答使用中文，先给结论，再给依据；引用资料时用 [编号] 标注。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"问题：{question}\n\n"
                f"资料：\n{context}\n\n"
                "请基于上述资料回答问题。"
            ),
        },
    ]
    if on_delta is not None:
        parts: list[str] = []
        try:
            for piece in llm.stream(messages, max_tokens=1_200):
                if not piece:
                    continue
                parts.append(piece)
                on_delta(piece)
            answer = "".join(parts).strip()
            if not answer:
                raise LLMError("模型返回空答案")
            return GenerationResult(
                answer=answer,
                model=model_name,
                complexity=score,
                fallback=False,
            )
        except Exception as exc:  # noqa: BLE001 - 流式失败需降级
            logger.warning("LLM 流式生成失败：%s", exc)
            partial = "".join(parts).strip()
            if partial:
                return GenerationResult(
                    answer=partial,
                    model=model_name,
                    complexity=score,
                    fallback=True,
                )
            answer = _fallback_answer(question, documents)
            _emit_text(on_delta, answer)
            return GenerationResult(
                answer=answer,
                model=model_name,
                complexity=score,
                fallback=True,
            )

    try:
        answer = llm.invoke(messages, max_tokens=1_200)
        return GenerationResult(
            answer=answer,
            model=model_name,
            complexity=score,
            fallback=False,
        )
    except (LLMUnavailable, LLMError) as exc:
        logger.warning("LLM 生成失败，使用抽取式降级答案：%s", exc)
        return GenerationResult(
            answer=_fallback_answer(question, documents),
            model=model_name,
            complexity=score,
            fallback=True,
        )
