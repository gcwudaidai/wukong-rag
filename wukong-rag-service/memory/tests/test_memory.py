from __future__ import annotations

from app import memory
from app.config import settings


def test_short_term_uses_recent_window(isolated_db, monkeypatch):
    monkeypatch.setattr(settings, "short_term_messages", 4)
    session = memory.create_session("local", "窗口测试")
    for index in range(15):
        memory.add_message(session["id"], "user", f"message-{index}")

    recent = memory.short_term_messages(session["id"])
    assert [item["content"] for item in recent] == [
        "message-11",
        "message-12",
        "message-13",
        "message-14",
    ]


def test_long_term_add_search_and_dedupe(isolated_db, fake_vectors):
    coffee, created = memory.add_memory("local", "用户喜欢喝美式咖啡", importance=0.8)
    assert created is True

    duplicate, created_again = memory.add_memory("local", "用户喜欢喝美式咖啡", importance=0.9)
    assert created_again is False
    assert duplicate["id"] == coffee["id"]
    assert duplicate["importance"] == 0.9

    memory.add_memory("local", "用户住在上海", importance=0.6)
    memory.add_memory("local", "用户是程序员", importance=0.7)

    hits = memory.search_memories("local", "咖啡")
    assert hits
    assert hits[0]["id"] == coffee["id"]
    assert hits[0]["content"].startswith("用户喜欢")
    assert hits[0]["score"] >= settings.memory_min_score


def test_delete_memory(isolated_db, fake_vectors):
    item, _ = memory.add_memory("local", "用户住在上海")
    assert memory.delete_memory("local", item["id"]) is True
    assert memory.delete_memory("local", item["id"]) is False


def test_stats(isolated_db, fake_vectors):
    session = memory.create_session("local")
    memory.add_message(session["id"], "user", "你好")
    memory.add_memory("local", "用户喜欢咖啡")
    result = memory.stats("local")
    assert result == {"sessions": 1, "messages": 1, "memories": 1}
