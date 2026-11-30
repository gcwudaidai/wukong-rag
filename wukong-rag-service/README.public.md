# wukong-rag-service

悟空 RAG 后端服务（FastAPI）。

> 这是可提交到 Git 的公开版 README；密码、密钥、Token 等敏感值统一用 `******` 代替。
> 实际值请以本地 `.env` 为准（`.env` 不提交），字段模板见 `.env.example`。

> Ragas 质量闭环的运行方式、数据集与已知限制见 [quality/README.md](quality/README.md)。

## 目录结构

```
wukong-rag-service/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI 实例、CORS、审计中间件、生命周期（admin 兜底/建表/重建向量）
│   ├── api/
│   │   ├── __init__.py
│   │   ├── routes.py        # 版本路由汇总（挂载 v1，未来挂载 v2）
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── routes.py    # v1 路由（/health + /auth + /knowledge-bases + /upload + /files + /search + /query）
│   │       ├── auth.py      # 注册 / 登录 / 当前用户 / 退出登录
│   │       ├── knowledge_bases.py # 知识库 CRUD 与文档列表
│   │       ├── uploads.py   # 批量上传 HTTP 入口
│   │       ├── files.py     # 文档详情、切片、原文预览、删除与移动
│   │       ├── search.py    # 混合检索接口
│   │       ├── query.py     # RAG 问答接口
│   │       └── deps.py      # JWT 强制校验、Bearer/token 头解析、注入 roles/clearance
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── chart.py         # 流式问答 SSE（Redis 缓存 + LangGraph）
│   │   ├── chat_sessions.py # 问答会话/消息 CRUD
│   │   ├── order.py         # 工单列表/创建/流转/评论/事件
│   │   ├── audit.py         # 审计日志分页/筛选/统计
│   │   ├── eval.py          # 评测集 CRUD 与运行
│   │   ├── legal.py         # 法务合同审查/补丁/导出/法规入库
│   │   └── admin.py         # 管理员用户列表、角色/密级/部门编辑
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py        # 读取 .env 的配置（pydantic-settings）
│   │   ├── departments.py   # 部门 ID → 名称映射
│   │   ├── access.py        # 角色/密级/ACL 核心规则与上传密级分类
│   │   └── security.py      # 密码哈希（PBKDF2）与 JWT 签发/校验
│   ├── datas/
│   │   ├── __init__.py
│   │   ├── metadata_store.py # PostgreSQL 元数据仓（知识库/文档/切片）
│   │   ├── mongo.py          # MongoDB 连接、users/chat/orders/audit/eval/legal 集合与索引初始化
│   │   ├── mymilvus.py       # Milvus 客户端/集合/向量写入与检索
│   │   ├── es_store.py       # Elasticsearch BM25 索引与检索
│   │   ├── chart_cache.py    # 流式问答 Redis 缓存
│   │   └── object_store.py   # 本地对象存储 + MinIO 适配器（当前使用 MinIO）
│   ├── service/
│   │   ├── __init__.py
│   │   ├── documents.py      # 文档详情/原文/删除/移动业务
│   │   ├── ingestion/        # 上传接入流水线
│   │   │   ├── common.py     # 解析/切片共享常量与数据结构
│   │   │   ├── parser.py     # PDF/DOCX/Excel/文本解析
│   │   │   ├── chunking.py   # 三策略切片与权限元数据
│   │   │   └── pipeline.py   # 上传校验、保存、解析、入库、向量化
│   │   ├── embeddings.py     # BGE 本地模型（HuggingFaceEmbeddings）
│   │   ├── indexer.py        # 文档 Milvus + ES 索引/删除/重建
│   │   ├── index_queue.py    # Redis Queue 增量索引投递
│   │   ├── rerank.py         # 本地 BGE-Reranker / DashScope 精排
│   │   ├── retrieval.py      # 稠密 + BM25 + RRF 混合检索
│   │   ├── queryService.py   # 复杂度评分、上下文与旧版生成兼容
│   │   ├── llm_router.py     # 复杂度→模型候选链与 token 单价
│   │   ├── generation.py     # qllm→dllm→抽取式三级降级与成本计量
│   │   ├── chat_sessions.py  # 问答会话/消息业务（MongoDB）
│   │   ├── order_service.py  # 工单编号/流转/评论/事件业务（MongoDB）
│   │   ├── audit.py          # 审计日志写入/查询/聚合
│   │   ├── eval_service.py   # 评测集、逐题跑 RAG 与报告
│   │   └── legal_service.py  # docx 合同解析、LLM 审查、补丁、导出、法规入库
│   ├── models/
│   │   ├── __init__.py
│   │   ├── basemodel.py      # 普通 Dllm / 高级 Qllm（OpenAI 兼容）
│   │   └── baseGraph.py      # LangGraph RAG 问答图
│   ├── intent/
│   │   ├── __init__.py       # classify_intent 公开入口
│   │   ├── models.py         # 六类意图与决策结构
│   │   ├── rules.py          # L1 关键词/正则预筛
│   │   ├── classifier.py     # L2 本地 Qwen2.5-0.5B
│   │   ├── router.py         # L3 三档兜底
│   │   ├── config.py         # INTENT_* 配置
│   │   ├── dataset.py        # 回归集加载/分层切分
│   │   ├── calibrate.py      # 阈值校准
│   │   ├── evaluate.py       # holdout 评测
│   │   ├── data/             # regression.jsonl + 构建脚本
│   │   ├── thresholds.json   # 校准结果
│   │   ├── eval_results.json # holdout 指标
│   │   └── .env.example      # 可选配置示例
│   ├── workers/
│   │   └── index_worker.py  # Redis Queue 索引消费者（Windows 无信号超时）
│   └── schemas/
│       ├── __init__.py
│       ├── auth.py          # 注册/登录请求、用户/令牌响应模型
│       ├── files.py         # 上传、知识库、文档详情/切片模型
│       ├── query.py         # RAG 问答请求/响应模型
│       ├── chat.py          # 流式问答/会话/消息模型
│       ├── retrieval.py     # 检索请求/响应模型
│       ├── order.py         # 工单请求/响应/事件模型
│       ├── eval.py          # 评测集/用例/运行报告模型
│       ├── legal.py         # 法务合同/风险/补丁/导出模型
│       └── admin.py         # 管理员用户列表/角色/密级/部门模型
├── quality/                       # 隔离的 Ragas 质量闭环（不污染生产存储）
│   ├── README.md                  # 构建数据集/运行/门禁说明与已知限制
│   ├── env.py                     # 强制 quality 存储命名空间
│   ├── corpus.py                  # 48 篇合成文档与 500 条问题定义
│   ├── build_data.py              # 隔离入库 + 500 条预标注生成
│   ├── run_eval.py                # 生产 RAG 图 trace + Ragas 评测
│   ├── gate.py                    # 本地质量门禁
│   ├── config.example.env
│   ├── data/annotations/v1/qa_500.jsonl
│   └── tests/
├── .env                     # 本地真实环境变量（已 gitignore，不提交）
├── .env.example             # 环境变量模板（值用 * 占位）
├── .gitignore
├── requirements.txt
├── README.md                # 本机私有版（已 gitignore）
└── README.public.md         # 对外公开版
```

## API 版本管理

- 接口实现放在 `app/api/v1/`，由 `app/api/routes.py` 统一挂载到 `/api`，对外路径仍是 `/api/auth/...`，前端无需改动。
- 新增 v2 时：新建 `app/api/v2/`，在 `app/api/routes.py` 中增加
  `router.include_router(v2_router, prefix="/v2")`，即可通过 `/api/v2/...` 访问，v1 保持兼容。
- 配置、安全、数据库与 schema 等公共代码放在 `app/core/`、`app/datas/`、`app/schemas/`，供各版本共享。

## 环境

使用 conda 环境 **wukong-rag20**（Python 3.11）。

```bash
conda activate wukong-rag20
python -m pip install -r requirements.txt
```

## MongoDB

用户数据保存在 Docker 中的 MongoDB（容器名 `mongodb`，端口 `27017`，root 用户 `admin`）。

```bash
docker run -d \
  --name mongodb \
  -p 27017:27017 \
  -e MONGO_INITDB_ROOT_USERNAME=admin \
  -e MONGO_INITDB_ROOT_PASSWORD=****** \
  -v mongo-data:/data/db \
  mongo:latest
```

连接配置在 `.env`：

```env
MONGODB_URI=mongodb://admin:******@127.0.0.1:27017/?authSource=admin
MONGODB_DB=wukong_rag
MONGODB_USERS_COLLECTION=users
```

- 数据库：`wukong_rag`，业务集合：`users`、`chat_sessions`、`chat_messages`、`orders`、`order_events`、`audit_logs`、`eval_sets`、`eval_runs`、`legal_contracts`（首次启动自动创建集合与索引）。
- `users` 文档字段：`_id`（形如 `usr_xxx`）、`username`、`username_lower`（小写，唯一索引 `uniq_username_lower`）、`password_hash`、`display_name`、`department_id`、`department_name`、`created_at`，以及安全字段：
  - `role`：中文展示名，如 `管理员、普通用户`；
  - `roles`：角色 ID 数组，权限依据，如 `["admin", "user"]`；
  - `clearance`：密级 ID，权限依据，如 `regulation`；
  - `clearance_name`：中文密级名，如 `法规`。
- 角色只有 4 种：`admin`（管理员）、`legal`（法务）、`hr`（人事）、`user`（普通用户）；密级只有 4 种：`public`（公开文档）、`internal`（内部文档）、`confidential`（部门级）、`regulation`（公司核心级）。
- `username_lower` 用于保证用户名不区分大小写唯一，`username` 保留用户输入的大小写。

## PostgreSQL

知识库、文档、切片的元数据保存在 Docker 中的 PostgreSQL（容器名 `postgres`，宿主机端口 `5433`，数据库 `wukong_rag`）。

```bash
docker run -d \
  --name postgres \
  -p 5433:5432 \
  -e POSTGRES_PASSWORD=****** \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_DB=wukong_rag \
  -v pg_data:/var/lib/postgresql \
  postgres:18
```

连接配置在 `.env`：

```env
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
POSTGRES_DB=wukong_rag
POSTGRES_USER=postgres
POSTGRES_PASSWORD=******
```

- 启动时由 `app/main.py` 的 lifespan 调用 `init_metadata_db()` 自动建表、补列和清理旧表。
- 表结构（只有三张表）：
  - `knowledge_bases`：知识库，`name_key` 唯一，保证名称不区分大小写；
  - `documents`：文档元信息，`knowledge_base_id` 外键级联删除，含 `object_key`、`size`、`chunks`、`tokens`、`status`、`chunk_strategy`、`chunk_params`、`security_level`、`acl_roles` 等；
  - `chunks`：切片正文、页码、`security_level`、`acl_roles`、`permission` JSONB 权限元数据，按 `doc_id` 级联删除。
- 检索可见性依据 `security_level`（部门由文档的 `department_id` 决定）；`acl_roles` 为历史兼容字段，固定保留 `["all"]`，不参与判定；`permission` 保留完整权限 JSON，供接口返回和排查。
- 启动时只建上述三张表；旧 `folders`/`metadata_meta` 表与 `documents.folder_id` 列会在启动时幂等删除，不再种子化默认知识库。
- 旧的 `data/folders.json` 与 `data/folders.json.pre-postgres.bak` 仅作为历史备份保留，运行期不再读写。
- 用户账号仍保存在 MongoDB，知识库/文档/切片元数据存放在 PostgreSQL；原始上传文件按 `OBJECT_STORAGE` 存放于 MinIO 或本地 `data/uploads`。

## Milvus 与向量检索

切片向量保存在 Docker 中的 Milvus（`milvus-standalone`，端口 `19530`），集合默认 `wukog_collection`，向量维度 512、度量 `COSINE`。

连接与模型配置在 `.env`：

```env
MILVUS_URI=http://127.0.0.1:19530
MILVUS_COLLECTION=wukog_collection
MILVUS_METRIC_TYPE=COSINE
MILVUS_INDEX_TYPE=AUTOINDEX
VECTOR_INDEX_ENABLED=true

EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_MODEL_PATH=data/models/bge-small-zh-v1.5
EMBEDDING_DEVICE=cpu
EMBEDDING_DIM=512
```

- Embedding：`HuggingFaceEmbeddings` 加载本地 BGE 模型（CPU、归一化）；模型目录不存在时回退为 `EMBEDDING_MODEL` 在线加载。
- 写入顺序：上传先保存 PostgreSQL 元数据（真相源），再投递 Redis Queue；Worker 消费后同时写 Milvus 向量与 Elasticsearch BM25 索引。上传接口不等待索引完成；队列不可用时回退同步索引。
- 索引 Worker：`python -m app.workers.index_worker`，队列默认 `wukong:index`；Windows 下使用 `SimpleWorker` 并禁用 RQ 的 SIGALRM 超时（任务内部/上游负责超时）。索引任务失败自动重试 3 次（10/30/60 秒），仍失败进入 RQ failed registry（可作死信队列人工重放）。
- 集合/索引字段包含 `department_id`、`knowledge_base_id`、`chunk_index`、`page`、`strategy`、`security_level`、`acl_roles`、`metadata`（完整切片元数据）。
- Milvus 表达式按「部门 + 知识库 + `security_level`」过滤；`acl_roles` 仅作为字段保留，不再参与过滤；只有 `dept_wukong` 的 `admin` 可跳过部门条件，且仍受自身 `clearance` 限制。
- 检索：`app/service/retrieval.py` 做 Milvus 稠密召回 + Elasticsearch BM25 召回（`ES_ENABLED=true`），用 RRF 融合；Elasticsearch 不可用时词法路自动回退 PostgreSQL BM25。
- 精排：`RERANK_PROVIDER=bge` 时使用本地 `BAAI/bge-reranker-base`（`CrossEncoder`，`local_files_only`），失败回退 RRF；`RERANK_PROVIDER=dashscope` 时使用 `gte-rerank-v2`。
- 当前 `RERANK_TOP_N=30`，候选池先按 `max(top_k*2, 30)` 保留再精排；上下文预算由 `RAG_CONTEXT_MAX_TOKENS` 控制（tiktoken，默认 6000），按 token 而非字符截断。
- 删除文档/知识库会同时清理 PostgreSQL、Milvus、Elasticsearch；移动文档先清理旧索引，再入队按新部门/知识库重建，避免 ACL 元数据过期。
- 已有历史文档可在 Python 中重建 Milvus + Elasticsearch：

```python
from app.service.indexer import index_document, reindex_document, rebuild_es_index
index_document("doc_xxx")      # 新增或重建
reindex_document("doc_xxx")    # 先删旧索引再重建（移动后使用）
rebuild_es_index()             # 从 PostgreSQL 全量重建 ES 索引
```

### Elasticsearch

```bash
docker run -d --name es-wukong -p 9200:9200 \
  -e discovery.type=single-node \
  -e xpack.security.enabled=false \
  -e "ES_JAVA_OPTS=-Xms512m -Xmx512m" \
  m.daocloud.io/docker.io/library/elasticsearch:8.15.3
```

```env
ES_ENABLED=true
ES_URL=http://127.0.0.1:9200
ES_INDEX=wukog_chunks
INDEX_QUEUE_ENABLED=true
INDEX_QUEUE_NAME=wukong:index
INDEX_QUEUE_TIMEOUT_SECONDS=300
RERANK_PROVIDER=bge
BGE_RERANKER_MODEL_PATH=<本地 BGE-Reranker 模型目录>
BGE_RERANKER_MAX_LENGTH=512
RAG_CONTEXT_MAX_TOKENS=6000
```

## Redis

流式问答的答案缓存使用 Docker 中的 Redis（容器名 `redis-wukong`，端口 `6379`）。

```bash
docker run -d --name redis-wukong -p 6379:6379 redis:latest \
  redis-server --appendonly yes --requirepass ******
```

```env
REDIS_URL=redis://:******@127.0.0.1:6379/0
CHART_CACHE_ENABLED=true
CHART_CACHE_TTL_SECONDS=3600
CHART_CACHE_PREFIX=wukong:chart:
SEMANTIC_CACHE_ENABLED=true
SEMANTIC_CACHE_THRESHOLD=0.86
SEMANTIC_CACHE_MAX_ENTRIES=200
SEMANTIC_CACHE_PREFIX=wukong:semantic:
```

- **L1 exact**：`CHART_CACHE_*`，键含问题/部门/知识库/roles/clearance/top_k；
- **L1 semantic**：`SEMANTIC_CACHE_*`，按权限 scope 分片，同一 scope 内跨用户复用；
- **L2/L3**：只有 `GET /api/health`、`GET /api/public/info` 允许公共缓存，其余认证接口 `private, no-store`；
- **可观测**：请求头 `X-Trace-ID`，`/api/query` 与 `/api/chart done` 返回 `trace_id/spans`；管理员可用 `GET /api/observability/summary?hours=24` 查看缓存命中、降级、token/成本、P50/P95/P99 与告警。

- 缓存键由问题、部门、`top_k`、`knowledge_base_id`、`roles`、`clearance` 生成 SHA-256，前缀默认 `wukong:chart:`；切换知识库或身份不会命中旧缓存；
- Redis 不可用时自动熔断 30 秒并直接走问答图，不影响流式接口；
- 命中缓存时直接回放答案文本、引用和 `done` 事件，`cached=true`。

## 对象存储（MinIO / 本地）

原始上传文件由 `OBJECT_STORAGE` 切换：

```env
OBJECT_STORAGE=minio
MINIO_ENDPOINT=127.0.0.1:9000
MINIO_ACCESS_KEY=******
MINIO_SECRET_KEY=******
MINIO_BUCKET=wukong-rag
MINIO_SECURE=false
```

- 本机 MinIO 复用 Milvus 的 `milvus-minio` 容器，宿主机端口是 **9002**（容器内 9000），不是 9000；
- 需要安装 `minio` Python 包（`requirements.txt` 已包含 `minio>=7.0,<8.0`）；
- 当前 bucket 为 `wukong-rag`，上传对象 key 为 `<doc_id>/<文件名>`；
- 删除文档/知识库会同步删除对象；MinIO 删除失败只记录 warning，不回滚已完成的元数据删除；
- 如果不想用 MinIO，把 `OBJECT_STORAGE` 改为 `local`，文件会落在 `data/uploads/`，不需要 `MINIO_*`。

## 启动

```bash
# 开发模式（热重载）
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 或
python -m app.main
```

- 健康检查：<http://localhost:8000/api/health>
- Swagger 文档：<http://localhost:8000/docs>

## 认证接口

### 注册

```http
POST /api/auth/register
Content-Type: application/json

{ "username": "test_user", "password": "secret123", "department_id": "dept_wukong" }
```

- `username`：3-20 位字母、数字或下划线，不区分大小写唯一。
- `password`：6-32 位。
- 可选字段：`display_name`（默认同用户名）、`department_id`。
- 注册时后端按 `department_id` 解析并保存 `department_name`；当前支持 `dept_wukong`（悟空 RAG 工作台）、`dept_cs`（客户成功部）、`dept_legal`（法务部）、`dept_ops`（运维部），未知 ID 时 `departmentName` 为 `null`。
- 自助注册不能选择 `dept_legal`（会获得法务角色）；该部门账号需管理员创建。
- JWT 中带 `roles`、`clearance` 和 `ver`（ACL 版本）；响应同时返回 `refresh_token`，用于无感续签。
- 当前权限以 MongoDB 用户记录为准；JWT 里的角色/密级只是签发时的快照，管理员改权限后旧 access token 会因 `ver` 不一致失效。

成功 `201`：

```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "refresh_token": "随机不透明字符串",
  "expires_in": 86400,
  "refresh_expires_in": 604800,
  "user": {
    "id": "usr_f2296f92dd7c",
    "username": "test_user",
    "displayName": "test_user",
    "role": "普通用户",
    "departmentId": "dept_wukong",
    "departmentName": "悟空 RAG 工作台",
    "roles": ["user"],
    "clearance": "public",
    "clearanceName": "公开"
  }
}
```

用户名已存在返回 `409`：`{"detail": "账号已存在，请直接登录"}`。

### 登录

```http
POST /api/auth/login
Content-Type: application/json

{ "username": "test_user", "password": "secret123" }
```

成功 `200`，响应结构同注册；用户名或密码错误返回 `401`：`{"detail": "用户名或密码错误"}`。

### 刷新访问令牌

```http
POST /api/auth/refresh
Content-Type: application/json

{ "refresh_token": "<登录时返回的 refresh_token>" }
```

- 成功 `200` 返回与登录相同的结构（新 `token` + 新 `refresh_token`）；
- 刷新令牌**一次性轮换**：旧刷新令牌立即失效，复用返回 `401`；
- 刷新时会重新读取 MongoDB 当前角色/密级，因此管理员改权限后可拿到新权限；
- 刷新令牌存 MongoDB `refresh_tokens` 集合，只存 SHA-256 哈希，7 天过期。

### 当前用户

```http
GET /api/auth/me
Authorization: Bearer <token>
# 或（兼容前端 http.ts 的写法）
token: <token>
```

成功 `200` 返回当前权限（从 MongoDB 读取，不是 token 快照）；未携带、令牌无效、过期、或 `ver` 与用户当前 `acl_version` 不一致返回 `401`。

### 退出登录

```http
POST /api/auth/logout
Content-Type: application/json

{ "refresh_token": "<refresh_token>" }
```

返回 `200`：`{"ok": true}`，并撤销该刷新令牌。`refresh_token` 为可选字段，兼容旧前端只清本地 token 的调用。access token 仍按自身 `exp` 过期，不做服务端黑名单。

## 管理员用户管理

管理员登录后，前端 `/admin/users` 可下拉选择角色 ID、密级 ID、部门并直接写 MongoDB。后端接口如下（均要求当前用户含 `admin` 角色）：

> 临时部门规则：只有 **悟空 RAG 工作台（`dept_wukong`）** 的 admin 是全局管理员，可跨部门查看/管理，并在用户管理里看到所有用户；其他部门的 admin 只能看到、编辑本部门的用户和数据。非 `dept_wukong` 的 admin 在 `access-meta` 里只会拿到本部门的部门下拉选项。

```http
GET   /api/admin/users?keyword=...
GET   /api/admin/access-meta
PATCH /api/admin/users/{user_id}
```

`PATCH` 请求示例：

```json
{
  "roles": ["legal", "user"],
  "clearance": "regulation",
  "department_id": "dept_legal"
}
```

- `roles` 的 ID 是权限依据，`role` 中文名由 ID 派生；
- `clearance` 的 ID 是权限依据，`clearanceName` 中文名由 ID 派生；用户管理下拉会同时显示中文含义（公开文档 / 内部文档（默认） / 部门级 / 公司核心级）；
- 角色和密级是**分别设置**的：角色可多选，密级单选；角色决定管理能力，密级决定能看哪一层文档。`clearance` 是文件可见性的唯一用户侧上限；
- MongoDB `users` 同时保存 `role`、`roles`、`clearance`、`clearance_name`，便于直接查看；
- 管理员可以修改自己的角色/密级/部门，但系统至少保留一个管理员；
- 管理员修改角色/密级/部门时会让该用户的 `acl_version` 递增；旧 access token 下次请求即 `401`，刷新令牌仍可换取带新权限的 access token，无需等待原 token 自然过期。

## 安全模型（JWT / ACL / 密级）

- JWT claims：`sub`、`dept_id`、`roles`、`clearance`、`ver`、`typ`，保留 `iat/exp`。校验失败、过期、篡改、缺少 `sub`、`typ` 非 `access` 一律 `401`。
- 身份以 MongoDB 当前用户为准：JWT 只证明登录身份并携带 `acl_version`；`roles/clearance/department_id` 每次请求从 Mongo 读取，不信任请求体，也不使用 token 里的旧快照。`/api/chart` 只使用当前登录用户的部门（用户没有部门时 422）。
- 管理员改权限时 `acl_version` 递增；旧 access token 因版本不一致返回 `401`，可调用 `/api/auth/refresh` 用刷新令牌换取新 access token。
- 角色：`admin`、`legal`、`hr`、`user`。角色不再作为文档的第二道门；`admin` 拥有用户管理能力，但只有 `dept_wukong` 的 admin 可以跨部门，其他部门 admin 仍只能访问本部门。
- 密级从低到高：`public < internal < confidential < regulation`（当前没有单独的“绝密”级别，`regulation` 是最高级）。
- 密级分类含义：

| ID | 中文 | 含义 |
|---|---|---|
| `public` | 公开 | 公开文档 |
| `internal` | 内部 | 内部文档 |
| `confidential` | 机密 | 部门级 |
| `regulation` | 法规 | 公司核心级 |

- **文件可见性只有两条规则**：
  1. 用户与文档必须同部门（仅 `dept_wukong` 的 `admin` 可跨部门）；
  2. 用户 `clearance` 不低于文档 `security_level`。
- 因此 `clearance=regulation` 的普通用户在本部门能看到全部密级的文件；`public` 用户只能看到 `public` 文件；只有 `dept_wukong` 的 admin 配合 `regulation` 才能看所有部门所有密级。
- `acl_roles`（`["all"]`）是历史字段，数据库中保留用于兼容旧文档和旧索引，但**不再参与可见性判断**。
- `confidential` 文档在上传时必须选择归属部门，且与目标知识库部门一致；服务端会校验，前端也会提前提示。
- 自助注册默认 `roles=["user"]`、`clearance="public"`、中文 `role="普通用户"`；注册不能选 `dept_legal`。管理员可在 `/admin/users` 调整。
- 用户记录中的 `clearance` 缺失或不是四个合法 ID 时，登录/刷新会按最低权限 `public` 处理，写回 MongoDB，并记录审计事件 `auth.clearance_invalid`（保留原值）；不会因 admin/legal 角色自动升到 `regulation`。
- 文件 `security_level` 缺失/非法时也按 `public` 处理；但文件仍受部门边界约束，`public` 只表示同部门内不再按密级拦截，不代表跨部门可见。低于 `public` 的未知密级不会被提升为 `regulation`。
- 上传时可显式指定密级（前端已提供下拉）；不传时服务端按扩展名/文件名/部门自动分类。`xlsx/xls`、合同/简历/薪酬/财务/个人信息等为 `confidential`，法规/条例/合规/监管等为 `regulation`，其余为 `internal`。
- PostgreSQL `documents/chunks` 与 Milvus 集合均保存 `security_level`、`acl_roles`；稠密与 BM25 两路使用同一套「部门 + 密级」过滤规则。
- 引用统一返回 `source`、`page`、`security_level`，用于页面溯源。
- 旧 Milvus 集合缺少 ACL 字段时，启动会重建集合并按 PostgreSQL 文档重新索引；旧文档默认回填为 `internal` + `["all"]`。
- 管理员权限只能由已有管理员在 `/admin/users` 手动授予；系统不再根据用户名或启动时自动提升任何账号。

> 零出网例外：当前 LLM 使用公网 DeepSeek、精排使用 DashScope；如要求完全零出网，需要切换到内网 vLLM/本地 rerank 或关闭精排。

### 安全相关文件索引

| 能力 | 文件 |
|---|---|
| 角色/密级/ACL 规则、上传密级分类 | `app/core/access.py` |
| JWT 签发与 claims 解析 | `app/core/security.py` |
| 请求强制鉴权、身份注入 | `app/api/v1/deps.py` |
| 注册/登录、用户 ACL 兜底 | `app/api/v1/auth.py` |
| 管理员用户管理 API | `app/routers/admin.py` |
| PostgreSQL 密级/角色过滤 | `app/datas/metadata_store.py` |
| Milvus 密级/角色过滤 | `app/datas/mymilvus.py` |
| 上传时自动打密级/permission | `app/service/ingestion/pipeline.py`、`app/service/ingestion/chunking.py` |
| 检索链路透传身份 | `app/service/retrieval.py`、`app/models/baseGraph.py` |
| 引用溯源（source/page/security_level） | `app/service/queryService.py`、`app/routers/chart.py`、`app/schemas/chat.py` |
| 审计日志与中间件 | `app/service/audit.py`、`app/main.py` |

## 知识库接口

知识库与文档、切片共用 PostgreSQL 元数据仓，数据从 `knowledge_bases` 表读取；不再有内置默认知识库，空库时列表为空，需要先通过接口创建。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/knowledge-bases` | 知识库列表，含 `description`、`department_id`、`doc_count`、`size` |
| POST | `/api/knowledge-bases` | 新建知识库，body `{"name": "...", "description": "...", "department_id": "dept_wukong"}`，返回 `201` |
| PATCH | `/api/knowledge-bases/{knowledge_base_id}` | 修改名称/说明，body 可只传 `name` 或 `description`，返回 `200` |
| DELETE | `/api/knowledge-bases/{knowledge_base_id}` | 删除知识库，级联删除文档/切片并清理原始文件，返回 `204` |
| GET | `/api/knowledge-bases/{knowledge_base_id}/documents` | 该知识库下的文档列表 |

- `name` 必填，去首尾空格后 1-50 个字符；同名（不区分大小写）返回 `409`：`知识库名称已存在`；
- `description` 可选，最长 200 个字符；
- 所有知识库接口都需要登录；列表只返回当前身份可见部门的知识库；
- `department_id` 必须存在于 `app/core/departments.py` 的部门映射，否则返回 `422`：`部门不存在`；非 admin 不能为其他部门创建；
- 新建返回 `id=kb_<12hex>`、`doc_count=0`、创建/更新时间；
- PATCH/DELETE 对不存在的知识库返回 `404`：`知识库不存在`；删除会一并清理该库下文档、切片和 MinIO/本地对象存储中的原始文件，且不可恢复；
- 前端资料管理与知识入库页固定使用这些真实接口，没有演示数据或 mock 切换。

## 文档详情接口

文档详情、切片与原文预览由 `app/api/v1/files.py` 提供，字段与前端 `FileMeta` / `ChunkItem` / `FileContent` 对齐。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/files/{doc_id}` | 文档元信息（文件名、类型、大小、切片数、知识库、状态、页数、tokens、hash） |
| GET | `/api/files/{doc_id}/chunks?page=1&page_size=6` | 切片分页，返回 `{total, page, pageSize, items}` |
| GET | `/api/files/{doc_id}/content` | 原文预览，返回 `{type, content, truncated}`；解析失败时回退为切片正文拼接 |
| POST | `/api/files/delete` | 批量删除，body `{"ids": ["doc_..."]}`，返回 `{"deleted": [...]}` |
| POST | `/api/files/{doc_id}/move` | 移动到其他知识库，body `{"folder_id": "kb_..."}`，同步部门/权限元数据 |
| DELETE | `/api/files/{doc_id}` | 删除单个文档，成功 `204` |

- 文档或切片不存在返回 `404`：`文档不存在`；移动目标知识库不存在返回 `404`：`目标知识库不存在`；
- 删除文档会同时删除切片，并清理 MinIO/本地对象存储中的原始文件；无法恢复。

## 上传与切片接口

前端「知识入库」页调用 `POST /api/upload`（`app/api/v1/uploads.py` → `app/service/ingestion/pipeline.py`）。文件先落 MinIO（或本地对象存储），再解析、切片并写入元数据仓，同时归属到所选知识库。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/upload` | 前端上传入口，FormData：`files`（可多个）+ `knowledge_base`（知识库 ID，推荐）+ `department_id`（可省略）+ `security_level`（可省略，`public`/`internal`/`confidential`/`regulation`） |
| GET | `/api/knowledge-bases` | 上传页知识库选项 |

说明：

- 上传必须登录；扩展名白名单：`pdf`、`txt`、`md`、`docx`、`xlsx`、`xls`；单文件上限由 `MAX_UPLOAD_SIZE_MB` 控制（默认 50 MB）。
- `knowledge_base` 传知识库 ID；后端以该知识库的 `department_id` 作为文档与切片的权限部门；除 `dept_wukong` 的 admin 外，只能上传到本部门知识库，知识库不存在/越权返回 `404`：`知识库不存在`。
- 普通上传的部门由服务端从 JWT/知识库确定，表单里的 `department_id` 只做一致性校验；越权返回 `422`：`不能向其他部门上传`。`confidential` 例外：必须显式传部门，且与目标知识库部门一致。
- `security_level` 可选，用于上传者**显式指定密级**（4 档：`public` / `internal` / `confidential` / `regulation`）；不传时仍走 `classify_security_level()` 的服务端自动判定（文件名关键字、扩展名、部门）。传了非法值返回 `422`：`密级不合法：xxx，可选 public / internal / confidential / regulation`。显式密级写入文档与切片的 `security_level`。
- 「机密（confidential）」**必须**带 `department_id`，且必须与目标知识库部门一致；未带返回 `422 机密文档必须选择归属部门`，不一致返回 `422 机密文档的归属部门必须与目标知识库一致`。前端也会提前拦截。
- 文档与切片的 `knowledge_base_id`、`knowledge_base_name` 会写入元数据，切片 `permission.knowledge_base_id` 同步记录；知识库的 `doc_count`、`size` 由 PostgreSQL 聚合实时计算。
- 批量中单个文件失败不会中断整批，响应逐文件返回：

```json
{
  "total": 2,
  "succeeded": 1,
  "failed": 1,
  "results": [
    {"file_name": "说明.pdf", "status": "success", "chunks": 8, "doc_id": "doc_xxx"},
    {"file_name": "坏文件.exe", "status": "failed", "message": "不支持的文件类型「.exe」"}
  ]
}
```

- 原始文件存储见上文「对象存储（MinIO / 本地）」：当前 `OBJECT_STORAGE=minio`，写入 `milvus-minio` 的 `wukong-rag` bucket；切到 `local` 时保存到 `data/uploads/<doc_id>/<文件名>`。
- 删除文档/知识库会同步删除对象；删除失败只记 warning，不影响元数据删除。
- 解析：PDF 用 `pypdf`，DOCX 用 `python-docx`，Excel 用 `openpyxl`/`xlrd`，文本按多编码回退。安装 MinerU 后设置 `MINERU_ENABLED=true`，PDF/DOCX 会优先走 MinerU（命令 `MINERU_COMMAND`，默认 `mineru`），失败自动回退内置解析器。
- 切片：按文档结构在 `structural`（标题/表格/Sheet）、`recursive`（段落/句子递归合并）、`sliding`（滑动窗口）中自动选择；目标大小、最大大小、重叠量根据文档长度与中英文比例自适应（`app/service/ingestion/chunking.py` 的 `adaptive_params`）。
- 每个切片包含 `department_id`、`department_name` 和权限元数据：

```json
{
  "permission": {
    "visibility": "department",
    "department_id": "dept_wukong",
    "allowed_departments": ["dept_wukong"],
    "security_level": "internal",
    "acl_roles": ["all"],
    "source": "document_upload"
  }
}
```

- 文档与切片分别写入 PostgreSQL 的 `documents` / `chunks` 表；`doc_count`、`size` 由 SQL 聚合实时计算，上传/删除/移动后立即同步。

## 检索接口

```http
POST /api/search
Authorization: Bearer <token>
Content-Type: application/json

{"query": "试用期最长多久", "top_k": 10, "use_rerank": true}
```

- 必须登录；除 `dept_wukong` 的 admin 外，都只能检索本部门；所有人都只能检索 `clearance` 允许的密级。Milvus 与 BM25 使用同一套 `department/security_level` 条件。
- 返回 `dense_count`、`lexical_count`、`reranked`、`items`；每项含 `chunk_id`、`doc_id`、`content`、`file_name`、`knowledge_base_id`、`page`、`security_level`、`acl_roles`、`source`、`dense_score`、`lexical_score`、`score`、`distance`、`approx_similarity`。
- `approx_similarity` 取稠密余弦分（0–1），`distance = 1 - approx_similarity`；接口只返回命中片段，不生成答案。
- Milvus 不可用时接口会降级为词法检索；Elasticsearch 启用时走 ES BM25，ES 也不可用时回退 PostgreSQL BM25，并在 `dense_error`/`lexical_error` 返回原因。
- `RERANK_PROVIDER=bge` 时无需 DashScope Key；BGE 模型缺失/失败时回退 RRF。`RERANK_ENABLED=false` 或 provider=none 时 `reranked=false`。

## RAG 问答

问答图位于 `app/models/baseGraph.py`，节点链为：

```text
START → retrieve → grade_documents
                     ├─ 有相关片段 → generate → END
                     └─ 全部不相关且未达上限 → rewrite_question → retrieve
```

- `retrieve` 复用 `app/service/retrieval.py` 的 Milvus + Elasticsearch BM25 + RRF 检索（ES 不可用时回退 PostgreSQL BM25），department 由当前登录用户决定；
- `grade_documents` 用普通模型批量输出相关片段编号，全部不相关时最多改写 `RAG_MAX_REWRITES` 次；
- `generate` 调 `app/service/generation.py`：先用 `queryService.calculate_complexity()` 判定复杂度（法律/合同/产品等关键词直接 `1.0`，其余按长度、条款号、对比/步骤/风险等精确句式加分），再经 `llm_router.route_for_complexity()` 路由。达到阈值候选链为 `Qllm → Dllm → 抽取式`，否则为 `Dllm → 抽取式`；每次降级都写入 `degradations`，并按实际 prompt/completion tokens 计算 `token_usage` 与 `cost`。

模型配置（OpenAI 兼容接口）：

```env
# 本机当前使用 DeepSeek 的 OpenAI 兼容接口；真实 Key 见 .env，不要提交
OPENAI_API_KEY=<见 .env>
OPENAI_BASE_URL=https://your-compatible-endpoint/v1
DLLM_MODEL=your-normal-model
QLLM_MODEL=your-advanced-model

# 可选：为普通/高级模型分别配置不同的网关和模型；为空时回退 OPENAI_*
DLLM_API_KEY=
DLLM_BASE_URL=
QLLM_API_KEY=
QLLM_BASE_URL=

# 检索/精排
RAG_TOP_K=8
RAG_MAX_REWRITES=2
RAG_COMPLEXITY_THRESHOLD=0.55
RAG_CONTEXT_MAX_CHARS=8000
RERANK_ENABLED=true
RERANK_TOP_N=30
DASHSCOPE_API_KEY=<见 .env>
DASHSCOPE_RERANK_MODEL=gte-rerank-v2
RERANK_PROVIDER=bge
BGE_RERANKER_MODEL_PATH=<本地 BGE-Reranker 模型目录>
RAG_CONTEXT_MAX_TOKENS=6000

# token 成本（USD / 1K tokens；0 表示不核算，按实际供应商价格填写）
DLLM_COST_PER_1K=0
QLLM_COST_PER_1K=0

# JWT / refresh token
ACCESS_TOKEN_EXPIRE_MINUTES=1440
REFRESH_TOKEN_EXPIRE_DAYS=7
```

- 未配置 API Key 时不会发起网络请求，`generate` 返回基于命中片段的抽取式降级答案，`fallback=true`；
- 模型调用失败同样回退，不会让问答接口整体 500；
- 降级标签分三层：向量/检索层 `milvus_unavailable`、`vector_service_unavailable`、`es_unavailable`、`rerank_unavailable`、`lexical_only`、`retrieval_empty`；生成层 `qllm_unavailable`、`qllm_failed`、`qllm_stream_partial`、`dllm_unavailable`、`dllm_failed`、`llm_unavailable_extractive`；无资料 `no_documents`。`token_usage.currency` 固定为 USD。

```http
POST /api/query
Authorization: Bearer <token>
Content-Type: application/json

{"question": "中华人民共和国劳动法对工作时间是怎么规定的？", "top_k": 5}
```

响应包含 `answer`、`citations`（`file_name`、`chunk_index`、`page`、`source`、`security_level`、`score`、`dense_score`、`rerank_score`）、`rewritten_question`、`rewrite_count`、`retrieved_count`、`used_chunks`、`complexity`、`model`、`requested_model`、`route_reason`、`token_usage`、`cost`、`degradations`、`fallback`、`error`。接口只用当前登录用户的 `department_id`，不接受跨部门查询。

## 流式问答与会话

```http
POST /api/chart
token: <token>
Content-Type: application/json

{"question": "...", "department_id": "dept_wukong", "session_id": "", "knowledge_base_id": "kb_xxx"}
```

- `session_id` 为空时自动创建会话；非空时校验是否属于当前用户；
- `knowledge_base_id` 可选：传空字符串/省略表示在部门全部知识库中检索，传知识库 ID 时 Milvus 与 BM25 都只在该库内召回；知识库不存在返回 404，不属于当前部门返回 422；
- 返回 `text/event-stream`，事件依次为：

```text
data: {"type":"delta","content":"..."}
data: {"type":"citations","citations":[{"id":"...","title":"...","file_name":"...","chunkNo":1,"chunk_index":1,"page":1,"source":"document_upload","security_level":"internal","score":0.8,"similarity":0.83,"scoreType":"cosine"}]}
data: {"type":"done","session_id":"sess_xxx","message_id":"msg_xxx","cached":false,"model":"qllm","fallback":false}
data: [DONE]
```

- 生成在后台线程执行，主线程逐段推送；答案与引用在生成完成后写入 `chat_messages`；
- 部门**只取当前登录用户 JWT 中的 `dept_id`**，请求体的 `department_id` 仅为兼容字段，不参与鉴权；用户未设置部门返回 `422`；
- 缓存命中时按答案文本分片回放，事件结构与实时生成一致；缓存键已包含 `knowledge_base_id` 和 `roles/clearance`。

会话接口（均需登录）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/chat/sessions` | 当前用户会话列表 |
| POST | `/api/chat/sessions` | 创建会话，body `{"title":"新对话"}` |
| DELETE | `/api/chat/sessions/{id}` | 删除会话及其消息 |
| GET | `/api/chat/sessions/{id}/messages` | 会话消息列表 |
| POST | `/api/chat/sessions/{id}/messages` | 追加一条用户消息并同步生成助手回复 |

会话与消息存储在 MongoDB 的 `chat_sessions`、`chat_messages` 集合，按 `user_id` 隔离。

## 审计日志

审计中间件对携带合法 token 的请求写一条日志到 MongoDB `audit_logs`，字段为时间、用户、方法、路径、状态码、耗时、IP；写入在后台线程执行，失败不影响业务响应。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/audit/logs` | 分页/筛选：`action`、`actor`、`start_date`、`end_date`、`page`、`page_size`；返回 `total/items/stats` |
| GET | `/api/audit/stats` | 聚合统计：`total/actionTypes/byAction/byDay/byPath`，支持同样筛选参数 |

- 时间按 Asia/Shanghai 切日；`detail` 内含 `path/method/latency_ms/ip`。
- 只有能解析出登录用户的请求才记录；登录/注册等未携带 token 的请求不记录。

## 评测中心

评测集、用例与运行报告存储在 MongoDB 的 `eval_sets`、`eval_runs`，逐题调用真实 RAG 问答图。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/api/eval/sets` | 评测集列表 / 创建 |
| GET/PUT/DELETE | `/api/eval/sets/{set_id}` | 详情 / 更新 / 删除 |
| POST | `/api/eval/sets/{set_id}/cases` | 添加题目，body `{"question":"...","expected":"..."}` |
| DELETE | `/api/eval/sets/{set_id}/cases/{case_id}` | 删除题目 |
| POST | `/api/eval/sets/{set_id}/runs` | 提交运行，返回 `status=running` |
| GET | `/api/eval/runs` | 运行历史，可按 `dataset_id` 筛选 |
| GET | `/api/eval/runs/{run_id}` | 运行详情与逐题结果 |
| POST | `/api/eval/runs/{run_id}/stop` | 停止运行中的评测，保留已完成题目 |

- 每题按关键词覆盖率（60%）、答案命中（25%，期望答案完整出现在实际回答中）与文本相似度（15%）合成得分，`>=0.6` 为通过；
- 报告含 `processed/total/passed/avgScore/recallRate/citationRate/avgLatencyMs/results`；评测在后台线程串行执行，前端轮询运行详情；
- 运行状态为 `running/stopping/completed/stopped/failed`；停止后已完成的逐题结果保留，`stopped` 记录带 `error=用户手动停止评测`。

## 工单接口

工单存储在 MongoDB 的 `orders`、`order_events` 集合，所有操作都需要登录（`token` 或 Bearer）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/orders` | 列表，查询参数 `status`、`keyword`、`page`、`page_size`；返回 `total/items/counts` |
| POST | `/api/orders` | 创建，body `{"title":"...","description":"...","priority":"high","assignee_id":"u_lin"}` |
| GET | `/api/orders/{id}` | 工单详情 |
| PATCH | `/api/orders/{id}/status` | 流转状态，body `{"status":"processing"}` |
| POST | `/api/orders/{id}/comments` | 添加评论，body `{"content":"..."}` |
| GET | `/api/orders/{id}/events` | 事件时间线（新的在前） |
| GET | `/api/orders/assignees` | 处理人列表 |

- 工单号格式 `WO-YYYYMMDD-XXXXXX`，创建时状态为 `pending`；
- 合法流转：`pending → processing → resolved → closed`，`resolved/closed → pending` 视为「重新打开」；
- 非法流转返回 `400`，工单不存在返回 `404`；
- 创建、状态变更、评论都会写入 `order_events`，状态流转事件带 `from`/`to`；评论同时作为 `comment` 事件；
- 兼容旧前端：`POST /api/orders/{id}/status` 与 PATCH 等价（不出现在 OpenAPI 文档中）。

## 法务合同审查

合同存储在 MongoDB 的 `legal_contracts` 集合，接口均需登录。支持 `.docx`（≤25 MB），解析条款后调用 Qllm 输出风险；LLM 不可用或无 Key 时使用内置规则兜底。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/legal/contracts` | 合同列表（最新在前，最多 50 条） |
| POST | `/api/legal/contracts` | multipart `file` 上传 docx，返回合同详情（201） |
| GET | `/api/legal/contracts/{id}` | 合同详情：条款、风险、已应用补丁 |
| POST | `/api/legal/contracts/{id}/patches` | body `{"risk_ids":[...]}`，按建议替换条款并标记已修订 |
| POST | `/api/legal/contracts/{id}/export` | 生成 docx，返回 `{downloadUrl,fileName}` |
| GET | `/api/legal/contracts/{id}/download` | 下载导出的 docx |
| POST | `/api/legal/knowledge/ingest` | multipart 上传法规文档，向量化入 `dept_legal` 的「法务知识库」 |

- 每项风险包含 `level/title/reason/suggestion`，`suggestion` 是用于替换条款正文的完整文本；
- 应用补丁会记录 `before/after/applied_at`，可重复导出修订后的正文与审查意见；
- 导出文件保存在 `data/legal_exports/{contract_id}.docx`，可重复下载；
- 法规入库沿用上传流水线（PostgreSQL 元数据 + Milvus 向量），部门固定为 `dept_legal`，与业务知识库隔离；
- 真实 LLM 审查单份合同约需数十秒，前端上传后需等待。

## 说明

- 密码使用 PBKDF2-HMAC-SHA256 加盐哈希后存入 MongoDB，不保存明文。
- access token 有效期由 `ACCESS_TOKEN_EXPIRE_MINUTES` 控制（当前 1440 分钟，即 24 小时）；refresh token 有效期由 `REFRESH_TOKEN_EXPIRE_DAYS` 控制（当前 7 天），存 MongoDB `refresh_tokens` 哈希，轮换后旧令牌立即失效。
- 用户数据存放在 MongoDB 的 `wukong_rag.users` 集合；启动时自动创建唯一索引 `uniq_username_lower`。
- 原 SQLite 文件 `data/wukong.db` 仅作历史备份，服务不再读写。
- 配置全部来自 `.env`，字段说明见 `.env.example`；`app/core/config.py` 当前要求所有配置项必须提供，不再写死地址、账号、密码或 API Key。
- 本机真实值写在 `.env`（已 gitignore）；公开模板 `README.public.md` 不包含本机密钥；`.env.example` 的所有值用 `*` 占位，不能直接运行。
