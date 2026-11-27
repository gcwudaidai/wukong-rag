import sys
import time
from dataclasses import replace

import pytest

import app.intent.classifier as classifier_module
from app.intent.classifier import IntentModelTimeout, LocalIntentClassifier
from app.intent.config import IntentConfig
from app.intent.models import IntentPrediction
from app.intent.router import classify_intent, route_prediction


def _config(**kwargs) -> IntentConfig:
    base = IntentConfig(
        enabled=True,
        high_threshold=0.8,
        low_threshold=0.5,
        min_margin=0.1,
        model_timeout_ms=1000,
    )
    return replace(base, **kwargs)


def test_l3_execute():
    prediction = IntentPrediction(
        intent="refund", confidence=0.9, top2=[("refund", 0.9), ("order_query", 0.05)], source="l2"
    )
    decision = route_prediction(prediction, config=_config(), elapsed_ms=1)
    assert decision.action == "execute"


def test_l3_clarify():
    prediction = IntentPrediction(
        intent="refund", confidence=0.6, top2=[("refund", 0.6), ("order_query", 0.2)], source="l2"
    )
    decision = route_prediction(prediction, config=_config(), elapsed_ms=1)
    assert decision.action == "clarify"


def test_l3_rejects_invalid_l2_intent():
    prediction = IntentPrediction(
        intent="not_an_intent", confidence=0.99, top2=[("not_an_intent", 0.99)], source="l2"
    )
    decision = route_prediction(prediction, config=_config(), elapsed_ms=1)
    assert decision.action == "handoff"
    assert decision.model_available is False


def test_l3_handoff_for_low_confidence():
    prediction = IntentPrediction(
        intent="refund", confidence=0.2, top2=[("refund", 0.2), ("other", 0.18)], source="l2"
    )
    decision = route_prediction(prediction, config=_config(), elapsed_ms=1)
    assert decision.action == "handoff"


def test_disabled_bypasses_without_model():
    classifier_module.reset_classifier()
    decision = classify_intent("我要退款", IntentConfig(enabled=False))
    assert decision.bypassed is True
    assert decision.source == "disabled"
    assert decision.model_available is False
    assert decision.action == "handoff"
    assert classifier_module._CLASSIFIER is None
    assert "transformers" not in sys.modules


def test_model_missing_becomes_handoff(tmp_path):
    config = _config(model_path=tmp_path / "missing-model")
    decision = classify_intent("请问这个怎么处理", config)
    assert decision.action == "handoff"
    assert decision.model_available is False
    assert "L2 不可用" in decision.reason


def test_model_timeout_is_handled(monkeypatch):
    classifier = LocalIntentClassifier(_config(model_timeout_ms=10))

    def slow_infer(_question):
        time.sleep(0.2)
        raise AssertionError("should time out before this")

    monkeypatch.setattr(classifier, "_infer", slow_infer)
    with pytest.raises(IntentModelTimeout):
        classifier.predict("请问这个怎么处理")
