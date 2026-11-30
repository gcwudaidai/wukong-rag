"""本地记忆服务的配置。

优先读取本项目 .env；如果本机已存在 wukong-rag-service 的 .env，则复用其中的
DeepSeek 兼容地址和 API Key。所有记忆数据、SQLite 和 BGE 向量都在本机。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# 本项目配置优先；共享配置只补缺失项，不覆盖本项目 .env。
load_dotenv(ROOT / ".env")
_shared_env = Path(os.getenv("WUKONG_SHARED_ENV", r"D:\wukongRag\wukong-rag-service\.env"))
if _shared_env.is_file():
    load_dotenv(_shared_env, override=False)


def _env(name: str, default: str = "") -> str:
    """空字符串也视为未设置，便于 .env.example 的占位值回落到共享配置。"""
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def _path(value: str, default: Path) -> Path:
    if not value:
        return default
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


def _default_embedding_path() -> Path:
    """优先使用本项目 models，其次复用 RAG 服务已经下载的 BGE。"""
    local = ROOT / "models" / "bge-small-zh-v1.5"
    if local.is_dir():
        return local
    shared = Path(r"D:\wukongRag\wukong-rag-service\data\models\bge-small-zh-v1.5")
    return shared if shared.is_dir() else local


class Settings:
    app_name = "wukong-memory"
    app_version = "0.1.0"

    db_path = _path(_env("MEMORY_DB_PATH", "data/memory.db"), ROOT / "data" / "memory.db")
    embedding_model_path = _path(_env("EMBEDDING_MODEL_PATH", ""), _default_embedding_path())
    embedding_device = _env("EMBEDDING_DEVICE", "cpu")
    embedding_batch_size = int(_env("EMBEDDING_BATCH_SIZE", "16") or 16)

    llm_api_key = _env("MEMORY_LLM_API_KEY", _env("OPENAI_API_KEY"))
    llm_base_url = _env("MEMORY_LLM_BASE_URL", _env("OPENAI_BASE_URL", "https://api.deepseek.com"))
    llm_model = _env("MEMORY_LLM_MODEL", _env("DLLM_MODEL", "deepseek-flash"))
    llm_reasoning_effort = _env("MEMORY_LLM_REASONING_EFFORT", "none")
    llm_temperature = float(_env("MEMORY_LLM_TEMPERATURE", "0.3") or 0.3)
    llm_max_tokens = int(_env("MEMORY_LLM_MAX_TOKENS", "1024") or 1024)
    llm_timeout_seconds = float(_env("MEMORY_LLM_TIMEOUT_SECONDS", "90") or 90)

    short_term_messages = int(_env("SHORT_TERM_MESSAGES", "10") or 10)
    long_term_top_k = int(_env("LONG_TERM_TOP_K", "5") or 5)
    memory_min_score = float(_env("MEMORY_MIN_SCORE", "0.2") or 0.2)
    memory_dedupe_score = float(_env("MEMORY_DEDUPE_SCORE", "0.9") or 0.9)
    max_memory_chars = int(_env("MAX_MEMORY_CHARS", "500") or 500)
    default_user_id = _env("DEFAULT_USER_ID", "local") or "local"

    cors_origins = [item.strip() for item in _env("CORS_ORIGINS", "*").split(",") if item.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key and self.llm_base_url and self.llm_model)


settings = Settings()
settings.db_path.parent.mkdir(parents=True, exist_ok=True)
