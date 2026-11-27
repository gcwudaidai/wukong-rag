"""创建一套可保留的演示数据，覆盖知识库/文档、工单、法务、评测和会话。

用法（项目根目录、后端已启动）：
    E:\\miniconda3\\envs\\wukong-rag20\\python.exe scripts\\seed_demo_data.py

脚本可重复执行：已存在的用户/知识库/文档/工单/合同/评测集/会话会跳过。
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.access import clearance_label, role_label  # noqa: E402
from app.core.departments import resolve_department_name  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.datas import es_store  # noqa: E402
from app.datas.metadata_store import metadata_store  # noqa: E402
from app.datas.mongo import get_users  # noqa: E402

BASE = "http://localhost:5173/api"
PASSWORD = "Demo123456"
SOURCE = ROOT / "demo_data" / "source"
SOURCE.mkdir(parents=True, exist_ok=True)

DEMO_USERS = [
    ("demo_admin", "演示管理员", "dept_wukong", ["admin", "user"], "regulation"),
    ("demo_legal", "演示法务", "dept_legal", ["legal", "user"], "regulation"),
    ("demo_hr", "演示人事", "dept_cs", ["hr", "user"], "confidential"),
    ("demo_csadmin", "客服部管理员", "dept_cs", ["admin", "user"], "regulation"),
    ("demo_user", "演示用户", "dept_wukong", ["user"], "public"),
]

DOCS = [
    ("产品知识库", "dept_wukong", "产品介绍与部署方式.txt", "public",
     """悟空 RAG 产品介绍

悟空 RAG 是面向企业知识库的智能问答平台，支持私有化部署和云端部署两种方式。
私有化部署要求至少 8 核 CPU、32GB 内存和 100GB 磁盘，支持离线运行。
标准版价格为每年 6.8 万元，包含 50 个账号和 1TB 文档空间。
平台支持 PDF、Word、Markdown、TXT、Excel 等格式，单文件最大 50MB。
默认回答会给出引用来源；涉及法务、财务等敏感内容时按部门与密级控制权限。
"""),
    ("产品知识库", "dept_wukong", "部署运维手册.docx", "internal",
     """部署运维手册

1. 准备 Docker 与 Docker Compose 环境。
2. 启动 PostgreSQL、MongoDB、Redis、Milvus 与 Elasticsearch。
3. 配置 .env 中的数据库、对象存储和模型地址。
4. 启动后端 8000 端口与索引 Worker。
5. 启动前端 5173 端口，使用管理员账号登录。
6. 健康检查地址为 /api/health，返回 status=ok 表示服务正常。
7. 索引失败时检查 Redis 队列 wukong:index 与 worker 日志。
"""),
    ("产品知识库", "dept_wukong", "客户成功案例.txt", "confidential",
     """客户成功案例（部门内部）

某大型制造企业上线悟空 RAG 后，售后知识检索时间从平均 4 分钟下降到 20 秒。
某互联网公司将内部制度、产品手册和会议纪要统一入库，月活账号 320 个。
本文件包含客户名称与合同金额，仅限产品与销售部门内部使用，不得外传。
"""),
    ("会议记录", "dept_wukong", "2026年第三季度部门工作例会.txt", "internal",
     """2026 年第三季度部门工作例会

主持人：张伟（部门经理）
记录人：李娜
时间：2026-09-28 14:00
参会人：张伟、李娜、王强、赵敏

会议开始由张伟宣布本次会议议题：复盘第三季度交付、确认第四季度冲刺方案。
销售部王强负责在 9 月 30 日前提交三季度冲刺方案。
会议结束时由张伟作会议总结，要求所有事项在 10 月 10 日前闭环。
"""),
    ("客服FAQ", "dept_cs", "退货退款政策.txt", "public",
     """退货退款政策

自签收之日起 7 天内可申请无理由退货，商品需保持完好且不影响二次销售。
退款审核通过后，原路退回一般需要 3-5 个工作日，具体以支付渠道为准。
因质量问题产生的退货运费由商家承担，非质量问题由买家承担。
退款进度可在订单详情页查看，超过 5 个工作日未到账请联系在线客服。
"""),
    ("客服FAQ", "dept_cs", "售后维修流程.txt", "internal",
     """售后维修流程

客户提交维修申请后，客服需在 48 小时内完成首次响应。
保修期内非人为损坏免费维修；人为损坏按检测报价收费。
维修周期一般为 7-15 个工作日，缺件情况会另行通知。
维修完成后由客服回访并记录满意度。
"""),
    ("人事制度", "dept_cs", "员工考勤与年假制度.txt", "confidential",
     """员工考勤与年假制度

工作时间：周一至周五 9:00-18:00，午休 1 小时。
员工累计工作满 1 年不满 10 年，年假 5 天；满 10 年不满 20 年，年假 10 天；满 20 年，年假 15 天。
年假需提前 3 个工作日申请，由直属主管审批。
病假需提供医院证明，连续病假超过 3 天需人事备案。
"""),
    ("法务合同库", "dept_legal", "技术开发委托合同.txt", "regulation",
     """技术开发（委托）合同

甲方：某某科技有限公司
乙方：某某软件工作室
签订日期：2026-10-12

第一条 项目内容
乙方为甲方开发智能知识库问答系统，包含文档解析、检索、问答和权限管理功能。

第二条 合同金额与付款
合同总金额为人民币 300,000 元。签订后 7 日内甲方支付 60% 预付款，验收后支付 40%。

第三条 验收
乙方交付后，甲方应在 10 个工作日内完成验收；逾期未提出异议视为验收通过。

第四条 知识产权
项目成果的著作权归甲方所有，乙方保留通用技术组件的使用权。

第五条 违约责任
逾期交付的，每逾期一日按合同总额的千分之三支付违约金。
"""),
]

KBS = [
    ("产品知识库", "dept_wukong", "产品资料、部署方案与客户案例"),
    ("会议记录", "dept_wukong", "部门会议纪要与行动项"),
    ("客服FAQ", "dept_cs", "售后、退款与常见问题"),
    ("人事制度", "dept_cs", "考勤、年假与员工制度"),
    ("法务合同库", "dept_legal", "合同模板与法规资料"),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_users() -> dict[str, str]:
    users = get_users()
    ids: dict[str, str] = {}
    for username, display_name, dept, roles, clearance in DEMO_USERS:
        doc = users.find_one({"username_lower": username.lower()})
        user_id = doc["_id"] if doc else f"usr_demo_{username.split('_')[-1]}"
        fields = {
            "username": username,
            "username_lower": username.lower(),
            "display_name": display_name,
            "password_hash": hash_password(PASSWORD),
            "role": role_label(roles),
            "roles": roles,
            "department_id": dept,
            "department_name": resolve_department_name(dept),
            "clearance": clearance,
            "clearance_name": clearance_label(clearance),
            "updated_at": now(),
        }
        if doc:
            users.update_one({"_id": user_id}, {"$set": fields})
        else:
            users.insert_one({"_id": user_id, **fields, "created_at": now()})
        ids[username] = user_id
    return ids


def login(username: str) -> str:
    r = requests.post(f"{BASE}/auth/login", json={"username": username, "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def ensure_kbs(token: str) -> dict[str, str]:
    existing = {k["name"]: k["id"] for k in metadata_store.list_knowledge_bases()}
    out = dict(existing)
    for name, dept, desc in KBS:
        if name in existing:
            continue
        r = requests.post(
            f"{BASE}/knowledge-bases",
            headers=headers(token) | {"Content-Type": "application/json"},
            json={"name": name, "description": desc, "department_id": dept},
            timeout=60,
        )
        r.raise_for_status()
        out[name] = r.json()["id"]
        print(f"KB created: {name} -> {out[name]}")
    return out


def write_docx(path: Path, text: str) -> None:
    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    doc.save(path)


def ensure_docs(token: str, kbs: dict[str, str]) -> None:
    existing_by_kb = {kb_id: {d["name"] for d in metadata_store.list_documents(knowledge_base_id=kb_id)}
                      for kb_id in kbs.values()}
    for kb_name, dept, filename, level, content in DOCS:
        kb_id = kbs[kb_name]
        if filename in existing_by_kb.get(kb_id, set()):
            continue
        path = SOURCE / filename
        if filename.endswith(".docx"):
            write_docx(path, content)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            path.write_text(content, encoding="utf-8")
            mime = "text/plain"
        with path.open("rb") as fh:
            r = requests.post(
                f"{BASE}/upload",
                headers=headers(token),
                data={"knowledge_base": kb_id, "security_level": level, "department_id": dept},
                files={"files": (filename, fh, mime)},
                timeout=300,
            )
        r.raise_for_status()
        payload = r.json()
        if payload.get("succeeded") != 1:
            raise RuntimeError(f"upload failed: {filename}: {payload}")
        print(f"DOC uploaded: {filename} [{level}] -> {payload['results'][0].get('doc_id')}")


def wait_index(expected_chunks: int) -> None:
    deadline = time.time() + 180
    while time.time() < deadline:
        es_store.get_client().indices.refresh(index=es_store.settings.es_index)
        es = es_store.index_stats()["count"]
        if es >= expected_chunks:
            print(f"index ready: ES={es}")
            return
        time.sleep(2)
    print(f"warning: index not ready, ES={es_store.index_stats()['count']} expected={expected_chunks}")


def ensure_orders(token: str) -> None:
    existing = requests.get(f"{BASE}/orders", headers=headers(token), params={"page_size": 100}, timeout=30)
    existing.raise_for_status()
    titles = {x["title"] for x in existing.json().get("items", [])}
    orders = [
        ("客户反馈导出 PDF 乱码", "导出 PDF 时中文字体显示为方块，请排查字体配置。", "high", "u_lin", "pending"),
        ("知识库批量上传失败", "批量上传 20 个文档时有 3 个失败，需要查看失败原因。", "medium", "u_zhao", "processing"),
        ("增加单点登录支持", "客户希望接入企业微信和 LDAP 单点登录。", "low", "u_chen", "resolved"),
        ("移动端页面适配", "工单列表在手机上操作列被遮挡。", "medium", "u_mao", "closed"),
    ]
    created = []
    for title, desc, priority, assignee, status in orders:
        if title in titles:
            continue
        r = requests.post(
            f"{BASE}/orders",
            headers=headers(token) | {"Content-Type": "application/json"},
            json={"title": title, "description": desc, "priority": priority, "assignee_id": assignee},
            timeout=60,
        )
        r.raise_for_status()
        order = r.json()
        created.append(order)
        if status != "pending":
            for nxt in {"processing": ["processing"], "resolved": ["processing", "resolved"],
                        "closed": ["processing", "resolved", "closed"]}[status]:
                r = requests.patch(f"{BASE}/orders/{order['id']}/status",
                                   headers=headers(token) | {"Content-Type": "application/json"},
                                   json={"status": nxt}, timeout=60)
                r.raise_for_status()
        if title.startswith(("客户反馈", "知识库")):
            requests.post(f"{BASE}/orders/{order['id']}/comments",
                          headers=headers(token) | {"Content-Type": "application/json"},
                          json={"content": "已收到，正在安排处理。"}, timeout=30)
    if created:
        print(f"orders created: {len(created)}")


def ensure_legal(token: str) -> None:
    contracts = requests.get(f"{BASE}/legal/contracts", headers=headers(token), timeout=30)
    contracts.raise_for_status()
    if contracts.json():
        print("legal contracts already exist, skip")
        return
    path = SOURCE / "演示技术开发合同.docx"
    write_docx(path, """技术开发（委托）合同

甲方：某某科技有限公司
乙方：某某软件工作室
签订日期：2026-10-12

第一条 项目内容
乙方为甲方开发智能知识库问答系统。

第二条 合同金额与付款
合同总金额为人民币 300,000 元。签订后 7 日内甲方支付 60% 预付款，验收后支付 40%。

第三条 验收
乙方交付后，甲方应在 10 个工作日内完成验收；逾期未提出异议视为验收通过。

第四条 知识产权
项目成果的著作权归甲方所有。

第五条 违约责任
逾期交付的，每逾期一日按合同总额的千分之三支付违约金。
""")
    with path.open("rb") as fh:
        r = requests.post(
            f"{BASE}/legal/contracts",
            headers=headers(token),
            files={"file": (path.name, fh, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            timeout=300,
        )
    r.raise_for_status()
    print(f"legal contract: {r.json()['id']}")


def ensure_evals(token: str) -> None:
    existing = requests.get(f"{BASE}/eval/sets", headers=headers(token), timeout=30)
    existing.raise_for_status()
    payload = existing.json()
    items = payload if isinstance(payload, list) else payload.get("items", [])
    names = {x["name"] for x in items}
    sets = [
        ("产品问答评测", "验证产品功能、部署方式与价格问题", [
            ("悟空 RAG 支持哪些部署方式？", "私有化部署 云端部署"),
            ("标准版价格是多少？", "6.8 万元"),
            ("平台支持哪些文件格式？", "PDF Word Markdown TXT Excel"),
        ]),
        ("客服FAQ评测", "验证退款与售后政策问答", [
            ("退货后多久能收到退款？", "3-5 个工作日"),
            ("维修首次响应需要多久？", "48 小时"),
        ]),
    ]
    for name, desc, cases in sets:
        if name in names:
            continue
        r = requests.post(f"{BASE}/eval/sets", headers=headers(token) | {"Content-Type": "application/json"},
                          json={"name": name, "description": desc}, timeout=60)
        r.raise_for_status()
        ds = r.json()
        for question, expected in cases:
            r = requests.post(f"{BASE}/eval/sets/{ds['id']}/cases",
                              headers=headers(token) | {"Content-Type": "application/json"},
                              json={"question": question, "expected": expected}, timeout=60)
            r.raise_for_status()
        print(f"eval set created: {name} ({len(cases)} cases)")
        if name == "客服FAQ评测":
            r = requests.post(f"{BASE}/eval/sets/{ds['id']}/runs", headers=headers(token), timeout=60)
            if r.ok:
                run_id = r.json()["id"]
                for _ in range(120):
                    time.sleep(2)
                    rr = requests.get(f"{BASE}/eval/runs/{run_id}", headers=headers(token), timeout=30)
                    if rr.ok and rr.json().get("status") in {"completed", "failed"}:
                        print(f"eval run: {run_id} {rr.json().get('status')}")
                        break


def ensure_chats(tokens: dict[str, str]) -> None:
    questions = [
        ("demo_user", "产品支持哪些部署方式？"),
        ("demo_hr", "员工年假有几天？"),
        ("demo_legal", "合同预付款比例是多少？"),
    ]
    for username, question in questions:
        token = tokens[username]
        sessions = requests.get(f"{BASE}/chat/sessions", headers=headers(token), timeout=30)
        sessions.raise_for_status()
        payload = sessions.json()
        items = payload if isinstance(payload, list) else payload.get("items", [])
        if any(s.get("title") == question[:30] for s in items):
            continue
        r = requests.post(f"{BASE}/chat/sessions", headers=headers(token) | {"Content-Type": "application/json"},
                          json={"title": question[:30]}, timeout=30)
        r.raise_for_status()
        sid = r.json()["id"]
        r = requests.post(f"{BASE}/chat/sessions/{sid}/messages",
                          headers=headers(token) | {"Content-Type": "application/json"},
                          json={"content": question}, timeout=300)
        if r.ok:
            print(f"chat seeded: {username} -> {question}")
        else:
            print(f"chat seed failed: {username} {r.status_code} {r.text[:200]}")


def main() -> None:
    ids = ensure_users()
    print("users ready:", ", ".join(ids))
    tokens = {name: login(name) for name in ids}
    admin = tokens["demo_admin"]
    kbs = ensure_kbs(admin)
    ensure_docs(admin, kbs)
    total_chunks = sum(len(metadata_store.get_chunks(d["id"])) for d in metadata_store.list_documents())
    wait_index(total_chunks)
    ensure_orders(admin)
    ensure_legal(tokens["demo_legal"])
    ensure_evals(admin)
    ensure_chats(tokens)
    print("SEED DONE")
    print("demo password:", PASSWORD)
    for name, uid in ids.items():
        print(name, uid)


if __name__ == "__main__":
    main()
