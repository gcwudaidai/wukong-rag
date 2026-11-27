"""检查停止评测 API：启动一个 50 题评测，等待数秒后停止并轮询状态。"""
from __future__ import annotations

import sys
import time

import requests

BASE = "http://localhost:8000/api"


def login() -> dict[str, str]:
    response = requests.post(
        f"{BASE}/auth/login",
        json={"username": "demo_admin", "password": "Demo123456"},
        timeout=10,
    )
    response.raise_for_status()
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def main() -> int:
    headers = login()
    sets = requests.get(f"{BASE}/eval/sets", headers=headers, timeout=10).json()
    target = next(item for item in sets if len(item.get("cases") or []) == 50)
    print("target", target["id"], target["name"], len(target["cases"]))

    created = requests.post(
        f"{BASE}/eval/sets/{target['id']}/runs", headers=headers, timeout=10
    )
    print("start", created.status_code)
    created.raise_for_status()
    run = created.json()
    print("run", run["id"], run["status"], run["total"], run.get("processed"))
    time.sleep(3)

    stopped = requests.post(
        f"{BASE}/eval/runs/{run['id']}/stop", headers=headers, timeout=10
    )
    print("stop", stopped.status_code, stopped.text[:500])

    for index in range(30):
        time.sleep(1)
        current = requests.get(
            f"{BASE}/eval/runs/{run['id']}", headers=headers, timeout=10
        ).json()
        print(
            index,
            current["status"],
            current.get("processed"),
            current["total"],
            len(current.get("results") or []),
            current.get("error"),
        )
        if current["status"] not in ("running", "stopping"):
            return 0 if current["status"] == "stopped" else 1
    print("timed out waiting for stopped")
    return 1


if __name__ == "__main__":
    sys.exit(main())
