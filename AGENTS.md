# AGENTS.md

给 AI 看的项目地图。改动代码前先读完本文件，再按需查阅下面的详细文档。

## 项目是什么

把个人语雀知识库（前端和全栈学习笔记）做成可检索、可对话的 RAG Agent。单用户、本地运行的内部工具，没有登录和权限系统。

- `PROJECT_SUMMARY.md`：项目宪法，所有已定决策。与它冲突时以它为准。
- `ARCHITECTURE.md`：分层、目录、里程碑（M0–M8）、待定项。

## 常用命令（在仓库根目录执行）

```bash
make install      # 安装依赖（按 backend/uv.lock 锁定的版本）
make check        # 全部检查：格式、lint、类型、分层依赖、测试。提交前必须全绿
make db-up        # 启动 docker-compose 里的数据库（本机 5433 端口）和应用
make db-down      # 停止 docker-compose 服务
make smoke        # 检查数据库可用且 pgvector 已启用（需先 make db-up 和 backend/.env）
make run          # 本地启动后端，地址 http://127.0.0.1:8000
```

首次使用：`make install`，然后 `cp backend/.env.example backend/.env`。

## 目录职责

```
yuque_docs/                 语雀导出的文档，唯一可信源，只读
backend/                    后端与 AI，同一个 Python 项目（uv 管理，Python 3.12）
  pyproject.toml            依赖和全部工具配置都在这一个文件里
  src/yuque_rag/
    api/                    HTTP 接口（FastAPI 路由）
    ai/agent/               Agent 编排、工具、提示词
    ai/retrieval/           检索、融合、引用组装
    ai/pipeline/            文档登记、质量校验、切块、embedding、入库
    repo/                   数据库读写、表结构、扩展
    domain/                 纯数据类型
    config.py               配置（来自环境变量或 backend/.env）
    observability/          日志、运行记录、成本统计
  tests/                    pytest 测试
  scripts/                  辅助脚本
docker-compose.yml          PostgreSQL 16 + pgvector（本机 5433）和应用（本机 8000）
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
- 不要自动 `git commit` 或 `git push`：完成并验证后汇报改动，等 Mark 下达指令。
- 不要删除文件或目录，除非是本次任务明确要删除的代码文件；其他删除必须先询问。
- 不要绕过 `make check`，不要为了让检查通过而放宽检查规则。
- 不要引入新的大型依赖，先在 `ARCHITECTURE.md` 记录理由。

## 工作流程

1. 开始前确认当前里程碑的范围，见 `ARCHITECTURE.md` 第五节。
2. 实现后运行 `make check`；涉及数据库的改动再运行 `make smoke`。
3. 汇报：改了哪些文件、检查结果、新概念的大白话解释。
4. 有新决策时更新 `PROJECT_SUMMARY.md` 或 `ARCHITECTURE.md`。

## 当前进度

- M0 脚手架与最小 harness：已完成（`make check` 全绿，应用可连上数据库并启用 pgvector）。
- 下一步 M1：数据管道 v1 与治理，开始前需先确定 embedding 模型。
