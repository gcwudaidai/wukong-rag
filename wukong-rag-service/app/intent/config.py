"""意图路由配置：全部从环境变量读取，模型路径只允许本地。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = Path(r"E:\ai_models\Qwen2.5-0.5B-Instruct")
DEFAULT_THRESHOLDS_PATH = BASE_DIR / "app" / "intent" / "thresholds.json"
_FILE_VALUES = dotenv_values(BASE_DIR / ".env")


def _raw(name: str) -> str | None:
    """进程环境优先，其次项目 .env（不修改全局 os.environ）。"""
    value = os.getenv(name)
    if value is not None:
        return value
    value = _FILE_VALUES.get(name)
    return value if value is not None else None


def _bool(name: str, default: bool) -> bool:
    value = _raw(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _number(name: str, default: float, cast=float):
    value = _raw(name)
    if value is None or not value.strip():
        return default
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class IntentConfig:
    enabled: bool = False
    model_path: Path = DEFAULT_MODEL_PATH
    device: str = "cpu"
    max_input_chars: int = 512
    high_threshold: float = 0.75
    low_threshold: float = 0.45
    min_margin: float = 0.05
    model_timeout_ms: int = 30000
    l1_min_confidence: float = 0.85
    thresholds_path: Path = DEFAULT_THRESHOLDS_PATH

    @classmethod
    def from_env(cls) -> "IntentConfig":
        base = cls(  # 第一步：造一个基础配置对象
            enabled=_bool("INTENT_ENABLED", False),  # 总开关，默认关闭
            model_path=Path(_raw("INTENT_MODEL_PATH") or DEFAULT_MODEL_PATH),  # 环境变量没给就用默认本地路径
            device=(_raw("INTENT_DEVICE") or "cpu").strip() or "cpu",  # 空白字符串也回退到 cpu
            max_input_chars=max(32, int(_number("INTENT_MAX_INPUT_CHARS", 512))),  # 问题截断长度，下限 32
            high_threshold=_number("INTENT_HIGH_THRESHOLD", 0.75),  # 这三个先取环境变量/默认值
            low_threshold=_number("INTENT_LOW_THRESHOLD", 0.45),  # 后面会被校准文件覆盖
            min_margin=_number("INTENT_MIN_MARGIN", 0.05),
            model_timeout_ms=max(1000, int(_number("INTENT_MODEL_TIMEOUT_MS", 30000))),  # 超时下限 1 秒
            l1_min_confidence=_number("INTENT_L1_MIN_CONFIDENCE", 0.85),  # L1 放行下限
            thresholds_path=Path(_raw("INTENT_THRESHOLDS_PATH") or DEFAULT_THRESHOLDS_PATH),
        )
        return base._with_threshold_file()  # 第二步：用校准文件修正阈值

    def _with_threshold_file(self) -> "IntentConfig":
        """校准脚本写出的阈值文件优先；环境变量仍可覆盖。"""
        path = self.thresholds_path
        if not path.exists():
            return self
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return self
        # 显式环境变量优先；否则采用校准文件。
        high = self.high_threshold
        low = self.low_threshold
        margin = self.min_margin
        if _raw("INTENT_HIGH_THRESHOLD") is None:
            high = float(data.get("high_threshold", high))
        if _raw("INTENT_LOW_THRESHOLD") is None:
            low = float(data.get("low_threshold", low))
        if _raw("INTENT_MIN_MARGIN") is None:
            margin = float(data.get("min_margin", margin))
        return IntentConfig(
            enabled=self.enabled,
            model_path=self.model_path,
            device=self.device,
            max_input_chars=self.max_input_chars,
            high_threshold=high,
            low_threshold=low,
            min_margin=margin,
            model_timeout_ms=self.model_timeout_ms,
            l1_min_confidence=self.l1_min_confidence,
            thresholds_path=self.thresholds_path,
        )
