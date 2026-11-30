"""应用配置：所有字段从项目根目录的 .env 读取。

约定：
- 本文件只保留字段声明、类型和派生属性，不再写死地址、账号、密码或密钥；
- `.env` 是唯一运行配置，`.env.example` 提供同名的占位模板；
- 字段名与 .env 中的大写键一一对应（pydantic-settings 不区分大小写）。
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# app/core/config.py -> 项目根目录
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """从 .env 加载的环境配置；所有字段均为必填。"""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ===== 应用 =====
    app_name: str
    app_version: str
    app_env: str
    debug: bool

    # ===== 服务 =====
    host: str
    port: int
    api_prefix: str

    # CORS：逗号分隔的允许来源
    cors_origins: str

    # ===== 认证 =====
    secret_key: str
    jwt_algorithm: str
    access_token_expire_minutes: int
    # 刷新令牌有效期（天）；刷新后旧令牌立即轮换失效
    refresh_token_expire_days: int = 7

    # ===== MongoDB（用户/会话/工单/审计/评测/法务）=====
    mongodb_uri: str
    mongodb_db: str
    mongodb_users_collection: str

    # ===== PostgreSQL（知识库/文档/切片元数据）=====
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    # ===== 文件上传与对象存储 =====
    max_upload_size_mb: int
    upload_dir: str
    object_storage: str
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str
    minio_secure: bool

    # ===== 文档解析 =====
    mineru_enabled: bool
    mineru_command: str
    mineru_timeout_seconds: int

    # ===== 向量检索 =====
    embedding_model: str
    embedding_model_path: str
    embedding_device: str
    embedding_dim: int
    embedding_batch_size: int

    milvus_uri: str
    milvus_token: str
    milvus_collection: str
    milvus_metric_type: str
    milvus_index_type: str
    vector_index_enabled: bool

    # ===== 混合检索 / 精排 =====
    retrieval_dense_top_k: int
    retrieval_lexical_top_k: int
    retrieval_rrf_k: int
    rerank_enabled: bool
    rerank_top_n: int
    dashscope_api_key: str
    dashscope_rerank_model: str

    # ===== RAG 问答 / OpenAI 兼容 LLM =====
    openai_api_key: str
    openai_base_url: str
    dllm_model: str
    qllm_model: str
    dllm_api_key: str
    dllm_base_url: str
    qllm_api_key: str
    qllm_base_url: str
    grade_model: str = "deepseek-flash"
    grade_api_key: str = ""
    grade_base_url: str = ""
    grade_reasoning_effort: str = "none"
    llm_temperature: float
    llm_timeout_seconds: float
    dllm_cost_per_1k: float
    qllm_cost_per_1k: float

    rag_top_k: int
    rag_max_rewrites: int
    rag_complexity_threshold: float
    rag_context_max_chars: int

    # ===== 流式问答缓存 =====
    redis_url: str
    chart_cache_enabled: bool
    chart_cache_ttl_seconds: int
    chart_cache_prefix: str
    semantic_cache_enabled: bool = True
    semantic_cache_threshold: float = 0.86
    semantic_cache_max_entries: int = 200
    semantic_cache_prefix: str = "wukong:semantic:"

    # ===== Elasticsearch BM25 / 精排 / token 预算 / 增量索引队列 =====
    es_enabled: bool
    es_url: str
    es_index: str
    es_username: str
    es_password: str
    rerank_provider: str
    bge_reranker_model_path: str
    bge_reranker_max_length: int
    rag_context_max_tokens: int
    context_tokenizer: str
    index_queue_enabled: bool
    index_queue_name: str
    index_queue_timeout_seconds: int

    @property
    def cors_origin_list(self) -> list[str]:
        """把逗号分隔的 CORS 来源拆成列表，并去掉空项。"""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def postgres_dsn(self) -> str:
        """生成 PostgreSQL 连接字符串。"""
        return (
            f"host={self.postgres_host} port={self.postgres_port} "
            f"dbname={self.postgres_db} user={self.postgres_user} "
            f"password={self.postgres_password}"
        )

    @property
    def max_upload_bytes(self) -> int:
        """把上传大小限制从 MB 换算成字节。"""
        return max(1, self.max_upload_size_mb) * 1024 * 1024

    @property
    def upload_root(self) -> Path:
        """返回上传根目录；相对路径按项目根目录解析。"""
        path = Path(self.upload_dir)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def embedding_model_location(self) -> str:
        """优先使用本地 embedding 目录；否则回退到配置的模型名。"""
        if not self.embedding_model_path:
            return self.embedding_model
        path = Path(self.embedding_model_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        return str(path) if path.exists() else self.embedding_model


settings = Settings()
