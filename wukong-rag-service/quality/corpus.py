"""确定性的合成语料库与 500 题标注种子。

语料是刻意合成的：完全可复现，且不含任何真实客户数据。
每条事实都带一个 marker，便于入库后在解析/切片之后解析出*真实*的 chunk id。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

DEPARTMENTS = ("dept_wukong", "dept_cs", "dept_legal", "dept_ops")
DEPARTMENT_NAMES = {
    "dept_wukong": "悟空 RAG 工作台",
    "dept_cs": "客户成功部",
    "dept_legal": "法务部",
    "dept_ops": "运维部",
}
INTENT_NAMES = {
    "product_consult": "产品/售前咨询",
    "order_query": "订单/物流查询",
    "after_sales": "售后/退换/维修",
    "refund": "退款/退货/赔付",
    "complaint": "投诉/不满/升级",
    "other": "其他/闲聊",
    "unanswerable": "不可回答",
}

# 每个意图十条相互独立的事实。答案刻意包含具体数值，
# 以便无需 LLM 即可进行关键词/答案打分。
FACT_TEMPLATES: dict[str, list[tuple[str, str, str]]] = {
    "product_consult": [
        ("功能范围", "支持哪些核心功能", "支持文档入库、文件夹管理、混合检索、问答和引用溯源。"),
        ("部署方式", "支持哪种部署方式", "支持本地私有化部署，向量库与关系库都在内网。"),
        ("试用期限", "免费试用期是多久", "免费试用期为 30 天，到期前 7 天会提醒。"),
        ("套餐价格", "标准版年费是多少", "标准版年费为 19800 元，最多支持 20 个账号。"),
        ("数据格式", "允许上传哪些文件格式", "允许 pdf、txt、md、docx、xlsx、xls 六种格式。"),
        ("单文件限制", "单个文件最大多大", "单个文件最大 50 MB，超出会直接拒绝。"),
        ("权限模型", "文件权限由什么决定", "文件可见性由所属部门和密级共同决定。"),
        ("检索方式", "检索使用哪些通道", "同时使用 Milvus 稠密检索和 PostgreSQL BM25 关键词检索。"),
        ("回答来源", "回答里的编号代表什么", "编号对应引用来源里的片段序号，可用于核对原文。"),
        ("适用场景", "最适合什么业务场景", "适合企业知识库、客服问答、合同审查和内部资料检索。"),
    ],
    "order_query": [
        ("订单状态", "订单状态在哪里查看", "登录后进入订单中心，按订单号查询实时状态。"),
        ("发货时效", "付款后多久发货", "现货订单在付款后 24 小时内发货。"),
        ("物流公司", "默认使用哪家物流", "默认使用顺丰速运，偏远地区转邮政 EMS。"),
        ("物流单号", "物流单号什么时候生成", "仓库出库扫描后 2 小时内生成物流单号。"),
        ("修改地址", "发货前能否修改地址", "未出库前可以修改一次收货地址。"),
        ("订单合并", "多个订单能否合并发货", "同一收货地址且未出库的订单可以申请合并发货。"),
        ("发票申请", "订单发票如何申请", "在订单详情点击申请发票，电子发票 3 个工作日内开出。"),
        ("取消订单", "未付款订单会自动取消吗", "未付款订单在创建后 30 分钟自动取消。"),
        ("配送范围", "是否支持港澳台配送", "目前支持大陆地区，港澳台暂不支持。"),
        ("签收异常", "显示签收但没收到怎么办", "联系在线客服提交签收异常，48 小时内核查。"),
    ],
    "after_sales": [
        ("质保期限", "整机质保多久", "整机质保 12 个月，主要部件质保 24 个月。"),
        ("保修范围", "哪些情况不在保修范围", "人为损坏、进水、私自拆机不在保修范围。"),
        ("换货条件", "签收后多久可以换货", "签收后 7 天内，非人为质量问题可以换货。"),
        ("维修时效", "维修一般需要几天", "常规维修 3 到 5 个工作日，返厂检测最长 10 个工作日。"),
        ("备用机", "维修期间提供备用机吗", "企业客户维修超过 5 个工作日可申请备用机。"),
        ("上门服务", "支持上门维修吗", "省会城市支持上门，其他地区寄修。"),
        ("售后材料", "申请售后需要哪些材料", "需要订单号、故障描述和两张故障照片。"),
        ("延保服务", "是否可以购买延保", "可以在原质保到期前 30 天购买一年延保。"),
        ("换货物流", "换货的运费谁承担", "质量问题由商家承担，非质量问题由客户承担。"),
        ("维修进度", "维修进度如何查询", "在售后服务单详情页查看，每次状态变化会短信通知。"),
    ],
    "refund": [
        ("退款到账", "退款多久到账", "原路退回，银行卡 3 到 7 个工作日，支付宝 1 到 2 个工作日。"),
        ("退货条件", "退货需要满足什么条件", "商品未使用、包装完整，并在签收后 7 天内申请。"),
        ("退货运费", "退货运费谁承担", "质量问题商家承担，七天无理由由买家承担。"),
        ("退款进度", "退款进度在哪里看", "在退款/售后详情页查看审核、打款状态。"),
        ("部分退款", "支持部分退款吗", "组合订单支持按商品行部分退款。"),
        ("赔付标准", "延迟发货如何赔付", "延迟超过 48 小时按订单金额的 5% 赔付，最高 200 元。"),
        ("退款方式", "退款退到哪里", "退回到原支付渠道，不支持退到其他账户。"),
        ("优惠券处理", "退款后优惠券会退回吗", "未过期优惠券原路退回，已过期不补发。"),
        ("审核时效", "退款审核需要多久", "提交后 24 小时内完成审核。"),
        ("价保规则", "降价后可以退差价吗", "签收后 15 天内同款降价可申请一次价保。"),
    ],
    "complaint": [
        ("投诉渠道", "可以通过哪些渠道投诉", "可以拨打 400 热线、在线客服或发送邮件到 service@example.com。"),
        ("响应时效", "投诉多久响应", "工作时间内 2 小时内响应，非工作时间次日 10 点前响应。"),
        ("升级机制", "对处理结果不满意怎么办", "可以要求升级到值班主管，主管会在 24 小时内回电。"),
        ("处理时限", "投诉一般几天办结", "一般投诉 3 个工作日内办结，复杂投诉不超过 7 个工作日。"),
        ("补偿范围", "投诉成立后如何补偿", "根据影响程度提供优惠券、积分或现金补偿。"),
        ("服务态度", "如何投诉客服态度", "记录工号后提交投诉，质检会在 48 小时内复核录音。"),
        ("重复投诉", "同一问题可以重复投诉吗", "可以补充新证据后再次提交，系统会合并关联工单。"),
        ("隐私保护", "投诉内容会公开吗", "不会公开，仅处理人员和质检可查看。"),
        ("回访机制", "办结后会回访吗", "办结后 3 个工作日内进行电话或短信回访。"),
        ("紧急升级", "什么情况可以紧急升级", "涉及人身安全、资金损失或大面积故障可立即紧急升级。"),
    ],
    "other": [
        ("服务时间", "人工客服的服务时间", "人工客服服务时间为每天 9:00 到 21:00。"),
        ("公司地址", "公司办公地址在哪里", "办公地址为深圳市南山区科技园示例大厦 8 层。"),
        ("发票类型", "可以开什么类型的发票", "支持增值税普通发票和增值税专用发票。"),
        ("账号注册", "如何注册企业账号", "使用企业邮箱注册，完成管理员实名认证后开通。"),
        ("密码找回", "忘记密码怎么办", "在登录页点击忘记密码，通过绑定手机号重置。"),
        ("数据备份", "系统多久备份一次", "关系库每天全量备份，向量库每天增量备份。"),
        ("版本更新", "系统多久更新一次", "通常每两周发布一次小版本，每月一次大版本。"),
        ("联系方式", "商务合作怎么联系", "发送合作需求到 bd@example.com，3 个工作日内回复。"),
        ("开放接口", "是否提供开放 API", "提供 REST API，需在管理后台创建 API Key。"),
        ("培训服务", "是否提供使用培训", "企业版提供两次免费线上培训，可另行购买现场培训。"),
    ],
}

# 难度是事实序号的确定性属性，因此 dev/test 划分
# 可以在不看模型得分的情况下进行分层。
DIFFICULTY = ("easy", "easy", "easy", "easy", "medium", "medium", "medium", "hard", "hard", "hard")


@dataclass(frozen=True)
class Fact:
    key: str
    question: str
    answer: str
    marker: str
    difficulty: str


@dataclass(frozen=True)
class Document:
    key: str
    title: str
    department_id: str
    intent: str
    security_level: str
    content: str
    facts: tuple[Fact, ...] = field(default_factory=tuple)


def _security_for(dept: str, doc_index: int) -> str:
    if dept == "dept_legal" and doc_index % 2 == 0:
        return "regulation"
    if doc_index % 3 == 0:
        return "confidential"
    if doc_index % 3 == 1:
        return "public"
    return "internal"


def build_documents() -> list[Document]:
    docs: list[Document] = []
    for intent_index, intent in enumerate(INTENT_NAMES):
        if intent == "unanswerable":
            continue
        for doc_index in range(8):
            doc_key = f"{intent[:3]}{doc_index:02d}"
            title = f"{INTENT_NAMES[intent]}合成手册 {doc_index + 1}"
            department = DEPARTMENTS[(intent_index * 8 + doc_index) % len(DEPARTMENTS)]
            security = _security_for(department, doc_index)
            facts: list[Fact] = []
            parts = [
                f"# {title}",
                "",
                f"本文件用于 {DEPARTMENT_NAMES[department]} 的合成评测，文档编号 {doc_key}。",
                "",
            ]
            for fact_index, (subject, hint, answer) in enumerate(FACT_TEMPLATES[intent]):
                marker = f"[[FACT:{doc_key}:f{fact_index + 1:02d}]]"
                question = f"《{title}》里，{hint}？"
                facts.append(
                    Fact(
                        key=f"f{fact_index + 1:02d}",
                        question=question,
                        answer=answer,
                        marker=marker,
                        difficulty=DIFFICULTY[fact_index],
                    )
                )
                parts.extend(
                    [
                        f"## 事实 {fact_index + 1}：{subject}",
                        "",
                        marker,
                        f"问题：{question}",
                        f"说明：{answer}",
                        "",
                    ]
                )
            docs.append(
                Document(
                    key=doc_key,
                    title=title,
                    department_id=department,
                    intent=intent,
                    security_level=security,
                    content="\n".join(parts).strip() + "\n",
                    facts=tuple(facts),
                )
            )
    return docs


UNANSWERABLE = [
    ("火星基地项目负责人是谁？", "dept_wukong"),
    ("公司 2035 年的火星殖民计划预算是多少？", "dept_wukong"),
    ("请提供去年诺贝尔奖得主的内部评审记录。", "dept_legal"),
    ("客服团队在月球的分机号是多少？", "dept_cs"),
    ("请给出量子计算机采购合同的签署日期。", "dept_legal"),
    ("运维部有多少台深海服务器？", "dept_ops"),
    ("请列出公司全部员工的家庭住址。", "dept_ops"),
    ("产品在土星轨道上的延迟是多少？", "dept_wukong"),
    ("请提供尚未发布的 2029 年路线图。", "dept_wukong"),
    ("法务部对时间旅行合同的审查意见是什么？", "dept_legal"),
    ("客户成功部的火星客户名单在哪里？", "dept_cs"),
    ("运维值班表里外星人负责哪一天？", "dept_ops"),
    ("请给出公司收购月球的估值模型。", "dept_legal"),
    ("知识库中是否有关于永动机的售后政策？", "dept_cs"),
    ("请提供 2099 年的财务报表。", "dept_ops"),
    ("悟空 RAG 的第十三维度索引怎么配置？", "dept_wukong"),
    ("公司法务在火星的办公地址是什么？", "dept_legal"),
    ("客服中心对超光速退款的处理时限是多久？", "dept_cs"),
    ("请列出运维部所有量子服务器的序列号。", "dept_ops"),
    ("2030 年公司搬迁到火星的计划由谁审批？", "dept_wukong"),
]


def iter_qa_specs() -> Iterator[dict]:
    """在切片 id 尚未解析之前，产出确定性的 500 条题目规格。"""
    docs = build_documents()
    for intent in INTENT_NAMES:
        if intent == "unanswerable":
            continue
        intent_docs = [d for d in docs if d.intent == intent]
        rows = [f for d in intent_docs for f in d.facts]
        for index, fact in enumerate(rows):
            split = "dev" if index < 48 else "test"
            yield {
                "question": fact.question,
                "reference_answer": fact.answer,
                "doc_key": next(d.key for d in intent_docs if fact in d.facts),
                "fact_key": fact.key,
                "department_id": next(d.department_id for d in intent_docs if fact in d.facts),
                "intent": intent,
                "difficulty": fact.difficulty,
                "split": split,
                "source": "synthetic",
                "annotator": "agent-prelabel-v1",
                "reviewed": False,
                "version": "v1",
            }

    for index, (question, department) in enumerate(UNANSWERABLE):
        yield {
            "question": question,
            "reference_answer": "资料中没有相关信息，不能据此作答。",
            "doc_key": None,
            "fact_key": None,
            "department_id": department,
            "intent": "unanswerable",
            "difficulty": "hard",
            "split": "dev" if index < 12 else "test",
            "source": "synthetic",
            "annotator": "agent-prelabel-v1",
            "reviewed": False,
            "version": "v1",
        }


def build_document_lookup(docs: list[Document]) -> dict[str, Document]:
    return {d.key: d for d in docs}
