# AGENTS.md

给 AI 看的项目地图。改动代码前先读完本文件，再按需查阅下面的详细文档。

## 项目是什么

把个人语雀知识库（前端和全栈学习笔记）做成可检索、可对话的 RAG Agent。单用户、本地运行的内部工具，没有登录和权限系统。

- `docs/PROJECT_SUMMARY.md`：项目宪法，所有已定决策。与它冲突时以它为准。
- `docs/ARCHITECTURE.md`：分层、目录、里程碑（M0–M8，每个里程碑的步骤与门禁）、待定项。
- `docs/HARNESS.md`：开发约定，与编码工具无关：协作规则、每个里程碑的循环、踩坑记录。动手前必读。
- `docs/DECISIONS.md`：决策记录，每个方向性决定的背景、理由和讨论过程。想知道"为什么这么定"时查它；有新决策时当场在这里追加，写明发生的背景。

换用其他 AI 编码工具（Codex、Claude Code 等）时入口相同：本文件是统一入口，`CLAUDE.md` 只负责把本文件和 `docs/HARNESS.md` 导入 Claude Code。

## 常用命令（在仓库根目录执行）

```bash
make install      # 安装依赖（按 backend/uv.lock 锁定的版本）
make check        # 全部检查：格式、lint、类型、分层依赖、测试。提交前必须全绿
make db-up        # 启动 docker-compose 里的数据库（本机 5433 端口）和应用
make db-down      # 停止 docker-compose 服务
make smoke        # 检查数据库可用、pgvector 已启用且关键词索引已建立（需先 make db-up、make ingest）
make run          # 本地启动后端，地址 http://127.0.0.1:8000
```

首次使用：`make install`，然后 `cp backend/.env.example backend/.env`。

## 目录职责

```
yuque_docs/                 语雀导出的笔记，可信源之一，只读
project_docs/               GitHub 自建项目档案，可信源之二，脚本生成初稿 + 人工补写，不入 git
docs/HARNESS.md              开发约定：协作规则、里程碑循环、踩坑记录（给所有 AI 编码工具）
docs/DECISIONS.md            决策记录：每个方向性决定的背景、理由与讨论过程
CLAUDE.md                   仅为 Claude Code 存在：导入 AGENTS.md 与 HARNESS.md
backend/                    后端与 AI，同一个 Python 项目（uv 管理，Python 3.12）
  pyproject.toml            依赖和全部工具配置都在这一个文件里
  src/knowledge_assistant/
    api/                    HTTP 接口（FastAPI 路由）
    ai/agent/               Agent 编排、工具、提示词
    ai/retrieval/           检索、融合、引用组装
    ai/pipeline/            文档登记、质量校验、切块、embedding、入库
    repo/                   数据库读写、表结构、扩展、BM25 关键词索引
    domain/                 纯数据类型
    config.py               配置（来自环境变量或 backend/.env）
    observability/          日志、运行记录、成本统计
  tests/                    pytest 测试
  scripts/                  辅助脚本
docker-compose.yml          ParadeDB 镜像（PostgreSQL 16 + pgvector + pg_search，本机 5433）和应用（本机 8000）
frontend/                   React + Tailwind 前端，M7 才创建
```

## 分层规则（由 `make check` 中的 import-linter 强制检查）

依赖只能向下，下层不得 import 上层：

```
api → ai.agent → ai.retrieval → ai.pipeline → repo → domain
```

`domain` 不依赖任何其他层。`config` 和 `observability` 可以被任意层引用，它们自己不引用业务层。

## 代码规则

- 全部函数带类型注解，mypy 严格模式必须通过。
- 格式和 lint 用 ruff，配置在 `backend/pyproject.toml`。
- 每个新功能都要有 pytest 测试；行为变化先改测试。
- 数据库相关逻辑放在 `repo/`，接口层不直接写 SQL。
- 密钥和本机配置只放 `backend/.env`，该文件不入库；新增配置项时同步更新 `.env.example`。
- 数据治理规则以宪法为准：文件级 hash 查重、字符数少于 200 不入库、hash 未变则跳过。

## 禁止事项

- 不要修改 `yuque_docs/` 里的任何文件。
- 不要自动 `git commit` 或 `git push`：完成并验证后汇报改动，等 Mark 下达指令。提交前验证和提交信息的写法见 `docs/HARNESS.md` 第三节。
- 不要删除文件或目录，除非是本次任务明确要删除的代码文件；其他删除必须先询问。
- 不要绕过 `make check`，不要为了让检查通过而放宽检查规则。
- 不要引入新的大型依赖，先在 `docs/ARCHITECTURE.md` 记录理由。

## 工作流程

1. 开始前读 `docs/HARNESS.md`，确认当前里程碑的范围和"开始前需确认"的事项，见 `docs/ARCHITECTURE.md` 第五节。
2. **先更新文档，再改代码**：先同步受本次改动影响的项目文档和配置说明；方向性决策当场记录到 `docs/DECISIONS.md`，涉及架构的同步更新 `docs/ARCHITECTURE.md`。文档更新后再实现代码，完成时核对文档与实现一致。
3. 实现后运行 `make check`；涉及数据库的改动再运行 `make smoke`。
4. 汇报：改了哪些文件、检查结果、新概念的大白话解释。
5. 进度变化时更新本文件下面的"当前进度"。

## 当前进度

- M0 脚手架与最小 harness：已完成（`make check` 全绿，应用可连上数据库并启用 pgvector）。
- 评估集：`backend/evals/retrieval_v1.json` 1.1.0（51 题：直述 31、换说法 13、无答案 7，指标 Hit@5）；1.0.0 为 50 题，1.1.0 的改动（q32 改标为有答案、新增 q51）见 D-028。
- embedding 模型：通义 text-embedding-v4（阿里云百炼，1024 维），模型名、接口地址、密钥放在配置里。
- M1 数据管道 v1 与治理：已完成；Unstructured 切块器（D-042）加代码块单独成块（D-044）后，22 篇文档、827 个 chunk 已入库（19 yuque、3 github），其中 426 个代码子 chunk 分属 413 个代码块，14 篇含图片 OCR、75 个 OCR chunk；3 份 GitHub 项目档案已补充实现、场景和工程经验。
- M2 检索 v1：已完成；向量检索、证据组装、百炼 Qwen3.8 Flash 问答与引用校验已实现；测试和数据库 smoke 通过；50 题评估 Hit@5 为 42/43（97.7%），7 道无答案题共检回 17 篇文档；真实问答 smoke 中，q01 带有效引用回答，q46 因证据不足正确拒答。
- M3 评估集与检索评估：已完成；`make eval-retrieval` 可重复输出报告；1.0.0 基线 Hit@5 为 42/43（97.7%），直述 30/31、换说法 12/12；评估集升到 1.1.0 后重跑为 42/44（95.5%），未命中 q27、q32。
- M4 Agent v1：已完成；FastAPI 问答接口、三个只读工具、运行记录与 LangGraph ReAct 已实现；`make check` 全绿；评估集 1.1.0 上完整 Agent 评估命中 43/44（97.7%），无答案题明确拒答 7/7；未命中的题目在 q27 和 q32 之间随模型生成的检索词变化，列为观察项。回答标准：回答的详细程度不能超过证据，只有相邻概念或只有背景时第一句拒答（D-028）。
- M5 混合检索：已完成；数据库镜像换成 ParadeDB（PostgreSQL 16 + pgvector + pg_search），关键词分支用 BM25 + `chinese_compatible` 分词，与向量检索用 RRF 合并，未做重排（D-029）；D-044 代码块父子检索上线后，评估集 1.1.0 上向量检索 43/44、混合检索 44/44，向量检索未命中 q27；详细结果见 `docs/ARCHITECTURE.md` 5.7。
- M6 上下文管理与可观测性：已完成；单次模型调用的输入预算为 16,000 token，超出时先丢弃最早的历史轮次，再把最早的工具证据截短为 200 字（D-030）；`ask_agent` 支持 `history` 多轮对话；每次问答的 token 用量和费用写入 `agent_runs` 表，用 `GET /api/runs` 和 `GET /api/runs/summary` 查询。模型和 embedding 的单次请求超时为 60 秒（D-031）。此前 5 轮对话输入在 D-042 切块重建前验证；D-044 上线后重跑了完整 Agent 评估，结果与 M4 相同（命中 43/44，拒答 7/7，未命中 q27），5 轮多轮对话尚未重验。
- M7 Web 界面：已完成；`frontend/` 的 React + Tailwind 聊天界面展示回答、可点击引用、工具调用与费用；开发用 `make dev`（localhost:5173），部署由 compose 的 nginx 容器托管（127.0.0.1:8088，D-033）；前端检查接入 `make check`，lint 用 oxlint（D-034），包管理用 pnpm（D-035）；前端 Node 钉在 `frontend/.nvmrc`（22.24.0）。真实浏览器验证问答、多轮、拒答、错误重试、新对话和 SSE 增量回答均通过，见 `docs/ARCHITECTURE.md` 5.9。SSE 保留整包接口并新增流式端点（D-041）。
- M8 本地操作工具：已完成；新增 `agent_notes/` 专用写目录，支持列出、新建、追加；覆盖和删除通过 LangGraph `interrupt` 暂停并由后端确认接口恢复；`yuque_docs/`、`project_docs/`、绝对路径、`..`、符号链接逃逸和非 `.md` 文件一律禁止；前端提供确认卡片；`make check` 全绿，后端 124 条通过/3 条跳过，前端 41 条组件测试通过。
