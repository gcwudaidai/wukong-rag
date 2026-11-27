"""普通 / 高级 OpenAI 兼容模型。

环境变量优先级：
1. 角色专用：``DLLM_API_KEY`` / ``DLLM_BASE_URL``、``QLLM_API_KEY`` / ``QLLM_BASE_URL``
2. 通用：``OPENAI_API_KEY`` / ``OPENAI_BASE_URL``

模型名分别来自 ``DLLM_MODEL`` 与 ``QLLM_MODEL``。没有配置 API Key 时不会发请求，
调用方通过 ``is_available()`` 判断并走本地降级答案。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from threading import Lock
from typing import Any, Iterator, Sequence

from app.core.config import settings

logger = logging.getLogger(__name__)


class LLMUnavailable(RuntimeError):
    """未配置密钥，或网络/服务端暂不可用。"""


class LLMError(RuntimeError):
    """模型返回了无法解析的结果。"""


@dataclass(frozen=True)
class LLMConfig:
    """单个 OpenAI 兼容模型的连接参数。"""

    model: str
    api_key: str
    base_url: str
    temperature: float
    timeout: float

    @property
    def enabled(self) -> bool:
        return bool(self.api_key.strip())


def _role_config(role: str) -> LLMConfig:
    """读取角色专用配置，未配置时回退到通用 OPENAI_*。"""
    prefix = role.lower()
    api_key = (getattr(settings, f"{prefix}_api_key", "") or "").strip()
    base_url = (getattr(settings, f"{prefix}_base_url", "") or "").strip()
    model = (getattr(settings, f"{prefix}_model", "") or "").strip()

    return LLMConfig(
        model=model or "qwen-plus",
        api_key=api_key or settings.openai_api_key.strip(),
        base_url=base_url or settings.openai_base_url.strip(),
        temperature=float(settings.llm_temperature),
        timeout=float(settings.llm_timeout_seconds),
    )


class BaseLLM:
    """同步 OpenAI Chat Completions 封装。"""

    role = "base"

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or _role_config(self.role)
        self._client: Any | None = None
        self._lock = Lock()

    @property
    def model(self) -> str:
        return self.config.model

    def is_available(self) -> bool:
        return self.config.enabled

    def _get_client(self):
        if not self.is_available():
            raise LLMUnavailable(f"{self.role} 未配置 OPENAI_API_KEY / DLLM_API_KEY")
        if self._client is not None:
            return self._client
        with self._lock:
            if self._client is not None:
                return self._client
            from openai import OpenAI

            kwargs: dict[str, Any] = {
                "api_key": self.config.api_key,
                "timeout": self.config.timeout,
            }
            if self.config.base_url:
                kwargs["base_url"] = self.config.base_url
            self._client = OpenAI(**kwargs)
            return self._client

    def invoke(
        self,
        messages: Sequence[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int = 1_024,
        reasoning_effort: str | None = None,
    ) -> str:
        """调用 Chat Completions，返回纯文本。"""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": max_tokens,
        }
        if reasoning_effort:
            kwargs["reasoning_effort"] = reasoning_effort
        try:
            response = self._get_client().chat.completions.create(**kwargs)
        except LLMUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转成业务异常
            raise LLMUnavailable(f"{self.role} 调用失败：{exc}") from exc

        try:
            choice = response.choices[0]
            content = choice.message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.role} 返回结构异常：{exc}") from exc
        if not content or not str(content).strip():
            finish_reason = getattr(choice, "finish_reason", None)
            reasoning = getattr(choice.message, "reasoning_content", None) or ""
            raise LLMError(
                f"{self.role} 返回了空内容"
                f"（finish_reason={finish_reason}，reasoning_chars={len(reasoning)}）"
            )
        return str(content).strip()

    def stream(
        self,
        messages: Sequence[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int = 1_024,
    ) -> Iterator[str]:
        """流式输出；调用方负责捕获 LLMUnavailable。"""
        try:
            stream = self._get_client().chat.completions.create(
                model=self.model,
                messages=list(messages),
                temperature=self.config.temperature if temperature is None else temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None)
                if content:
                    yield str(content)
        except LLMUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailable(f"{self.role} 流式调用失败：{exc}") from exc


class Dllm(BaseLLM):
    """普通模型：处理简单、短、直接的问题。"""

    role = "dllm"


class Qllm(BaseLLM):
    """高级模型：处理复杂、法律/合同/产品等高风险问题。"""

    role = "qllm"


class Grader(BaseLLM):
    """相关性评估专用非推理模型，只输出 JSON 判断。"""

    role = "grade"


_dllm: Dllm | None = None
_qllm: Qllm | None = None
_grader: Grader | None = None
_singleton_lock = Lock()


def get_dllm() -> Dllm:
    global _dllm
    if _dllm is None:
        with _singleton_lock:
            if _dllm is None:
                _dllm = Dllm()
    return _dllm


def get_qllm() -> Qllm:
    global _qllm
    if _qllm is None:
        with _singleton_lock:
            if _qllm is None:
                _qllm = Qllm()
    return _qllm


def get_grader() -> Grader:
    global _grader
    if _grader is None:
        with _singleton_lock:
            if _grader is None:
                _grader = Grader()
    return _grader
