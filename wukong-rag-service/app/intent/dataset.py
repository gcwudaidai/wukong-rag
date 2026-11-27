"""回归集读取与分层切分。"""

from __future__ import annotations

import json
import random
from pathlib import Path

DATA_PATH = Path(__file__).with_name("data") / "regression.jsonl"


def load_rows(path: Path | None = None) -> list[dict]:
    path = path or DATA_PATH
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def stratified_split(
    rows: list[dict], *, calibration_ratio: float = 0.6, seed: int = 42
) -> tuple[list[dict], list[dict]]:
    by_intent: dict[str, list[dict]] = {}
    for row in rows:
        by_intent.setdefault(row["intent"], []).append(row)
    rng = random.Random(seed)
    calibration: list[dict] = []
    holdout: list[dict] = []
    for intent in sorted(by_intent):
        items = list(by_intent[intent])
        rng.shuffle(items)
        cut = max(1, int(round(len(items) * calibration_ratio)))
        calibration.extend(items[:cut])
        holdout.extend(items[cut:])
    rng.shuffle(calibration)
    rng.shuffle(holdout)
    return calibration, holdout
