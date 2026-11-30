"""分级用模与生成层三级降级。

优先使用复杂度路由选出的模型；模型不可用/失败时依次尝试候选模型，
最后退回抽取式答案。所有降级都写入 degradations，token 用量与成本
写入 token_usage/cost，供接口和看板归因。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Sequence

from app.service import llm_router, queryService
from app.service.llm_router import estimate_cost


@dataclass(frozen=True)
class GenerationOutput:
    answer: str
    model: str
    requested_model: str
    complexity: float
    fallback: bool
    route_reason: str = ""
    token_usage: dict[str, int | float] = field(default_factory=dict)
    cost: float = 0.0
    degradations: tuple[str, ...] = ()


def _usage(model: str, prompt_text: str, answer: str) -> tuple[dict[str, int | float], float]:
    prompt_tokens = queryService._token_len(prompt_text)
    completion_tokens = queryService._token_len(answer or "")
    total = prompt_tokens + completion_tokens
    cost = estimate_cost(model, total)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total,
        "cost": cost,
        "currency": "USD",
    }, cost


def _messages(question: str, context: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "你是企业知识库问答助手。只能依据用户给出的资料片段回答；"
                "不要编造资料中没有的事实。资料不足时明确说明缺少什么。"
                "先给结论，再给依据；引用资料时用 [编号] 标注。"
            ),
        },
        {
            "role": "user",
            "content": f"问题：{question}\n\n资料：\n{context}\n\n请基于上述资料回答问题。",
        },
    ]


def generate_answer(
    question: str,
    documents: Sequence[dict],
    *,
    complexity: float | None = None,
    on_delta: Callable[[str], None] | None = None,
    on_context: Callable[[str, Sequence[dict]], None] | None = None,
    degradations: Sequence[str] = (),
) -> GenerationOutput:
    score = queryService.calculate_complexity(question) if complexity is None else complexity
    #决定模型
    route = llm_router.route_for_complexity(score)
    tagged = list(degradations)
    context, context_documents = queryService.build_context_details_tokens(documents)
    if on_context is not None:
        on_context(context, context_documents)

    if not documents:
        answer = queryService._fallback_answer(question, documents)
        queryService._emit_text(on_delta, answer)
        usage, cost = _usage("extractive", question + context, answer)
        return GenerationOutput(
            answer=answer,
            model="extractive",
            requested_model=route.requested_model,
            complexity=score,
            fallback=True,
            route_reason=route.reason,
            token_usage=usage,
            cost=cost,
            degradations=tuple(tagged + ["no_documents"]),
        )

    messages = _messages(question, context)
    prompt_text = messages[0]["content"] + messages[1]["content"]
    #挨个模型试（降级链）
    for model_name, llm in route.candidates:
        if not llm.is_available():
            tagged.append(f"{model_name}_unavailable")
            continue
        try:
            if on_delta is not None: # 流式：逐字吐给前端
                parts: list[str] = []
                for piece in llm.stream(messages, max_tokens=1_200):
                    if not piece:
                        continue
                    parts.append(piece)
                    on_delta(piece)
                answer = "".join(parts).strip()
                if not answer:
                    raise queryService.LLMError("模型返回空答案")
            else:  # 普通：一次性拿完整答案
                answer = llm.invoke(messages, max_tokens=1_200).strip()
                if not answer:
                    raise queryService.LLMError("模型返回空答案")
            usage, cost = _usage(model_name, prompt_text, answer)
            return GenerationOutput(
                answer=answer,
                model=model_name,
                requested_model=route.requested_model,
                complexity=score,
                fallback=model_name != route.requested_model,
                route_reason=route.reason,
                token_usage=usage,
                cost=cost,
                degradations=tuple(tagged),
            )
        except Exception as exc:  # noqa: BLE001 - 降级到下一候选
            partial = "".join(parts).strip() if on_delta is not None and "parts" in locals() else ""
            if partial:
                usage, cost = _usage(model_name, prompt_text, partial)
                return GenerationOutput(
                    answer=partial,
                    model=model_name,
                    requested_model=route.requested_model,
                    complexity=score,
                    fallback=True,
                    route_reason=route.reason,
                    token_usage=usage,
                    cost=cost,
                    degradations=tuple(tagged + [f"{model_name}_stream_partial"]),
                )
            tagged.append(f"{model_name}_failed")
            queryService.logger.warning("%s 生成失败，尝试降级：%s", model_name, exc)

    answer = queryService._fallback_answer(question, documents)
    queryService._emit_text(on_delta, answer)
    usage, _ = _usage("extractive", prompt_text, answer)
    tagged.append("llm_unavailable_extractive")
    return GenerationOutput(
        answer=answer,
        model="extractive",
        requested_model=route.requested_model,
        complexity=score,
        fallback=True,
        route_reason=route.reason,
        token_usage=usage,
        cost=0.0,
        degradations=tuple(tagged),
    )
