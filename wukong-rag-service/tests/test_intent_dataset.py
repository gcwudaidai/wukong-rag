from collections import Counter

from app.intent.dataset import load_rows, stratified_split
from app.intent.models import INTENT_IDS


def test_regression_set_is_balanced_and_large_enough():
    rows = load_rows()
    assert len(rows) >= 300
    counts = Counter(row["intent"] for row in rows)
    assert set(counts) == set(INTENT_IDS)
    assert max(counts.values()) - min(counts.values()) <= 2


def test_split_is_stratified_and_disjoint():
    rows = load_rows()
    calibration, holdout = stratified_split(rows)
    assert len(calibration) + len(holdout) == len(rows)
    assert not ({r["id"] for r in calibration} & {r["id"] for r in holdout})
    assert {r["intent"] for r in calibration} == set(INTENT_IDS)
    assert {r["intent"] for r in holdout} == set(INTENT_IDS)
