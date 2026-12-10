# 技术架构与工作顺序（Harness Engineering 视角）

> 更新：2026-12-10
> 上游文档：`PROJECT_SUMMARY.md`（项目宪法，定决策）。本文把宪法里的决策落成可执行的架构和里程碑。
> 两者冲突时以宪法为准，并回来修本文。

## 一、Harness Engineering 在本项目的含义

**定义**：这个词由 Mitchell Hashimoto 于 2026-02-05 提出，OpenAI 在 2026-02-11 的博客中推广。核心公式是 **Agent = 模型 + Harness**。Harness 指模型之外的一切：规则文件、工具、权限边界、测试、类型检查、lint、钩子、日志。

**三个角色分工**

| 角色 | 职责 |
|---|---|
| 人（Mark） | 设计约束：定架构边界、定规则、定"什么算做完" |
| AI | 在约束范围内写代码 |
| 机器 | 验证每一步：不满足门禁就不能进入下一步 |

**核心原则**：Agent 每犯一个错，就把约束固化成工具（类型、lint、测试），而不是只在提示词里加一句"不要这样做"。约束的可靠性从高到低：类型检查 > lint > 测试 > git 钩子 > CI > 文档里写的约定。

**分工方式**：本项目按 Harness Engineering 的方式开发，**AI 写大部分代码，Mark 不逐行手写**。"真正学懂技术"通过以下三个途径实现：

1. **设计约束**：架构边界、数据治理规则、评估标准由 Mark 拍板。决定"做什么、不做什么、什么算做完"，是这个项目里最主要的学习内容。
2. **讲解**：每个里程碑交付时，AI 用大白话讲清新概念和设计取舍，Mark 可以随时追问任何一段代码的原因。
3. **看验证结果**：Mark 通过测试结果和评估报告判断是否达标，不需要靠通读代码来确认质量。

**工作约定**：

1. 每个里程碑开始前，AI 说明这一步要做什么、为什么这样做，Mark 确认范围。
2. AI 交付代码时附带讲解，新概念用大白话解释。
3. Mark 下达 commit 指令后才提交。
4. 评估集由 AI 起草并逐题核对，Mark 决定是否采用。2026-12-11 Mark 决定不做人工核对，直接采用 1.0.0 版。

**harness 的生长规则**：起步只建最小配置（见第四节）。同一种错误出现第二次，才把它固化成一条规则或一个检查。不预先搭建用不上的流程。

## 二、两层 harness

### 2.1 产品层：要构建的 Agent 本身就是一个模型加一套 harness

| Harness 组件 | 本项目对应物 |
|---|---|
| 上下文 | 检索工具返回的带编号证据 chunk、系统提示词、token 预算与裁剪 |
| 工具 | `search_notes`（检索）、`list_notes`（列文档）、`read_section`（读指定标题段落） |
| 权限边界 | 默认只读；低风险写操作可执行；危险操作必须人工确认 |
| 控制流 | LangGraph 状态机、最大步数上限、失败重试 |
| 结果校验 | 引用编号由代码校验，必须对应库里真实存在的 chunk，不信任模型自己报的编号 |
| 反馈回路 | 评估集：真实问题对应期望命中的文档，用检索命中率衡量 |
| 可观测性 | 每次运行记录工具调用、命中的 chunk、token 与成本 |

### 2.2 开发层：怎样开发这个项目

| Harness 组件 | 本项目对应物 |
|---|---|
| 仓库即事实源 | `PROJECT_SUMMARY.md`、`ARCHITECTURE.md`、`AGENTS.md`、进度文件，决策只写在仓库里 |
| 知识地图 | `AGENTS.md`，控制在 100 行以内，只放入口信息并链接到详细文档 |
| 架构约束 | 分层依赖规则，由 import-linter 机械检查 |
| 类型约束 | Python 全量类型注解，mypy 严格检查 |
| 代码规范 | ruff 负责格式化和 lint，报错信息要能直接照着修 |
| 测试 | pytest，管道、检索、引用校验都必须有测试 |
| 统一入口 | `make check` 一条命令跑完全部检查 |

## 三、技术架构

### 3.1 分层与依赖方向

依赖只能单向向下，上层可以 import 下层，下层不能 import 上层。括号内为代码所在目录。

```
api        FastAPI 路由（HTTP 入口）                 backend/src/yuque_rag/api/
ai.agent   LangGraph 状态机、工具定义、提示词         backend/src/yuque_rag/ai/agent/
ai.retrieval  向量/混合检索、融合、重排、引用组装      backend/src/yuque_rag/ai/retrieval/
ai.pipeline   同步、质量校验、切块、embedding、入库    backend/src/yuque_rag/ai/pipeline/
repo       documents / chunks 表的数据访问（SQL）、表结构迁移   backend/src/yuque_rag/repo/
domain     纯数据类型：Document、Chunk、SearchResult   backend/src/yuque_rag/domain/
config     配置读取                                   backend/src/yuque_rag/config.py
```

`ai` 内部同样只能向下依赖：agent → retrieval → pipeline。

### 3.2 目录结构

```
personal-knowledge-agent/
├── yuque_docs/                 可信源（语雀导出的文档），只读，管道不修改
├── PROJECT_SUMMARY.md          项目宪法
├── ARCHITECTURE.md             本文
├── AGENTS.md                   给 AI 看的知识地图（M0 产出）
├── docker-compose.yml          PostgreSQL(pgvector) + 应用
├── Makefile                    统一命令入口
├── backend/                    后端与 AI：一个 Python 项目
│   ├── pyproject.toml          依赖与工具配置（uv 管理），项目名 yuque_rag
│   ├── Dockerfile
│   ├── src/yuque_rag/          代码包
│   │   ├── config.py           配置
│   │   ├── api/                后端：FastAPI 路由（HTTP 入口）
│   │   ├── observability/      后端：运行记录、token 与成本统计
│   │   ├── ai/                 AI：Agent、检索、数据管道
│   │   │   ├── agent/          graph / tools / state / prompts
│   │   │   ├── retrieval/      向量检索、混合检索、融合、引用组装
│   │   │   └── pipeline/       sync / quality / chunker / embedder / indexer
│   │   ├── repo/               后端：documents / chunks 表读写（SQL）、表结构迁移
│   │   └── domain/             数据类型：Document、Chunk、SearchResult
│   ├── evals/                  评估集（问题 → 期望文档）与评估脚本
│   └── tests/                  测试
└── frontend/                   前端：React + Tailwind（M7 产出）
    ├── package.json
    └── src/
```

目录划分参考社区常见做法：FastAPI 官方全栈模板和带 AI 功能的全栈模板都采用 `frontend/` 加 `backend/` 两个顶级目录，Agent 代码放在后端项目内的独立目录里。检索必须读写向量表，和后端共用同一个数据库连接与依赖环境，所以 AI 代码放在 `backend/` 内并单独成组，不拆成第三个顶级项目。

### 3.3 数据模型

两张表，与 `PROJECT_SUMMARY.md` 的数据治理方案一致。

| 表 | 字段 |
|---|---|
| `documents` | `doc_id` PK、`title`、`source_path`、`content_hash`、`version`、`synced_at` |
| `chunks` | `chunk_id` PK、`doc_id` FK、`chunk_index`、`heading_path`、`content`、`content_hash`、`embedding vector(N)` |

治理规则：文件级 hash 查重；字符数少于 200 的文档不入库；编码必须为 UTF-8；hash 未变则跳过，变了则 `version` 加 1 并重建该文档的 chunk。

### 3.4 主链路

1. **离线管道**：`yuque_docs/` → 算 hash 登记 → 质量校验 → 按标题层级切块 → 调用 embedding 接口 → 幂等写入 `documents` 和 `chunks`。
2. **在线问答**：请求进入 `api` → `agent` 决定是否调用检索工具 → `retrieval` 在 pgvector 中查询并组装带编号的证据 → 模型基于证据生成回答 → 代码校验引用编号 → 返回回答、引用、工具调用记录。

### 3.5 待定项与风险

| 事项 | 现状 | 处理 |
|---|---|---|
| embedding 模型未选型 | 语料是中文，模型必须支持中文；据我所知 DeepSeek 不提供 embedding 接口，选型时需核实 | 候选：通义 text-embedding 系列、BAAI/bge-m3。在 M1 确定并写入宪法 |
| 中文全文检索 | PostgreSQL 16 自带的全文检索没有中文分词能力，直接用于中文效果差 | M5 验证 zhparser、pg_jieba 或支持 BM25 的扩展（如 ParadeDB pg_search）后定方案 |
| 混合检索中的 BM25 | pgvector 不提供 BM25，PostgreSQL 自带的排序也不是 BM25 | 同上，在 M5 用评估集对比后决定 |
| Python 解释器 | 当前终端里的 `python3` 是 WorkBuddy 自带的解释器，不应被项目依赖 | 已解决：`backend/.python-version` 固定 3.12，项目使用 uv 管理的独立虚拟环境 |
| Git 仓库 | 目录尚未 `git init` | 已解决：M0 已初始化仓库，并推送到 GitHub 公开仓库 `MARKX97/personal-agent`（原名 `yuque_rag`，2026-12-10 改名；定位是通过实现 Agent 掌握技术栈的用法，名称与简介不绑定语料来源） |
| 语料入库 | `yuque_docs/` 是个人笔记，仓库为公开 | 已定：语料不进 git，已写入 `.gitignore`；每篇文档的版本由管道的 content hash 记录 |
| 依赖下载 | 本机访问 pypi.org 超时 | 已解决：`backend/pyproject.toml` 把清华镜像设为默认源 |
| 本机 5432 端口 | 已被本机另一个 PostgreSQL 占用 | 已解决：docker-compose 把数据库映射到本机 5433，应用和数据库都只绑定 127.0.0.1 |
| git 提交身份 | 本机没有配置全局 `user.name` 和 `user.email` | 已解决：身份只配在本仓库的本地配置里，不影响其他项目 |

## 四、开发层 harness 的最小配置

### 4.1 反馈速度

| 速度 | 机制 | 检查内容 |
|---|---|---|
| 即时 | mypy、IDE 类型提示 | 类型错误 |
| 快 | ruff、import-linter | 代码规范、分层依赖违规 |
| 中 | pytest | 单元测试与集成测试 |
| 慢 | 评估脚本 | 检索命中率 |
| 人工 | Mark 审查 | 设计取舍是否符合宪法 |

### 4.2 仓库里的文件分工

| 文件 | 作用 |
|---|---|
| `PROJECT_SUMMARY.md` | 宪法：所有已定决策 |
| `ARCHITECTURE.md` | 架构、里程碑顺序、待定项 |
| `AGENTS.md` | 项目一句话说明、常用命令、目录职责、禁止事项 |
| `.workbuddy/memory/` | 工作日志（不进入产品代码） |

### 4.3 每个里程碑的循环

1. 确认范围：说明这一步做什么、不做什么。
2. AI 实现：代码带类型注解和测试。
3. 机器验证：`make check` 全绿，涉及检索的里程碑还要跑评估。
4. AI 讲解：改了什么、新概念是什么。
5. Mark 审查并下达 commit 指令后才提交，不自动 commit，不自动 push。
6. 更新文档：有新决策就写入宪法或本文。

## 五、工作顺序

| 里程碑 | 目标 | 门禁（机器可验证的完成标准） |
|---|---|---|
| **M0** 脚手架与最小 harness | `git init`，`backend/` 下的 uv 项目、ruff/mypy/import-linter/pytest 配置，根目录的 `Makefile`、`docker-compose.yml`、`AGENTS.md`，FastAPI 骨架 | `make check` 全绿；`docker compose up` 后应用能连上数据库并启用 pgvector 扩展 |
| **M1** 数据管道 v1 与治理 | 读取 `yuque_docs/`，hash 登记、质量校验、按标题层级切块、embedding、幂等入库；确定 embedding 模型 | 切块器单元测试通过；同一批文件连续跑两次，行数不变；修改一个文件后只有该文档 `version` 加 1；`monorepo.md` 被最小长度规则拦下 |
| **M2** 检索 v1 | 向量相似度检索，拼装证据，模型带引用回答 | 检索单元测试通过；引用校验器测试通过（伪造的编号必须被拒绝） |
| **M3** 评估集与检索评估 | 评估集已定稿（`backend/evals/retrieval_v1.json`，50 题）；编写脚本计算命中率 | 评估脚本可重复运行并输出报告；得到 v1 的基线命中率 |
| **M4** Agent v1 | LangGraph 状态机、三个只读工具、ReAct 循环、步数上限、重试、运行记录 | Agent 端到端测试通过；工具调用记录完整；评估集上 Agent 实际检索的命中率不低于 M3 基线 |
| **M5** 混合检索与重排 | 向量加全文检索，RRF 融合，可选重排；确定中文分词方案 | 评估命中率高于 M3 基线，否则不合并 |
| **M6** 上下文管理与可观测性 | token 预算、裁剪策略、成本统计 | 长对话测试不超预算；成本可查询 |
| **M7** Web 界面 | `frontend/` 下的 React + Tailwind 聊天界面，展示回答、引用、工具调用记录 | 界面能完成一次问答并展示引用 |
| **M8** 本地操作工具 | 低风险写操作，危险操作人工确认 | 未确认的危险操作在测试中被拦截 |

补齐剩余语料与 M0 并行，由 Mark 手动导出后放入 `yuque_docs/`。语料变化后重跑 M1 的管道即可。

**进度**：M0 已完成（2026-12-10）。`make check` 全绿；`docker compose up` 后 `/health` 返回 ok，数据库中 pgvector 0.8.2 已启用；停掉数据库后 `/health` 返回 503。

## 六、相对最初计划的调整（2026-12-10 用户已确认，宪法已同步）

最初计划的评估排在 Agent 之后、骨架只含 FastAPI 和 Docker Compose、本地操作工具没有排期。调整如下，`PROJECT_SUMMARY.md` 第五节已按此更新：

1. **评估前移**：从第 6 步提前到 M3，放在 Agent 之前。原因是评估集相当于这个项目的测试，按 harness 的原则，反馈回路应尽早建立；检索的命中率不需要等 Agent 就能测量。
2. **M0 扩充**：把类型检查、lint、分层检查、统一命令入口一并放进 M0，因为后面的每个里程碑都要靠它们验证。
3. **本地操作工具排到 M8**：在检索准确率验证通过之后再做。

## 附：术语表

| 术语 | 大白话解释 |
|---|---|
| 类型检查 | 写代码时就能发现"把字符串当数字用"这类错误的检查工具 |
| lint | 按规则挑出代码里不规范写法的工具 |
| 分层依赖 | 规定哪层代码可以调用哪层，防止代码缠成一团 |
| import-linter | 检查 import 是否违反分层规则的工具 |
| git 钩子 | 在 commit 等动作前后自动运行的脚本 |
| 虚拟环境 | 这个项目专用的依赖安装目录，不影响电脑上的其他项目 |
| pgvector | PostgreSQL 的扩展，让数据库能存向量并按相似度查询 |
| embedding | 把文字转换成一串数字（向量），意思相近的文字，数字也相近 |
| RRF | 把多种检索方法的结果合并排序的方法 |
| 命中率（Hit@k） | 前 k 条结果里包含正确文档的问题占总问题的比例 |
| 幂等 | 同一份操作重复执行多次，结果和执行一次相同 |
| uv | Python 的依赖管理工具，负责安装依赖并管理虚拟环境，类似前端的 pnpm |
| Docker Compose | 用一个配置文件同时启动多个容器（数据库、应用），类似一键启动整套服务 |
| .env | 存放本机配置和密钥的文件，不入库；`.env.example` 是它的模板 |
| 健康检查 | 应用提供的一个接口，访问它就能知道应用和数据库是否正常 |
