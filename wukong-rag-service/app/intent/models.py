"""意图定义与统一返回结构。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Action = Literal["execute", "clarify", "handoff"]
Source = Literal["l1", "l2", "l3", "disabled"]


@dataclass(frozen=True)
class IntentDefinition:
    id: str
    name: str
    description: str
    examples: tuple[str, ...] = ()


INTENTS: tuple[IntentDefinition, ...] = (
    IntentDefinition(
        "product_consult",
        "产品/售前咨询",
        "功能、价格、适用场景、选型、试用、优惠等售前问题",
        ("这个产品有什么功能？", "多少钱？", "适合新手吗？"),
    ),
    IntentDefinition(
        "order_query",
        "订单/物流查询",
        "订单状态、发货、物流、收货地址、取消订单等",
        ("我的订单到哪了？", "什么时候发货？", "怎么改地址？"),
    ),
    IntentDefinition(
        "after_sales",
        "售后/退换/维修",
        "质量问题、保修、换货、维修、安装等售后问题",
        ("设备坏了怎么办？", "保修多久？", "怎么申请维修？"),
    ),
    IntentDefinition(
        "refund",
        "退款/退货/赔付",
        "退款进度、退货条件、退货邮费、赔付等",
        ("退款多久到账？", "怎么退货？", "运费谁承担？"),
    ),
    IntentDefinition(
        "complaint",
        "投诉/不满/升级",
        "投诉、态度差、要求领导处理、情绪升级等",
        ("我要投诉。", "客服态度太差。", "找你们领导。"),
    ),
    IntentDefinition(
        "other",
        "其他/闲聊/无法判断",
        "问候、闲聊、感谢、与客服业务无关的问题",
        ("你好", "谢谢", "今天天气怎么样？"),
    ),
)

INTENT_BY_ID = {item.id: item for item in INTENTS}
INTENT_IDS = tuple(item.id for item in INTENTS)


@dataclass
class IntentPrediction:
    """一层分类器的原始输出。"""

    intent: str
    confidence: float
    top2: list[tuple[str, float]] = field(default_factory=list)
    source: str = ""
    matched_rules: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    model_available: bool = True
    reason: str = ""


@dataclass
class IntentDecision:
    """对外统一返回结构。"""

    intent: str | None
    intent_name: str
    confidence: float
    action: Action
    source: Source
    top2: list[dict[str, float | str]] = field(default_factory=list)
    matched_rules: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    reason: str = ""
    model_available: bool = False
    bypassed: bool = False

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "intent_name": self.intent_name,
            "confidence": self.confidence,
            "action": self.action,
            "source": self.source,
            "top2": self.top2,
            "matched_rules": self.matched_rules,
            "latency_ms": self.latency_ms,
            "reason": self.reason,
            "model_available": self.model_available,
            "bypassed": self.bypassed,
        }
