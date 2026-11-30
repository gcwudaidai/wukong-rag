"""本地三级意图路由实验台接口。

只用于调试和可视化：手动测试时强制启用意图路由，不受生产开关
``INTENT_ENABLED`` 影响；真实问答链路是否接入由 chat/routers 决定。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.v1.deps import get_current_user
from app.intent.config import IntentConfig
from app.intent.dataset import load_rows
from app.intent.models import INTENTS
from app.intent.router import classify_intent
from app.intent.rules import RULES

router = APIRouter(prefix="/intent", tags=["意图路由"])

EVAL_PATH = Path(__file__).resolve().parents[1] / "intent" / "eval_results.json"

# 与 tests/test_intent_rules.py 中的 L1 用例保持一致；空问题用于展示 L3 handoff。
SAMPLE_CASES: list[dict[str, Any]] = [
    {
        "id": "case-01",
        "title": "投诉优先",
        "question": "我要投诉，退款一直不到账",
        "expected_intent": "complaint",
        "expected_action": "execute",
        "note": "投诉强信号优先于退款，L1 直接执行。",
    },
    {
        "id": "case-02",
        "title": "订单强信号",
        "question": "我的订单到哪了？",
        "expected_intent": "order_query",
        "expected_action": "execute",
        "note": "订单状态命中 L1 强信号。",
    },
    {
        "id": "case-03",
        "title": "退款强信号",
        "question": "我要退款",
        "expected_intent": "refund",
        "expected_action": "execute",
        "note": "退款意图直接进入执行。",
    },
    {
        "id": "case-04",
        "title": "负向排除",
        "question": "我不是投诉，只想问产品功能",
        "expected_intent": "product_consult",
        "expected_action": "execute",
        "note": "“不是投诉”被负向规则排除，回到产品咨询。",
    },
    {
        "id": "case-05",
        "title": "空问题兜底",
        "question": "",
        "expected_intent": None,
        "expected_action": "handoff",
        "note": "空问题不做模型推理，直接转人工。",
    },
]


class ClassifyRequest(BaseModel):
    question: str = Field(default="", max_length=1000)


class RunCasesRequest(BaseModel):
    pass


def _test_config() -> IntentConfig:
    """实验台强制启用；生产开关仍由 .env 的 INTENT_ENABLED 控制。"""
    try:
        return replace(IntentConfig.from_env(), enabled=True)
    except Exception as exc:
        # 配置错误显式暴露，而不是静默 bypass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"意图配置加载失败：{exc}",
        ) from exc


def _decision_payload(question: str, decision: Any) -> dict[str, Any]:
    payload = decision.to_dict()#把自己转换成字典并返回
    payload["question"] = question
    return payload


def _thresholds(config: IntentConfig) -> dict[str, float]:
    return {
        "high_threshold": config.high_threshold,
        "low_threshold": config.low_threshold,
        "min_margin": config.min_margin,
        "l1_min_confidence": config.l1_min_confidence,
    }


def _eval_summary() -> dict[str, Any] | None:
    """读取已有离线评测结果；不存在时页面显示空状态。"""
    import json

    if not EVAL_PATH.exists():
        return None
    try:
        data = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return {
        "metrics": data.get("metrics", {}),
        "latency_ms": data.get("latency_ms", {}),
        "thresholds": data.get("thresholds", {}),
        "per_class": data.get("per_class", {}),
        "errors": data.get("errors", [])[:5],
    }


@router.get("/overview")
def overview(_user: dict = Depends(get_current_user)) -> dict[str, Any]:
    """返回实验台状态、阈值、数据集和固定测试用例。"""
    config = _test_config()
    rows = load_rows()
    class_counts = {item.id: 0 for item in INTENTS}
    for row in rows:
        intent = str(row.get("intent") or "")
        if intent in class_counts:
            class_counts[intent] += 1

    return {
        "enabled": IntentConfig.from_env().enabled,
        "forced_enabled": True,
        "model": {
            "path": str(config.model_path),
            "exists": config.model_path.exists(),
            "device": config.device,
            "timeout_ms": config.model_timeout_ms,
        },
        "thresholds": _thresholds(config),
        "dataset": {
            "total": len(rows),
            "class_counts": class_counts,
        },
        "rules": {"total": len(RULES)},
        "eval": _eval_summary(),
        "cases": SAMPLE_CASES,
    }


@router.post("/classify")
def classify(
    payload: ClassifyRequest,
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """对单条问题跑完整 L1→L2→L3 链路。"""
    config = _test_config()
    question = payload.question.strip()
    decision = classify_intent(question, config)
    return {
        "decision": _decision_payload(question, decision),
        "thresholds": _thresholds(config),
        "model_exists": config.model_path.exists(),
    }


@router.post("/cases/run")
def run_cases(
    _payload: RunCasesRequest,
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """逐条运行固定测试用例，返回期望值与实际值。"""
    config = _test_config()
    results: list[dict[str, Any]] = []
    for case in SAMPLE_CASES:
        decision = classify_intent(case["question"], config)
        actual = decision.to_dict()
        expected_intent = case["expected_intent"]
        passed = (
            actual["action"] == case["expected_action"]
            and (expected_intent is None or actual["intent"] == expected_intent)
        )
        results.append(
            {
                **case,
                "actual": actual,
                "passed": passed,
            }
        )

    passed_count = sum(1 for row in results if row["passed"])
    return {
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "results": results,
    }
