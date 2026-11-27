"""L3：置信度三档兜底，以及对外 classify_intent 接口。"""

from __future__ import annotations

import time

from app.intent.classifier import IntentModelError, get_classifier
from app.intent.config import IntentConfig
from app.intent.models import INTENT_BY_ID, IntentDecision, IntentPrediction
from app.intent.rules import match_rules, normalize_text


def _top2_dict(top2: list[tuple[str, float]]) -> list[dict[str, float | str]]:
    return [
        {"intent": intent, "name": INTENT_BY_ID[intent].name, "probability": round(float(prob), 6)}
        for intent, prob in top2
    ]


def _decision(
    prediction: IntentPrediction | None,
    *,
    action: str,
    source: str,
    elapsed_ms: float,
    reason: str,
    model_available: bool,
    matched_rules: list[str] | None = None,
) -> IntentDecision:
    intent = prediction.intent if prediction else None
    return IntentDecision(
        intent=intent,
        intent_name=INTENT_BY_ID[intent].name if intent in INTENT_BY_ID else "无法判断",
        confidence=round(float(prediction.confidence), 6) if prediction else 0.0,
        action=action,  # type: ignore[arg-type]
        source=source,  # type: ignore[arg-type]
        top2=_top2_dict(prediction.top2) if prediction else [],
        matched_rules=matched_rules if matched_rules is not None else (prediction.matched_rules if prediction else []),
        latency_ms=round(elapsed_ms, 3),
        reason=reason,
        model_available=model_available,
    )


def route_prediction(
    prediction: IntentPrediction,
    *,
    config: IntentConfig,
    elapsed_ms: float,
    model_available: bool = True,
) -> IntentDecision:
    """根据一层结果 + 置信度做 L3 三档判断。"""
    if prediction.intent not in INTENT_BY_ID:
        return _decision(
            None,
            action="handoff",
            source="l3",
            elapsed_ms=elapsed_ms,
            reason=f"L2 返回非法意图 {prediction.intent!r}，转人工",
            model_available=False,
        )

    margin = 0.0
    if len(prediction.top2) >= 2:
        margin = prediction.top2[0][1] - prediction.top2[1][1]

    if prediction.confidence >= config.high_threshold and margin >= config.min_margin:
        return _decision(
            prediction,
            action="execute",
            source=prediction.source or "l3",
            elapsed_ms=elapsed_ms,
            reason=f"高置信度 {prediction.confidence:.3f}，top1-top2={margin:.3f}",
            model_available=model_available,
        )
    if prediction.confidence >= config.low_threshold:
        return _decision(
            prediction,
            action="clarify",
            source=prediction.source or "l3",
            elapsed_ms=elapsed_ms,
            reason=f"中置信度 {prediction.confidence:.3f}，建议澄清",
            model_available=model_available,
        )
    return _decision(
        prediction,
        action="handoff",
        source="l3",
        elapsed_ms=elapsed_ms,
        reason=f"低置信度 {prediction.confidence:.3f}，建议转人工",
        model_available=model_available,
    )


def classify_intent(question: str, config: IntentConfig | None = None) -> IntentDecision:
    """判意图 + 给动作建议。

    INTENT_ENABLED=false 时直接返回 bypassed 决策，不加载模型。
    """
    config = config or IntentConfig.from_env()
    started = time.perf_counter()
    if not config.enabled:
        return IntentDecision(
            intent=None,
            intent_name="无法判断",
            confidence=0.0,
            action="handoff",
            source="disabled",
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            reason="INTENT_ENABLED=false，意图路由已旁路",
            model_available=False,
            bypassed=True,
        )

    text = normalize_text(question)
    if not text:
        return IntentDecision(
            intent=None,
            intent_name="无法判断",
            confidence=0.0,
            action="handoff",
            source="l3",
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            reason="问题为空，转人工",
            model_available=False,
        )

    l1 = match_rules(text, min_confidence=config.l1_min_confidence)
    if l1 is not None:
        return _decision(
            l1,
            action="execute",
            source="l1",
            elapsed_ms=(time.perf_counter() - started) * 1000,
            reason=l1.reason,
            model_available=False,
            matched_rules=l1.matched_rules,
        )

    try:
        prediction = get_classifier(config).predict(text)
    except IntentModelError as exc:
        return _decision(
            None,
            action="handoff",
            source="l3",
            elapsed_ms=(time.perf_counter() - started) * 1000,
            reason=f"L2 不可用，转人工：{exc}",
            model_available=False,
        )

    return route_prediction(
        prediction,
        config=config,
        elapsed_ms=(time.perf_counter() - started) * 1000,
        model_available=True,
    )


def classify_intent_or_none(question: str, config: IntentConfig | None = None) -> IntentDecision | None:
    """旁路友好入口：关闭时返回 None，调用方继续原流程。"""
    decision = classify_intent(question, config=config)
    return None if decision.bypassed else decision
