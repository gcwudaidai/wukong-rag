"""把演示评测集收敛为每个 50 题。

只保留每个评测集前 50 题；不创建或修改运行记录。
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.datas.mongo import get_eval_sets  # noqa: E402


def main() -> None:
    collection = get_eval_sets()
    now = datetime.now(timezone.utc)
    for dataset in collection.find({}):
        dataset_id = str(dataset["_id"])
        name = str(dataset.get("name") or "")
        cases = list(dataset.get("cases") or [])
        if len(cases) > 50:
            cases = cases[:50]
            collection.update_one(
                {"_id": dataset_id},
                {"$set": {"cases": cases, "updated_at": now}},
            )
        print(f"{name}: {len(dataset.get('cases') or [])} -> {len(cases)}")


if __name__ == "__main__":
    main()
