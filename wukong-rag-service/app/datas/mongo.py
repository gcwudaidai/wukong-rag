"""MongoDB 连接与认证/会话集合初始化。"""

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.core.config import settings

_client: MongoClient | None = None


def get_client() -> MongoClient:
    """返回全局 MongoClient（线程安全，内部维护连接池）。"""
    global _client
    if _client is None:
        _client = MongoClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
            appname=settings.app_name,
        )
    return _client


def get_db() -> Database:
    """返回业务数据库。"""
    return get_client()[settings.mongodb_db]


def get_users() -> Collection:
    """返回 users 集合。"""
    return get_db()[settings.mongodb_users_collection]


def get_chat_sessions() -> Collection:
    """返回问答会话集合。"""
    return get_db()["chat_sessions"]


def get_chat_messages() -> Collection:
    """返回问答消息集合。"""
    return get_db()["chat_messages"]


def get_orders() -> Collection:
    """返回工单集合。"""
    return get_db()["orders"]


def get_order_events() -> Collection:
    """返回工单事件集合。"""
    return get_db()["order_events"]


def get_audit_logs() -> Collection:
    """返回审计日志集合。"""
    return get_db()["audit_logs"]


def get_eval_sets() -> Collection:
    """返回评测集集合。"""
    return get_db()["eval_sets"]


def get_eval_runs() -> Collection:
    """返回评测运行记录集合。"""
    return get_db()["eval_runs"]


def get_legal_contracts() -> Collection:
    """返回法务合同集合。"""
    return get_db()["legal_contracts"]


def get_observability_events() -> Collection:
    """问答缓存/降级事件，供质量看板聚合。"""
    return get_db()["observability_events"]


def get_refresh_tokens() -> Collection:
    """刷新令牌集合：只保存令牌哈希，不保存明文。"""
    return get_db()["refresh_tokens"]


def init_db() -> None:
    """初始化集合与索引：用户名统一按小写做唯一约束（保留原始大小写展示）。"""
    get_users().create_index(
        "username_lower",
        unique=True,
        name="uniq_username_lower",
    )
    get_chat_sessions().create_index(
        [("user_id", 1), ("updated_at", -1)],
        name="idx_chat_sessions_user_updated",
    )
    get_chat_messages().create_index(
        [("session_id", 1), ("created_at", 1)],
        name="idx_chat_messages_session_created",
    )
    get_orders().create_index("code", unique=True, name="uniq_order_code")
    get_orders().create_index(
        [("status", 1), ("updated_at", -1)],
        name="idx_orders_status_updated",
    )
    get_orders().create_index(
        [("assignee_id", 1), ("updated_at", -1)],
        name="idx_orders_assignee_updated",
    )
    get_order_events().create_index(
        [("order_id", 1), ("created_at", -1)],
        name="idx_order_events_order_created",
    )
    get_audit_logs().create_index(
        [("created_at", -1)],
        name="idx_audit_created",
    )
    get_audit_logs().create_index(
        [("actor", 1), ("created_at", -1)],
        name="idx_audit_actor_created",
    )
    get_eval_sets().create_index(
        "name_key",
        unique=True,
        name="uniq_eval_set_name",
    )
    get_eval_runs().create_index(
        [("dataset_id", 1), ("started_at", -1)],
        name="idx_eval_runs_dataset_started",
    )
    get_legal_contracts().create_index(
        [("updated_at", -1)],
        name="idx_legal_contracts_updated",
    )
    get_observability_events().create_index(
        [("created_at", -1)],
        name="idx_observability_created",
    )
    get_eval_runs().create_index(
        [("started_at", -1)],
        name="idx_eval_runs_started",
    )
    get_refresh_tokens().create_index(
        "expires_at",
        expireAfterSeconds=0,
        name="ttl_refresh_expires",
    )
    get_refresh_tokens().create_index(
        [("user_id", 1), ("created_at", -1)],
        name="idx_refresh_user_created",
    )


def close_db() -> None:
    """关闭 MongoClient，释放连接池。"""
    global _client
    if _client is not None:
        _client.close()
        _client = None
