"""RAG 问答图：retrieve → grade_documents →（必要时 rewrite_question 回环）→ generate。

图状态只保留问答所需字段，检索与生成仍复用 service 层：
- retrieve 调 ``app.service.retrieval.search``（Milvus + PG BM25 + RRF + 精排）；
- grade_documents 调非推理评估模型判断片段是否与问题相关，全部不相关时重写问题；
- generate 按 queryService 的复杂度评分路由 Dllm / Qllm。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.core import tracing
from app.core.config import settings
from app.models.basemodel import get_dllm, get_grader
from app.service import generation, queryService, retrieval

logger = logging.getLogger(__name__)

_GRADE_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
_LEADING_FILLER_RE = re.compile(
    r"^(请问|请帮我|帮我|我想知道|能否|可以|麻烦|请)\s*[，,：:]?\s*"
)


class GraphState(TypedDict, total=False):
    """LangGraph 状态。"""

    question: str#用户最初提出的问题
    department_id: str#用户所属部门，用于权限过滤
    roles: list[str]#JWT 角色，用于 ACL
    clearance: str#JWT 密级，用于 ACL
    knowledge_base_id: str#指定知识库 ID
    generation: str#最终生成的答案
    top_k: int
    documents: list[dict[str, Any]]#检索和筛选后的文档
    citations: list[dict[str, Any]]#答案引用来源
    rewritten_question: str#改写后的检索问题
    rewrite_count: int#已经改写了多少次
    retrieved_count: int#最近一次检索命中的数量
    complexity: float#问题复杂度评分
    model: str#实际使用的模型
    requested_model: str
    route_reason: str
    token_usage: dict[str, Any]
    cost: float
    degradations: list[str]
    fallback: bool#是否使用降级方案
    grade_reason: str#	相关性评估采用的处理方式
    error: str
    on_delta: Any#流式输出回调
    on_context: Any#评测上下文回调
    trace_id: str#请求级 trace
    on_context: Any#质量评测回调：实际送入 LLM 的上下文与片段

#把大模型返回的相关文档编号解析出来。
def _parse_grade(raw: str, count: int) -> set[int] | None:
    """解析模型返回的 1-based 相关片段编号；失败返回 None。"""
    #raw 是大模型返回的原始文本。
    match = _GRADE_JSON_RE.search(raw or "")
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    #获取相关文档编号
    values = payload.get("relevant")
    if values is None:
        values = payload.get("relevant_indexes")
    if not isinstance(values, list):
        return None
    #创建集合并遍历
    indexes: set[int] = set()
    for value in values:
        try:
            index = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= index <= count:
            indexes.add(index)
    return indexes

#没有大模型时的降级相关性判断
def _heuristic_grade(
    question: str,
    documents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """无 LLM 时的降级相关性判断：关键词重合，否则保留高分前三条。"""
    query_terms = set(retrieval.tokenize(question))
    if not query_terms:
        return documents[:3]
    matched = [
        document
        for document in documents
        if query_terms & set(retrieval.tokenize(str(document.get("content") or "")))
    ]
    if matched:
        return matched
    return documents[:3]


class RAGGraph:
    """可复用的 LangGraph RAG 问答图。"""

    def __init__(self) -> None:
        workflow = StateGraph(GraphState)#创建一个 LangGraph 状态图
        workflow.add_node("retrieve", self.retrieve)#检索知识库
        workflow.add_node("grade_documents", self.grade_documents)#评估文档相关性
        workflow.add_node("rewrite_question", self.rewrite_question)#改写用户问题
        workflow.add_node("generate", self.generate)#生成最终答案

        workflow.add_edge(START, "retrieve")
        workflow.add_edge("retrieve", "grade_documents")
        workflow.add_conditional_edges(
            "grade_documents",
            self.after_grade,
            {
                "rewrite_question": "rewrite_question",
                "generate": "generate",
            },
        )
        workflow.add_edge("rewrite_question", "retrieve")
        workflow.add_edge("generate", END)
        self.graph = workflow.compile()
    #根据当前问题，从有权限访问的知识库中检索相关文档。
    def retrieve(self, state: GraphState) -> dict[str, Any]:
        """Milvus/BM25 混合检索，按部门 ACL 过滤。"""
        #获取原始问题
        question = str(state.get("question") or "").strip()
        #确定本次实际检索的问题
        query = str(state.get("rewritten_question") or question).strip()
        department_id = str(state.get("department_id") or "").strip()
        if not department_id:
            return {"documents": [], "error": "department_id 不能为空"}
        knowledge_base_id = str(state.get("knowledge_base_id") or "").strip() or None
        roles = list(state.get("roles") or [])
        clearance = str(state.get("clearance") or "").strip() or None

        top_k = int(state.get("top_k") or settings.rag_top_k)
        try:
            with tracing.span(
                "retrieve",
                top_k=top_k,
                knowledge_base_id=knowledge_base_id or "",
            ):
                result = retrieval.search(
                    query,
                    department_id,
                    top_k=top_k,
                    use_rerank=True,
                    knowledge_base_id=knowledge_base_id,
                    roles=roles,
                    clearance=clearance,
                )
        except Exception as exc:  # noqa: BLE001 - 图内降级，避免整次问答 500
            logger.warning("RAG 检索失败：%s", exc)
            return {
                "documents": [],
                "retrieved_count": 0,
                "citations": [],
                "error": str(exc),
                "degradations": ["retrieval_failed"],
            }

        documents = list(result.get("items") or [])
        return {
            "documents": documents,
            "retrieved_count": len(documents),
            "citations": queryService.build_citations(documents),
            "degradations": list(result.get("degradations") or []),
            "error": "",
        }

    def grade_documents(self, state: GraphState) -> dict[str, Any]:
        """用非推理评估模型批量判断片段相关性；无模型时用关键词降级判断。"""
        documents = list(state.get("documents") or [])
        if not documents:
            return {"documents": [], "grade_reason": "no_documents"}

        llm = get_grader()
        if not llm.is_available():
            kept = _heuristic_grade(str(state.get("question") or ""), documents)
            return {
                "documents": kept,
                "citations": queryService.build_citations(kept),
                "grade_reason": "heuristic",
            }

        numbered = "\n\n".join(
            f"[{index}] {str(document.get('content') or '')[:800]}"
            for index, document in enumerate(documents, start=1)
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "你是检索结果相关性评估器。判断每个片段是否能直接帮助回答用户问题，"
                    "只能输出 JSON，格式为 {\"relevant\": [相关片段编号]}；"
                    "编号从 1 开始，全部不相关时输出 {\"relevant\": []}。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"用户问题：{state.get('question', '')}\n\n"
                    f"片段：\n{numbered}\n\n"
                    "只输出 JSON，不要解释。"
                ),
            },
        ]
        try:
            raw = llm.invoke(
                messages,
                temperature=0.0,
                max_tokens=300,
                reasoning_effort=settings.grade_reasoning_effort or None,
            )
            relevant_indexes = _parse_grade(raw, len(documents))
        except Exception as exc:  # noqa: BLE001 - 评估失败不阻断问答
            logger.warning("相关性评估失败，保留原始片段：%s", exc)
            relevant_indexes = None
        #模型输出不合法时，不筛了，原样保留所有片段
        if relevant_indexes is None:
            return {
                "documents": documents,
                "citations": queryService.build_citations(documents),
                "grade_reason": "grade_fallback",
            }
        #按模型给出的编号，把对应位置的片段留下，其余丢弃
        kept = [
            document
            for index, document in enumerate(documents, start=1)
            if index in relevant_indexes
        ]
        # 小模型偶尔会把明显相关的结果判成空；有词面重合时保留参与判断的片段，
        # 避免整轮问答因一次误判而返回“没有资料”。
        if not kept:
            query_terms = set(retrieval.tokenize(str(state.get("question") or "")))
            overlapped = [
                document
                for document in documents
                if query_terms
                & set(retrieval.tokenize(str(document.get("content") or "")))
            ]
            if overlapped:
                kept = overlapped[:3]
                return {
                    "documents": kept,
                    "citations": queryService.build_citations(kept),
                    "grade_reason": "llm_empty_heuristic",
                }

        return {
            "documents": kept,
            "citations": queryService.build_citations(kept),
            "grade_reason": "llm",
        }

    def after_grade(self, state: GraphState) -> Literal["rewrite_question", "generate"]:
        """全部不相关且未超过重写上限时回环，否则生成。"""
        documents = state.get("documents") or [] # 评估后剩下的文档
        rewrite_count = int(state.get("rewrite_count") or 0)# 已改写次数
        if not documents and rewrite_count < settings.rag_max_rewrites:
            return "rewrite_question"# ← 触发改写
        return "generate"

    def rewrite_question(self, state: GraphState) -> dict[str, Any]:
        """把问题改写成更适合检索的查询，再回到 retrieve。"""
        question = str(state.get("question") or "").strip()
        previous = str(state.get("rewritten_question") or question).strip()
        rewrite_count = int(state.get("rewrite_count") or 0) + 1

        llm = get_dllm()
        rewritten = ""
        if llm.is_available():
            messages = [
                {
                    "role": "system",
                    "content": (
                        "你是检索查询改写器。把用户问题改写成一条更适合知识库检索的查询，"
                        "保留实体、条款号、产品名和限定条件；不要回答问题，"
                        "只输出改写后的查询文本。"
                    ),
                },
                {
                    "role": "user",
                    "content": f"原问题：{question}\n上次查询：{previous}\n请输出一条新查询。",
                },
            ]
            try:
                rewritten = llm.invoke(messages, temperature=0.0, max_tokens=120).strip()
            except Exception as exc:  # noqa: BLE001
                logger.warning("问题改写失败，使用降级改写：%s", exc)

        if not rewritten:
            rewritten = _fallback_rewrite(question)
        rewritten = re.sub(r"^[\"'“”‘’]+|[\"'“”‘’]+$", "", rewritten).strip()[:300]
        return {
            "rewritten_question": rewritten or question,
            "rewrite_count": rewrite_count,
        }

    def generate(self, state: GraphState) -> dict[str, Any]:
        """按复杂度路由 Dllm/Qllm，基于命中片段生成答案。"""
        question = str(state.get("question") or "").strip()
        documents = list(state.get("documents") or [])
        complexity = queryService.calculate_complexity(question)
        with tracing.span("generate", complexity=complexity, documents=len(documents)):
            result = generation.generate_answer(
                question,
                documents,
                complexity=complexity,
                on_delta=state.get("on_delta"),
                on_context=state.get("on_context"),
                degradations=state.get("degradations") or [],
            )
        citations = queryService.build_citations(documents)
        return {
            "generation": result.answer,
            "citations": citations,
            "complexity": result.complexity,
            "model": result.model,
            "requested_model": result.requested_model,
            "route_reason": result.route_reason,
            "token_usage": result.token_usage,
            "cost": result.cost,
            "degradations": list(result.degradations),
            "fallback": result.fallback,
        }

    def run(
        self,
        question: str,
        department_id: str,
        *,
        top_k: int | None = None,
        on_delta: Any = None,
        on_context: Any = None,
        knowledge_base_id: str | None = None,
        roles: list[str] | None = None,
        clearance: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """执行一次完整问答，返回可直接序列化的结果。"""
        text = (question or "").strip()
        department = (department_id or "").strip()
        knowledge_base = (knowledge_base_id or "").strip()
        if not text:
            raise ValueError("question 不能为空")
        if not department:
            raise ValueError("department_id 不能为空")

        trace = tracing.current_trace()
        if trace is None or (trace_id and trace.trace_id != trace_id):
            trace = tracing.start_trace(trace_id)

        initial: GraphState = {
            "question": text,
            "department_id": department,
            "roles": list(roles or []),
            "clearance": str(clearance or ""),
            "knowledge_base_id": knowledge_base,
            "generation": "",
            "top_k": max(1, min(int(top_k or settings.rag_top_k), 20)),
            "documents": [],
            "citations": [],
            "rewrite_count": 0,
            "rewritten_question": "",
            "retrieved_count": 0,
            "fallback": False,
            "degradations": [],
            "error": "",
            "on_delta": on_delta,
            "on_context": on_context,
            "trace_id": trace.trace_id,
        }
        final_state = self.graph.invoke(
            initial,
            config={"recursion_limit": 40},
        )
        documents = list(final_state.get("documents") or [])
        return {
            "question": text,
            "department_id": department,
            "knowledge_base_id": knowledge_base,
            "answer": str(final_state.get("generation") or ""),
            "citations": list(final_state.get("citations") or []),
            "rewritten_question": str(final_state.get("rewritten_question") or ""),
            "rewrite_count": int(final_state.get("rewrite_count") or 0),
            "retrieved_count": int(final_state.get("retrieved_count") or 0),
            "used_chunks": len(documents),
            "documents": documents,
            "complexity": float(final_state.get("complexity") or 0.0),
            "model": str(final_state.get("model") or ""),
            "requested_model": str(final_state.get("requested_model") or ""),
            "route_reason": str(final_state.get("route_reason") or ""),
            "token_usage": dict(final_state.get("token_usage") or {}),
            "cost": float(final_state.get("cost") or 0.0),
            "degradations": list(final_state.get("degradations") or []),
            "fallback": bool(final_state.get("fallback")),
            "trace_id": trace.trace_id,
            "spans": trace.as_dict()["spans"],
            "trace_total_ms": trace.as_dict()["total_ms"],
            "error": str(final_state.get("error") or ""),
        }


def _fallback_rewrite(question: str) -> str:
    """无 LLM 时做保守改写：去掉口语化前缀并补检索提示。"""
    cleaned = _LEADING_FILLER_RE.sub("", question).strip()
    if not cleaned:
        cleaned = question
    if cleaned == question:
        return f"{question} 相关规定 说明"
    return cleaned


_rag_graph: RAGGraph | None = None


def get_rag_graph() -> RAGGraph:
    global _rag_graph
    if _rag_graph is None:
        _rag_graph = RAGGraph()
    return _rag_graph


rag_graph = get_rag_graph()
