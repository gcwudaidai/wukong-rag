"""DeepSeek / OpenAI 兼容的异步聊天客户端。

模型走现有 .env 的 DeepSeek 兼容接口；SQLite、BGE 和记忆检索均在本机。
"""

from __future__ import annotations

import httpx

from .config import settings


class LLMError(RuntimeError):
    pass


def _completion_url() -> str:
    base = settings.llm_base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def is_configured() -> bool:
    return settings.llm_configured


async def chat(
    messages: list[dict[str, str]],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    if not is_configured():
        raise LLMError("未配置 MEMORY_LLM_API_KEY / OPENAI_API_KEY")

    payload: dict = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": settings.llm_temperature if temperature is None else temperature,
        "max_tokens": settings.llm_max_tokens if max_tokens is None else max_tokens,
        "stream": False,
    }
    if settings.llm_reasoning_effort:
        payload["reasoning_effort"] = settings.llm_reasoning_effort

    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            response = await client.post(_completion_url(), headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise LLMError(f"调用 DeepSeek 失败：{type(exc).__name__}") from exc

    if response.status_code >= 400:
        body = response.text[:500]
        raise LLMError(f"DeepSeek 返回 HTTP {response.status_code}：{body}")

    try:
        data = response.json()
        content = (data["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError("DeepSeek 返回格式异常") from exc

    if not content:
        raise LLMError("DeepSeek 返回了空内容")
    return content
