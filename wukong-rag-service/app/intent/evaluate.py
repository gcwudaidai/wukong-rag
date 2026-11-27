"""在固定 holdout 上评测 L1+L2+L3，输出真实指标与延迟。

用法：
    python -m app.intent.evaluate
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import replace
from pathlib import Path

from app.intent.classifier import get_classifier, reset_classifier
from app.intent.config import IntentConfig
from app.intent.dataset import load_rows, stratified_split
from app.intent.models import INTENT_BY_ID, INTENT_IDS, IntentPrediction
from app.intent.rules import match_rules

OUT_PATH = Path(__file__).with_name("eval_results.json")


def _decide(prediction: IntentPrediction, config: IntentConfig) -> str:
    if prediction.source == "l1":
        return "execute"
    margin = 0.0
    if len(prediction.top2) >= 2:
        margin = prediction.top2[0][1] - prediction.top2[1][1]
    if prediction.confidence >= config.high_threshold and margin >= config.min_margin:
        return "execute"
    if prediction.confidence >= config.low_threshold:
        return "clarify"
    return "handoff"


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return round(ordered[index], 3)


def main() -> None:
    config = replace(IntentConfig.from_env(), enabled=True)
    rows = load_rows()
    _, holdout = stratified_split(rows)
    classifier = get_classifier(config)

    records = []
    for index, row in enumerate(holdout, 1):
        started = time.perf_counter()
        l1_started = time.perf_counter()
        prediction = match_rules(row["question"], min_confidence=config.l1_min_confidence)
        l1_ms = (time.perf_counter() - l1_started) * 1000
        if prediction is None:
            prediction = classifier.predict(row["question"])
        action = _decide(prediction, config)
        records.append(
            {
                "row": row,
                "prediction": prediction,
                "action": action,
                "l1_ms": l1_ms,
                "total_ms": (time.perf_counter() - started) * 1000,
            }
        )
        if index % 10 == 0 or index == len(holdout):
            print(f"holdout {index}/{len(holdout)}", flush=True)

    total = len(records)
    execute = [r for r in records if r["action"] == "execute"]
    clarify = [r for r in records if r["action"] == "clarify"]
    handoff = [r for r in records if r["action"] == "handoff"]
    wrong_execute = [r for r in execute if r["prediction"].intent != r["row"]["intent"]]
    l1_records = [r for r in records if r["prediction"].source == "l1"]
    l2_records = [r for r in records if r["prediction"].source == "l2"]

    confusion = {
        label: {pred: 0 for pred in INTENT_IDS + ("none",)}
        for label in INTENT_IDS
    }
    for record in records:
        true_intent = record["row"]["intent"]
        pred = record["prediction"].intent
        confusion[true_intent][pred if pred in INTENT_IDS else "none"] += 1

    per_class = {}
    for label in INTENT_IDS:
        tp = sum(
            1
            for r in records
            if r["row"]["intent"] == label and r["prediction"].intent == label
        )
        fp = sum(
            1
            for r in records
            if r["row"]["intent"] != label and r["prediction"].intent == label
        )
        fn = sum(
            1
            for r in records
            if r["row"]["intent"] == label and r["prediction"].intent != label
        )
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {
            "name": INTENT_BY_ID[label].name,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": sum(1 for r in records if r["row"]["intent"] == label),
        }

    l1_latency = [r["l1_ms"] for r in records]
    l2_latency = [r["prediction"].latency_ms for r in l2_records]
    total_latency = [r["total_ms"] for r in records]
    result = {
        "thresholds": {
            "high_threshold": config.high_threshold,
            "low_threshold": config.low_threshold,
            "min_margin": config.min_margin,
            "l1_min_confidence": config.l1_min_confidence,
        },
        "metrics": {
            "total": total,
            "execute": len(execute),
            "clarify": len(clarify),
            "handoff": len(handoff),
            "wrong_execute": len(wrong_execute),
            "wrong_execute_rate": round(len(wrong_execute) / total, 6),
            "execute_coverage": round(len(execute) / total, 6),
            "clarify_rate": round(len(clarify) / total, 6),
            "handoff_rate": round(len(handoff) / total, 6),
            "l1_coverage": round(len(l1_records) / total, 6),
            "l2_calls": len(l2_records),
            "l2_call_rate": round(len(l2_records) / total, 6),
        },
        "per_class": per_class,
        "confusion": confusion,
        "latency_ms": {
            "l1_p50": _percentile(l1_latency, 50),
            "l1_p95": _percentile(l1_latency, 95),
            "l1_p99": _percentile(l1_latency, 99),
            "l2_p50": _percentile(l2_latency, 50),
            "l2_p95": _percentile(l2_latency, 95),
            "l2_p99": _percentile(l2_latency, 99),
            "end_to_end_p50": _percentile(total_latency, 50),
            "end_to_end_p95": _percentile(total_latency, 95),
            "end_to_end_p99": _percentile(total_latency, 99),
        },
        "errors": [
            {
                "question": r["row"]["question"],
                "expected": r["row"]["intent"],
                "predicted": r["prediction"].intent,
                "action": r["action"],
                "confidence": round(r["prediction"].confidence, 6),
            }
            for r in wrong_execute
        ],
    }
    OUT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: result[k] for k in ("metrics", "latency_ms")}, ensure_ascii=False, indent=2))
    reset_classifier()


if __name__ == "__main__":
    main()
