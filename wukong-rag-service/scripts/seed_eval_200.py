"""为演示知识库生成 200 道问答评测题（人工模板，不调用外部模型）。

用法（项目根目录、后端 8000 / Vite 5173 已启动）：
    E:\\miniconda3\\envs\\wukong-rag20\\python.exe scripts\\seed_eval_200.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:5173/api"
PASSWORD = "Demo123456"
SET_NAME = "综合知识库评测_200题"

# 每篇文档 8-9 个事实，按前缀生成 25 道问法；expected 用于关键词/文本相似度评分。
DOC_FACTS: list[tuple[str, list[tuple[str, str]]]] = [
    ("产品介绍与部署方式.txt", [
        ("悟空 RAG 支持哪些部署方式？", "私有化部署、云端部署"),
        ("私有化部署的最低硬件要求是什么？", "8核 CPU、32GB 内存、100GB 磁盘"),
        ("标准版每年的价格是多少？", "6.8 万元"),
        ("标准版包含多少个账号？", "50 个账号"),
        ("标准版包含多少文档空间？", "1TB"),
        ("平台支持哪些文件格式？", "PDF、Word、Markdown、TXT、Excel"),
        ("单个文件最大支持多少 MB？", "50MB"),
        ("回答是否会给出引用来源？", "默认给出引用来源"),
        ("敏感内容按什么规则控制？", "按部门与密级控制权限"),
    ]),
    ("部署运维手册.docx", [
        ("部署前需要准备什么环境？", "Docker、Docker Compose"),
        ("需要启动哪些基础服务？", "PostgreSQL、MongoDB、Redis、Milvus、Elasticsearch"),
        ("环境配置写在哪里？", ".env"),
        ("后端默认端口是多少？", "8000"),
        ("索引消费者如何启动？", "启动索引 Worker"),
        ("前端默认端口是多少？", "5173"),
        ("登录前端需要什么账号？", "管理员账号"),
        ("健康检查接口是什么？", "/api/health"),
        ("索引失败时要检查什么？", "Redis 队列 wukong:index 与 worker 日志"),
    ]),
    ("客户成功案例.txt", [
        ("制造企业售后检索时间从多少降到多少？", "4 分钟降到 20 秒"),
        ("互联网公司月活账号有多少？", "320 个账号"),
        ("客户统一入库了哪些内容？", "内部制度、产品手册、会议纪要"),
        ("客户案例文件的使用范围是什么？", "产品与销售部门内部使用"),
        ("客户案例是否可以外传？", "不得外传"),
    ]),
    ("2026年第三季度部门工作例会.txt", [
        ("会议主持人是谁？", "张伟"),
        ("会议记录人是谁？", "李娜"),
        ("会议时间是什么时候？", "2026-09-28 14:00"),
        ("会议参会人有哪些？", "张伟、李娜、王强、赵敏"),
        ("谁负责提交三季度冲刺方案？", "销售部王强"),
        ("三季度冲刺方案的提交截止时间？", "9 月 30 日前"),
        ("会议总结由谁作？", "张伟"),
        ("会议要求所有事项何时闭环？", "10 月 10 日前"),
    ]),
    ("退货退款政策.txt", [
        ("签收后多少天内可以无理由退货？", "7 天"),
        ("退货商品需要满足什么条件？", "商品完好且不影响二次销售"),
        ("退款一般需要几个工作日？", "3-5 个工作日"),
        ("质量问题退货运费由谁承担？", "商家承担"),
        ("非质量问题退货运费由谁承担？", "买家承担"),
        ("退款进度在哪里查看？", "订单详情页"),
        ("超过几个工作日未到账可以联系客服？", "5 个工作日"),
    ]),
    ("售后维修流程.txt", [
        ("售后维修首次响应需要多久？", "48 小时内"),
        ("保修期内非人为损坏是否免费维修？", "免费维修"),
        ("人为损坏如何收费？", "按检测报价收费"),
        ("维修周期一般多久？", "7-15 个工作日"),
        ("缺件时如何处理？", "另行通知"),
        ("维修完成后由谁回访？", "客服回访"),
        ("客户满意度在哪里记录？", "回访记录"),
    ]),
    ("员工考勤与年假制度.txt", [
        ("公司工作时间是什么？", "周一至周五 9:00-18:00"),
        ("午休时间多长？", "1 小时"),
        ("工作满 1 年不满 10 年有几天年假？", "5 天"),
        ("工作满 10 年不满 20 年有几天年假？", "10 天"),
        ("工作满 20 年有几天年假？", "15 天"),
        ("年假需要提前几天申请？", "3 个工作日"),
        ("年假由谁审批？", "直属主管"),
        ("连续病假超过几天需要人事备案？", "3 天"),
        ("病假需要提供什么证明？", "医院证明"),
    ]),
    ("技术开发委托合同.txt", [
        ("合同的甲方是谁？", "某某科技有限公司"),
        ("合同的乙方是谁？", "某某软件工作室"),
        ("合同总金额是多少？", "300,000 元"),
        ("签订后甲方支付多少预付款？", "60%"),
        ("验收后支付多少尾款？", "40%"),
        ("验收期限是多少个工作日？", "10 个工作日"),
        ("逾期未提异议的后果是什么？", "视为验收通过"),
        ("项目成果的著作权归谁？", "归甲方所有"),
        ("逾期交付的违约金比例是多少？", "合同总额的千分之三/日"),
    ]),
]

PREFIXES = ["", "请回答：", "根据知识库，", "我想了解，", "麻烦确认："]


def login() -> str:
    r = requests.post(f"{BASE}/auth/login", json={"username": "demo_admin", "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def main() -> None:
    token = login()
    h = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{BASE}/eval/sets", headers=h, timeout=30)
    r.raise_for_status()
    items = r.json() if isinstance(r.json(), list) else r.json().get("items", [])
    existing = next((x for x in items if x["name"] == SET_NAME), None)
    if existing:
        print(f"eval set already exists: {existing['id']} cases={len(existing.get('cases', []))}")
        return
    r = requests.post(
        f"{BASE}/eval/sets",
        headers=h | {"Content-Type": "application/json"},
        json={"name": SET_NAME, "description": "基于 8 篇演示文档生成的 200 道人工模板评测题，覆盖不同密级与部门"},
        timeout=60,
    )
    r.raise_for_status()
    ds = r.json()
    total = 0
    for filename, facts in DOC_FACTS:
        for i in range(25):
            question, expected = facts[i % len(facts)]
            prefix = PREFIXES[(i // len(facts)) % len(PREFIXES)]
            # 保证 25 条不重复
            q = f"{prefix}{question}"
            if i >= len(facts) * len(PREFIXES):
                q = f"另外，{q}"
            r = requests.post(
                f"{BASE}/eval/sets/{ds['id']}/cases",
                headers=h | {"Content-Type": "application/json"},
                json={"question": q, "expected": expected},
                timeout=60,
            )
            r.raise_for_status()
            total += 1
        print(f"{filename}: 25 cases")
    print(f"created {SET_NAME}: {ds['id']} total={total}")


if __name__ == "__main__":
    main()
