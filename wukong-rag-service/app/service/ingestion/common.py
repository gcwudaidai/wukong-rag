"""文档接入共享的常量、异常与数据结构。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ALLOWED_EXTENSIONS = frozenset({"pdf", "txt", "md", "docx", "xlsx", "xls"})
TABLE_EXTENSIONS = frozenset({"xlsx", "xls"})


class DocumentParseError(RuntimeError):
    """文档无法解析或没有可提取的文本。"""


@dataclass
class ParsedDocument:
    """解析后的文档。"""

    text: str
    pages: int = 1
    parser: str = "builtin"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChunkingParams:
    """自适应切片参数（token 为估算值）。"""

    target_tokens: int
    max_tokens: int
    min_tokens: int
    overlap_tokens: int

    def as_dict(self) -> dict[str, int]:
        return {
            "target_tokens": self.target_tokens,
            "max_tokens": self.max_tokens,
            "min_tokens": self.min_tokens,
            "overlap_tokens": self.overlap_tokens,
        }


@dataclass
class ChunkingResult:
    """一次切片的结果。"""

    chunks: list[dict[str, Any]]
    strategy: str
    params: ChunkingParams
    text_tokens: int
