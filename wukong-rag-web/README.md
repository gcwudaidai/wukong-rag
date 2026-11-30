# wukong-rag-web

悟空 RAG 的前端工程，基于 **Vue 3 + TypeScript + Vite**。

## 技术栈

| 能力 | 选型 |
| --- | --- |
| 框架 | Vue 3（`<script setup>` + Composition API） |
| 语言 | TypeScript |
| 构建 | Vite |
| UI | Element Plus（中文语言包） |
| 状态 | Pinia |
| 路由 | Vue Router 4（history 模式） |
| 请求 | Axios（统一实例 `/api`） |
| 样式 | Sass（SCSS） |

## 快速开始

```bash
npm install
npm run dev        # 开发：http://localhost:5173
npm run build      # vue-tsc 类型检查 + 生产构建
npm run preview    # 预览 dist
```

## 目录结构

```
wukong-rag-web/
├── index.html
├── vite.config.ts          # @ 别名 + /api 代理
├── tsconfig.app.json       # paths: @/* -> src/*
└── src/
    ├── main.ts             # 注册 Element Plus / Pinia / Router / Axios
    ├── App.vue             # 空壳根组件，仅承载 <router-view />
    ├── layouts/
    │   └── AppRootShell.vue    # 全局骨架：el-aside + el-header + el-main
    ├── components/
    │   ├── PagePlaceholder.vue # 占位页公共组件
    │   ├── auth/
    │   │   └── AuthShell.vue   # 登录/注册共用的左右分栏外壳
    │   ├── chat/           # 智能助手三段式布局
    │       ├── ChatSidebar.vue   # 会话列表：新建 / 删除 / 按日期分组
    │       ├── MessageList.vue   # 消息气泡 + Markdown + 引用来源
    │       └── ChatComposer.vue  # 输入框：Enter 发送 / Shift+Enter 换行
    │   └── legal/          # 法务审查
    │       ├── ReviewSidePanel.vue  # 右侧风险条款清单（定位 / 一键应用）
    │       └── clauseParagraph.ts   # 自定义 TipTap 节点：带 clauseId / risk 的段落
    ├── stores/
    │   ├── app.ts          # 侧边栏折叠状态（localStorage 持久化）
    │   ├── chat.ts         # 智能助手：会话列表 / 当前会话 / 消息流 / 发送
    │   └── user.ts         # 登录态：当前用户 / 登录 / 退出 / 恢复
    ├── utils/markdown.ts   # marked + DOMPurify（无 DOM 环境自动降级）
    ├── api/
    │   ├── http.ts         # axios 实例（baseURL: /api，含拦截器）
    │   ├── auth.ts         # 登录 / 退出 / 当前用户 / 登录态判断（mock 优先）
    │   ├── upload.ts       # 知识入库：知识库 / 校验 / 上传（真实接口）
    │   ├── files.ts        # 文档 / 切片 / 原文 / 删除 / 移动（真实接口）
    │   ├── chatSessions.ts # 会话与消息（真实接口）
    │   ├── order.ts        # 工单：列表 / 创建 / 流转 / 评论 / 时间线（真实接口）
    │   ├── legal.ts        # 法务：合同 / 风险 / 补丁 / 上传 / 导出（真实接口）
    │   ├── eval.ts         # 评测集 / 运行记录 / 结果明细（真实接口）
    │   ├── audit.ts        # 审计日志：筛选 / 分页 / 统计（真实接口）
    │   └── chat.ts         # 流式问答：fetch + ReadableStream 解析 SSE
    ├── router/index.ts     # 路由表：/login + / 重定向 /kb + 9 个子路由（懒加载）+ 登录守卫
    ├── views/              # 业务页
    │   ├── LoginView.vue               # /login 登录（左右分栏，不套全局布局）
    │   ├── RegisterView.vue            # /register 注册（复用 AuthShell 外壳）
    │   ├── KnowledgeBaseView.vue       # /kb                     知识入库（上传）
    │   ├── DocumentManagementView.vue  # /docs                   资料管理（知识库卡片）
    │   ├── FolderDetailView.vue        # /kb/f/:folderId         文件夹内文档表格
    │   ├── FileDetailView.vue          # /kb/f/:folderId/d/:docId 文档详情（切片 + 原文）
    │   ├── ChatView.vue                # /chat  智能助手
    │   ├── OrdersView.vue              # /orders 工单中心
    │   ├── LegalView.vue               # /legal  法务审查
    │   ├── EvalView.vue                # /eval   问答评测
    │   └── AuditView.vue               # /audit  审计日志
    ├── types/global.d.ts   # 全局类型（$http）
    └── assets/styles/      # Sass
        ├── _variables.scss # design tokens
        ├── _reset.scss     # 轻量 reset
        └── index.scss      # 全局入口（main.ts 引入）
```

## 约定

### 路径别名 `@`

`@` 指向 `src/`：

```ts
import KnowledgeBaseView from '@/views/KnowledgeBaseView.vue'
```

- 运行时：`vite.config.ts` 的 `resolve.alias`
- 类型检查：`tsconfig.app.json` 的 `compilerOptions.paths`

两处必须保持一致。

### 接口代理

开发环境下所有 `/api` 开头的请求由 Vite 代理到 `http://localhost:8000`（`changeOrigin: true`，不做 rewrite，因为后端路由本身带 `/api` 前缀）。

```
浏览器 /api/health  ->  http://localhost:8000/api/health
```

生产环境请由 Nginx 等反向代理承担同样的转发。

### axios

`src/api/http.ts` 导出一个实例：`baseURL` 为 `/api`，超时 **2 分钟**（`REQUEST_TIMEOUT = 120_000`）。

```ts
import http from '@/api/http'

// 成功时拿到完整 AxiosResponse（data / status / headers 都在，未做解包）
const { data, status } = await http.get<{ ok: boolean }>('/health')
```

组件内也可通过全局属性 `$http` 使用（类型见 `src/types/global.d.ts`）。

**token 不再手写**：请求拦截器每次请求都把 token 写进 `headers.token`，优先级为

```
VITE_API_TOKEN（.env 环境变量）> localStorage.rag_token > 'dev-token'
```

登录成功后调 `setToken('xxx')` 写入 `rag_token`（退出传 `null`），下一次请求立即生效，无需刷新；联调时可在 `.env.local` 写 `VITE_API_TOKEN=xxx` 强制指定。

**错误统一处理**：响应拦截器会提取可读文案 → `ElMessage.error` 弹出（`grouping: true`，并发重复文案只弹一次）→ `reject`。支持三种后端格式：

| 响应体 | 提取结果 |
|---|---|
| `"知识库名称已存在"`（纯字符串） | 原文 |
| `{ "detail": "知识库不存在" }`（FastAPI） | `知识库不存在` |
| `{ "detail": [{ "msg": "字段不能为空" }, { "msg": "长度超限" }] }` | `字段不能为空；长度超限` |

其余兜底：`message` / `error` 字段、超时（`请求超时（超过 2 分钟）…`）、离线/后端未启动、请求取消、以及纯状态码 `请求失败（HTTP 500 …）`。`catch` 里可直接读 `err.friendlyMessage` 取到同一句话（不必重复弹窗）：

```ts
try {
  await http.post('/kb', payload)
} catch (err) {
  const { friendlyMessage } = err as ApiError // 已弹过，这里只做日志/埋点
}
```

### 知识入库页与上传（真实接口）

`/kb`（`src/views/KnowledgeBaseView.vue`）是知识入库页，接口封装在 `src/api/upload.ts`。

- `el-upload` 开启 `drag` + `multiple`，`accept=".pdf,.txt,.md,.docx,.xlsx,.xls"`，`auto-upload=false`（点「开始上传」才发请求）；拖入的文件先过客户端白名单校验（扩展名 / 50 MB / 空文件），不合法直接提示并丢弃。
- 必须先选**目标知识库**，否则按钮置灰；知识库列表来自 `GET /api/knowledge-bases`（数组或 `{ items: [] }` 都支持）。
- 选择器旁有「新建知识库」按钮：弹窗填写名称、说明、所属部门，`POST /api/knowledge-bases`，成功后插入列表并自动选中；名称重复后端返回 `409`，部门非法返回 `422`。
- 提交时组装 `FormData`：`files` 多文件 + `knowledge_base`（知识库 id）+ `knowledge_base_name`（冗余名称，便于后端日志）+ `department_id`（优先取所选知识库的部门）+ `security_level`（所选密级），`POST /api/upload`。
- **密级**：页面可选 `公开 / 内部（默认）/ 机密 / 法规` 四档（与后端 `app/core/access.py` 的 4 档一致）。选「机密」时会多出一个**归属部门**下拉（必填，未选则按钮置灰、提交前也会拦一道提示），并把该部门作为 `department_id` 提交；其余档位沿用知识库的部门。不选（即保持默认「内部」）时也会显式提交 `internal`，避免后端按文件名自动升级密级，若想让后端自动判定可把 `security_level` 留空不传。
- 进度：一次请求传多个文件时，浏览器只给整包字节进度，所以整体进度来自 `onUploadProgress`，**每个文件的进度按字节区间估算**（单调递增，教学演示足够）。
- 结果：优先用后端返回的 `results` 明细按文件名匹配，缺明细时按成功处理。后端返回示例：

```json
{
  "total": 2,
  "succeeded": 1,
  "failed": 1,
  "results": [
    { "file_name": "产品手册.pdf", "status": "success", "chunks": 12 },
    { "file_name": "坏文件.docx", "status": "failed", "message": "文档已加密，无法解析" }
  ]
}
```

- 页面不再提供「真实接口 / 演示数据」开关，直接调用后端；上传进度按整包 `onUploadProgress` 展示。

### 资料管理页（/docs）

与知识入库页是「一对」页面：两项放在侧边栏顶部，做成左右并排的胶囊切换（点左侧「资料管理」/ 右侧「知识入库」互切），页面内容区不再放切换控件。

- 顶部：标题「知识库」+ 关键字搜索（260ms 防抖）+ 「新建」按钮，弹窗填写名称/说明/部门后调用 `POST /api/knowledge-bases`，成功后刷新列表。
- 两个 tab：**文件知识库** / **问答对数据集**（后者暂无数据，显示空态）。
- 内容：知识库以卡片网格展示（图标、名称、描述、`N 个文件 · 大小 · 更新日期`），右上角 `⋯` 可重命名 / 删除。分别调用 `PATCH /api/knowledge-bases/{id}` 与 `DELETE /api/knowledge-bases/{id}`，删除前二次确认并级联删除文档、切片与原始文件；至少保留一个知识库时才能删除。
- 点卡片进入 **文件夹详情** `/kb/f/:folderId`。
- 数据全部来自真实接口，页面没有 mock 开关或演示数据。
- 分页：底部固定一条分页栏（`total, sizes, prev, pager, next, jumper`，即「Total N · 每页条数 · 页码 · 跳到第 N 页」），默认每页 10 条，可选 10/20/50；改每页条数自动回到第 1 页，删除或搜索导致总页数变少时页码自动夹回有效范围。
- **与智能助手联动**：`stores/knowledge.ts` 是两处共用的知识库上下文。资料管理页、知识入库页加载后都会把列表 `sync()` 进去，智能助手左栏的「知识库」下拉框因此与这里永远同源（新建/删除/改名都会同步，选中的知识库被删掉时下拉框自动退回「全部知识库」）。智能助手里选中某个知识库只影响问答检索范围，**不会反向过滤资料管理页**；本页始终展示当前部门的全部知识库，避免刚入库的知识库看起来“丢了”。从卡片进入文件夹详情时仍会把当前知识库记进这个 store，供智能助手使用。

### 文件夹详情（/kb/f/:folderId）

- 面包屑「资料管理 / 文件夹名」可回退；头部显示文档数、合计大小、切片总数（均为全量，不受分页影响）。
- `folderId` 即知识库 ID，列表读 `GET /api/knowledge-bases/{id}/documents`，展示已上传文档；行首多选、删除、移动、点行进入文档详情均调用 `/api/files/*`。
- 文档表格列：文件名、**类型**（密级：公开 / 内部 / 机密 / 法规，取自后端文档字段 `security_level`，缺失时按「内部」展示）、**格式**（扩展名标签 PDF/Word/Excel…）、大小、切片数、状态、时间。
- **类型（密级）** 直接读 `GET /api/knowledge-bases/{id}/documents` 返回的 `security_level`（后端返回的是原始文档 dict，字段即 `security_level`），配色：公开绿、内部蓝、机密橙、法规红。
- 支持关键字过滤（260ms 防抖）、刷新、删除（二次确认，批量删除支持多选）、移动（移动到其他知识库）。
- 表格下方分页栏与资料管理页同款（默认每页 10 条，10/20/50 可选）；筛选或删除后页码/总页数自动回正。
- 点行或「查看」进入 **文档详情** `/kb/f/:folderId/d/:docId`。

### 文档详情（/kb/f/:folderId/d/:docId）

- 面包屑「知识库 / 文件夹 / 文档名」；标题行：类型图标 + 文件名 + 状态胶囊，右侧「← 返回文件夹」。
- **文档元信息** 卡：三列键值网格（文件名、类型标签、大小、切片数、上传时间、状态标签），右上角复制按钮（复制这段文本，`navigator.clipboard` 不可用时降级提示）。
- **切片列表 / 原文预览** 卡：两个 tab 切换（紫色下划线表示当前 tab），右侧显示「共 N 片」或原文格式。
  - 切片：圆形序号 + `【小节标题】` 高亮 + 正文 + 底部 `tokens · 第 N 页`，条目间虚线分隔，底部居中翻页（每页 6 片，单页自动隐藏）。
  - 原文：等宽预格式文本，超长文档标记「已截断」；不支持的格式显示空态。

切片标题的两种来源：后端返回 `title` 字段优先；没有该字段时，前端从 `content` 开头的 `【标题】` 前缀解析（`chunkTitleOf` / `chunkBodyOf` 在 `src/api/files.ts`）。

后端契约（`src/api/files.ts`，baseURL 已是 `/api`）：

```http
GET    /knowledge-bases                          -> KnowledgeBase[]
GET    /knowledge-bases/{id}/documents           -> FileItem[]
GET    /files/{docId}                            -> FileMeta
GET    /files/{docId}/chunks?page=1&page_size=6  -> { total, page, pageSize, items }
GET    /files/{docId}/content                    -> { type: 'markdown'|'text'|'unsupported', content, truncated }
POST   /files/delete      { ids: [] }            -> { deleted: string[] }
POST   /files/{docId}/move { folder_id }         -> KnowledgeBase
```

单项字段：

```json
{
  "id": "doc_001",
  "folderId": "kb_wukong",
  "name": "悟空产品白皮书_v2.pdf",
  "ext": "pdf",
  "size": 4682342,
  "chunks": 128,
  "updatedAt": "2025-08-17T10:24:00+08:00"
}
```

切片段 `{ "index": 1, "title": "产品概述", "content": "【产品概述】…", "tokens": 128, "page": 1 }`（`title` 可选，缺省时前端从 content 的 `【】` 前缀解析）。删除/移动会直接修改 PostgreSQL 元数据，删除同时清理原始文件。

### 智能助手页（/chat，真实接口）

三段式布局，拆成三个组件 + 一个 Pinia store；页面没有演示/真实开关，固定调用后端：

| 位置 | 文件 | 职责 |
|---|---|---|
| 左栏 | `components/chat/ChatSidebar.vue` | 「添加对话」、**知识库下拉框**（默认「全部知识库」，选项与资料管理页同源）、搜索、按**今天 / 昨天 / 更早**分组、悬停删除、当前会话高亮；底部显示当前登录用户的头像 + 显示名 + 所在部门（取自注册时选的部门） |
| 中间 | `components/chat/MessageList.vue` | 用户消息靠右紫色气泡、助手消息靠左白卡 + Markdown 渲染 + 引用来源列表、自动滚到底部 |
| 底部 | `components/chat/ChatComposer.vue` | 自适应高度输入框，**Enter 发送 / Shift+Enter 换行**（输入法组词时不误发） |
| 状态 | `stores/chat.ts` | 会话列表、当前会话、消息流、`sending` 状态、日期分组 |
| 接口 | `api/chatSessions.ts` | 会话 / 消息的增删查（真实接口） |

Markdown 渲染走 `utils/markdown.ts`：`marked`（gfm + breaks）转 HTML，再用 `DOMPurify` 净化，最后 `v-html` 输出；没有 DOM 的环境（SSR / Node 脚本）里 DOMPurify 不可用，会自动降级成纯文本，避免把未净化的 HTML 塞进页面。

对应接口：

```
GET    /api/chat/sessions                          -> ChatSession[]
POST   /api/chat/sessions         { title }        -> ChatSession
DELETE /api/chat/sessions/{id}                     -> { deleted: true }
GET    /api/chat/sessions/{id}/messages            -> ChatMessage[]
POST   /api/chat/sessions/{id}/messages { content } -> ChatMessage
```

```json
// ChatMessage
{
  "id": "m_001_2",
  "sessionId": "cs_001",
  "role": "assistant",
  "content": "### 结论\n\n支持 **混合检索**…",
  "createdAt": "2026-11-19T10:21:00.000Z",
  "citations": [{ "id": "cite_01", "title": "产品白皮书 v2.pdf", "chunkNo": 12, "score": 0.0328, "similarity": 0.59, "scoreType": "cosine" }]
}
```

> 发送流程是「乐观更新」：先把用户消息插进列表（立刻可见），再通过 SSE 逐段追加助手消息；失败时保留已生成内容并在输入框上方显示错误，不会丢用户输入。引用卡片展示 `similarity`（语义相似度）或精排分，`score` 只用于排序。

#### 流式问答（SSE）

发送固定走 `src/api/chat.ts` 的 `streamAnswer()`：

```
POST /api/chart                      ← 注意后端拼写是 /chart
headers: { Content-Type: application/json, token: <resolveToken()> }
body:    { question, department_id, session_id, knowledge_base_id }
```

`knowledge_base_id` 取自左栏「知识库」下拉（`stores/knowledge.ts` 的 `currentId`）：为空表示部门全部知识库，非空时后端对 Milvus 向量召回和 PostgreSQL BM25 都加 `knowledge_base_id` 过滤，缓存键也包含该 ID，避免切换知识库后命中旧答案。

为什么不用 axios：浏览器里 `responseType: 'stream'` 拿不到可读流，只有 `fetch` + `response.body.getReader()` 才能边收边渲染。token 仍复用 `http.ts` 的 `resolveToken()`（环境变量 > `localStorage.rag_token` > `dev-token`），保证优先级不漂移。

后端按 SSE 逐行下发，前端按行解析 `data:`（跳过空行与 `:` 心跳注释，`data: [DONE]` 结束）：

```
data: {"type":"delta","content":"产品白皮书里提到的"}
data: {"type":"delta","content":"核心能力有："}
data: {"type":"citations","citations":[{"file_name":"产品白皮书 v2.pdf","chunk_index":12,"similarity":0.59,"score":0.0328,"scoreType":"cosine"}]}
data: {"type":"done","session_id":"cs_stream_1"}
data: [DONE]
```

兼容性做的几件事：

- 增量字段认 `delta` / `content` / `text` / `answer` / `token`，`type` 认 `delta` / `done` / `end` / `error`
- 引用字段认 `file_name`·`filename`·`title` + `chunk_index`·`chunk_no` + `score`·`similarity`，分值 > 1 时按百分制归一化
- 网关降级成整包 JSON（`Content-Type: application/json`）也能渲染，不会白屏
- 非 2xx 时从 `detail` / `message` / `error` 提取文案（兼容 FastAPI 的 `[{msg}]` 数组）

交互：

- 助手气泡是**逐段长出来**的（先插一条空的助手消息，`onDelta` 往里追加），末尾带闪烁光标
- 生成过程中输入框上方出现「停止生成」，点击走 `AbortController.abort()`，**已生成的部分保留**
- 回答结束后在气泡下方展示「引用来源 n」列表：文件名 + `切片 #12` + `相似度 92%`

### 工单中心（/orders，真实接口）

`src/views/OrdersView.vue` + `src/api/order.ts`。列表、新建、详情抽屉三块：

- **状态筛选 tab**：全部 / 待处理 / 处理中 / 已解决 / 已关闭，每个 tab 带数量角标（`counts` 由接口返回，后端不返回时用当前页数据兜底）
- **表格**：编号、标题（含描述首行）、状态胶囊、优先级、处理人（首字头像）、更新时间、操作；点行或「查看」打开右侧抽屉
- **新建工单对话框**：标题（必填，≤100 字）、描述（≤500 字）、优先级、处理人；提交到后端后刷新列表并回到第一页
- **详情抽屉**：元信息（处理人 / 提交人 / 创建时间 / 更新时间）、问题描述、流转按钮、评论输入与列表、事件时间线

状态流转规则写在 `STATUS_FLOW`，按钮文案在 `STATUS_ACTIONS`：

| 当前状态 | 可流转到 |
|---|---|
| 待处理 `pending` | 处理中（开始处理） |
| 处理中 `processing` | 已解决（标记已解决） |
| 已解决 `resolved` | 已关闭（关闭工单）/ 待处理（重新打开） |
| 已关闭 `closed` | 待处理（重新打开，需二次确认） |

页面没有演示/真实开关，固定调用后端；非法流转由后端返回 400，前端展示错误消息。

接口：

```
GET    /api/orders?status=&keyword=&page=&page_size=   -> { total, items, counts? }
POST   /api/orders        { title, description, priority, assignee_id } -> OrderItem
PATCH  /api/orders/{id}/status   { status }            -> OrderItem
POST   /api/orders/{id}/comments { content }           -> OrderComment
GET    /api/orders/{id}/events                          -> OrderEvent[]
GET    /api/orders/assignees                           -> OrderAssignee[]
```

```json
// OrderEvent
{
  "id": "evt_0008",
  "orderId": "order_001",
  "type": "status",
  "from": "pending",
  "to": "processing",
  "actor": "林工",
  "content": "状态变更为「处理中」",
  "createdAt": "2026-11-19T07:12:00.000Z"
}
```

`type` 取 `created` / `status` / `reopened` / `comment` / `assignee`，前端按类型给时间线节点上不同颜色（创建灰、流转紫、重开橙、评论绿）。新建、流转、评论与事件记录都持久化在 MongoDB，刷新页面后仍保留。

### 法务审查（/legal，真实接口）

`src/views/LegalView.vue` + `src/components/legal/` + `src/api/legal.ts`。左边合同正文、右边风险清单：

- **富文本编辑器**：TipTap（`@tiptap/vue-3` + `starter-kit` + `extension-placeholder`）。正文可以直接编辑
- **自定义节点 `clauseParagraph`**：继承 `Paragraph`，多带 4 个属性 —— `clauseId`（`data-clause-id`）、`clauseTitle`、`risk`（`data-risk`，渲染成左侧色条）、`resolved`（`data-resolved`）。它的 `parseHTML` 规则限定 `p[data-clause-id]` 且 **`priority: 70`**，只接带属性的段落；普通 `<p>` 仍由内置 `paragraph` 解析
- **右侧风险面板**：按 高→中→低 排序，未解决的在前；每条显示等级、条款标题、风险说明、可展开的修订建议；点风险项 → 正文对应条款 `scrollIntoView` 并用 ProseMirror Decoration 闪一下
- **一键应用修订**：先用 `setNodeMarkup` 把该段落标成 `resolved` + 风险等级，再 `insertText` 替换段落正文（标题段落独立，不会被一起替换）
- **工具栏**：上传合同 docx（`el-upload` 手动上传）、导出下载、撤销、刷新、法规入库；没有演示/真实开关，固定调用后端

> ⚠️ 两个 TipTap 坑（都踩过，已修）：
> 1. **不要 `StarterKit.configure({ paragraph: false })`**：`listItem` 的内容声明里写着 `paragraph block*`，删掉 `paragraph` 后 `new Schema()` 直接抛 `SyntaxError: No node type or group 'group paragraph' found`，整个页面白屏、路由像卡死。自定义 `clauseParagraph` 只认 `p[data-clause-id]` 就够了。
> 2. **自定义节点的 `parseHTML` 必须给 `priority`**：ProseMirror 默认优先级 50 且按注册顺序匹配，`paragraph` 的「任意 `<p>`」规则会先命中，导致 `data-clause-id` 全丢。提到 70 才抢得过来。
> 3. 定位高亮也不能直接 `classList.add('is-flash')`：编辑器重绘会抹掉它，得用 `Decoration.node()` + 事务 meta（见 `clauseParagraph.ts` 的 `ClauseFlash`）。

> TipTap v3 的 `useEditor` 是在 `onMounted` 里才 `new Editor()`，所以 SSR 天然安全，不需要 v2 的 `immediatelyRender: false`；代价是首屏渲染时编辑器内容为空，正文在挂载后才灌入（代码里用 `pendingHtml` + `watch(editor)` 处理「合同先到、编辑器后到」的时序）。

接口（全部需要登录，`LegalView` 直接调用）：

```
GET    /api/legal/contracts                          -> LegalContract[]（最新在前）
POST   /api/legal/contracts        (multipart file)  -> LegalContract   // 上传 docx，201
GET    /api/legal/contracts/{id}                     -> LegalContract
POST   /api/legal/contracts/{id}/patches {risk_ids}  -> {contract, patches}
POST   /api/legal/contracts/{id}/export              -> {downloadUrl, fileName}
GET    /api/legal/contracts/{id}/download            -> Blob（docx）
POST   /api/legal/knowledge/ingest (multipart file)  -> {knowledgeBaseId, documentId, chunks}
```

- 上传后后端解析 `第X条` 条款并调用 Qllm 审查，真实模型单份约需数十秒；无 Key/失败时用内置规则兜底；
- 「一键应用修订」调用 patches，后端按 `suggestion` 替换条款并记录补丁，前端用返回的 contract 重建正文；
- 导出由后端生成 docx（修订后正文 + 审查意见），前端再调 download 取文件；
- 导出文件保存在后端 `data/legal_exports/{contract_id}.docx`。

```json
// RiskItem
{
  "id": "risk_001",
  "clauseId": "clause_2",
  "clauseTitle": "第二条 合同价款与支付方式",
  "level": "high",
  "title": "首付款比例过高",
  "reason": "签约后 7 日内预付 50%，甲方资金占用与履约风险偏大。",
  "suggestion": "签约后 10 个工作日内支付合同总价款的 30%…",
  "resolved": false
}
```

页面不再包含 mock 合同、`resetMockContract()` 或演示开关；打开时加载后端最新的合同，没有合同时正文和风险面板为空，上传 `.docx` 后展示解析与审查结果。法规入库上传的文件进入后端 `dept_legal` 部门下的「法务知识库」，不会混入业务知识库。

### 问答评测（/eval，真实接口）

`src/views/EvalView.vue` + `src/api/eval.ts`。两栏布局：左边**评测集列表**（选中项左侧紫条），右边当前评测集的**详情 + 运行历史**。

- 新建 / 编辑评测集：名称必填、≤50 字；描述 ≤200 字；重名会被接口拒绝（`评测集「x」已存在`）。列表项双击也能改名。
- **编辑题目**：弹窗里逐条增删用例（问题 + 期望答案），问题 ≤200 字、期望答案 ≤500 字。
- **运行评测**：点下后由后端创建 `running` 记录并逐题调用真实 RAG 问答链，前端每 400ms 轮询 `getRun`（最多约 2 分钟），完成后提示「评测完成：通过 x/y，平均分 z」并自动打开结果抽屉。
- **运行历史**列：时间 / 状态（`running` `completed` `failed`，绿黄红三色）/ **召回命中率** / **引用有效率** / **平均耗时**。点行打开结果抽屉。
- **结果抽屉**：五项汇总（发起时间、状态、召回命中率、引用有效率、平均耗时）+ 按「全部 / 通过 / 未通过」过滤 + 逐题表格（问题、期望答案与实际回答、得分、是否通过）。
- 通过线为 `PASS_SCORE = 0.6`；后端按关键词覆盖率（60%）、答案命中（25%，期望答案完整出现在实际回答中）与文本相似度（15%）合成得分。每条结果还带 `keywordCoverage/answerMatch/textSimilarity` 三个分项，以及 `recall`（是否召回命中）、`citationOk`（引用是否有效）、`latencyMs`，由真实问答结果计算。

```
GET    /api/eval/sets                          -> EvalDataset[]
POST   /api/eval/sets              { name, description } -> EvalDataset
PUT    /api/eval/sets/{id}         { name, description } -> EvalDataset
DELETE /api/eval/sets/{id}                         -> { deleted: true }
POST   /api/eval/sets/{id}/cases   { question, expected } -> EvalDataset
DELETE /api/eval/sets/{id}/cases/{caseId}          -> EvalDataset
POST   /api/eval/sets/{id}/runs                    -> EvalRun（先返回 running）
GET    /api/eval/runs?dataset_id&page&page_size    -> { total, items }
GET    /api/eval/runs/{runId}                      -> EvalRun
```

```json
// EvalRun
{
  "id": "run_ab12cd",
  "datasetId": "ds_001",
  "datasetName": "产品白皮书问答",
  "status": "completed",
  "startedAt": "2026-11-19T09:35:00.000Z",
  "finishedAt": "2026-11-19T09:35:01.200Z",
  "total": 8,
  "passed": 5,
  "avgScore": 0.798,
  "recallRate": 0.75,
  "citationRate": 0.75,
  "avgLatencyMs": 855,
  "results": [
    {
      "id": "res_x1",
      "question": "产品白皮书中提到的核心能力有哪些？",
      "expected": "混合检索、引用溯源、可编排的知识入库流水线。",
      "answer": "混合检索、引用溯源、可编排的知识入库流水线。",
      "score": 0.85,
      "passed": true,
      "recall": true,
      "citationOk": true,
      "latencyMs": 761
    }
  ]
}
```

页面不再提供「真实接口 / 演示数据」开关和「复位数据」按钮，全部读写后端 `/api/eval/*`。新建的评测集用例数为 0，直接点运行会提示「该评测集还没有用例」。

### 审计日志（/audit，真实接口）

`src/views/AuditView.vue` + `src/api/audit.ts`。

- 顶部一排统计卡：**日志总量**、**动作类型数**，再按动作拆开（`http.get` `http.post` `http.delete` `qa.chat` `eval.run` `http.put`）
- 筛选条：动作（关键字，同时匹配动作名、路径、方法，如 `qa` / `http.post` / `eval`）、操作者（用户标识）、时间范围（起止日期，含结束日当天）；回车或点「查询」触发，有筛选时出现「重置」
- 表格列：时间（`YYYY/MM/DD HH:mm:ss`）、动作（等宽浅灰标签）、操作者（等宽）、状态（2xx 绿 / 4xx 橙 / 5xx 红）、详情（等宽 JSON：`{"path":…,"method":…,"latency_ms":…,"ip":…}`）
- 分页 `total, sizes, prev, pager, next, jumper`，可选 20 / 50 / 100 条

```
GET /api/audit/logs?action&actor&start_date&end_date&page&page_size
    -> { total, items, stats }
GET /api/audit/stats?action&actor&start_date&end_date -> AuditStats
```

`AuditLog` 结构：

```json
{
  "id": "log_0001",
  "time": "2026-11-19T09:55:34.881Z",
  "action": "http.get",
  "actor": "dev-token",
  "status": 200,
  "detail": { "path": "/audit/logs", "method": "GET", "latency_ms": 437.9, "ip": "10.0.3.17" }
}
```

`stats` 由后端按**当前筛选条件**的全量数据算出（不是只算当前页），所以翻页时统计卡不会跳。页面固定调用真实 `/api/audit/logs` 与 `/api/audit/stats`，没有演示数据、开关或复位按钮；只有携带合法 token 的请求才会写入日志。

### Sass

全局样式统一在 `src/assets/styles/index.scss` 汇总，由 `main.ts` 引入一次；变量写在 `_variables.scss`。

组件内使用变量：

```scss
<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.title { color: $primary; }
</style>
```

### 登录 / 注册（/login、/register，默认 mock，可单独接后端）

`src/views/LoginView.vue`、`src/views/RegisterView.vue` + `src/api/auth.ts` + `src/stores/user.ts`，两个页面共用 `src/components/auth/AuthShell.vue` 的左右分栏外壳（左侧蓝色品牌区：渐变 + 网格纹理 + 底部柔光；右侧居中表单；不套侧边栏布局）。

- **只切换认证到真实后端**：在 `.env.local` 写 `VITE_USE_MOCK_AUTH=false`，登录/注册/`me`/`logout` 走 `http://localhost:8000`，其余页面仍保持各自的 mock；不设置该变量时回退到全局 `VITE_USE_MOCK`。真实模式需先启动后端，且后端同时兼容 `token` 与 `Authorization: Bearer` 请求头
- 资料管理与知识入库两个模块固定走真实后端，上传 FormData 包含 `files`、`knowledge_base`、`knowledge_base_name`、`department_id`
- mock 模式下的测试账号 **admin / 123456**（另有 front / 123456），点登录表单底部那行提示可一键填入；真实模式下该提示会自动隐藏
- 登录/注册成功后：token 写入 `localStorage.rag_token`、用户信息写入 `rag_user`；`http.ts` 的 `resolveToken()` 与流式问答的 `fetch` 都会自动带上，无需手动改任何请求
- 刷新页面由 `stores/user.ts` 的 `restore()` 恢复登录态；顶栏头像下拉可以「退出登录」（清 token + 用户信息后回登录页）
- **路由守卫**（`src/router/index.ts`）：未登录访问任何业务页 → `/login?redirect=<原路径>`，登录成功后原路返回；`meta.public` 的 `/login`、`/register` 对未登录放行，已登录访问则送回知识库。守卫只依赖 `localStorage`，不依赖 Pinia 是否已初始化
- **登录过期（HTTP 401）自动跳登录页**：`http.ts` 的响应拦截器发现 401 → 先 `clearAuthStorage()`（清 `rag_token` / `rag_user`，否则守卫会拿旧 token 把人送回去）→ 弹一次「登录已过期，请重新登录」→ 回调 `onUnauthorized`（`main.ts` 里注册，用 `router.replace` 带 `redirect` 跳 `/login`）；并发请求在 1.5s 内只处理一次。页面自己的 catch 里用 `isUnauthorized(err)` 跳过重复的错误提示

注册页字段与校验（与后端保持同一套文案）：

| 字段 | 规则 |
|---|---|
| 账号 | `^[a-zA-Z0-9_]{3,20}$`，重名提示「账号已存在，请直接登录」 |
| 密码 / 确认密码 | 6~32 位，两次必须一致 |
| 显示名 | 选填，最多 20 字；留空时默认用账号 |
| 部门 | 下拉：悟空 RAG 工作台 / 客户成功部 / 法务部 / 运维部 |

注册成功即登录（mock 会把账号加进内存账号表，刷新后失效；真实模式写入后端 MongoDB），并带着 `redirect` 跳回原页面。

```
POST /api/auth/login    { username, password }                        -> { token, user }
POST /api/auth/register { username, password, display_name, department_id } -> { token, user }
GET  /api/auth/me                                                     -> AuthUser
POST /api/auth/logout                                                 -> { ok: true }
```

```json
// AuthUser
{
  "id": "u_admin",
  "username": "admin",
  "displayName": "管理员",
  "role": "系统管理员",
  "departmentId": "dept_wukong",
  "departmentName": "悟空 RAG 工作台"
}
```

mock 模式下 `login()` 本地校验账号密码并生成 `mock-token-<username>-<时间戳>`；缓存被改坏（`rag_user` 不是合法 JSON）时按**未登录**处理，不会卡在空白页。

## 全局布局 AppRootShell

路由结构为「布局路由 + 子路由」，`App.vue` 只留一个 `<router-view />`：

```
/ (AppRootShell, redirect -> /kb)
├── /kb                          知识入库    KnowledgeBaseView.vue
├── /docs                        资料管理    DocumentManagementView.vue
├── /kb/f/:folderId              文件夹详情  FolderDetailView.vue
├── /kb/f/:folderId/d/:docId     文档详情    FileDetailView.vue
├── /chat                        智能助手    ChatView.vue
├── /orders                      工单中心    OrdersView.vue
├── /legal                       法务审查    LegalView.vue
├── /eval                        问答评测    EvalView.vue
└── /audit                       审计日志    AuditView.vue
```

- 骨架：`el-container` > `el-aside`（品牌 + 「知识入库 / 资料管理」胶囊切换 + `el-menu`）+ `el-container` > `el-header` + `el-main`（`<router-view>`）。
- 「知识入库 / 资料管理」是侧边栏顶部的一组**左右并排的胶囊切换**（`<nav class="shell__modules">` 里的两个 `<RouterLink class="module-chip">`）：图标在上、文字在下；当前页为紫色渐变块，另一项透明、hover 轻微提亮；容器为半透明圆角底板 + 细边框。折叠侧边栏时两个胶囊改为竖排、只留图标。
- 其余 5 项走 `el-menu`：高 46px、圆角、`margin: 2px 8px`，选中项紫色渐变 + 柔和投影。
- 菜单高亮：胶囊用 `:class="{ 'is-active': activeMenu === item.path }"`，`el-menu` 用 `:default-active="activeMenu"`；`activeMenu` 取 `route.path` 的一级路径，因此 `/kb/123` 这类子路径仍高亮「知识入库」。**特例**：文件夹/文档详情挂在 `/kb/f/...` 下，但逻辑上属于资料管理，`activeMenu` 对这些路径返回 `/docs`。
- 9 个页面全部**懒加载**（`() => import(...)`），构建后各自独立 chunk，首屏不加载业务页。
- 侧边栏折叠状态存在 Pinia `useAppStore`，并持久化到 `localStorage`（键 `wukong:sidebar-collapsed`）。
- 图标：`@iconify/vue` 的 `<Icon icon="mdi:xxx" />`，随 `el-icon` 一起用。

> 注意：`@iconify/vue` 默认在**运行时**从 `api.iconify.design` 拉取图标数据。若部署在无外网的内网环境，图标会空白，需改用 `@iconify-json/mdi` + `unplugin-icons` 做离线打包。

## 关于 App.vue

`App.vue` 保持为空壳（无业务内容、无逻辑），只保留 `<router-view />` 作为路由出口；页面内容由 `layouts/AppRootShell.vue` 及其子路由渲染。若把 `router-view` 去掉，路由将无处渲染导致白屏。
