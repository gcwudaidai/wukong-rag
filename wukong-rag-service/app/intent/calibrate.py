"""在 calibration split 上校准 L3 阈值。

用法：
    python -m app.intent.calibrate
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

from app.intent.classifier import IntentModelError, get_classifier, reset_classifier
from app.intent.config import IntentConfig
from app.intent.dataset import load_rows, stratified_split
from app.intent.models import IntentPrediction
from app.intent.rules import match_rules


def _l2_predictions(rows: list[dict], config: IntentConfig) -> list[IntentPrediction]:
    classifier = get_classifier(config)
    out: list[IntentPrediction] = []
    for index, row in enumerate(rows, 1):
        started = time.perf_counter()
        l1 = match_rules(row["question"], min_confidence=config.l1_min_confidence)
        if l1 is not None:
            l1.latency_ms = (time.perf_counter() - started) * 1000
            out.append(l1)
        else:
            prediction = classifier.predict(row["question"])
            out.append(prediction)
        if index % 10 == 0 or index == len(rows):
            print(f"calibration inference {index}/{len(rows)}", flush=True)
    return out


def _decide(prediction: IntentPrediction, high: float, low: float, margin: float) -> str:
    if prediction.source == "l1":
        return "execute"
    top_margin = 0.0
    if len(prediction.top2) >= 2:
        top_margin = prediction.top2[0][1] - prediction.top2[1][1]
    if prediction.confidence >= high and top_margin >= margin:
        return "execute"
    if prediction.confidence >= low:
        return "clarify"
    return "handoff"


def main() -> None:
    config = replace(IntentConfig.from_env(), enabled=True)
    rows = load_rows()
    calibration, _ = stratified_split(rows)
    predictions = _l2_predictions(calibration, config)

    best = None
    for high_int in range(50, 100):
        for low_int in range(30, 96):
            high = high_int / 100
            low = low_int / 100
            if low >= high:
                continue
            for margin in (0.0, 0.02, 0.05, 0.1, 0.15):
                execute = clarify = handoff = wrong = 0
                for row, prediction in zip(calibration, predictions):
                    action = _decide(prediction, high, low, margin)
                    if action == "execute":
                        execute += 1
                        if prediction.intent != row["intent"]:
                            wrong += 1
                    elif action == "clarify":
                        clarify += 1
                    else:
                        handoff += 1
                wrong_rate = wrong / max(1, len(calibration))
                if wrong_rate > 0.03:
                    continue
                candidate = (execute, -wrong, high, low, margin, clarify, handoff)
                if best is None or candidate > best:
                    best = candidate

    if best is None:
        raise SystemExit("没有找到满足误执行率 <3% 的阈值组合")

    execute, neg_wrong, high, low, margin, clarify, handoff = best
    result = {
        "high_threshold": high,
        "low_threshold": low,
        "min_margin": margin,
        "calibration": {
            "total": len(calibration),
            "execute": execute,
            "clarify": clarify,
            "handoff": handoff,
            "wrong_execute": -neg_wrong,
            "wrong_execute_rate": round((-neg_wrong) / len(calibration), 6),
            "l1_coverage": round(
                sum(1 for p in predictions if p.source == "l1") / len(calibration), 6
            ),
            "l2_calls": sum(1 for p in predictions if p.source == "l2"),
        },
    }
    config.thresholds_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    reset_classifier()


if __name__ == "__main__":
    main()
