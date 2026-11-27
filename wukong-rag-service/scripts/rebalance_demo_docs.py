"""把演示知识库的每篇文档调整为 6-12 个切片，并适当放大正文。

做法：保留原正文前部，补充操作细则附录，删除旧文档后重新上传，
使每篇文档按现有自适应切片参数落在 6-12 片。
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE = ROOT / "demo_data" / "source"
BASE = "http://localhost:5173/api"
PASSWORD = "Demo123456"

from app.service.ingestion.chunking import chunk_document  # noqa: E402


def read_source(name: str) -> str:
    path = SOURCE / name
    if not path.exists():
        return ""
    if path.suffix.lower() == ".docx":
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    return path.read_text(encoding="utf-8")


def appendix(title: str, kb: str) -> str:
    sections = [
        ("一、适用范围", f"本附录适用于{kb}相关的日常操作、培训和检查，{title}中的标准与流程应优先执行。"),
        ("二、角色与职责", "业务发起人负责提出需求并确认结果，执行人负责按流程操作，复核人负责检查完整性和合规性，负责人负责异常升级。"),
        ("三、标准操作流程", "先确认目标和范围，再核对输入材料；执行过程中记录关键节点，完成后由复核人检查并归档。"),
        ("四、输入材料检查", "检查文件名称、版本、日期、部门、密级和适用范围，缺项时退回补充，不得使用过期版本。"),
        ("五、操作规范", "所有操作必须留痕；不得跳过审批；涉及客户信息、合同金额和权限变更的，必须二次确认。"),
        ("六、异常处理", "发现数据不一致、权限异常或流程超时，先停止后续操作，记录现象并通知负责人，按升级路径处理。"),
        ("七、质量检查", "按完整性、准确性、及时性、可追溯性四项检查；发现问题记录整改人和完成时间。"),
        ("八、常见问题", "材料缺失时先补材料；系统报错时保留截图和请求编号；跨部门事项由发起人协调并抄送负责人。"),
        ("九、记录与归档", "操作记录、审批记录、检查结果和交付物统一归档，保存期限按公司制度执行。"),
        ("十、版本与变更", "制度变更需更新版本号、生效日期和变更说明；旧版本保留只读，避免误用。"),
    ]
    lines = [f"附录：{title}详细操作细则与检查清单", ""]
    for head, body in sections:
        lines += [head, body, ""]
    lines += ["附：执行检查清单"]
    checks = [
        "目标、范围和责任人均已确认",
        "输入材料版本和密级正确",
        "关键操作已记录操作人和时间",
        "异常已按升级路径处理",
        "客户信息已脱敏",
        "审批记录完整",
        "输出结果已复核",
        "相关文档已归档",
        "后续行动项有责任人和截止时间",
        "版本和变更说明已更新",
    ]
    for i, item in enumerate(checks, 1):
        lines.append(f"{i}. {item}。")
    lines += ["", "附：常见问答"]
    qa = [
        ("材料不齐怎么办？", "一次性列出缺项，退回补充，补齐后重新提交。"),
        ("遇到系统异常怎么办？", "保留错误信息和请求编号，联系系统负责人，不重复提交。"),
        ("跨部门协作怎么处理？", "由业务发起人牵头，明确接口人和完成时间。"),
        ("历史版本还能用吗？", "只读保留，不再作为执行依据。"),
        ("需要谁审批？", "按金额、密级和影响范围确定审批层级。"),
    ]
    for i, (q, a) in enumerate(qa, 1):
        lines += [f"{i}. 问：{q}", f"   答：{a}"]
    return "\n".join(lines)


def count_chunks(text: str, name: str, ext: str) -> int:
    return len(
        chunk_document(
            text,
            doc_id="tmp",
            file_name=name,
            ext=ext,
            department_id="dept_wukong",
            security_level="internal",
        ).chunks
    )


def build_content(name: str, kb: str, base: str) -> str:
    ext = Path(name).suffix.lower().lstrip(".")
    # 超长文档保留前部核心内容；演示数据不追求保留 37KB 全文
    if len(base) > 6000:
        base = base[:5500].rstrip() + "\n\n（后文为演示数据省略）"
    content = base.strip()
    app = appendix(Path(name).stem, kb)
    content = (content + "\n\n" + app).strip()
    for _ in range(8):
        n = count_chunks(content, name, ext)
        if 6 <= n <= 12:
            return content
        if n < 6:
            content += "\n\n" + app
        else:
            # 超长时从尾部裁剪，保留开头事实与标题
            content = content[: int(len(content) * 0.88)].rstrip()
    raise RuntimeError(f"{name} 无法调整为 6-12 片（当前 {count_chunks(content, name, ext)}）")


def main() -> None:
    from app.datas.metadata_store import metadata_store

    r = requests.post(f"{BASE}/auth/login", json={"username": "demo_admin", "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    docs = metadata_store.list_documents()
    for d in docs:
        name = d["name"]
        ext = Path(name).suffix.lower().lstrip(".")
        base = read_source(name)
        if not base.strip():
            print(f"skip empty {name}")
            continue
        content = build_content(name, d.get("knowledge_base_name") or "", base)
        path = SOURCE / name
        if ext == "docx":
            document = Document()
            for line in content.splitlines():
                document.add_paragraph(line)
            document.save(path)
        else:
            path.write_text(content, encoding="utf-8")
        # 删除旧文档（同时清理 PG/ES/Milvus）
        rr = requests.delete(f"{BASE}/files/{d['id']}", headers=headers, timeout=60)
        if rr.status_code not in (204, 404):
            rr.raise_for_status()
        with path.open("rb") as fh:
            rr = requests.post(
                f"{BASE}/upload",
                headers=headers,
                data={
                    "knowledge_base": d["knowledge_base_id"],
                    "security_level": d["security_level"],
                    "department_id": d["department_id"],
                },
                files={"files": (name, fh, "application/octet-stream")},
                timeout=300,
            )
        rr.raise_for_status()
        print(f"{name}: {len(content.encode('utf-8'))} bytes, chunks={count_chunks(content, name, ext)}")
    print("DONE")


if __name__ == "__main__":
    main()
