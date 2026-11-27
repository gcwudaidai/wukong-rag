from __future__ import annotations

import json

from quality.env import QUALITY_ANNOTATIONS
from quality.gate import check


def _rows():
    path = QUALITY_ANNOTATIONS / "qa_500.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_dataset_shape_and_split():
    rows = _rows()
    assert len(rows) == 500
    assert sum(row["split"] == "dev" for row in rows) == 300
    assert sum(row["split"] == "test" for row in rows) == 200
    assert all(row["source"] == "synthetic" for row in rows)
    assert all(row["reviewed"] is False for row in rows)


def test_gold_ids_are_present_and_answerable():
    rows = _rows()
    answerable = [row for row in rows if row["intent"] != "unanswerable"]
    assert len(answerable) == 480
    assert all(row["gold_chunk_ids"] for row in answerable)
    assert all(row["reference_contexts"] for row in answerable)
    assert all(not row["gold_chunk_ids"] for row in rows if row["intent"] == "unanswerable")


def test_six_intents_plus_unanswerable():
    rows = _rows()
    intents = {row["intent"] for row in rows}
    assert intents == {
        "product_consult",
        "order_query",
        "after_sales",
        "refund",
        "complaint",
        "other",
        "unanswerable",
    }
    for intent in ("product_consult", "order_query", "after_sales", "refund", "complaint", "other"):
        assert sum(row["intent"] == intent for row in rows) == 80


def test_gate_detects_regression_and_dataset_change():
    base = {
        "dataset_sha256": "a",
        "n": 10,
        "recall": {"final_recall8": 0.9},
        "ragas": {"faithfulness": 0.9},
    }
    good = {
        "dataset_sha256": "a",
        "n": 10,
        "recall": {"final_recall8": 0.9},
        "ragas": {"faithfulness": 0.9},
    }
    assert check(base, good, 0.02) == []
    bad = {**good, "recall": {"final_recall8": 0.5}}
    assert check(base, bad, 0.02)
    changed = {**good, "dataset_sha256": "b"}
    assert check(base, changed, 0.02)
