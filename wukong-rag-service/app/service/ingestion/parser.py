"""文档解析器：MinerU 可选，内置 PDF/DOCX/Excel/文本解析。"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import settings

from app.service.ingestion.common import (
    ALLOWED_EXTENSIONS,
    DocumentParseError,
    ParsedDocument,
)

logger = logging.getLogger(__name__)


def parse_document(path: str | Path, ext: str) -> ParsedDocument:
    """解析文档，返回纯文本/Markdown 与页数。"""

    file_path = Path(path)
    extension = ext.lower().lstrip(".")
    if extension not in ALLOWED_EXTENSIONS:
        raise DocumentParseError(f"不支持的文件类型：{extension or '无扩展名'}")

    if settings.mineru_enabled and extension in {"pdf", "docx"}:
        parsed = _parse_with_mineru(file_path)
        if parsed is not None:
            return parsed

    if extension == "pdf":
        return _parse_pdf(file_path)
    if extension == "docx":
        return _parse_docx(file_path)
    if extension == "xlsx":
        return _parse_xlsx(file_path)
    if extension == "xls":
        return _parse_xls(file_path)
    return _parse_text(file_path)


def _parse_with_mineru(path: Path) -> ParsedDocument | None:
    """尝试调用 MinerU CLI；未安装或失败时返回 None 并回退。"""

    executable = shutil.which(settings.mineru_command)
    if not executable:
        logger.warning(
            "MINERU_ENABLED=true，但未找到 MinerU 命令 %r，回退到内置解析器",
            settings.mineru_command,
        )
        return None

    output_dir = Path(tempfile.mkdtemp(prefix="mineru-"))
    try:
        command = [executable, "-p", str(path), "-o", str(output_dir)]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=settings.mineru_timeout_seconds,
            check=False,
        )
        if completed.returncode != 0:
            logger.warning("MinerU 退出码 %s：%s", completed.returncode, completed.stderr[-800:])
            return None

        markdown_files = sorted(output_dir.rglob("*.md"), key=lambda item: item.stat().st_size)
        if not markdown_files:
            logger.warning("MinerU 未生成 Markdown 文件")
            return None
        text = markdown_files[-1].read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            return None
        return ParsedDocument(
            text=text,
            pages=_pdf_page_count(path) or 1,
            parser="mineru",
            metadata={"mineru_output": str(markdown_files[-1].name)},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("MinerU 调用失败：%s", exc)
        return None
    finally:
        shutil.rmtree(output_dir, ignore_errors=True)


def _pdf_page_count(path: Path) -> int:
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001 - 页数只是展示信息
        return 0


def _parse_pdf(path: Path) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise DocumentParseError("缺少 pypdf 依赖，无法解析 PDF") from exc

    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"PDF 打开失败：{exc}") from exc

    parts: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("PDF 第 %s 页解析失败：%s", index, exc)
            text = ""
        if text:
            parts.append(f"# 第 {index} 页\n{text}")

    if not parts:
        raise DocumentParseError("PDF 未提取到文本，可能是扫描件，请安装 MinerU/OCR 后重试")
    return ParsedDocument(
        text="\n\n".join(parts),
        pages=len(reader.pages),
        parser="pypdf",
    )


def _parse_docx(path: Path) -> ParsedDocument:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise DocumentParseError("缺少 python-docx 依赖，无法解析 DOCX") from exc

    try:
        document = Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"DOCX 打开失败：{exc}") from exc

    blocks: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name or "").lower()
        if "heading 1" in style or "title" in style or "标题 1" in style:
            blocks.append(f"# {text}")
        elif "heading 2" in style or "标题 2" in style:
            blocks.append(f"## {text}")
        elif "heading 3" in style or "标题 3" in style:
            blocks.append(f"### {text}")
        else:
            blocks.append(text)

    for index, table in enumerate(document.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            blocks.append(f"## 表格 {index}\n" + "\n".join(rows))

    text = "\n\n".join(blocks).strip()
    if not text:
        raise DocumentParseError("DOCX 未提取到文本")
    return ParsedDocument(text=text, pages=1, parser="python-docx")


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_xlsx(path: Path) -> ParsedDocument:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise DocumentParseError("缺少 openpyxl 依赖，无法解析 XLSX") from exc

    try:
        workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"XLSX 打开失败：{exc}") from exc

    blocks: list[str] = []
    sheet_count = 0
    try:
        for sheet in workbook.worksheets:
            lines = [f"## {sheet.title}"]
            row_count = 0
            for row in sheet.iter_rows(values_only=True):
                values = [_cell_text(value) for value in row]
                if any(values):
                    lines.append("\t".join(values).rstrip())
                    row_count += 1
            if row_count:
                blocks.append("\n".join(lines))
                sheet_count += 1
    finally:
        workbook.close()

    if not blocks:
        raise DocumentParseError("XLSX 没有可提取的内容")
    return ParsedDocument(text="\n\n".join(blocks), pages=max(1, sheet_count), parser="openpyxl")


def _parse_xls(path: Path) -> ParsedDocument:
    try:
        import xlrd
    except ImportError as exc:  # pragma: no cover
        raise DocumentParseError("缺少 xlrd 依赖，无法解析 XLS") from exc

    try:
        workbook = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"XLS 打开失败：{exc}") from exc

    blocks: list[str] = []
    sheet_count = 0
    try:
        for sheet in workbook.sheets():
            lines = [f"## {sheet.name}"]
            row_count = 0
            for row_index in range(sheet.nrows):
                values = [_cell_text(sheet.cell_value(row_index, col)) for col in range(sheet.ncols)]
                if any(values):
                    lines.append("\t".join(values).rstrip())
                    row_count += 1
            if row_count:
                blocks.append("\n".join(lines))
                sheet_count += 1
    finally:
        workbook.release_resources()

    if not blocks:
        raise DocumentParseError("XLS 没有可提取的内容")
    return ParsedDocument(text="\n\n".join(blocks), pages=max(1, sheet_count), parser="xlrd")


def _parse_text(path: Path) -> ParsedDocument:
    raw = path.read_bytes()
    encodings = ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1")
    text = ""
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    text = text.replace("\x00", "").strip()
    if not text:
        raise DocumentParseError("文本文件没有内容")
    pages = max(1, text.count("\f") + (1 if "\f" not in text else 0))
    return ParsedDocument(text=text, pages=pages, parser="text")


