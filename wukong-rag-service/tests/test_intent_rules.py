from app.intent.rules import match_rules, normalize_text


def test_complaint_has_priority_over_refund():
    result = match_rules("我要投诉，退款一直不到账")
    assert result is not None
    assert result.intent == "complaint"
    assert result.confidence >= 0.95


def test_order_strong_signal():
    result = match_rules("我的订单到哪了？")
    assert result is not None
    assert result.intent == "order_query"


def test_generic_question_does_not_short_circuit():
    assert match_rules("请问这个怎么处理") is None


def test_conflicting_strong_signals_do_not_guess():
    assert match_rules("我的订单状态和退款进度") is None


def test_weak_signal_does_not_short_circuit():
    assert match_rules("这个功能怎么用") is None


def test_negative_complaint_is_not_short_circuited():
    result = match_rules("我不是投诉，只想问产品功能")
    assert result is not None
    assert result.intent == "product_consult"


def test_normalization_fullwidth_and_case():
    assert normalize_text("  ＨＥＬＬＯ　你好  ") == "hello 你好"
