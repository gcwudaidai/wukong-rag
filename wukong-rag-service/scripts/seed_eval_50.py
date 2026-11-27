"""重建 4 个评测集，每个 50 题，不创建任何运行记录。

题目来自演示文档事实模板，供后续手工/页面触发评测。
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from enrich_demo_300 import CS_FACTS, MEETING_FACTS, PRODUCT_FACTS  # noqa: E402
from seed_eval_200 import DOC_FACTS  # noqa: E402

BASE = "http://localhost:8000/api"
PASSWORD = "Demo123456"
PREFIXES = [
    "",
    "请回答：",
    "根据知识库，",
    "我想了解，",
    "麻烦说明：",
    "请确认：",
    "在制度中，",
    "另外，",
    "补充问一下：",
    "最后确认：",
]
TARGET = 50


def login() -> dict[str, str]:
    response = requests.post(
        f"{BASE}/auth/login",
        json={"username": "demo_admin", "password": PASSWORD},
        timeout=30,
    )
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def list_sets(headers: dict[str, str]) -> list[dict]:
    response = requests.get(f"{BASE}/eval/sets", headers=headers, timeout=30)
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, list) else data.get("items", [])


def create_set(headers: dict[str, str], name: str, description: str) -> dict:
    existing = next((item for item in list_sets(headers) if item["name"] == name), None)
    if existing:
        print(f"reuse {name}: {existing['id']}")
        return existing
    response = requests.post(
        f"{BASE}/eval/sets",
        headers=headers | {"Content-Type": "application/json"},
        json={"name": name, "description": description},
        timeout=30,
    )
    response.raise_for_status()
    created = response.json()
    print(f"created {name}: {created['id']}")
    return created


def fill_set(headers: dict[str, str], dataset: dict, facts: list[tuple[str, str]]) -> None:
    cases = list(dataset.get("cases") or [])
    existing = {case["question"] for case in cases}
    index = 0
    while len(cases) < TARGET and index < len(facts) * len(PREFIXES):
        question, expected = facts[index % len(facts)]
        prefix = PREFIXES[(index // len(facts)) % len(PREFIXES)]
        index += 1
        text = f"{prefix}{question}"
        if len(cases) >= len(facts) * len(PREFIXES):
            text = f"{question}（第{len(cases) + 1}题）"
        if text in existing:
            continue
        response = requests.post(
            f"{BASE}/eval/sets/{dataset['id']}/cases",
            headers=headers | {"Content-Type": "application/json"},
            json={"question": text, "expected": expected},
            timeout=30,
        )
        response.raise_for_status()
        existing.add(text)
        cases.append(response.json())
    print(f"{dataset['name']}: {len(cases)} cases")


def main() -> None:
    headers = login()
    comprehensive_facts = [
        (question, expected)
        for _, facts in DOC_FACTS
        for question, expected in facts
    ]
    definitions = [
        (
            "综合知识库评测_50题",
            "覆盖产品、部署、客服、会议、人事、法务等 8 篇演示文档的 50 题综合评测",
            comprehensive_facts,
        ),
        ("产品问答评测", "产品资料与部署方式，50 题", PRODUCT_FACTS),
        ("客服FAQ评测", "售后、退款与常见问题，50 题", CS_FACTS),
        ("会议", "会议纪要与行动项，50 题", MEETING_FACTS),
    ]
    for name, description, facts in definitions:
        dataset = create_set(headers, name, description)
        fill_set(headers, dataset, facts)
    print("DONE")


if __name__ == "__main__":
    main()
