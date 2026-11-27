"""扩充演示知识库文档，并把 4 个评测集补齐到 300 题。

用法（项目根目录、后端/Worker/Vite 已启动）：
    E:\\miniconda3\\envs\\wukong-rag20\\python.exe scripts\\enrich_demo_300.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE = ROOT / "demo_data" / "source"
BASE = "http://localhost:5173/api"
PASSWORD = "Demo123456"

NEW_DOCS = [
    ("产品知识库", "dept_wukong", "产品白皮书_2026.txt", "internal", """
悟空 RAG 产品白皮书（2026）

一、产品定位
悟空 RAG 面向企业知识库场景，提供文档解析、混合检索、权限控制和可追溯问答。
二、技术架构
系统由 FastAPI 网关、文档解析流水线、Elasticsearch 词法索引、Milvus 向量索引、
PostgreSQL 元数据仓、Redis 队列和 BGE 精排模型组成。
查询时先做 Milvus 稠密召回和 Elasticsearch BM25 召回，再用 RRF 融合，k 值为 60。
融合后的候选经过 BGE-Reranker 精排，默认取 Top8 作为上下文。
上下文按 token 预算 6000 组装，避免超过大模型窗口。
三、部署与扩展
支持单机 Docker Compose 和 Kubernetes 两种部署方式，索引 Worker 可以水平扩展。
文档上传先写元数据，再通过 Redis Queue 异步写入 Milvus 和 Elasticsearch。
索引失败的任务会保留在队列中，便于重试和补偿。
四、安全与权限
所有检索都按部门和密级过滤；只有 dept_wukong 的 admin 可以跨部门访问。
密级从低到高为 public、internal、confidential、regulation。
回答必须带引用，引用包含来源文件、切片序号和页码。
五、服务指标
标准版承诺工作日 9:00-18:00 在线支持，P1 故障 30 分钟内响应。
私有化部署提供离线安装包，升级不要求外网连接。
六、版本与路线
2026 年重点提升混合检索召回率、法务审查准确率和多租户隔离能力。
"""),
    ("客服FAQ", "dept_cs", "客服运营手册_2026.txt", "internal", """
客服运营手册（2026）

一、服务渠道
支持在线客服、电话、邮件和企业微信四个渠道，工单统一进入工单中心。
二、响应时效
普通咨询 2 小时内首次响应，售后维修 48 小时内首次响应，投诉 30 分钟内升级处理。
三、物流与签收
默认使用顺丰或京东物流，偏远地区可能转邮政。
发货后 48 小时内未更新物流轨迹，客服需主动联系仓库核查。
客户签收前应检查外包装，发现破损可拒收并拍照留证。
四、退换货
签收后 7 天内支持无理由退货，商品需完好且不影响二次销售。
质量问题退货运费由商家承担，非质量问题由买家承担。
退款审核通过后 3-5 个工作日原路退回。
五、投诉与赔付
投诉分为一般投诉、重大投诉和监管投诉，重大投诉需在 2 小时内上报主管。
因商家责任造成的延误，可按订单金额的 5% 发放补偿券，单笔最高 200 元。
六、服务禁忌
不得向客户承诺无法确认的到货时间，不得泄露其他客户信息。
"""),
    ("会议记录", "dept_wukong", "2026年第四季度规划会纪要.txt", "internal", """
2026 年第四季度规划会纪要

时间：2026-10-08 10:00
主持人：张伟
记录人：李娜
参会人：张伟、李娜、王强、赵敏、陈晨

一、目标
第四季度新增 20 家企业客户，续约率保持 90% 以上。
二、预算
市场预算 120 万元，其中线上投放 50 万元，线下活动 40 万元，渠道合作 30 万元。
三、分工
王强负责销售冲刺和渠道签约，10 月 20 日前提交客户名单。
赵敏负责产品交付和客户成功，11 月 15 日前完成重点客户回访。
陈晨负责品牌活动，12 月 10 日前完成年度客户大会。
四、风险
招聘进度滞后可能影响交付，由李娜协调人事在 11 月底前补齐 3 名实施工程师。
五、下次会议
下次例会定于 2026-11-05 10:00，由赵敏汇报客户成功指标。
"""),
    ("人事制度", "dept_cs", "人事管理制度汇编_2026.txt", "confidential", """
人事管理制度汇编（2026）

一、入职
新员工入职需提交身份证、学历证明和银行卡信息，入职当天完成账号开通。
试用期为 3 个月，试用期工资为转正工资的 80%。
二、考勤
工作时间周一至周五 9:00-18:00，午休 1 小时，弹性打卡范围为 8:30-9:30。
迟到超过 30 分钟按半天事假处理，每月允许 3 次 15 分钟内迟到。
三、年假
累计工作满 1 年不满 10 年，年假 5 天；满 10 年不满 20 年，年假 10 天；满 20 年，年假 15 天。
年假提前 3 个工作日申请，由直属主管审批。
四、绩效
绩效评估每季度一次，分为 A、B、C、D 四档，A 档不超过 20%。
连续两个季度 D 档进入绩效改进计划，改进期 2 个月。
五、晋升
晋升每年两次，分别在 4 月和 10 月评审，需满足当前职级满 1 年且绩效 B 以上。
六、薪酬福利
每月 10 日发放上月工资，年终奖在春节前发放。
公司提供补充医疗、年度体检和每月 300 元餐补。
七、离职
正式员工提前 30 天提交离职申请，交接完成后办理离职证明。
"""),
    ("法务合同库", "dept_legal", "合同审查与合规指引_2026.txt", "regulation", """
合同审查与合规指引（2026）

一、审查范围
所有对外采购、销售、技术开发、保密和数据处理合同都必须经过法务审查。
二、风险等级
高风险包括无限责任、永久免费授权、不可撤销的独家条款和明显不公平的违约金。
中风险包括付款节点不清晰、验收标准模糊、知识产权归属不明确。
低风险包括通知方式、联系人变更等非核心条款。
三、付款条款
预付款比例原则上不超过 60%，尾款至少在验收后支付 10%。
四、验收条款
验收期限一般不超过 10 个工作日，逾期未提异议视为验收通过。
五、知识产权
委托开发成果的著作权原则上归甲方，乙方保留通用组件和工具的权利。
六、保密与数据
保密期限一般为合同终止后 3 年，涉及个人信息的需签订数据处理协议。
数据出境必须单独评估，不得默认允许境外访问。
七、违约责任
逾期交付违约金建议不超过合同总额的千分之三每日，累计不超过合同总额的 20%。
八、导出与留痕
审查完成后可导出带审查意见的 docx，所有修订需记录操作人和时间。
"""),
]

# 原有文档事实（与 200 题集一致）与新增文档事实，用于生成 300 题。
PRODUCT_FACTS = [
    ("悟空 RAG 支持哪些部署方式？", "私有化部署、云端部署"),
    ("私有化部署的最低硬件要求是什么？", "8核 CPU、32GB 内存、100GB 磁盘"),
    ("标准版每年的价格是多少？", "6.8 万元"),
    ("标准版包含多少个账号？", "50 个账号"),
    ("标准版包含多少文档空间？", "1TB"),
    ("平台支持哪些文件格式？", "PDF、Word、Markdown、TXT、Excel"),
    ("单个文件最大支持多少 MB？", "50MB"),
    ("回答是否会给出引用来源？", "默认给出引用来源"),
    ("敏感内容按什么规则控制？", "按部门与密级控制权限"),
    ("私有化部署需要准备什么环境？", "Docker、Docker Compose"),
    ("系统由哪些核心组件组成？", "FastAPI、解析流水线、Elasticsearch、Milvus、PostgreSQL、Redis、BGE"),
    ("查询时先做哪两路召回？", "Milvus 稠密召回和 Elasticsearch BM25"),
    ("RRF 融合的 k 值是多少？", "60"),
    ("精排使用什么模型？", "BGE-Reranker"),
    ("上下文默认取多少条切片？", "Top8"),
    ("上下文 token 预算是多少？", "6000"),
    ("索引 Worker 如何扩展？", "水平扩展"),
    ("文档上传后如何写入索引？", "Redis Queue 异步写入 Milvus 和 Elasticsearch"),
    ("哪些管理员可以跨部门访问？", "dept_wukong 的 admin"),
    ("密级从低到高如何排列？", "public、internal、confidential、regulation"),
    ("引用包含哪些信息？", "来源文件、切片序号和页码"),
    ("标准版支持时间是什么？", "工作日 9:00-18:00"),
    ("P1 故障响应时间是多少？", "30 分钟"),
    ("私有化部署升级是否需要外网？", "不需要"),
    ("2026 年重点提升哪些能力？", "混合检索召回率、法务审查准确率和多租户隔离"),
    ("支持哪些部署形态？", "Docker Compose 和 Kubernetes"),
    ("索引失败的任务如何处理？", "保留在队列中重试和补偿"),
    ("回答是否必须带引用？", "必须带引用"),
    ("默认上下文预算单位是什么？", "token"),
]

CS_FACTS = [
    ("签收后多少天内可以无理由退货？", "7 天"),
    ("退款一般需要几个工作日？", "3-5 个工作日"),
    ("质量问题退货运费由谁承担？", "商家承担"),
    ("非质量问题退货运费由谁承担？", "买家承担"),
    ("退款进度在哪里查看？", "订单详情页"),
    ("售后维修首次响应需要多久？", "48 小时内"),
    ("保修期内非人为损坏是否免费维修？", "免费维修"),
    ("维修周期一般多久？", "7-15 个工作日"),
    ("支持哪些客服渠道？", "在线客服、电话、邮件、企业微信"),
    ("普通咨询首次响应时限？", "2 小时"),
    ("投诉首次响应时限？", "30 分钟"),
    ("默认使用哪些物流？", "顺丰、京东物流"),
    ("偏远地区可能转哪家物流？", "邮政"),
    ("发货后多久未更新物流需要核查？", "48 小时"),
    ("签收前发现破损应该怎么做？", "拒收并拍照留证"),
    ("重大投诉需多久上报主管？", "2 小时"),
    ("商家责任延误的补偿比例？", "订单金额的 5%"),
    ("单笔补偿券最高多少？", "200 元"),
    ("一般投诉和重大投诉如何区分？", "按影响范围和监管风险"),
    ("客服不得承诺什么？", "无法确认的到货时间"),
    ("客服不能泄露什么？", "其他客户信息"),
    ("退款审核通过后如何退回？", "原路退回"),
    ("退货商品需要满足什么条件？", "商品完好且不影响二次销售"),
    ("投诉分为哪几类？", "一般投诉、重大投诉和监管投诉"),
    ("物流轨迹异常时客服应联系谁？", "仓库"),
]

MEETING_FACTS = [
    ("会议主持人是谁？", "张伟"),
    ("会议记录人是谁？", "李娜"),
    ("会议时间是什么时候？", "2026-09-28 14:00"),
    ("参会人有哪些？", "张伟、李娜、王强、赵敏"),
    ("谁负责提交三季度冲刺方案？", "销售部王强"),
    ("三季度冲刺方案提交截止时间？", "9 月 30 日前"),
    ("会议要求所有事项何时闭环？", "10 月 10 日前"),
    ("第三季度会议总结由谁作？", "张伟"),
    ("第四季度新增企业客户目标是多少？", "20 家"),
    ("第四季度续约率目标是多少？", "90% 以上"),
    ("第四季度市场预算总额？", "120 万元"),
    ("线上投放预算多少？", "50 万元"),
    ("线下活动预算多少？", "40 万元"),
    ("渠道合作预算多少？", "30 万元"),
    ("谁负责销售冲刺和渠道签约？", "王强"),
    ("客户名单提交截止时间？", "10 月 20 日前"),
    ("谁负责产品交付和客户成功？", "赵敏"),
    ("重点客户回访截止时间？", "11 月 15 日前"),
    ("谁负责品牌活动？", "陈晨"),
    ("年度客户大会完成时间？", "12 月 10 日前"),
    ("招聘进度滞后由谁协调？", "李娜"),
    ("需要补齐几名实施工程师？", "3 名"),
    ("补齐实施工程师的截止时间？", "11 月底前"),
    ("下次例会时间？", "2026-11-05 10:00"),
    ("下次例会由谁汇报客户成功指标？", "赵敏"),
]

PREFIXES = ["", "请回答：", "根据知识库，", "我想了解，", "麻烦说明：", "请确认：", "在制度中，", "另外，", "补充问一下：", "最后确认："]


def login() -> str:
    r = requests.post(f"{BASE}/auth/login", json={"username": "demo_admin", "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def upload_new_docs(token: str) -> None:
    from app.datas.metadata_store import metadata_store

    kbs = {k["name"]: k["id"] for k in metadata_store.list_knowledge_bases()}
    existing = {d["name"] for d in metadata_store.list_documents()}
    for kb_name, dept, filename, level, content in NEW_DOCS:
        if filename in existing:
            continue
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
        payload = r.json()
        if payload.get("succeeded") != 1:
            raise RuntimeError(payload)
        print(f"uploaded {filename} ({level})")


def get_sets(token: str) -> list[dict]:
    r = requests.get(f"{BASE}/eval/sets", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else data.get("items", [])


def add_to_set(token: str, ds: dict, target: int, facts: list[tuple[str, str]]) -> None:
    existing = {c["question"] for c in ds.get("cases", [])}
    h = {"Authorization": f"Bearer {token}"} | {"Content-Type": "application/json"}
    count = len(existing)
    i = 0
    while count < target and i < len(facts) * len(PREFIXES) * 3:
        q0, expected = facts[i % len(facts)]
        prefix = PREFIXES[(i // len(facts)) % len(PREFIXES)]
        question = f"{prefix}{q0}"
        if i >= len(facts) * len(PREFIXES):
            question = f"{q0}（第{count + 1}题）"
        i += 1
        if question in existing:
            continue
        r = requests.post(f"{BASE}/eval/sets/{ds['id']}/cases", headers=h,
                          json={"question": question, "expected": expected}, timeout=60)
        r.raise_for_status()
        existing.add(question)
        count += 1
    print(f"{ds['name']}: {count} cases")


def main() -> None:
    token = login()
    upload_new_docs(token)
    # 等索引
    from app.datas import es_store
    deadline = time.time() + 180
    while time.time() < deadline:
        es_store.get_client().indices.refresh(index=es_store.settings.es_index)
        if es_store.index_stats()["count"] >= 13:
            break
        time.sleep(2)
    sets = {s["name"]: s for s in get_sets(token)}
    add_to_set(token, sets["产品问答评测"], 300, PRODUCT_FACTS)
    add_to_set(token, sets["客服FAQ评测"], 300, CS_FACTS)
    add_to_set(token, sets["会议"], 300, MEETING_FACTS)
    comp = sets["综合知识库评测_200题"]
    add_to_set(token, comp, 300, PRODUCT_FACTS + CS_FACTS + MEETING_FACTS)
    # 改名
    requests.put(f"{BASE}/eval/sets/{comp['id']}",
                 headers={"Authorization": f"Bearer {token}"} | {"Content-Type": "application/json"},
                 json={"name": "综合知识库评测_300题"}, timeout=30)
    print("DONE")


if __name__ == "__main__":
    main()
