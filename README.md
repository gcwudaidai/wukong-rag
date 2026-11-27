# wukong-rag（悟空 RAG）

面向企业知识库的 RAG 问答系统，包含 FastAPI 后端与 Vue 3 前端。

- **wukong-rag-service** — Python / FastAPI 后端：文档解析与切分、混合检索（稠密 + BM25 + RRF）、重排、RAG 问答、三级意图路由（L1 规则 / L2 Qwen2.5-0.5B / L3 兜底）、质量门禁（Ragas）。
- **wukong-rag-web** — Vue 3 + TypeScript + Vite 前端：登录、对话、知识库管理、工单与评测页面。

## 目录结构

```
wukong-rag-service/   后端服务
  app/                业务代码（api / rag / intent / datas ...）
  docs/               设计文档与测评报告
  quality/            Ragas 质量流水线与标注数据
  demo_data/          演示数据
  scripts/            数据初始化与工具脚本
  tests/              单元测试
wukong-rag-web/       前端（Vue 3 + Vite）
  src/                页面、组件、API 封装
```

## 快速开始

### 后端

```bash
cd wukong-rag-service
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # 按需填写数据库 / 模型 / API Key
uvicorn app.main:app --reload --port 8000
```

### 前端

```bash
cd wukong-rag-web
npm install
npm run dev                      # 默认 http://localhost:5173
```

## 配置说明

- 后端配置项见 `wukong-rag-service/.env.example`（真正的 `.env` 不入库）。
- 意图路由模型默认路径 `E:\ai_models\Qwen2.5-0.5B-Instruct`，可在 `app/intent/.env.example` 中调整；默认关闭（`INTENT_ENABLED=false`）。
- 安全改造与本地运行说明见 `wukong-rag-service/docs/安全改造与本地运行指南.md`。

## 文档

- 意图路由实现与实测：`wukong-rag-service/docs/intent_routing_report.md`
- 质量闭环（Ragas）：`wukong-rag-service/docs/quality_closure_report.md`
- Ragas 流水线说明：`wukong-rag-service/docs/ragas_quality_pipeline.md`

## License

仅供学习与内部使用；如需开源请补充 LICENSE。
