# 个人知识库 RAG Agent

把个人语雀笔记和 GitHub 项目档案整理成可检索、可对话的知识库。提问后由 Agent 检索笔记、给出带引用的回答；笔记里没有足够依据时会拒答。

单用户、本地运行的内部工具，没有登录和权限系统。当前状态：数据管道、混合检索、Agent 问答、Web 聊天界面和本地笔记工具均已实现，里程碑 M0–M8 已完成。

## 功能

- **入库与治理**：读取 `yuque_docs/`、`project_docs/` 里的 Markdown，按结构切块，图片文字自动识别后一并入库；重复文件和未改动的文件会跳过。
- **混合检索**：向量检索（pgvector）与关键词检索（BM25）各取一批结果后合并排序。命中被切开的代码块时，取回并拼成完整的代码。
- **Agent 问答**：Agent 可多次检索再回答，回答带可点击的引用；证据不足时明确拒答；支持多轮对话。
- **流式输出**：界面上回答逐字显示，同时展示检索进度、工具调用和费用。
- **本地笔记**：Agent 可以列出、新建、追加 `agent_notes/` 里的笔记；覆盖和删除需要你在界面上确认。`yuque_docs/` 和 `project_docs/` 只读。
- **用量记录**：每次问答的 token 用量和费用写入数据库，可通过接口查询。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI、Python 3.12、uv |
| Agent | LangGraph（ReAct 循环） |
| 数据库 | ParadeDB 镜像：PostgreSQL 16 + pgvector + pg_search |
| 模型 | 默认用阿里云百炼的通义 embedding 和 Qwen 对话模型，可在配置里更换 |
| 前端 | React、TypeScript、Tailwind、Vite |
| 运行 | Docker Compose（数据库、后端、托管前端的 nginx） |

## 项目结构

```
backend/        后端与 AI 代码，Python 项目（src/knowledge_assistant/ 布局）
frontend/       React 聊天界面
docs/           项目决策、架构、开发约定
Makefile        安装、检查、运行、评估的统一入口
docker-compose.yml   数据库、后端、前端三个服务
yuque_docs/     语雀导出的笔记（只读，不入 git）
project_docs/   GitHub 项目档案（不入 git）
agent_notes/    Agent 生成的本地笔记（不入 git）
```

## 环境要求

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker Compose
- Node.js 22（版本见 `frontend/.nvmrc`，建议用 nvm 安装）；包管理用 pnpm，由 corepack 按项目设定提供

## 开始使用

```bash
make install                          # 安装前后端依赖
cp backend/.env.example backend/.env  # 然后填入模型密钥
make db-up                            # 启动数据库、后端和前端
make ingest                           # 首次入库，同时建立向量数据和关键词索引
make smoke                            # 检查数据库可用、索引已建立
```

启动后：

- 聊天界面：<http://127.0.0.1:8088>
- 健康检查：<http://127.0.0.1:8000/health>
- PostgreSQL：`127.0.0.1:5433`

首次入库前，把语雀笔记导出为 Markdown 放进 `yuque_docs/`。GitHub 项目档案用 `make sync-github` 生成初稿后放进 `project_docs/`。入库会调用 embedding 接口并产生费用。

后端接口：

| 接口 | 作用 |
|---|---|
| `POST /api/ask` | 问答，返回回答、引用、工具调用记录、token 用量和费用；可带 `history` 表示之前的多轮对话 |
| `POST /api/ask/stream` | 同上，以 SSE 流式推送进度和回答，界面使用这个接口 |
| `POST /api/ask/confirm`、`POST /api/ask/confirm/stream` | 对等待确认的操作（覆盖、删除笔记）给出确认或取消 |
| `GET /api/runs`、`GET /api/runs/summary` | 查询问答记录，以及按天汇总的用量和费用 |

停止服务用 `make db-down`。

## 开发

前端开发用 `make dev`（<http://localhost:5173>），后端用 `make run` 在本机启动并自动重载；两者都需要先 `make db-up` 启动数据库。

```bash
make check           # 全部检查：格式、lint、类型、分层依赖、前后端测试。提交前必须通过
make smoke           # 检查数据库连接、pgvector、关键词索引和运行记录表
make eval-retrieval  # 检索评估：在评估集上计算 Hit@5
make eval-agent      # Agent 评估：检索命中率和无答案题的拒答情况
```

## 文档

- [项目宪法](docs/PROJECT_SUMMARY.md)：产品范围与已确认决策
- [架构与工作顺序](docs/ARCHITECTURE.md)：模块边界、里程碑和完成标准
- [开发约定](docs/HARNESS.md)：协作流程和工程约定
- [决策日志](docs/DECISIONS.md)：每个方向性决策的背景、理由、讨论过程和代价
- [AI 项目地图](AGENTS.md)：编码工具入口、常用命令和当前进度
