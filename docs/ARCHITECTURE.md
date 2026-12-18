# 技术架构与工作顺序（Harness Engineering 视角）

> 更新：2026-12-15
> 上游文档：`docs/PROJECT_SUMMARY.md`（项目宪法，定决策）。本文把宪法里的决策落成可执行的架构和里程碑。
> 两者冲突时以宪法为准，并回来修本文。
> 配套文档：`docs/HARNESS.md`（开发约定：协作规则、每个里程碑的循环、踩坑记录）。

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

**工作约定与 harness 的生长规则**：写在 `docs/HARNESS.md`，包括协作规则、每个里程碑的循环、踩坑记录。该文件与编码工具无关，任何 AI 编码工具进入项目都先读它。

## 二、两层 harness

### 2.1 产品层：要构建的 Agent 本身就是一个模型加一套 harness

| Harness 组件 | 本项目对应物 |
|---|---|
| 上下文 | 检索工具返回的带编号证据 chunk（混合检索：向量 + BM25 关键词，RRF 融合）、系统提示词、token 预算与裁剪 |
| 工具 | `search_notes`（检索）、`list_notes`（列文档）、`read_section`（读指定标题段落） |
| 权限边界 | 默认只读；低风险写操作可执行；危险操作必须人工确认 |
| 控制流 | LangGraph 状态机、最大步数上限、失败重试 |
| 结果校验 | 引用编号由代码校验，必须对应库里真实存在的 chunk，不信任模型自己报的编号 |
| 索引 | 查询词先用与建索引时相同的分词器切开，再查 BM25 索引；分词在数据库一端完成，应用不自带分词库 |
| 反馈回路 | 评估集：真实问题对应期望命中的文档，用检索命中率衡量 |
| 可观测性 | 每次运行记录工具调用、命中的 chunk、token 与成本，存入 `agent_runs` 表，通过 `GET /api/runs` 和 `GET /api/runs/summary` 查询（M6） |

### 2.2 开发层：怎样开发这个项目

| Harness 组件 | 本项目对应物 |
|---|---|
| 仓库即事实源 | `docs/PROJECT_SUMMARY.md`、`docs/ARCHITECTURE.md`、`AGENTS.md`、`docs/HARNESS.md`、`docs/DECISIONS.md`，决策只写在仓库里 |
| 知识地图 | `AGENTS.md`，控制在 100 行以内，只放入口信息并链接到详细文档 |
| 协作约定 | `docs/HARNESS.md`：协作规则、里程碑循环、踩坑记录；与编码工具无关，换工具后约定不变 |
| 架构约束 | 分层依赖规则，由 import-linter 机械检查 |
| 类型约束 | Python 全量类型注解，mypy 严格检查 |
| 代码规范 | ruff 负责格式化和 lint，报错信息要能直接照着修 |
| 测试 | pytest，管道、检索、引用校验都必须有测试 |
| 统一入口 | `make check` 一条命令跑完全部检查 |

## 三、技术架构

### 3.1 分层与依赖方向

依赖只能单向向下，上层可以 import 下层，下层不能 import 上层。括号内为代码所在目录。

```
api        FastAPI 路由（HTTP 入口）                 backend/src/knowledge_assistant/api/
ai.agent   LangGraph 状态机、工具定义、提示词、上下文预算与裁剪   backend/src/knowledge_assistant/ai/agent/
ai.retrieval  向量检索、关键词检索的调用、RRF 融合、引用组装      backend/src/knowledge_assistant/ai/retrieval/
ai.pipeline   同步、质量校验、切块、embedding、入库    backend/src/knowledge_assistant/ai/pipeline/
repo       documents / chunks 表的数据访问（SQL）、表结构与 BM25 索引   backend/src/knowledge_assistant/repo/
domain     纯数据类型：Document、Chunk、SearchResult   backend/src/knowledge_assistant/domain/
config     配置读取                                   backend/src/knowledge_assistant/config.py
```

`ai` 内部同样只能向下依赖：agent → retrieval → pipeline。

### 3.2 目录结构

```
personal-knowledge-agent/
├── yuque_docs/                 可信源一（语雀导出的文档），只读，管道不修改
├── project_docs/               可信源二（GitHub 自建项目档案），只读，脚本生成初稿 + 人工补写，不入 git
├── docs/PROJECT_SUMMARY.md          项目宪法
├── docs/ARCHITECTURE.md             本文
├── AGENTS.md                   给 AI 看的知识地图（M0 产出），所有编码工具的统一入口
├── docs/HARNESS.md                  开发约定：协作规则、里程碑循环、踩坑记录（给所有 AI 编码工具）
├── CLAUDE.md                   仅为 Claude Code 存在：导入 AGENTS.md 与 HARNESS.md
├── docs/DECISIONS.md                决策记录：每个方向性决定的背景、理由与讨论过程
├── docker-compose.yml          PostgreSQL(pgvector) + 应用
├── Makefile                    统一命令入口
├── backend/                    后端与 AI：一个 Python 项目
│   ├── pyproject.toml          依赖与工具配置（uv 管理），项目名 knowledge_assistant
│   ├── Dockerfile
│   ├── src/knowledge_assistant/ 代码包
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
    ├── package.json            依赖与脚本（pnpm 管理，版本钉在 packageManager 字段）
    ├── pnpm-lock.yaml          依赖锁定文件（入 git）
    ├── Dockerfile              多阶段构建：先编译出静态文件，再交给 nginx 托管
    ├── nginx.conf              部署时的转发规则：/api 和 /health 转给应用容器
    └── src/                    页面、组件、接口封装与测试
```

目录划分参考社区常见做法：FastAPI 官方全栈模板和带 AI 功能的全栈模板都采用 `frontend/` 加 `backend/` 两个顶级目录，Agent 代码放在后端项目内的独立目录里。检索必须读写向量表，和后端共用同一个数据库连接与依赖环境，所以 AI 代码放在 `backend/` 内并单独成组，不拆成第三个顶级项目。

### 3.3 数据模型

两张表，与 `docs/PROJECT_SUMMARY.md` 的数据治理方案一致。

| 表 | 字段 |
|---|---|
| `documents` | `doc_id` PK、`title`、`source_path`、`source_type`（yuque / github）、`content_hash`、`version`、`embedding_model`、`embedding_dimensions`、`image_ocr_hash`、`chunker_version`、`synced_at` |
| `chunks` | `chunk_id` PK、`doc_id` FK、`chunk_index`、`heading_path`、`content`、`content_hash`、`code_block_index`（属于同一 fenced code block 的子 chunk 共用编号；普通正文为空）、`embedding vector(N)` |
| `code_blocks` | `doc_id` FK、`code_block_index`（与 `chunks` 中的分组编号对应）、`heading_path`、`content`（完整 fenced code block；不单独生成 embedding），联合主键为 `doc_id + code_block_index` |

治理规则：文件级 hash 查重；字符数少于 200 的文档不入库；编码必须为 UTF-8；`source_path` 使用可信源根目录相对路径（如 `yuque_docs/JS.md`、`project_docs/example.md`）；hash 未变、embedding 模型与维度未变且 `chunker_version` 未变则跳过；内容变化时 `version` 加 1，模型或切块器版本变化时重建 chunk 但不改变源文档版本。重新切块后若正文与已存 chunk 相同、只有 `heading_path` 变化，则只更新标题路径，不重新生成向量，也不增加文档版本。向量维度变化前必须重建 `chunks` 向量列。曾入库的文件变成不合格文档时，删除其旧索引，避免检索到过期内容。`source_type` 标记文档来自语雀笔记还是 GitHub 项目档案，用于回答时标注引用来源、支持按来源过滤。M5 起另有 `idx_chunks_bm25`：建在 `chunks` 表上的 ParadeDB BM25 索引，覆盖 `content` 和 `heading_path`，分词器为 `chinese_compatible`；它由管道建表时自动创建，不是一张表，不改变 `chunks` 的列。M6 起增加 `agent_runs` 表，记录每次问答的运行与成本，字段见 5.8；它由应用启动时自动创建，与文档数据无关。

### 3.4 主链路

1. **离线管道**：`yuque_docs/` 与 `project_docs/` → 算 hash 登记（带 source_type）→ 质量校验 → 按 Markdown 结构元素切块 → 调用 embedding 接口 → 幂等写入 `documents` 和 `chunks`。GitHub 档案由 `scripts/sync_github.py`（gh CLI 调 API）提前生成初稿，人工补写后入库。
2. **在线问答**：请求进入 `api` → `agent` 决定是否调用检索工具 → `retrieval` 同时做向量检索（pgvector）和关键词检索（BM25），用 RRF 合并后组装带编号的证据；命中代码子 chunk 时，按 `doc_id` 和 `code_block_index` 取回完整父级 fenced code block 作为一条证据，避免依赖固定邻接距离或把同标题下其他代码混入 → 模型基于证据生成回答 → 代码校验引用编号 → 返回回答、引用、工具调用记录。

### 3.5 待定项与风险

| 事项 | 现状 | 处理 |
|---|---|---|
| embedding 模型 | 语料是中文，模型必须支持中文；DeepSeek 官方文档只有对话接口，不提供 embedding | 已解决（2026-12-11）：选定通义 text-embedding-v4，1024 维；模型名、接口地址、密钥放在配置里 |
| 中文全文检索 | PostgreSQL 16 自带的全文检索没有中文分词能力，直接用于中文效果差 | 已解决（2026-12-14）：用 ParadeDB `pg_search` 的 `chinese_compatible` 分词器，实测与选择理由见 D-029 |
| 混合检索中的 BM25 | pgvector 不提供 BM25，PostgreSQL 自带的排序也不是 BM25 | 已解决（2026-12-14）：数据库镜像换成 `paradedb/paradedb:0.28.0-pg16`（自带 pgvector），由 `pg_search` 提供 BM25，见 D-029 |
| Python 解释器 | 当前终端里的 `python3` 是 WorkBuddy 自带的解释器，不应被项目依赖 | 已解决：`backend/.python-version` 固定 3.12，项目使用 uv 管理的独立虚拟环境 |
| Git 仓库 | 目录尚未 `git init` | 已解决：M0 已初始化仓库，并推送到 GitHub 公开仓库 `MARKX97/personal-agent`（原名 `yuque_rag`，2026-12-10 改名；定位是通过实现 Agent 掌握技术栈的用法，名称与简介不绑定语料来源） |
| 语料入库 | `yuque_docs/` 是个人笔记，仓库为公开 | 已定：语料不进 git，已写入 `.gitignore`；每篇文档的版本由管道的 content hash 记录 |
| GitHub 语料同步 | 三个项目四个仓库（两私两公），档案含私有仓库内容 | 已定：`scripts/sync_github.py` 走 gh CLI 调 API，私有仓库要求当前 gh 账号有读取权限；已有档案不会被覆盖；`project_docs/` 不入 git。本次私有项目档案的实现细节以本地克隆核对；M1 实现 |
| 依赖下载 | 本机访问 pypi.org 超时 | 已解决：`backend/pyproject.toml` 把清华镜像设为默认源 |
| 本机 5432 端口 | 已被本机另一个 PostgreSQL 占用 | 已解决：docker-compose 把数据库映射到本机 5433，应用和数据库都只绑定 127.0.0.1 |
| git 提交身份 | 本机没有配置全局 `user.name` 和 `user.email` | 已解决：身份只配在本仓库的本地配置里，不影响其他项目 |
| 应用容器的模型密钥 | `docker-compose.yml` 只给应用容器传了 `DATABASE_URL`，没有 `EMBEDDING_API_KEY` 和 `CHAT_API_KEY`，所以容器内的 `/api/ask` 返回 400（缺少密钥）；`make run` 启动的本地后端读取 `backend/.env`，可以正常问答 | 已解决（2026-12-15，D-033）：`app` 服务增加 `env_file: backend/.env`，`environment` 里的 `DATABASE_URL` 优先级更高，容器仍连接 `db` 服务 |
| 模型请求超时 | 调用模型时没有设置单次请求的超时时间，一次请求卡住时整次问答会一直等待；M6 验证期间一次评估在第 13 题停了 10 分钟以上 | 已解决（2026-12-15，D-031）：模型和 embedding 的单次请求超时统一为配置项 `REQUEST_TIMEOUT_SECONDS`，默认 60 秒 |
| 本机 8080 端口 | 本机另一个 nginx 进程占用了 8080 端口，compose 的前端服务无法绑定它（D-033 里约定的界面地址是 8080） | 已解决（2026-12-15）：前端服务改为映射到本机 8088，只绑定 127.0.0.1；那个进程不属于本项目，没有动它 |
| 前端 lint 工具 | 脚手架默认带的是 TypeScript 7.0，而 ESLint 的 TypeScript 插件 `typescript-eslint` 支持的范围是 `>=4.8.4 <6.1.0`，两者不能搭配 | 已解决（2026-12-15，D-034）：lint 用脚手架自带的 oxlint，TypeScript 保持 7.0，不为了用 ESLint 降级 TypeScript |
| 前端 Node 版本 | 终端默认 Node 是 20.13.1（nvm），低于前端工具链的最低要求：Vite 8 要求 `^20.19.0 \|\| >=22.12.0`，jsdom 31 的依赖是纯 ESM，undici 8 要求 ≥22.19.0 | 已解决（2026-12-15）：用 nvm 安装 22.24.0 并钉在 `frontend/.nvmrc`；Makefile 的前端目标显式使用该版本，不改机器全局默认 |
| Docker Hub 镜像拉取 | 直连 `auth.docker.io` 超时，前端镜像构建时拉不下 `node` 和 `nginx-unprivileged` 基础镜像 | 已解决（2026-12-15）：从 DaoCloud 镜像 `docker.m.daocloud.io` 拉取同名镜像，再 `docker tag` 回原名；Dockerfile 里的镜像名不变 |

## 四、开发层 harness 的最小配置

### 4.1 反馈速度

| 速度 | 机制 | 检查内容 |
|---|---|---|
| 即时 | mypy、IDE 类型提示 | 类型错误 |
| 快 | ruff、import-linter | 代码规范、分层依赖违规 |
| 中 | pytest | 单元测试与集成测试 |
| 慢 | 评估脚本 | 检索命中率 |
| 人工 | Mark 审查 | 设计取舍是否符合宪法 |

### 4.2 文件分工与每个里程碑的循环

写在 `docs/HARNESS.md`：第二节是仓库里各文档的分工，第四节是每个里程碑从确认范围到更新文档的六步循环。

## 五、工作顺序

### 5.1 总览

| 里程碑 | 目标 | 门禁（机器可验证的完成标准） | 预估难度与主要原因 | 状态 |
|---|---|---|---|---|
| **M0** 脚手架与最小 harness | `git init`，`backend/` 下的 uv 项目、ruff/mypy/import-linter/pytest 配置，根目录的 `Makefile`、`docker-compose.yml`、`AGENTS.md`，FastAPI 骨架 | `make check` 全绿；`docker compose up` 后应用能连上数据库并启用 pgvector 扩展 | 低：工具链和服务骨架，范围明确，机器检查反馈快。 | **已完成（2026-12-10）**：`make check` 全绿；`/health` 能反映数据库和 pgvector 状态 |
| **M1** 数据管道 v1 与治理 | 读取 `yuque_docs/` 与 `project_docs/`，hash 登记（带 source_type）、质量校验、图片 OCR、按 Markdown 结构元素切块、调用通义 text-embedding-v4 生成向量、幂等入库；`scripts/sync_github.py` 生成 GitHub 档案初稿并完成人工补写 | 切块器、图片 OCR 单元测试通过；同一批文件连续跑两次，行数不变；修改一个文件后只有该文档 `version` 加 1；`monorepo.md` 被最小长度规则拦下 | 高：跨文件治理、切块、OCR 与外部 embedding API、数据库幂等更新，需同时处理失败与重复运行。 | **已完成**：D-042 全库重建后 22 篇文档（19 yuque、3 github）、467 个 chunk 已入库；14 篇文档含 OCR，共 70 个 OCR chunk；3 份项目档案已补充实现、场景和工程经验 |
| **M2** 检索 v1 | 向量相似度检索，拼装证据，百炼 Qwen3.8 Flash 带引用回答；提供 Python 服务 | 检索单元测试通过；引用校验器测试通过（伪造的编号必须被拒绝）  | 中高：要串起向量检索、模型回答和可验证引用，涉及数据库与模型接口边界。 | **已完成**：代码、单元测试、数据库 smoke 通过；50 题评估 Hit@5 为 42/43（97.7%）；真实问答 smoke：q01 带有效引用作答，q46 证据不足时拒答 |
| **M3** 评估集与检索评估 | 评估集已定稿（`backend/evals/retrieval_v1.json`，50 题）；编写脚本计算命中率 | 评估脚本可重复运行并输出报告；得到 v1 的基线命中率  | 低：评估规则已定，主要是脚本、统计和可重复报告；依赖 M2 可用。 | **已完成（2026-12-14）**：`make eval-retrieval` 输出 JSON 报告；Hit@5 为 42/43（97.7%），直述 30/31、换说法 12/12；无答案题 7 题检回 9 篇不同文档。评估集同日升到 1.1.0 后重跑为 42/44（95.5%），见 5.5 |
| **M4** Agent v1 | LangGraph 状态机、三个只读工具、ReAct 循环、步数上限、重试、运行记录、FastAPI 问答接口 | Agent 端到端测试通过；工具调用记录完整；评估集上 Agent 实际检索的命中率不低于 M3 基线  | 高：多步状态流、工具调用、重试和运行记录相互影响，端到端验证复杂。 | **已完成（2026-12-14）**：`make check` 通过；完整评估命中 43/43（100%）；无答案题明确拒答 6/7。评估集升到 1.1.0、提示词加强后重跑：命中 43/44（97.7%），无答案题拒答 7/7，见 5.6 |
| **M5** 混合检索与重排 | 向量加全文检索，RRF 融合，可选重排；确定中文分词方案 | 评估命中率高于 M3 基线，否则不合并  | 高：中文全文检索方案需实测取舍，且涉及索引、融合、评估；结果未达基线可能不合并。 | **已完成（2026-12-14）**：ParadeDB pg_search（`chinese_compatible` 分词 + BM25）+ RRF，未做重排；混合检索 43/44（97.7%），高于向量检索基线 42/44，见 5.7 与 D-029 |
| **M6** 上下文管理与可观测性 | token 预算、裁剪策略、成本统计 | 长对话测试不超预算；成本可查询  | 中：预算裁剪和成本记录范围较集中，但需处理长上下文与计量准确性。 | 已完成（2026-12-15） |
| **M7** Web 界面 | `frontend/` 下的 React + Tailwind 聊天界面，展示回答、引用、工具调用记录；保留整包接口并新增 SSE 流式问答（D-041） | 界面能完成一次问答并展示引用；流式端到端增量展示回答与最终元数据 | 中高：需新增前端工程、接口联调和引用展示，工作跨前后端。 | **已完成（2026-12-15）**：部署（8088）与开发（5173）两条链路均在真实浏览器完成问答并展示引用；多轮、拒答、错误重试、新对话及 SSE 增量回答验证通过，见 5.9 |
| **M8** 本地操作工具 | 低风险写操作，危险操作人工确认 | 未确认的危险操作在测试中被拦截 | 高：权限分级与人工确认属于安全关键流程，边界和失败路径需明确。 | **已完成（2026-12-17）**：路径边界、低风险写、LangGraph interrupt 人工确认、后端恢复接口、前端确认卡片与 Compose 数据卷均已落地；`make check` 全绿 |

**难度为实现阶段的相对预估（低 / 中 / 高），不是工期承诺**；主要按跨层范围、外部依赖、状态/数据一致性、验证复杂度判断。前置条件尚未满足时，实际推进成本可能上升；M1 中 GitHub 档案初稿步骤可与管道实现并行。

每个里程碑都按 `docs/HARNESS.md` 第四节的六步循环推进：确认范围 → 实现 → 机器验证 → 讲解 → Mark 审查并下达 commit 指令 → 更新文档。5.2 起是每个里程碑的前置条件、具体步骤、范围边界。各里程碑列出的"开始前需确认"的事项还没有定，由 Mark 在该里程碑开始时拍板，AI 不自行决定。

### 5.2 M0 脚手架与最小 harness（已完成）

产出：`AGENTS.md`、`Makefile`、`docker-compose.yml`，`backend/` 下的 uv 项目与工具链配置，FastAPI 骨架（`/health` 接口）。

### 5.3 M1 数据管道 v1 与治理

- **前置条件**：Mark 把阿里云百炼的密钥放进 `backend/.env`；已用 `make db-up` 启动数据库；`yuque_docs/` 里已有导出的笔记。
- **步骤**：
  1. 配置：`config.py` 增加 embedding 的模型名、接口地址、密钥、向量维度（1024），同步更新 `.env.example`。
  2. 表结构：在 `repo/` 建 `documents`、`chunks` 两张表（字段见 3.3），列类型用到 pgvector 的向量类型。
  3. GitHub 档案初稿：`backend/scripts/sync_github.py` 通过 gh CLI 读取各仓库的 README、描述、topics、语言构成，在 `project_docs/` 下生成档案初稿；随后由 Mark 人工补写"关键功能实现、应用场景、踩坑"。这一步与第 4–7 步互不依赖，可以并行，补写完成后重跑管道即可。
  4. 登记与质量校验（`ai/pipeline/`）：遍历两个可信源目录，标记来源类型（yuque 或 github），计算每个文件的 content hash。文件级 hash 与已有文档重复、字符数少于 200、编码不是 UTF-8 的文件不入库，并输出被拦下的文件和原因。
  5. 图片文字提取：Markdown 图片链接保留；对 HTTPS 的语雀 CDN 图片调用本地 Tesseract（简体中文 + 英文）做 OCR，识别文字附在原图片引用后并带图片链接。图片下载或 OCR 单项失败时记录原因，不阻断文档入库；图片 OCR 文本随文档 chunk 一起向量化。`make ingest` 在 Docker 容器中运行 OCR，不要求本机安装 Tesseract；Docker 镜像包含运行时和 `chi_sim` 语言数据。
  6. 切块：使用 Unstructured `partition_md` 识别 Markdown 标题、正文和 fenced code 元素，再用其元素级 chunking 组合相邻内容。目标长度为 1200 字符，硬上限为 2400 字符；正常大小的代码块作为完整元素进入 chunk，超长代码按硬上限切分并保留围栏、语言标记和全部空白。每个 chunk 记录所属文档、在文档内的序号和标题路径；标题祖先路径及代码块内容/格式通过回归测试验证。
     D-044 起 fenced code block 单独成 chunk，不与正文合并；被长度上限拆开的代码块，其子 chunk 在 `code_block_index` 记录同一个代码块编号（文档内唯一，从 0 开始），普通正文该字段为空。
  7. 生成向量：调用通义 text-embedding-v4（OpenAI 兼容接口），把每个 chunk 转成 1024 维向量。
  8. 入库（`repo/`）：同路径文档的内容 hash 和 embedding 配置都未变、且 OCR 结果已登记则跳过；若源文档重切块后某些 chunk 正文与数据库中相同、但标题路径不同，只更新这些 chunk 的 `heading_path`，不重新生成向量；source_path 变化而文档含图片时，重建 chunk 前必须重新 OCR，OCR 失败则保留旧索引；内容 hash 变化时 `version` 加 1，embedding 配置或首次 OCR 变化时重建 chunk 但保持 `version`；每篇文档单独提交；之前入库的文件变为不合格时删除它的旧索引。只升级切块规则（`chunker_version` 变化）而所有 chunk 正文与库中逐条相同时，只更新 `heading_path`、`code_block_index` 和 `chunker_version`，沿用已有向量（D-044）；正文有任何差异时按上述规则重建并重新生成向量。
  9. 运行方式：`make ingest` 通过 Docker 扫描两个只读挂载的语料目录并入库；`make sync-github` 单独生成 GitHub 档案初稿，已有档案不会被覆盖。
  10. 测试：切块器、质量校验、图片 OCR 的单元测试；入库幂等性用本机 `.env` 中的 `DATABASE_URL` 验证，覆盖"同一批文件连跑两次"和"修改一个文件"两种情况。
- **门禁**：切块器、质量校验单元测试通过；同一批文件连续跑两次，两张表的行数不变；修改一个文件后只有该文档的 `version` 加 1；`monorepo.md` 被最小长度规则拦下。
- **不做**：不接对话模型，不做检索（M2）；入库脚本不修改 `yuque_docs/` 和 `project_docs/` 的源文件，但 `project_docs/` 档案允许人工补写；同一内容出现在多篇笔记里不做去重。
- **开始前需确认**：已确定采用 `make ingest` 作为管道统一入口，集成验证连接 `.env` 中 `DATABASE_URL` 指向的本机 PostgreSQL；2026-12-18 确认先试点 Unstructured Markdown 元素解析与切块（D-042）。
- **切块器（D-042）**：新增 `unstructured[md]` 依赖，是为了用现成 Markdown/HTML 元素解析而非继续用字符串边界猜测代码块结构。代价是 Python 依赖和应用镜像增大，且 element chunking 会改变存量 chunk 边界；`documents.chunker_version` 用于让新切块规则只触发一次增量重建。全库重建与检索评估已于 2026-12-18 完成；结果见 5.7，EventBus 完整性见 D-042。全量重入库会调用 embedding API 并产生费用。
- **代码块父子检索（D-044）**：子 chunk 是检索单位，保持切块上限和向量精度；命中任一子 chunk 后，按 `doc_id + code_block_index` 取回该代码块的全部子 chunk，按 `chunk_index` 顺序拼成一条检索结果（去掉各段的围栏后还原成一个完整的代码块，作为一条证据、一条引用（D-045），`chunk_id` 取其中最小的子 chunk，`distance` 取最小值）交给模型。D-044 把 `CHUNKER_VERSION` 升到 3，代码块不再与正文合并，所以 2026-12-18 的 `make ingest` 重新切分并重新生成了全部 22 篇文档的向量（467 → 827 个 chunk，其中 426 个代码子 chunk、分属 413 个代码块；含 OCR 的 chunk 75 个、涉及 14 篇文档）。"只回填元数据、不重新生成向量"的路径有数据库集成测试覆盖（需设置 `TEST_DATABASE_URL`），本次升级因正文变化没有走到。

### 5.4 M2 检索 v1

- **前置条件**：M1 门禁通过，库里有向量化后的数据；`backend/.env` 配好对话模型的接口地址和密钥。
- **步骤**：
  1. 问题向量化：用与入库时相同的 embedding 模型把问题转成向量。两个环节必须用同一个模型，不同模型的向量不能互相比较。
  2. 相似度检索（`ai/retrieval/` 调用 `repo/`）：在 pgvector 中按向量相似度取出最相近的若干 chunk，带上所属文档和标题路径。
  3. 证据拼装：给每个 chunk 编号，整理成提示词里的证据段落。
  4. 带引用回答：调用对话模型（OpenAI 兼容接口），要求回答中的结论标注证据编号。
  5. 引用校验器：用代码检查回答里的引用编号是否都对应本次检索真实返回的 chunk，不采信模型自己报的编号。
  6. 测试：检索结果的测试；引用校验器对伪造编号、越界编号必须拒绝的测试。
- **门禁**：检索单元测试通过；引用校验器测试通过（伪造的编号必须被拒绝）。
- **不做**：不做 Agent 的多步工具调用（M4）；不做全文检索和融合（M5）。
- **开始前需确认**：已于 2026-12-12 确认 M2 只提供 Python 问答服务，HTTP 接口留到 M4 与 Agent 统一设计；2026-12-14 将默认对话模型修订为百炼 Qwen3.8 Flash。

### 5.5 M3 评估集与检索评估

- **前置条件**：评估集 1.0.0 已定稿（`backend/evals/retrieval_v1.json`，50 题：直述 31、换说法 12、无答案 7，每道有答案的题对应一篇期望文档）；M2 的检索可用。2026-12-14 评估集升到 1.1.0（51 题：直述 31、换说法 13、无答案 7；q32 改标为有答案，新增 q51，见 D-028），命中规则不变。
- **步骤**：
  1. 读取评估集，逐题调用 M2 的检索，取前 5 条结果。
  2. 判定命中：前 5 条结果所属的文档中包含该题的期望文档，记为命中。
  3. 无答案题单独统计：它们没有期望文档，不计入命中率，只记录被检回了哪些文档。
  4. 输出报告：总体命中率（Hit@5）、按题目类型（直述、换说法）的命中率、每道未命中题目的检索结果。
  5. 记录基线：把总体命中率作为 v1 基线写进本文档，供 M4、M5 对比。
- **门禁**：评估脚本可重复运行并输出报告；得到 v1 的基线命中率。
- **实现**：`backend/scripts/evaluate_retrieval.py`，通过 `make eval-retrieval` 执行；报告含总体及题型命中率、未命中题检索结果、无答案题逐题与去重文档清单。
- **v1 基线**：42/43（97.7%）；直述 30/31（96.8%），换说法 12/12（100%）；唯一未命中 q27（期望文档“性能优化”，前五条未检出）；无答案题 7 道，检回 9 篇不同文档。
- **1.1.0 基线（2026-12-14 重跑）**：42/44（95.5%）；直述 30/31，换说法 12/13；未命中 q27 和 q32（q32 期望文档为《HTML》，向量检索前五只检出《面试》《浏览器&网络》里一句话带过的段落，没有检出《HTML》的“dom渲染的性能损耗在哪里”一节）；无答案题 7 道，检回 10 篇不同文档。与 1.0.0 的数字不直接可比，因为题量从 50 变为 51。
- **不做**：不修改语料，不为了评估集给管道加规则（命中规则只作用于评估集）。
- **开始前需确认**：无。

### 5.6 M4 Agent v1

- **前置条件**：M3 的基线命中率已记录。
- **步骤**：
  1. 状态机（`ai/agent/`）：用 LangGraph 搭建 ReAct 循环，模型决定下一步调用哪个工具，执行后把结果交回模型，直到给出回答。
  2. 三个只读工具：`search_notes`（检索）、`list_notes`（列出文档）、`read_section`（读取指定标题下的段落）。
  3. 保护措施：最大步数上限；工具调用失败时重试。
  4. 运行记录（`observability/`）：每次运行记录工具调用、命中的 chunk 和最终回答。
  5. 测试：Agent 端到端测试；在评估集上运行，记录 Agent 实际检索的命中率；用 7 道无答案题检查 Agent 能否如实回答"不知道"。
- **HTTP 接口**：由 FastAPI 暴露问答接口，调用 Agent 并返回回答、引用和工具调用记录；M7 前端复用该接口。
- **引用展示与去重（2026-12-17）**：多次检索时按 `chunk_id` 去重，相同原文只保留一个引用编号；回答生成后只保留正文实际出现的引用编号并按首次出现重编号，未被引用的检索 chunk 不再进入接口引用列表；接口为每条引用额外生成短摘要，优先显示章节前后的解释性文字，代码片段没有解释性文字时明确标为代码或结构化片段；前端按 `source_path` 合并同一文件的引用，文件内保留每条 chunk 的章节、摘要、原文和独立锚点；再展示可折叠的原始 Markdown。
- **门禁**：Agent 端到端测试通过；工具调用记录完整；评估集上 Agent 实际检索的命中率不低于 M3 基线。
- **评估实现与当前结果**：`make eval-agent`；脚本支持 `uv --directory backend run python scripts/evaluate_agent.py --unanswerable-only` 单独检查 7 道无答案题，也支持 `--question-id q47` 定向复核单题。评估集 1.0.0 时的结果（2026-12-14）：Agent 检索命中 43/43（100%），7 道无答案题中 6 道以拒答结论开头，q32 未拒答；复核后确认 q32 是评估集标注有误，已改标为有答案（D-028）。评估集 1.1.0、提示词加强后的完整 51 题结果（2026-12-14）：命中 43/44（97.7%），高于 M3 在 1.1.0 上的基线 42/44（95.5%）；7 道无答案题全部以拒答结论开头。未命中的是 q32：这一次 Agent 的多次检索没有取回《HTML》的“dom渲染的性能损耗在哪里”一节，只引用了《浏览器&网络》《面试》里一句话带过的虚拟滚动建议；同一天上一次完整运行取回了《HTML》。该题能否命中取决于模型生成的检索词，列为观察项。Agent 端到端测试、工具调用记录和命中率门禁均通过，M4 已完成。
- **不做**：不做任何写操作（M8）；不做 token 预算和成本统计（M6）。
- **开始前需确认**：无（2026-12-14 确认 M4 暴露 FastAPI 问答接口）。

### 5.7 M5 混合检索与重排

- **前置条件**：M3 的基线命中率可用于对比（1.1.0 上为 42/44）。
- **步骤**：
  1. 中文分词与 BM25 方案验证：候选是 zhparser、pg_jieba、支持 BM25 的扩展（如 ParadeDB pg_search）。在评估集上分别测全文检索的命中率，选定后把理由记入 3.5 的待定项表。
  2. 全文检索分支：在 `repo/` 为 `chunks` 表建立全文索引，提供关键词检索。
  3. 融合：向量检索与全文检索的结果用 RRF 合并成一份排序。
  4. 重排（可选）：对融合后靠前的若干条重新排序。
  5. 评估：与 M3 基线对比。
- **门禁**：评估命中率高于 M3 基线，否则不合并。
- **开始前需确认**：已于 2026-12-14 确认（D-029）——关键词分支用 ParadeDB `pg_search`，分词器 `chinese_compatible`；本轮不做重排。
- **方案实测（2026-12-14）**：把数据库复制到临时容器，比较了几种方案在 44 道有答案题上的 Hit@5。各方案与 zhparser 的对比数字、q27 和 q32 的表现、重排的实测结果都记在 D-029。结论：`chinese_compatible` 融合后 43/44，换参数都稳定在 42–43；重排（百炼 `qwen3-rerank`、`gte-rerank-v2`）对融合后的前 20 条重新排序，结果仍是 43/44。
- **q27、q32 的复核（对应"待验证"）**：q27 被关键词分支稳定检回（关键词分支排在第 2–3 位，融合后进前 5）。q32 仍不稳定，与预判一致：它的用词和期望文档几乎没有字面重叠，要靠查询改写解决，本轮不纳入范围，继续列为观察项。
- **实现**：
  - `docker-compose.yml` 的数据库镜像换成 `paradedb/paradedb:0.28.0-pg16`，并用启动参数固定预加载 `pg_search`（数据卷里保留的旧配置文件不会预加载它，启动参数的优先级高于配置文件）。
  - `repo/schema.py`：启用 `pg_search` 扩展；建表时创建 BM25 索引 `idx_chunks_bm25`（`content` 和 `heading_path` 两个字段，`chinese_compatible` 分词）。
  - `repo/keyword.py`：把查询词交给数据库用同一种分词器切开，拼成 OR 查询，按 BM25 得分返回靠前的 chunk。
  - `ai/retrieval/fusion.py`：查询词的清洗和 RRF 的纯函数。
  - `ai/retrieval/search.py`：`search_chunks` 改为混合检索——向量、关键词各取前 `RETRIEVAL_CANDIDATE_POOL`（默认 20）条，RRF（`RRF_K`，默认 60）合并后取前 `RETRIEVAL_TOP_K` 条。只做关键词检索时检回、向量检索没检回的 chunk，返回的距离仍是它真实的向量距离。`RETRIEVAL_CANDIDATE_POOL` 小于 `RETRIEVAL_TOP_K` 时直接报错。关键词索引不存在时（例如恢复了 M5 之前的备份），关键词分支报错后退回只用向量检索的结果并记一条警告日志，问答不中断；此时 `make smoke` 和 `/health` 会提示索引未就绪，重跑 `make ingest` 即可补上。
  - `make smoke` 额外检查 BM25 索引是否存在；`make eval-retrieval` 同时输出向量检索和混合检索两份报告。
  - 升级已有环境（数据卷不变，已入库内容不用重新生成向量）：
    1. `make db-down`，`make db-up`（换成新镜像）。
    2. `pg_search` 由 `docker-compose.yml` 的启动参数预加载，不需要手工修改数据库配置。
    3. 新镜像的文字排序规则版本更新，执行 `REINDEX DATABASE yuque_rag;` 和 `ALTER DATABASE yuque_rag REFRESH COLLATION VERSION;`。
    4. `make ingest` 建关键词索引（内容不变时 22 篇全部跳过），然后 `docker compose up -d --wait` 让应用容器用上新代码。
- **实现后评估（2026-12-14，`make eval-retrieval`）**：混合检索 43/44（97.7%），直述 31/31、换说法 12/13，未命中的只有 q32；同一脚本里的向量检索为 42/44（95.5%），与 M3 基线一致，门禁通过。7 道无答案题在混合检索的前 5 条里涉及 7 篇不同文档（向量检索为 10 篇）。
  同日重跑 `make eval-agent` 确认 M4 的结果不受影响：Agent 检索命中 44/44（100%），7 道无答案题全部拒答；这一次 q32 也被 Agent 的多次检索取回。
- **D-042 全库切块重建后回归（2026-12-18）**：评测集保持 1.1.0 不变；向量检索 42/44（95.5%），未命中 q27、q32；混合检索 43/44（97.7%），未命中 q27，门禁通过。7 道无答案题均计入评估；重建后尚未运行完整 Agent 评估。
- **D-044 代码块父子检索上线后回归（2026-12-18）**：评测集仍为 1.1.0；向量检索 43/44（97.7%，直述 30/31、换说法 13/13），未命中 q27；混合检索 44/44（100%），门禁通过。7 道无答案题均计入评估。与 D-042 重建后相比，两种检索各多命中 1 题（向量检索的 q32、混合检索的 q27）。同日重跑完整 Agent 评估：命中 43/44（97.7%），无答案题拒答 7/7，未命中的是 q27（D-042 重建后"尚未运行完整 Agent 评估"的缺口至此补上）。
- **不做**：不做重排；不做查询改写（q32 这类"说法差异大"的题留给以后的里程碑）；不改语料和切块。
- **待验证（2026-12-14 记入）**：第 1 步实测各分词方案时，顺带看 q27、q32 能否被关键词分支检出。q32 的问题用词（“滚动很卡”）与期望文档《HTML》的用词（“页面卡顿”“重排”）字面重叠很少，纯向量检索未命中，Agent 靠多次换词检索才时而取回。关键词分支若检不出，说明这类“说法差异大”的题要靠查询改写解决，届时再决定是否纳入范围；重排对它无效，因为期望段落不在候选里。（结论见上。）

### 5.8 M6 上下文管理与可观测性

- **前置条件**：M5 完成；`agent_runs` 表由应用启动时自动创建，已有数据库不需要迁移。
- **步骤**：
  1. token 预算：规定一次问答中交给模型的上下文上限。
  2. 裁剪策略：证据或对话历史超出预算时按规则裁剪，保留最重要的部分。
  3. 成本统计：记录每次运行的 token 用量和费用，并提供查询方式。
  4. 测试：长对话测试。
- **门禁**：长对话测试不超预算；成本可查询。
- **开始前需确认**：已于 2026-12-15 确认（D-030）——预算为单次模型调用输入 16,000 token；裁剪时系统提示词和当前问题始终完整，先丢弃最早的历史轮次，再把最早的工具证据截短为"编号、来源、路径和正文前 200 个字符"，编号不变。同次确认把多轮对话历史纳入 M6，运行与成本记入数据库表并通过接口查询。
- **实现**：
  - 配置（`config.py`、`.env.example`）：`CONTEXT_TOKEN_BUDGET`（默认 16000）、`EVIDENCE_KEEP_CHARS`（默认 200）、`CHAT_INPUT_PRICE_PER_M_TOKENS`（0.8）、`CHAT_CACHED_INPUT_PRICE_PER_M_TOKENS`（0.1）、`CHAT_OUTPUT_PRICE_PER_M_TOKENS`（2.7）、`EMBEDDING_PRICE_PER_M_TOKENS`（0.5）；M6 收尾补丁增加 `REQUEST_TIMEOUT_SECONDS`（默认 60），模型和 embedding 的单次请求超时时间（D-031）。单价单位为人民币元/百万 token，按百炼控制台 2026-12-15 的标价填写，官方调价后需要手动更新。
  - `ai/agent/context.py`：token 估算和裁剪的纯函数。估算公式为"中文字符 × 0.85 + 其他字符 × 0.47 + 每条消息 30 + 固定 650"，与真实 token 对照后偏高 12%–17%，是安全的上界（本地没有该模型的分词器，所以不追求精确计数）。
  - `ai/agent/service.py`：`ask_agent` 增加 `history` 参数（之前的问答轮次）；模型外面套一层预算包装，每次调用前估算输入、超预算时裁剪，并记下本次问答中单次输入的最大估算值和被裁剪的调用次数。接口返回的真实用量（`usage_metadata`）用于成本统计；真实输入超过估算值时记一条警告日志，提示估算公式需要重新校准。
  - `repo/runs.py`：`agent_runs` 表的建表、写入、按时间倒序查询和按日期汇总（`days=N` 指北京时间今天在内往前共 N 个自然日，D-032）。写入失败只记警告日志，不影响返回回答。
  - `api/runs.py`：`GET /api/runs?limit=20` 返回最近的运行记录；`GET /api/runs/summary?days=7` 返回这段时间的问答次数、token 用量合计、费用合计和按日期的明细。`GET /api/ask` 的响应增加 `run_id` 和 `usage`；模型请求超时时返回 504（D-032）。
  - `make smoke` 额外检查 `agent_runs` 表存在。
- **验证结果**（2026-12-15）：
  - `make check` 全绿（格式、lint、类型、分层依赖；84 个测试通过、3 个跳过），`make smoke` 通过（含 `agent_runs` 表）。
  - 长对话门禁：用真实模型连续问答 5 轮（每轮把之前的问答作为 `history` 传入），共 15 次模型调用，单次输入真实值最高 11,827 token，全部低于 16,000 的预算；每次调用的估算值都不低于真实值；第 5 轮触发了 1 次裁剪；5 轮合计费用约 ¥0.066（单轮 ¥0.010–0.016）。另一次同样 5 轮的运行最高为 12,377 token，第 2–4 轮共裁剪 3 次，结论一致。
  - 成本可查询：通过本机 HTTP 接口连续问答 2 轮，`GET /api/runs` 返回这 2 条记录，`GET /api/runs/summary?days=7` 的费用合计等于两条记录之和；非法参数（`limit=0`、`days=0`）返回 422。
  - 回归：评估集 1.1.0 上完整 Agent 评估命中 43/44（97.7%），无答案题拒答 7/7，与 M5 的结果相同，未命中的仍只有 q32（观察项，见 M4）。
  - 超时补丁（D-031）：加上 `REQUEST_TIMEOUT_SECONDS` 后 `make check` 全绿（88 个测试通过、3 个跳过）；真实模型问答正常（约 8 秒，带 5 条引用）；把模型地址指向一个不应答的本地服务并把超时设为 2 秒，问答在约 7.5 秒后报超时错误（3 次尝试加重试间隔），不再无限等待。
  - 代码审查修正（D-032）：`make check` 全绿（94 个测试通过、3 个跳过）。真实数据库上的日期边界：`days=7` 包含 6 天前零点的记录，不包含 7 天前 23:59 的记录；真实问答的用量与修正前一致；模型不应答时接口在约 7 秒后返回 504（超时设为 2 秒、共 3 次尝试）。
  - 观察项：无答案题通常要检索 2–4 次才拒答，是费用最高的题型；一次评估运行中出现过单次模型请求长时间无响应，重新运行后正常（见 3.5 的“模型请求超时”）。

### 5.9 M7 Web 界面

- **步骤**：
  1. 开始 M7 时调用本机已安装的 `$ui-ux-pro-max` skill，按其工作流设计并实现界面。
  2. 创建 `frontend/`（React + Tailwind）。
  3. 后端提供问答接口，返回回答、引用、工具调用记录。
  4. 界面：输入问题并展示回答；引用能看出来自哪篇文档的哪个段落；展示工具调用记录。
  5. 把前端接入 `docker-compose.yml`。做这一步之前先解决应用容器的模型密钥问题（3.5）：目前容器只拿到了数据库地址，容器内的问答接口因为缺少密钥不可用。
- **门禁**：界面能完成一次问答并展示引用；D-041 修订后还需验证 SSE 增量回答和最终元数据。
- **开始前需确认**：最初于 2026-12-15 确认 D-033 不做流式输出，后于 2026-12-18 由 D-041 修订为保留整包接口并新增 SSE 流式端点；开发时用 Vite 开发服务器（`make dev`），部署时由 compose 里的 nginx 容器托管静态文件并转发接口请求，后端不托管静态文件；应用容器的模型密钥用 compose 的 `env_file` 指向不入库的 `backend/.env`。前端检查（类型、lint、格式、组件测试）接入 `make check`；lint 工具按 D-034 用 oxlint。
- **界面设计**（按本机 `ui-ux-pro-max` skill 的工作流生成）：风格为 AI 原生界面，以内容为主、少装饰；配色为灰蓝中性色加蓝色强调色（背景 `#F8FAFC`、正文 `#1E293B`、强调 `#2563EB`、错误 `#DC2626`）；中文界面使用系统中文字体，不从外部加载字体；图标统一用 Lucide 的 SVG 图标，不用 emoji。只做浅色模式，深色模式留待以后需要时再加。
- **实现**：
  - `frontend/src/App.tsx`：单页聊天界面。输入框支持回车发送、Shift+回车换行；等待回答期间输入框和发送按钮禁用并显示加载提示，表单在这个阶段被提交时既不发送也不清空输入框；出错的消息显示原因和“重试”按钮；顶栏提供“新对话”。
  - `frontend/src/hooks/useChat.ts`：对话状态。每次提问把之前已完成的问答作为 `history` 传给后端（最多 50 轮，与接口限制一致），出错的轮次不计入历史。重试的结果插回原错误消息的位置，保持列表和后续历史的时间顺序。
  - `frontend/src/components/`：`MarkdownAnswer` 渲染回答正文，正文里的 `[n]` 变成可点击的标记，点击后跳到第 n 条引用；`CitationList` 展示每条引用的文档标题、标题路径、来源路径和原文（默认两行，可展开）；`ToolCallList` 展示本次问答的工具调用记录，默认折叠。
  - `frontend/src/api/ask.ts`：`POST /api/ask` 的类型与请求封装，类型字段与后端 `AskResponse` 一致；按状态码给出提示（504 为模型超时，400 为请求无效，其余为服务故障），连不上后端时单独提示。
  - 转发规则有两处，需要保持一致：开发时 `frontend/vite.config.ts` 把 `/api`、`/health` 代理到本机 8000 端口；部署时 `frontend/nginx.conf` 把同样的路径转给 compose 里的 `app` 服务。
  - `docker-compose.yml`：`app` 服务增加 `env_file: backend/.env`；新增 `frontend` 服务（构建 `frontend/Dockerfile`，本机 8088 端口），它依赖 `app`。
  - `Makefile`：`make install` 同时安装前端依赖（pnpm，D-035）；`make check` 增加前端的类型检查、lint、格式检查和组件测试；`make dev` 启动 Vite 开发服务器（本机 5173 端口）。前端命令统一使用 `frontend/.nvmrc` 钉住的 Node 版本（22.24.0，见 3.5 的“前端 Node 版本”）；pnpm 由 corepack 按 `packageManager` 字段提供。
- **验证结果**（2026-12-15）：
  - `make check` 全绿：后端 94 个测试通过、3 个跳过；前端类型检查、oxlint、Prettier 通过，38 个组件测试通过。`make smoke` 通过（数据库、pgvector、BM25 索引、`agent_runs` 表）。
  - 部署界面（compose 的 nginx 容器，http://127.0.0.1:8088）真实浏览器验证：问"手写防抖函数怎么写？"约 15 秒返回回答，10 条引用、2 次工具调用、用量与费用（¥0.0062）正常展示；正文里的 `[1]` 可点击并跳到对应引用；引用原文可展开；工具调用记录可展开，显示检索词。
  - 多轮对话：追问"那节流函数呢？它和上面那个的区别是什么？"正确理解上下文，`agent_runs` 里该条记录 `history_turns=1`；`GET /api/runs` 经 nginx 转发正常。
  - 无答案题（"Rust 语言的所有权机制"）明确拒答；临时停掉 app 容器后提问，界面显示错误原因和"重试"按钮，恢复容器后点重试成功返回回答；"新对话"清空消息回到示例问题页。
  - 开发界面（`make dev`，http://localhost:5173）：点示例问题经 Vite 代理完成问答，10 条引用，console 无错误。注意 Vite 8 默认只绑定 localhost（IPv6），用 127.0.0.1 访问会拒绝连接。
  - 环境修复（见 3.5）：终端默认 Node 20.13.1 过老导致前端测试无法启动，钉住 22.24.0；磁盘满导致 Docker 引擎无法启动，清理可再生缓存和 iOS 模拟器数据（经 Mark 确认）后恢复；Docker Hub 直连超时，基础镜像改从 DaoCloud 镜像源拉取；`favicon.svg` 本地权限 600 导致容器内 nginx 返回 403，改为 644 后重建镜像解决。
  - 包管理切换 pnpm 后（D-035）复验：`make check` 全绿，`make dev` 正常，镜像用容器内 corepack + pnpm 重新构建成功，浏览器冒烟问答返回 5 条引用。
  - 代码审查修正（D-037，2026-12-16）：修正两处缺陷——等待回答期间按回车会清空输入框里的草稿（输入框改为禁用，并且表单提交时检查等待状态）；重试列表中间的出错消息时，结果追加到了末尾，把问答对拆散并打乱后续历史（改为插回原错误消息的位置）。两条各有一条组件测试，去掉修复后对应的测试会失败；前端 40 个测试通过。

### 5.10 M8 本地操作工具

- **步骤**：
  1. 权限分级：只读操作直接执行；低风险写操作可以执行；危险操作必须人工确认后才执行。
  2. 人工确认点：在 LangGraph 状态机中暂停，等 Mark 确认或拒绝后再继续。
  3. 测试：未确认的危险操作被拦截。
- **参考素材**：宪法第四节记录的浏览器抓取经历（坐标系偏移、剪贴板权限、按键发到错误窗口），是设计这类工具安全边界的真实案例。
- **门禁**：未确认的危险操作在测试中被拦截。
- **开始前需确认**：已于 2026-12-17 确认（D-038）——分级按建议方案，确认交互做后端+前端完整链路。
- **范围（D-038）**：
  - 新增 Agent 专用笔记目录 `agent_notes/`（配置项 `AGENT_NOTES_DIR`，相对路径按仓库根目录解析；容器里显式设为 `/app/agent_notes` 并挂载数据卷），写工具只允许操作该目录内的 `.md` 文件，目录不入 git。
  - 只读：现有三个检索工具，另加 `list_agent_notes`（列出 agent 笔记）。
  - 低风险写（直接执行）：`create_note` 新建（已存在则报错，不覆盖）、`append_note` 向已有笔记追加（不存在则报错）。
  - 危险操作（必须人工确认）：`overwrite_note` 覆盖、`delete_note` 删除目录内已有文件。
  - 一律禁止（确认了也不放行）：写 `yuque_docs/`、`project_docs/`；绝对路径、`..`、符号链接逃逸；非 `.md` 文件。由 `ai/agent/local_ops.py` 的路径校验强制，不靠提示词。
  - 不做：shell 命令执行、浏览器/GUI 操作类工具；不改检索与评估口径。
- **实现要点**：
  - 危险工具在写文件前调用 LangGraph 的 `interrupt` 暂停，图状态由进程内检查点保存；`POST /api/ask` 返回 `status=pending_confirmation`、`confirmation`（含 `confirmation_id` 和操作清单）。`POST /api/ask/confirm` 传 `confirmation_id` 和 `approved` 恢复：同意则执行，拒绝则把"用户拒绝、文件未改动"作为工具结果交回模型继续回答。
  - 同一批工具调用在恢复时会重放：每个工具按 `tool_call_id` 记录已执行的结果，重放时直接返回缓存，避免低风险写被重复执行。
  - 待确认运行保存在进程内存（上限 50 个、有效期 1 小时），应用重启后作废，确认接口返回 404；确认结果记入该次运行的 `tool_calls`。
  - 前端：`useChat` 处理 pending 状态，聊天流中插入确认卡片（操作、目标文件、内容预览、同意/拒绝按钮），确认后原位替换为最终回答；待确认轮次不计入后续历史。
- **实现**：
  - `ai/agent/local_ops.py`：`agent_notes/` 根目录解析、相对路径校验、`.md` 后缀限制、符号链接逃逸检查、可信源目录禁写和创建/追加/覆盖/删除操作。
  - `ai/agent/service.py`：注册 `list_agent_notes`、`create_note`、`append_note`、`overwrite_note`、`delete_note` 工具；覆盖和删除在执行前用 `interrupt` 暂停，用工具调用 ID 缓存并避免恢复重放重复写。
  - `api/agent.py`：新增 `POST /api/ask/confirm`，pending 结果不提前写 `agent_runs`，确认或拒绝恢复后再记录运行。
  - 前端：确认卡片和确认接口封装，确认完成后把卡片替换为最终回答；拒绝仍作为正常完成回答呈现。
  - `docker-compose.yml`：应用挂载 `agent_notes` 命名卷并设置 `AGENT_NOTES_DIR=/app/agent_notes`；`.gitignore` 排除 `agent_notes/`。
- **验证结果（2026-12-17）**：
  - 定向后端测试 38 条通过，覆盖新建、追加、覆盖前拦截、同意、拒绝、删除、路径逃逸、重放和过期确认。
  - 前端确认卡片测试通过；组件测试共 41 条通过。
  - `make check` 全绿：后端 124 条通过、3 条跳过；前端类型、oxlint、Prettier 和 41 条组件测试通过；mypy、分层依赖和格式检查全部通过。

补齐剩余语料与 M0 并行，由 Mark 手动导出后放入 `yuque_docs/`。GitHub 档案的人工补写在 M1 脚本生成初稿后进行。语料变化后重跑 M1 的管道即可。


## 六、相对最初计划的调整（2026-12-10 用户已确认，宪法已同步）

最初计划的评估排在 Agent 之后、骨架只含 FastAPI 和 Docker Compose、本地操作工具没有排期。调整如下，`docs/PROJECT_SUMMARY.md` 第五节已按此更新：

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
| 全文检索 | 按词语查找内容：把文档和查询都切成一个个词，找出含有查询词的文档并按相关程度排序 |
| 分词 | 把一句中文切成一个个词。中文词与词之间没有空格，所以要由分词器决定在哪里切；本项目用的 `chinese_compatible` 是最简单的做法，每个汉字算一个词 |
| BM25 | 全文检索里给文档打分的常用公式：查询词在这篇文档里出现得越多、在整个库里越少见，得分越高 |
| ParadeDB pg_search | 给 PostgreSQL 加上 BM25 全文检索能力的扩展，本项目用的数据库镜像自带它 |
| 重排 | 用一个更精细的模型给初步检出的几十条结果重新打分排序，只调整顺序，不会带来新的结果 |
| 父子分块检索 | 小的子块用于精准匹配；命中后取回它所属的较大父级内容，让模型获得完整上下文 |
| 命中率（Hit@k） | 前 k 条结果里包含正确文档的问题占总问题的比例 |
| 幂等 | 同一份操作重复执行多次，结果和执行一次相同 |
| uv | Python 的依赖管理工具，负责安装依赖并管理虚拟环境，类似前端的 pnpm |
| Docker Compose | 用一个配置文件同时启动多个容器（数据库、应用），类似一键启动整套服务 |
| .env | 存放本机配置和密钥的文件，不入库；`.env.example` 是它的模板 |
| 健康检查 | 应用提供的一个接口，访问它就能知道应用和数据库是否正常 |
| token | 模型读写文字的最小单位，约等于一个词或半个汉字；模型按 token 数收费。中文大致一个汉字占 0.5–0.7 个 token
| 上下文预算 | 每次调用模型时允许带上的内容上限（按 token 计）。模型每走一步都会把此前的内容整包重发，所以上限按"单次调用"设
| 裁剪 | 内容超过预算时按规则删减：先丢最早的历史轮次，再把最早的证据截短到只剩开头，编号保持不变
| 多轮对话历史 | 之前几轮的问题和回答。交给模型后它能理解"接着刚才的话题"，但会占用预算
| 缓存命中 | 模型服务端记住了上次收到的前半段内容，这部分输入按更低的单价收费（本项目用的模型为 ¥0.1/百万，未命中为 ¥0.8/百万）
