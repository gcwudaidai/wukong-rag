"""法务合同审查：docx 解析、LLM 审查、修订补丁、导出与法规入库。"""

from __future__ import annotations

import io
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document
from fastapi import UploadFile

from app.core.config import BASE_DIR, settings
from app.datas import mongo
from app.datas.metadata_store import metadata_store
from app.models.basemodel import BaseLLM, LLMError, LLMUnavailable, get_qllm
from app.service.ingestion.pipeline import process_upload

LEGAL_DEPARTMENT_ID = "dept_legal"
LEGAL_KB_NAME = "法务知识库"
LEGAL_KB_DESCRIPTION = "法务合同审查使用的法规、司法解释与内部规范"
EXPORT_DIR = BASE_DIR / "data" / "legal_exports"

_RISK_LEVELS = {"high", "medium", "low"}
_CLAUSE_RE = re.compile(r"^第[一二三四五六七八九十百零〇两\d]+条(?:[\s　、.．:：].*)?$")


class LegalError(RuntimeError):
    """法务业务可预期错误基类。"""


class LegalNotFoundError(LegalError):
    """合同/导出文件不存在。"""


class LegalValidationError(LegalError):
    """上传或请求内容不合法。"""


class LegalServiceError(LegalError):
    """审查/导出/入库失败。"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _safe_download_name(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip().rstrip(".")
    return (name or "法务合同") + "_审查意见.docx"


def _docx_bytes_to_paragraphs(data: bytes) -> list[str]:
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - python-docx 的异常类型较杂
        raise LegalValidationError("无法解析 docx，请确认为有效的 Word 文档") from exc
    paragraphs: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            paragraphs.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                paragraphs.append(" | ".join(cells))
    if not paragraphs:
        raise LegalValidationError("合同内容为空，未解析到正文")
    return paragraphs


def _detect_field(paragraphs: list[str], names: tuple[str, ...]) -> str:
    joined = "\n".join(paragraphs)
    for name in names:
        match = re.search(rf"{name}\s*[:：]\s*(.+)", joined)
        if match:
            return match.group(1).strip()
    return ""


def _parse_clauses(paragraphs: list[str], fallback_title: str) -> tuple[str, list[dict[str, Any]]]:
    title = ""
    clauses: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for text in paragraphs:
        if not title and "合同" in text and len(text) <= 100 and not _CLAUSE_RE.match(text):
            if not re.search(r"(甲方|乙方|签订日期|签署日期)\s*[:：]", text):
                title = text
                continue
        if _CLAUSE_RE.match(text):
            if current and current["content"].strip():
                clauses.append(current)
            current = {"id": f"clause_{len(clauses) + 1}", "title": text, "content": ""}
        elif current is not None:
            current["content"] = (current["content"] + "\n" + text).strip()

    if current and current["content"].strip():
        clauses.append(current)

    if not clauses:
        body = "\n".join(paragraphs)
        clauses = [{"id": "clause_1", "title": "合同正文", "content": body}]

    for index, clause in enumerate(clauses, start=1):
        clause["id"] = f"clause_{index}"
        clause["title"] = clause["title"][:100]
        if not clause["content"].strip():
            clause["content"] = clause["title"]

    return (title or fallback_title).strip(), clauses


def _heuristic_risks(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """无 LLM 或模型无结果时的兜底规则，覆盖常见合同风险。"""

    risks: list[dict[str, Any]] = []

    def add(clause: dict[str, Any], level: str, title: str, reason: str, suggestion: str) -> None:
        risks.append(
            {
                "id": _new_id("risk"),
                "clauseId": clause["id"],
                "clauseTitle": clause["title"],
                "level": level,
                "title": title,
                "reason": reason,
                "suggestion": suggestion,
                "resolved": False,
            }
        )

    for clause in clauses:
        content = clause["content"]
        if ("60%" in content or "60％" in content) and ("预付" in content or "签订" in content):
            add(
                clause,
                "high",
                "预付款比例过高，缺少验收节点付款",
                "签订后支付比例超过一半，剩余款项集中在验收后一次性支付，项目延期或终止时甲方资金风险较大。",
                "甲方按里程碑分期支付：合同签订后五个工作日内支付合同总价款的 30%；"
                "需求确认与原型评审通过后支付 30%；系统上线试运行满一个月且验收通过后支付 30%；"
                "剩余 10% 作为质保金，于质保期满且无重大缺陷后支付。",
            )
        if "可转授" in content and ("知识产权" in content or "许可" in content):
            add(
                clause,
                "high",
                "背景知识产权许可范围过宽",
                "「永久、免费、可转授」的许可可能让乙方通用组件被转授给任意第三方，超出本项目使用范围。",
                content.replace("永久、免费、可转授", "在本项目范围内永久、免费、不可转授"),
            )
        if "视为验收通过" in content or ("逾期" in content and "书面异议" in content):
            add(
                clause,
                "medium",
                "逾期未异议即视为验收通过",
                "较短的异议期可能使甲方内部评审流程尚未完成就被动接受交付物。",
                content.replace("十个工作日", "十五个工作日").replace("视为验收通过", "视为验收未通过"),
            )
        if "千分之三" in content:
            add(
                clause,
                "medium",
                "违约金比例偏高",
                "日千分之三折算年化明显高于常见司法实践标准，且缺少对等上限，容易被认定显失公平。",
                content.replace("千分之三", "万分之五"),
            )
        if "不可抗力" in content and "五个工作日" in content:
            add(
                clause,
                "low",
                "不可抗力通知期限偏短",
                "重大公共事件中五个工作日可能不足以完成通知与证明收集，建议适当放宽。",
                content.replace("五个工作日", "十个工作日"),
            )

    return risks[:12]


def _strip_json_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = min([pos for pos in (text.find("["), text.find("{")) if pos >= 0], default=-1)
    end = max(text.rfind("]"), text.rfind("}"))
    if start >= 0 and end > start:
        text = text[start : end + 1]
    return text.strip()


def _extract_risks_from_llm(raw: str, clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    try:
        payload = json.loads(_strip_json_fence(raw))
    except json.JSONDecodeError:
        return []
    items = payload.get("risks") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        return []

    by_id = {clause["id"]: clause for clause in clauses}
    by_title = {clause["title"]: clause for clause in clauses}
    risks: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        clause_id = str(item.get("clauseId") or item.get("clause_id") or item.get("clause") or "")
        clause = by_id.get(clause_id) or by_title.get(str(item.get("clauseTitle") or item.get("clause_title") or ""))
        if clause is None and clause_id.isdigit():
            clause = clauses[int(clause_id) - 1] if 0 < int(clause_id) <= len(clauses) else None
        if clause is None:
            continue
        level = str(item.get("level") or item.get("risk_level") or "medium").lower()
        if level not in _RISK_LEVELS:
            level = "medium"
        title = str(item.get("title") or item.get("risk") or "合同风险").strip()
        reason = str(item.get("reason") or item.get("problem") or "").strip()
        suggestion = str(item.get("suggestion") or item.get("revision") or "").strip()
        if not suggestion:
            continue
        risks.append(
            {
                "id": _new_id("risk"),
                "clauseId": clause["id"],
                "clauseTitle": clause["title"],
                "level": level,
                "title": title[:120],
                "reason": reason[:1000],
                "suggestion": suggestion[:8000],
                "resolved": False,
            }
        )
    return risks[:12]


def review_clauses(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """调用 Qllm 审查；模型不可用/解析失败时走规则兜底。"""

    llm: BaseLLM | None = None
    try:
        llm = get_qllm()
        if not llm.is_available:
            llm = None
    except Exception:  # noqa: BLE001 - 配置缺失时降级
        llm = None

    if llm is not None:
        clause_text = "\n\n".join(f"[{c['id']}] {c['title']}\n{c['content']}" for c in clauses)
        messages = [
            {
                "role": "system",
                "content": (
                    "你是资深中国商事律师。请逐条审查合同条款，只输出 JSON 数组，不要输出任何解释。"
                    "每个元素字段：clauseId（条款 id，如 clause_2）、level（high/medium/low）、"
                    "title（风险点，20 字内）、reason（问题描述）、suggestion（完整的修订后条款正文，"
                    "应可直接替换原条款，不要只写一句建议）。"
                ),
            },
            {"role": "user", "content": f"合同条款如下：\n\n{clause_text}"},
        ]
        try:
            raw = llm.invoke(messages, temperature=0.1, max_tokens=3000)
            risks = _extract_risks_from_llm(raw, clauses)
            if risks:
                return risks
        except (LLMUnavailable, LLMError, Exception):  # noqa: BLE001 - 外部模型失败时降级
            pass

    return _heuristic_risks(clauses)


def _public_contract(document: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in document.items() if key != "_id"}
    result["id"] = str(document.get("_id", ""))
    result.setdefault("partyA", "")
    result.setdefault("partyB", "")
    result.setdefault("signDate", "")
    result.setdefault("fileName", None)
    result.setdefault("clauses", [])
    result.setdefault("risks", [])
    return result


def list_contracts(limit: int = 50) -> list[dict[str, Any]]:
    cursor = mongo.get_legal_contracts().find({}).sort("updated_at", -1).limit(limit)
    return [_public_contract(item) for item in cursor]


def get_contract(contract_id: str) -> dict[str, Any]:
    document = mongo.get_legal_contracts().find_one({"_id": contract_id})
    if document is None:
        raise LegalNotFoundError("合同不存在")
    return _public_contract(document)


async def upload_docx(file: UploadFile) -> dict[str, Any]:
    filename = (file.filename or "").strip()
    if not filename.lower().endswith(".docx"):
        raise LegalValidationError("仅支持 .docx 格式的合同文件")
    data = await file.read()
    if not data:
        raise LegalValidationError("上传文件为空")
    if len(data) > 25 * 1024 * 1024:
        raise LegalValidationError("合同文件不能超过 25 MB")

    paragraphs = _docx_bytes_to_paragraphs(data)
    fallback_title = re.sub(r"\.docx$", "", filename, flags=re.I) or "未命名合同"
    title, clauses = _parse_clauses(paragraphs, fallback_title)
    party_a = _detect_field(paragraphs, ("甲方", "委托方", "买方"))
    party_b = _detect_field(paragraphs, ("乙方", "受托方", "卖方"))
    sign_date = _detect_field(paragraphs, ("签订日期", "签署日期", "签约日期"))
    risks = review_clauses(clauses)

    now = _now_iso()
    contract_id = _new_id("contract")
    document = {
        "_id": contract_id,
        "title": title,
        "partyA": party_a or "未填写",
        "partyB": party_b or "未填写",
        "signDate": sign_date or "未填写",
        "clauses": clauses,
        "risks": risks,
        "fileName": filename,
        "created_at": now,
        "updated_at": now,
        "patches": [],
    }
    mongo.get_legal_contracts().insert_one(document)
    return _public_contract(document)


def apply_patches(contract_id: str, risk_ids: list[str] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    document = mongo.get_legal_contracts().find_one({"_id": contract_id})
    if document is None:
        raise LegalNotFoundError("合同不存在")

    requested = set(risk_ids or [])
    known_ids = {risk["id"] for risk in document.get("risks", [])}
    unknown = requested - known_ids
    if unknown:
        raise LegalValidationError(f"风险项不存在：{', '.join(sorted(unknown))}")

    clauses = {clause["id"]: clause for clause in document.get("clauses", [])}
    patches: list[dict[str, Any]] = []
    now = _now_iso()
    for risk in document.get("risks", []):
        if risk.get("resolved"):
            continue
        if requested and risk["id"] not in requested:
            continue
        clause = clauses.get(risk["clauseId"])
        if clause is None or not risk.get("suggestion"):
            continue
        before = clause["content"]
        clause["content"] = risk["suggestion"]
        risk["resolved"] = True
        patches.append(
            {
                "risk_id": risk["id"],
                "riskId": risk["id"],
                "clause_id": risk["clauseId"],
                "clauseId": risk["clauseId"],
                "before": before,
                "after": clause["content"],
                "applied_at": now,
                "appliedAt": now,
            }
        )

    if not patches:
        raise LegalValidationError("没有可应用的修订")

    document["updated_at"] = now
    document["patches"] = list(document.get("patches", [])) + patches
    mongo.get_legal_contracts().replace_one({"_id": contract_id}, document)
    return _public_contract(document), patches


def export_contract(contract_id: str) -> tuple[str, str]:
    document = mongo.get_legal_contracts().find_one({"_id": contract_id})
    if document is None:
        raise LegalNotFoundError("合同不存在")
    contract = _public_contract(document)

    docx = Document()
    docx.add_heading(contract["title"], 0)
    for label, key in (("甲方", "partyA"), ("乙方", "partyB"), ("签订日期", "signDate")):
        docx.add_paragraph(f"{label}：{contract.get(key, '')}")
    docx.add_paragraph("")
    for clause in contract.get("clauses", []):
        docx.add_heading(clause["title"], level=2)
        docx.add_paragraph(clause["content"])

    docx.add_page_break()
    docx.add_heading("审查意见", level=1)
    risks = contract.get("risks", [])
    if not risks:
        docx.add_paragraph("未发现需要提示的合同风险。")
    for index, risk in enumerate(risks, start=1):
        level = {"high": "高风险", "medium": "中风险", "low": "低风险"}.get(risk.get("level"), "风险")
        paragraph = docx.add_paragraph(style="List Bullet")
        paragraph.add_run(f"{index}. [{level}] {risk.get('title', '')}\n").bold = True
        paragraph.add_run(f"条款：{risk.get('clauseTitle', '')}\n")
        paragraph.add_run(f"问题：{risk.get('reason', '')}\n")
        paragraph.add_run(f"修订建议：{risk.get('suggestion', '')}\n")
        paragraph.add_run(f"状态：{'已采纳' if risk.get('resolved') else '待确认'}")

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    export_name = _safe_download_name(contract["title"])
    path = EXPORT_DIR / f"{contract_id}.docx"
    docx.save(path)
    now = _now_iso()
    mongo.get_legal_contracts().update_one(
        {"_id": contract_id},
        {"$set": {"export_path": str(path), "export_name": export_name, "updated_at": now}},
    )
    return str(path), export_name


def download_path(contract_id: str) -> tuple[str, str]:
    document = mongo.get_legal_contracts().find_one({"_id": contract_id})
    if document is None:
        raise LegalNotFoundError("合同不存在")
    path = document.get("export_path")
    if not path or not os.path.exists(path):
        raise LegalNotFoundError("导出文件不存在，请先导出")
    return str(path), str(document.get("export_name") or _safe_download_name(document.get("title", "")))


def _ensure_legal_knowledge_base() -> dict[str, Any]:
    for kb in metadata_store.list_knowledge_bases():
        if kb.get("department_id") == LEGAL_DEPARTMENT_ID and kb.get("name") == LEGAL_KB_NAME:
            return kb
    try:
        return metadata_store.create_knowledge_base(
            LEGAL_KB_NAME, LEGAL_KB_DESCRIPTION, LEGAL_DEPARTMENT_ID
        )
    except ValueError:
        for kb in metadata_store.list_knowledge_bases():
            if kb.get("department_id") == LEGAL_DEPARTMENT_ID and kb.get("name") == LEGAL_KB_NAME:
                return kb
        raise


async def ingest_knowledge(file: UploadFile) -> dict[str, Any]:
    kb = _ensure_legal_knowledge_base()
    result = await process_upload(
        file,
        department_id=LEGAL_DEPARTMENT_ID,
        knowledge_base_id=str(kb["id"]),
        knowledge_base_name=str(kb["name"]),
    )
    if result.status != "success":
        raise LegalValidationError(result.message or "法规文档入库失败")
    return {
        "fileName": result.file_name,
        "status": result.status,
        "message": result.message,
        "chunks": result.chunks,
        "docId": result.doc_id,
        "knowledgeBaseId": str(kb["id"]),
    }
