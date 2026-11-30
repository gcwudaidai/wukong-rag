"""L3：置信度三档兜底，以及对外 classify_intent 接口。

职责分层：
1. `classify_intent` 负责串起“旁路开关 → 空问题 → L1 规则 → L2 模型 → L3 兜底”；
2. `route_prediction` 只处理 L2 已给出的预测，按置信度和 top1-top2 间距决定动作；
3. `_decision` / `_top2_dict` 负责把内部预测整理成统一的对外结构。

本模块不直接执行业务动作，只返回 `execute` / `clarify` / `handoff` 建议，
由调用方决定是否真正调用检索、追问或转人工。
"""

from __future__ import annotations

import time  # 用于统计意图判定耗时（毫秒）

from app.intent.classifier import IntentModelError, get_classifier
from app.intent.config import IntentConfig
from app.intent.models import INTENT_BY_ID, IntentDecision, IntentPrediction
from app.intent.rules import match_rules, normalize_text


def _top2_dict(top2: list[tuple[str, float]]) -> list[dict[str, float | str]]:
    """把 L2 的 ``[(意图ID, 概率), ...]`` 转成前端/日志友好的字典列表。"""
    return [
        {
            "intent": intent,  # 稳定意图 ID，例如 refund
            "name": INTENT_BY_ID[intent].name,  # 中文名称，便于页面直接展示
            "probability": round(float(prob), 6),  # 概率保留 6 位，避免浮点尾巴
        }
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
    """统一构造 IntentDecision，保证各分支字段格式一致。

    ``prediction`` 为空表示没有可信的意图预测（例如空问题、L2 不可用、
    L2 返回非法意图），此时 intent/name/confidence 都按“无法判断”输出。
    """
    intent = prediction.intent if prediction else None
    return IntentDecision(
        intent=intent,  # 可能为 None，表示没有命中合法意图
        intent_name=INTENT_BY_ID[intent].name if intent in INTENT_BY_ID else "无法判断",
        confidence=round(float(prediction.confidence), 6) if prediction else 0.0,
        # action 仅允许 execute / clarify / handoff 执行/澄清/移交或转交
        action=action,  # type: ignore[arg-type]
        # source 标记决策来自 l1 / l2 / l3 / disabled
        source=source,  # type: ignore[arg-type]
        top2=_top2_dict(prediction.top2) if prediction else [],
        # 规则命中列表优先使用显式传入值；否则继承 prediction 里的规则信息
        matched_rules=matched_rules if matched_rules is not None else (prediction.matched_rules if prediction else []),
        latency_ms=round(elapsed_ms, 3),  # 毫秒，保留 3 位小数
        reason=reason,  # 给用户/日志看的可解释原因
        model_available=model_available,  # 本次是否实际可用 L2 模型
    )


def route_prediction(
    prediction: IntentPrediction,
    *,
    config: IntentConfig,
    elapsed_ms: float,
    model_available: bool = True,
) -> IntentDecision:
    """根据一层结果 + 置信度做 L3 三档判断。

    三档规则：
    * 高置信度且 top1 与 top2 有足够间距 → execute；
    * 达到低阈值但未达到高阈值 → clarify（先追问，不直接执行）；
    * 低于低阈值 → handoff（转人工）。
    """
    # L2 可能因为模型输出损坏返回不存在的意图 ID，此时不能硬猜，直接转人工。
    if prediction.intent not in INTENT_BY_ID:
        return _decision(
            None,
            action="handoff",
            source="l3",
            elapsed_ms=elapsed_ms,
            reason=f"L2 返回非法意图 {prediction.intent!r}，转人工",
            model_available=False,
        )

    # 默认间距为 0；只有至少两个候选时才计算 top1 - top2。
    margin = 0.0
    if len(prediction.top2) >= 2:
        margin = prediction.top2[0][1] - prediction.top2[1][1]

    # 第一档：置信度足够高，且第一、第二候选差距足够大，才允许直接执行。
    if prediction.confidence >= config.high_threshold and margin >= config.min_margin:
        return _decision(
            prediction,
            action="execute",
            source=prediction.source or "l3",  # 优先保留预测来源（l1/l2）
            elapsed_ms=elapsed_ms,
            reason=f"高置信度 {prediction.confidence:.3f}，top1-top2={margin:.3f}",
            model_available=model_available,
        )

    # 第二档：达到低阈值，但还不够高或候选太接近，先让用户澄清。
    if prediction.confidence >= config.low_threshold:
        return _decision(
            prediction,
            action="clarify",
            source=prediction.source or "l3",
            elapsed_ms=elapsed_ms,
            reason=f"中置信度 {prediction.confidence:.3f}，建议澄清",
            model_available=model_available,
        )

    # 第三档：低于低阈值，模型判断不可靠，转人工处理。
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

    执行顺序：
    1. 读取配置；``INTENT_ENABLED=false`` 时直接旁路，不加载模型；
    2. 空问题直接转人工；
    3. 先跑 L1 关键词/正则，命中即短路，节省模型调用；
    4. L1 未命中再调 L2 本地小模型；
    5. L2 不可用或输出异常时由 L3 兜底；
    6. 正常预测交给 ``route_prediction`` 做三档判断。
    """
    config = config or IntentConfig.from_env()
    started = time.perf_counter()  # 记录总耗时起点

    # 旁路模式：保留调用方原流程，不因为意图路由关闭而改变问答行为。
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

    # 统一做小写、去空白等规范化，保证规则和模型看到同样的文本。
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

    # L1：关键词/正则规则，零模型调用；命中后直接执行，不再走 L2。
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

    # L2：本地小模型分类；模型加载失败/推理异常时走统一异常分支。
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

    # L3：根据 L2 的置信度和候选间距，决定 execute/clarify/handoff。
    return route_prediction(
        prediction,
        config=config,
        elapsed_ms=(time.perf_counter() - started) * 1000,
        model_available=True,
    )


def classify_intent_or_none(question: str, config: IntentConfig | None = None) -> IntentDecision | None:
    """旁路友好入口：关闭时返回 None，调用方继续原流程。

    适合不希望判断“意图路由是否开启”的调用方：拿到 None 就当作
    “没有意图建议”，拿到决策再按 action 处理。
    """
    decision = classify_intent(question, config=config)
    return None if decision.bypassed else decision
