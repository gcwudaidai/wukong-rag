"""L1：零模型的关键词/正则预筛。

只在高置信度强信号下短路；弱信号、冲突、通用词一律交给 L2。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from app.intent.models import IntentPrediction


@dataclass(frozen=True)
class Rule:
    id: str # 这条规则唯一名字，比如 product_price
    intent: str # 大分类（意图），比如 product_consult、order_query、refund
    patterns: tuple[str, ...]# 正则：匹配哪些文字
    negative_patterns: tuple[str, ...] = ()# 反向排除：就算匹配上面，出现这些词就不算
    strong: bool = True # 强 / 弱信号
                         # strong=True：匹配上就可以直接判定走这个分支；
                         # strong=False：只是嫌疑，不能单独下定论，交给大模型再判断
    priority: int = 0# 优先级，数字越大越优先。投诉 100 最高，闲聊 0 最低
    description: str = "" # 备注说明

    # 把 patterns 编译成忽略大小写的正则
    def compiled(self) -> tuple[re.Pattern, ...]:
        return tuple(re.compile(p, re.IGNORECASE) for p in self.patterns)

    # 把排除词也编译成正则
    def compiled_negative(self) -> tuple[re.Pattern, ...]:
        return tuple(re.compile(p, re.IGNORECASE) for p in self.negative_patterns)


# 规则只覆盖高频、低歧义的强信号；不要用“怎么/为什么/可以”这类通用词单独短路。
RULES: tuple[Rule, ...] = (
    Rule(
        "product_features",
        "product_consult",
        (r"产品(有什么|有哪些|支持|功能|介绍)", r"功能(有|介绍|支持)", r"适合(新手|什么人|场景|小团队)", r"怎么选", r"选型", r"有什么区别", r"支持(哪些|什么|多用户|私有化)", r"部署", r"定制", r"手册", r"对接", r"版本", r"开通", r"更新频率", r"推广|体验"),
        strong=True,
        priority=10,
    ),
    Rule(
        "product_price",
        "product_consult",
        (r"多少钱", r"价格", r"报价", r"优惠", r"折扣", r"试用", r"免费试用"),
        strong=True,
        priority=10,
    ),
    Rule(
        "product_weak",
        "product_consult",
        (r"怎么(用|选|弄)", r"为什么", r"可以(吗|么)"),
        strong=False,
        priority=5,
        description="弱产品信号，交 L2，不单独短路",
    ),
    Rule(
        "order_status",
        "order_query",
        (r"订单(状态|到哪|进度|查询|号|编号)", r"物流(信息|单号|到哪|查询|更新)", r"快递(单号|到哪|查询|员|站|送)", r"签收", r"下单", r"待付款", r"收货人", r"加急", r"(一直)?没(发货|收到)"),
        strong=True,
        priority=20,
    ),
    Rule(
        "order_shipping",
        "order_query",
        (r"(什么时候|多久|几天)(发货|到货|送达)", r"还没(发货|收到)", r"修改(收货)?地址", r"取消订单"),
        strong=True,
        priority=20,
    ),
    Rule(
        "after_sales_repair",
        "after_sales",
        (r"售后", r"维修", r"保修", r"检修", r"安装(服务|指导)?", r"过保", r"零件", r"异响", r"屏幕", r"外壳", r"上门"),
        strong=True,
        priority=30,
    ),
    Rule(
        "after_sales_quality",
        "after_sales",
        (r"质量(问题|不好|差)", r"坏了", r"故障", r"换货", r"退换"),
        strong=True,
        priority=30,
    ),
    Rule(
        "refund_process",
        "refund",
        (r"退款", r"退货", r"退钱", r"赔付", r"退款进度", r"退款到账", r"退费", r"原路", r"运费险", r"退货地址"),
        strong=True,
        priority=40,
    ),
    Rule(
        "refund_policy",
        "refund",
        (r"七天无理由", r"运费(谁|怎么|承担)", r"买错", r"不想要了"),
        strong=True,
        priority=40,
    ),
    Rule(
        "complaint_escalation",
        "complaint",
        (r"投诉", r"服务态度", r"态度(差|不好|恶劣)", r"找(你们)?领导", r"上级", r"举报", r"赔偿", r"太失望", r"非常不满", r"负责人", r"说法", r"气人", r"没人(管|处理)", r"曝光", r"骂人", r"不负责任", r"处理结果"),
        negative_patterns=(r"(不是|并非|不想|没有).{0,4}投诉",),
        strong=True,
        priority=100,
    ),
    Rule(
        "other_greeting",
        "other",
        (r"^(请问[，,]?)?(你好|您好|在吗|嗨|hello|hi|早上好)[！!。.\s]*$",),
        strong=True,
        priority=0,
    ),
    Rule(
        "other_thanks",
        "other",
        (r"^(谢谢|感谢|多谢|辛苦了)[！!。.\s]*$", r"谢谢你的(帮助|解答)", r"感谢你的(帮助|解答)"),
        strong=True,
        priority=0,
    ),
    Rule(
        "other_bye",
        "other",
        (r"^(再见|拜拜|bye)[！!。.\s]*$",),
        strong=True,
        priority=0,
    ),
    Rule(
        "other_chitchat",
        "other",
        (r"今天天气", r"讲个笑话", r"你是谁", r"你是机器人", r"没事了", r"随便聊聊", r"吃了吗", r"几点了", r"节日快乐", r"哈哈哈哈", r"^好的[！!。.\s]*$", r"辛苦了", r"几点下班", r"陪我聊", r"先去忙", r"聊会儿", r"早上好", r"公司(在|地址|在哪)", r"公司在哪里"),
        strong=True,
        priority=0,
    ),
)


def normalize_text(text: str) -> str:
    """全半角/大小写/空白归一化，不改变语义。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.strip().lower()
    return re.sub(r"\s+", " ", text)


def match_rules(text: str, *, min_confidence: float = 0.85) -> IntentPrediction | None:
    """返回 L1 结果；未命中/弱命中/冲突返回 None。"""
    normalized = normalize_text(text)
    if not normalized:
        return None
    #strong 装"强信号"规则
    strong: list[tuple[Rule, list[str]]] = []
    #weak 装"弱信号"规则
    weak: list[tuple[Rule, list[str]]] = []
    for rule in RULES:
        #如果这条规则的"排除条件"里任意一个命中了当前文本，这条规则就不算数
        if any(p.search(normalized) for p in rule.compiled_negative()):
            continue
        #从规则的关键词清单里，把用户那句话真正说中的词，全挑出来记成一个名单。
        matched = [p.pattern for p in rule.compiled() if p.search(normalized)]
        if not matched:
            continue
        if rule.strong:
            strong.append((rule, matched))
        else:
            weak.append((rule, matched))

    # 投诉/升级优先级最高：明确的投诉信号不能被退款/订单词带走。
    complaints = [item for item in strong if item[0].intent == "complaint"]
    if complaints:
        rule, matched = max(complaints, key=lambda item: item[0].priority)
        return IntentPrediction(
            intent=rule.intent,
            confidence=0.99,
            top2=[(rule.intent, 0.99)],
            source="l1",
            matched_rules=[rule.id],
            reason=f"命中高优先级投诉强信号：{rule.id}",
        )

    distinct = {rule.intent for rule, _ in strong}
    if len(distinct) > 1:
        return None  # 多意图强信号冲突，交给 L2
    if strong:
        rule, matched = max(strong, key=lambda item: item[0].priority)
        confidence = 0.99 if rule.priority >= 20 else 0.96
        if confidence < min_confidence:
            return None
        return IntentPrediction(
            intent=rule.intent,
            confidence=confidence,
            top2=[(rule.intent, confidence)],
            source="l1",
            matched_rules=[rule.id],
            reason=f"命中强 FAQ 信号：{rule.id}",
        )

    # 弱信号不短路：交给 L2 判断。
    _ = weak
    return None


def matched_rule_ids(text: str) -> list[str]:
    """调试用：列出当前文本命中的全部规则 ID。"""
    normalized = normalize_text(text)
    return [
        rule.id
        for rule in RULES
        if not any(p.search(normalized) for p in rule.compiled_negative())
        and any(p.search(normalized) for p in rule.compiled())
    ]
