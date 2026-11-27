"""清空评测集与评测运行记录。

只删除 MongoDB 的 eval_sets / eval_runs，不影响知识库、文档、会话和其他演示数据。
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.datas.mongo import get_eval_runs, get_eval_sets  # noqa: E402


def main() -> None:
    for name, collection in (
        ("eval_sets", get_eval_sets()),
        ("eval_runs", get_eval_runs()),
    ):
        deleted = collection.delete_many({}).deleted_count
        print(f"{name}: 删除 {deleted} 条")


if __name__ == "__main__":
    main()
