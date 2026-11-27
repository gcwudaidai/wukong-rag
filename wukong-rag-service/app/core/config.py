"""搴旂敤閰嶇疆锛氬叏閮ㄥ瓧娈典粠椤圭洰鏍圭洰褰曠殑 .env 璇诲彇銆?

绾﹀畾锛?
- 鏈枃浠跺彧淇濈暀瀛楁澹版槑銆佺被鍨嬪拰娲剧敓灞炴€э紝涓嶅啀鍐欐鍦板潃銆佽处鍙枫€佸瘑鐮佹垨瀵嗛挜锛?
- `.env` 鏄敮涓€杩愯閰嶇疆锛宍.env.example` 鎻愪緵鍚屽悕鐨勫崰浣嶆ā鏉匡紱
- 瀛楁鍚嶄笌 .env 涓殑澶у啓閿竴涓€瀵瑰簲锛坧ydantic-settings 涓嶅尯鍒嗗ぇ灏忓啓锛夈€?
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# app/core/config.py -> 椤圭洰鏍圭洰褰?
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment settings loaded from .env; all fields are required."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ===== 搴旂敤 =====
    app_name: str
    app_version: str
    app_env: str
    debug: bool

    # ===== 鏈嶅姟 =====
    host: str
    port: int
    api_prefix: str

    # CORS锛氶€楀彿鍒嗛殧鐨勫厑璁告潵婧?
    cors_origins: str

    # ===== 璁よ瘉 =====
    secret_key: str
    jwt_algorithm: str
    access_token_expire_minutes: int

    # ===== MongoDB锛堢敤鎴?浼氳瘽/宸ュ崟/瀹¤/璇勬祴/娉曞姟锛?====
    mongodb_uri: str
    mongodb_db: str
    mongodb_users_collection: str

    # ===== PostgreSQL锛堢煡璇嗗簱/鏂囨。/鍒囩墖鍏冩暟鎹級=====
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    # ===== 鏂囦欢涓婁紶涓庡璞″瓨鍌?=====
    max_upload_size_mb: int
    upload_dir: str
    object_storage: str
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str
    minio_secure: bool

    # ===== 鏂囨。瑙ｆ瀽 =====
    mineru_enabled: bool
    mineru_command: str
    mineru_timeout_seconds: int

    # ===== 鍚戦噺妫€绱?=====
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

    # ===== 娣峰悎妫€绱?/ 绮炬帓 =====
    retrieval_dense_top_k: int
    retrieval_lexical_top_k: int
    retrieval_rrf_k: int
    rerank_enabled: bool
    rerank_top_n: int
    dashscope_api_key: str
    dashscope_rerank_model: str

    # ===== RAG 闂瓟 / OpenAI 鍏煎 LLM =====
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

    # ===== 娴佸紡闂瓟缂撳瓨 =====
    redis_url: str
    chart_cache_enabled: bool
    chart_cache_ttl_seconds: int
    chart_cache_prefix: str
    semantic_cache_enabled: bool = True
    semantic_cache_threshold: float = 0.86
    semantic_cache_max_entries: int = 200
    semantic_cache_prefix: str = "wukong:semantic:"

    # ===== Elasticsearch BM25 / 绮炬帓 / token 棰勭畻 / 澧為噺绱㈠紩闃熷垪 =====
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
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def postgres_dsn(self) -> str:
        return (
            f"host={self.postgres_host} port={self.postgres_port} "
            f"dbname={self.postgres_db} user={self.postgres_user} "
            f"password={self.postgres_password}"
        )

    @property
    def max_upload_bytes(self) -> int:
        return max(1, self.max_upload_size_mb) * 1024 * 1024

    @property
    def upload_root(self) -> Path:
        path = Path(self.upload_dir)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def embedding_model_location(self) -> str:
        """Prefer the local embedding directory; fall back to configured model name."""
        if not self.embedding_model_path:
            return self.embedding_model
        path = Path(self.embedding_model_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        return str(path) if path.exists() else self.embedding_model


settings = Settings()
