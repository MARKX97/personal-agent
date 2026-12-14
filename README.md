# 个人知识库 RAG Agent

把个人笔记和项目档案整理成可检索、可对话的知识库 Agent。项目采用 FastAPI、Python 3.12、PostgreSQL（pgvector 向量检索 + ParadeDB pg_search 全文检索）；后续计划加入 LangGraph Agent 和 React 聊天界面。

> 数据管道、混合检索和 LangGraph Agent 问答已实现，22 篇文档已入库；每次问答有上下文预算，token 用量和费用可以查询。Web 界面尚未实现。

## 项目结构

- `backend/`：Python 后端与 AI 代码，采用 `src/knowledge_assistant/` 布局。
- `docs/`：项目决策、架构、里程碑和开发约定。
- `yuque_docs/`、`project_docs/`：本地语料目录，不提交到仓库。
- `Makefile`：依赖安装、检查和本地运行入口。
- `docker-compose.yml`：本地 PostgreSQL（pgvector + pg_search）与应用服务。

## 环境要求

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker Compose

## 开始使用

```bash
make install
cp backend/.env.example backend/.env
make db-up
make ingest   # 首次入库，同时建立向量数据和关键词索引
make smoke
```

服务启动后：

- 健康检查：<http://127.0.0.1:8000/health>
- PostgreSQL：`127.0.0.1:5433`
- 问答：`POST /api/ask`，请求体 `{"question": "问题", "history": [{"question": "上一轮问题", "answer": "上一轮回答"}]}`（`history` 可省略）；返回回答、引用、工具调用记录、token 用量和费用。模型响应超过 60 秒时返回 504。
- 运行记录与费用：`GET /api/runs?limit=20`（最近的问答），`GET /api/runs/summary?days=7`（按北京时间自然日汇总用量和费用，`days` 包含今天）。

问答需要在 `backend/.env` 配置模型密钥；`make db-up` 启动的应用容器目前没有读取这些密钥，问答请用 `make run` 启动的本地后端。

停止服务：

```bash
make db-down
```

也可以只运行本地后端（需先启动数据库，并在 `backend/.env` 配置 `DATABASE_URL`）：

```bash
make run
```

## 常用命令

```bash
make check   # 格式、lint、类型、分层依赖和测试
make smoke   # 检查数据库连接、pgvector、关键词索引和运行记录表
```

## 文档

- [项目宪法](docs/PROJECT_SUMMARY.md)：产品范围与已确认决策
- [架构与工作顺序](docs/ARCHITECTURE.md)：模块边界、里程碑和完成标准
- [开发约定](docs/HARNESS.md)：协作流程和工程约定
- [决策日志](docs/DECISIONS.md)：决策背景与取舍
- [AI 项目地图](AGENTS.md)：编码工具入口、常用命令和当前进度
