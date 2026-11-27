"""本地三级客服意图路由。

L1 关键词/正则预筛 -> L2 本地 Qwen2.5-0.5B 分类 -> L3 置信度兜底。

本模块只在显式调用时加载模型；INTENT_ENABLED=false 时 classify_intent()
直接返回 bypass 决策，不加载 transformers/torch，也不发起任何网络请求。
"""

from app.intent.models import IntentDecision, IntentPrediction, INTENTS, INTENT_BY_ID
from app.intent.router import classify_intent, classify_intent_or_none
from app.intent.config import IntentConfig

__all__ = [
    "INTENTS",
    "INTENT_BY_ID",
    "IntentConfig",
    "IntentDecision",
    "IntentPrediction",
    "classify_intent",
    "classify_intent_or_none",
]
