"""为每个演示知识库补一份 100 问百答，进一步放大文件体量。"""
from __future__ import annotations

import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
SOURCE = ROOT / "demo_data" / "source"
BASE = "http://localhost:5173/api"
PASSWORD = "Demo123456"

from enrich_demo_300 import CS_FACTS, MEETING_FACTS, PRODUCT_FACTS  # noqa: E402

HR_FACTS = [
    ("试用期多长时间？", "3 个月"),
    ("试用期工资比例是多少？", "转正工资的 80%"),
    ("标准工作时间是什么？", "周一至周五 9:00-18:00，午休 1 小时"),
    ("弹性打卡范围是什么？", "8:30-9:30"),
    ("迟到超过 30 分钟如何处理？", "按半天事假处理"),
    ("每月允许几次 15 分钟内迟到？", "3 次"),
    ("累计工作满 1 年不满 10 年年假多少天？", "5 天"),
    ("累计工作满 10 年不满 20 年年假多少天？", "10 天"),
    ("累计工作满 20 年年假多少天？", "15 天"),
    ("年假需要提前几个工作日申请？", "3 个工作日"),
    ("绩效评估周期是多久？", "每季度一次"),
    ("绩效 A 档比例上限是多少？", "20%"),
    ("连续两个季度 D 档会怎样？", "进入绩效改进计划，改进期 2 个月"),
    ("晋升评审在每年哪几个月？", "4 月和 10 月"),
    ("晋升需要当前职级满几年？", "1 年"),
    ("工资每月几号发放？", "每月 10 日"),
    ("年终奖什么时候发放？", "春节前"),
    ("每月餐补多少？", "300 元"),
    ("正式员工离职需提前多少天申请？", "30 天"),
    ("公司提供哪些福利？", "补充医疗、年度体检、每月 300 元餐补"),
]

LEGAL_FACTS = [
    ("哪些合同必须经过法务审查？", "采购、销售、技术开发、保密和数据处理合同"),
    ("高风险条款包括哪些？", "无限责任、永久免费授权、不可撤销独家条款、明显不公平违约金"),
    ("预付款比例原则上不超过多少？", "60%"),
    ("尾款至少在什么时候支付？", "验收后支付 10%"),
    ("验收期限一般不超过几个工作日？", "10 个工作日"),
    ("逾期未提异议如何处理？", "视为验收通过"),
    ("委托开发成果著作权原则上归谁？", "甲方"),
    ("乙方保留什么权利？", "通用组件和工具的权利"),
    ("保密期限一般为合同终止后几年？", "3 年"),
    ("涉及个人信息需签什么协议？", "数据处理协议"),
    ("数据出境需要做什么？", "单独评估，不得默认允许境外访问"),
    ("逾期交付违约金建议每日多少？", "合同总额的千分之三"),
    ("违约金累计不超过多少？", "合同总额的 20%"),
    ("审查完成后可以导出什么格式？", "带审查意见的 docx"),
    ("合同审查必须看哪些方面？", "商业实质、权利义务、违约责任、知识产权、数据合规、争议解决"),
    ("合同不得出现哪些条款？", "无限责任、永久免费授权、单方任意解除"),
    ("争议解决地如何约定？", "合同签订地有管辖权的人民法院"),
    ("不可抗力通知期限是多久？", "5 个工作日"),
    ("合同归档保存期限是多久？", "不少于合同终止后 5 年"),
    ("电子合同需要保存什么？", "哈希和签署日志"),
]

DOCS = [
    ("产品知识库", "dept_wukong", "产品百问百答_2026.txt", "internal", "产品百问百答（2026）", PRODUCT_FACTS,
     ["", "请回答：", "根据产品资料，", "客户经常问："]),
    ("客服FAQ", "dept_cs", "客服百问百答_2026.txt", "internal", "客服百问百答（2026）", CS_FACTS,
     ["", "客户问：", "根据客服手册，", "请说明："]),
    ("会议记录", "dept_wukong", "会议百问百答_2026.txt", "internal", "会议管理百问百答（2026）", MEETING_FACTS,
     ["", "请回答：", "根据会议纪要，", "我想确认："]),
    ("人事制度", "dept_cs", "人事百问百答_2026.txt", "confidential", "人事制度百问百答（2026）", HR_FACTS,
     ["", "员工问：", "根据员工手册，", "请说明：", "我想了解："]),
    ("法务合同库", "dept_legal", "法务百问百答_2026.txt", "regulation", "法务审查百问百答（2026）", LEGAL_FACTS,
     ["", "业务问：", "根据合同指引，", "请确认：", "法务提醒："]),
]


def build(title: str, facts: list[tuple[str, str]], prefixes: list[str]) -> str:
    lines = [title, "", "本手册汇总高频问题与标准答复，供演示与培训使用。", ""]
    seen = set()
    i = 0
    n = 0
    while n < 100:
        q0, expected = facts[i % len(facts)]
        prefix = prefixes[(i // len(facts)) % len(prefixes)]
        q = f"{prefix}{q0}" if prefix else q0
        i += 1
        if q in seen:
            continue
        seen.add(q)
        n += 1
        lines += [f"{n}. 问：{q}", f"   答：{expected}。", ""]
    return "\n".join(lines)


def main() -> None:
    from app.datas.metadata_store import metadata_store

    r = requests.post(f"{BASE}/auth/login", json={"username": "demo_admin", "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    token = r.json()["token"]
    kbs = {k["name"]: k["id"] for k in metadata_store.list_knowledge_bases()}
    existing = {d["name"] for d in metadata_store.list_documents()}
    for kb_name, dept, filename, level, title, facts, prefixes in DOCS:
        if filename in existing:
            print(f"skip {filename}")
            continue
        content = build(title, facts, prefixes)
        path = SOURCE / filename
        path.write_text(content, encoding="utf-8")
        with path.open("rb") as fh:
            r = requests.post(
                f"{BASE}/upload",
                headers={"Authorization": f"Bearer {token}"},
                data={"knowledge_base": kbs[kb_name], "security_level": level, "department_id": dept},
                files={"files": (filename, fh, "text/plain")},
                timeout=300,
            )
        r.raise_for_status()
        print(f"uploaded {filename} ({len(content.encode('utf-8'))} bytes)")
    print("DONE")


if __name__ == "__main__":
    main()
