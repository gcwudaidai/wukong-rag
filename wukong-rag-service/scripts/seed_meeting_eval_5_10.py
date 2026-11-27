"""创建两组会议问答评测集：5 题基础版、10 题专项版。

只创建评测集和题目，不创建运行记录，也不触发评测。
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from enrich_demo_300 import MEETING_FACTS  # noqa: E402

BASE = "http://localhost:8000/api"
PASSWORD = "Demo123456"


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
    existing = {case["question"] for case in dataset.get("cases") or []}
    for question, expected in facts:
        if question in existing:
            continue
        response = requests.post(
            f"{BASE}/eval/sets/{dataset['id']}/cases",
            headers=headers | {"Content-Type": "application/json"},
            json={"question": question, "expected": expected},
            timeout=30,
        )
        response.raise_for_status()
    refreshed = next(item for item in list_sets(headers) if item["id"] == dataset["id"])
    print(f"{refreshed['name']}: {len(refreshed.get('cases') or [])} cases")


def main() -> None:
    headers = login()
    five = create_set(headers, "会议专项评测_5题", "会议纪要基础问答：主持人、记录人、时间、参会人、行动项。")
    fill_set(headers, five, MEETING_FACTS[:5])

    ten = create_set(headers, "会议专项评测_10题", "会议纪要专项问答：冲刺目标、预算、责任人、截止时间与下次例会。")
    fill_set(headers, ten, MEETING_FACTS[5:15])

    print("done; runs are not created")


if __name__ == "__main__":
    main()
