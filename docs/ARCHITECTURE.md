# 技术架构与工作顺序（Harness Engineering 视角）

> 更新：2026-12-11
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
ai.agent   LangGraph 状态机、工具定义、提示词         backend/src/knowledge_assistant/ai/agent/
ai.retrieval  向量/混合检索、融合、重排、引用组装      backend/src/knowledge_assistant/ai/retrieval/
ai.pipeline   同步、质量校验、切块、embedding、入库    backend/src/knowledge_assistant/ai/pipeline/
repo       documents / chunks 表的数据访问（SQL）、表结构迁移   backend/src/knowledge_assistant/repo/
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
├── docs/DECISIONS.md                决策记录：每个方向性决定的理由与讨论过程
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
    ├── package.json
    └── src/
```

目录划分参考社区常见做法：FastAPI 官方全栈模板和带 AI 功能的全栈模板都采用 `frontend/` 加 `backend/` 两个顶级目录，Agent 代码放在后端项目内的独立目录里。检索必须读写向量表，和后端共用同一个数据库连接与依赖环境，所以 AI 代码放在 `backend/` 内并单独成组，不拆成第三个顶级项目。

### 3.3 数据模型

两张表，与 `docs/PROJECT_SUMMARY.md` 的数据治理方案一致。

| 表 | 字段 |
|---|---|
| `documents` | `doc_id` PK、`title`、`source_path`、`source_type`（yuque / github）、`content_hash`、`version`、`embedding_model`、`embedding_dimensions`、`image_ocr_hash`、`synced_at` |
| `chunks` | `chunk_id` PK、`doc_id` FK、`chunk_index`、`heading_path`、`content`、`content_hash`、`embedding vector(N)` |

治理规则：文件级 hash 查重；字符数少于 200 的文档不入库；编码必须为 UTF-8；hash 未变且 embedding 模型与维度未变则跳过；内容变化时 `version` 加 1，模型变化时重建 chunk 但不改变源文档版本。向量维度变化前必须重建 `chunks` 向量列。曾入库的文件变成不合格文档时，删除其旧索引，避免检索到过期内容。`source_type` 标记文档来自语雀笔记还是 GitHub 项目档案，用于回答时标注引用来源、支持按来源过滤。

### 3.4 主链路

1. **离线管道**：`yuque_docs/` 与 `project_docs/` → 算 hash 登记（带 source_type）→ 质量校验 → 按标题层级切块 → 调用 embedding 接口 → 幂等写入 `documents` 和 `chunks`。GitHub 档案由 `scripts/sync_github.py`（gh CLI 调 API）提前生成初稿，人工补写后入库。
2. **在线问答**：请求进入 `api` → `agent` 决定是否调用检索工具 → `retrieval` 在 pgvector 中查询并组装带编号的证据 → 模型基于证据生成回答 → 代码校验引用编号 → 返回回答、引用、工具调用记录。

### 3.5 待定项与风险

| 事项 | 现状 | 处理 |
|---|---|---|
| embedding 模型 | 语料是中文，模型必须支持中文；DeepSeek 官方文档只有对话接口，不提供 embedding | 已解决（2026-12-11）：选定通义 text-embedding-v4，1024 维；模型名、接口地址、密钥放在配置里 |
| 中文全文检索 | PostgreSQL 16 自带的全文检索没有中文分词能力，直接用于中文效果差 | M5 验证 zhparser、pg_jieba 或支持 BM25 的扩展（如 ParadeDB pg_search）后定方案 |
| 混合检索中的 BM25 | pgvector 不提供 BM25，PostgreSQL 自带的排序也不是 BM25 | 同上，在 M5 用评估集对比后决定 |
| Python 解释器 | 当前终端里的 `python3` 是 WorkBuddy 自带的解释器，不应被项目依赖 | 已解决：`backend/.python-version` 固定 3.12，项目使用 uv 管理的独立虚拟环境 |
| Git 仓库 | 目录尚未 `git init` | 已解决：M0 已初始化仓库，并推送到 GitHub 公开仓库 `MARKX97/personal-agent`（原名 `yuque_rag`，2026-12-10 改名；定位是通过实现 Agent 掌握技术栈的用法，名称与简介不绑定语料来源） |
| 语料入库 | `yuque_docs/` 是个人笔记，仓库为公开 | 已定：语料不进 git，已写入 `.gitignore`；每篇文档的版本由管道的 content hash 记录 |
| GitHub 语料同步 | 三个项目四个仓库（两私两公），档案含私有仓库内容 | 已定：`scripts/sync_github.py` 走 gh CLI 调 API，私有仓库要求当前 gh 账号有读取权限；已有档案不会被覆盖；`project_docs/` 不入 git。本次私有项目档案的实现细节以本地克隆核对；M1 实现 |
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

### 4.2 文件分工与每个里程碑的循环

写在 `docs/HARNESS.md`：第二节是仓库里各文档的分工，第四节是每个里程碑从确认范围到更新文档的六步循环。

## 五、工作顺序

### 5.1 总览

| 里程碑 | 目标 | 门禁（机器可验证的完成标准） | 预估难度与主要原因 | 状态 |
|---|---|---|---|---|
| **M0** 脚手架与最小 harness | `git init`，`backend/` 下的 uv 项目、ruff/mypy/import-linter/pytest 配置，根目录的 `Makefile`、`docker-compose.yml`、`AGENTS.md`，FastAPI 骨架 | `make check` 全绿；`docker compose up` 后应用能连上数据库并启用 pgvector 扩展 | 低：工具链和服务骨架，范围明确，机器检查反馈快。 | **已完成（2026-12-10）**：`make check` 全绿；`/health` 能反映数据库和 pgvector 状态 |
| **M1** 数据管道 v1 与治理 | 读取 `yuque_docs/` 与 `project_docs/`，hash 登记（带 source_type）、质量校验、图片 OCR、按标题层级切块、调用通义 text-embedding-v4 生成向量、幂等入库；`scripts/sync_github.py` 生成 GitHub 档案初稿并完成人工补写 | 切块器、图片 OCR 单元测试通过；同一批文件连续跑两次，行数不变；修改一个文件后只有该文档 `version` 加 1；`monorepo.md` 被最小长度规则拦下 | 高：跨文件治理、切块、OCR 与外部 embedding API、数据库幂等更新，需同时处理失败与重复运行。 | **已完成**：22 篇文档（19 yuque、3 github）、818 个 chunk 已入库；14 篇文档含 OCR，共 118 个 OCR chunk；3 份项目档案已补充实现、场景和工程经验 |
| **M2** 检索 v1 | 向量相似度检索，拼装证据，百炼 Qwen3.8 Flash 带引用回答；提供 Python 服务 | 检索单元测试通过；引用校验器测试通过（伪造的编号必须被拒绝）  | 中高：要串起向量检索、模型回答和可验证引用，涉及数据库与模型接口边界。 | **已完成**：代码、单元测试、数据库 smoke 通过；50 题评估 Hit@5 为 42/43（97.7%）；真实问答 smoke：q01 带有效引用作答，q46 证据不足时拒答 |
| **M3** 评估集与检索评估 | 评估集已定稿（`backend/evals/retrieval_v1.json`，50 题）；编写脚本计算命中率 | 评估脚本可重复运行并输出报告；得到 v1 的基线命中率  | 低：评估规则已定，主要是脚本、统计和可重复报告；依赖 M2 可用。 | **已完成（2026-12-14）**：`make eval-retrieval` 输出 JSON 报告；Hit@5 为 42/43（97.7%），直述 30/31、换说法 12/12；无答案题 7 题检回 9 篇不同文档 |
| **M4** Agent v1 | LangGraph 状态机、三个只读工具、ReAct 循环、步数上限、重试、运行记录 | Agent 端到端测试通过；工具调用记录完整；评估集上 Agent 实际检索的命中率不低于 M3 基线  | 高：多步状态流、工具调用、重试和运行记录相互影响，端到端验证复杂。 | 未开始 |
| **M5** 混合检索与重排 | 向量加全文检索，RRF 融合，可选重排；确定中文分词方案 | 评估命中率高于 M3 基线，否则不合并  | 高：中文全文检索方案需实测取舍，且涉及索引、融合、评估；结果未达基线可能不合并。 | 未开始 |
| **M6** 上下文管理与可观测性 | token 预算、裁剪策略、成本统计 | 长对话测试不超预算；成本可查询  | 中：预算裁剪和成本记录范围较集中，但需处理长上下文与计量准确性。 | 未开始 |
| **M7** Web 界面 | `frontend/` 下的 React + Tailwind 聊天界面，展示回答、引用、工具调用记录 | 界面能完成一次问答并展示引用  | 中高：需新增前端工程、接口联调和引用展示，工作跨前后端。 | 未开始 |
| **M8** 本地操作工具 | 低风险写操作，危险操作人工确认 | 未确认的危险操作在测试中被拦截  | 高：权限分级与人工确认属于安全关键流程，边界和失败路径需明确。 | 未开始 |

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
  6. 切块：按标题层级切分，每个 chunk 记录所属文档、在文档内的序号、标题路径（`heading_path`）；单个 chunk 最多 1200 字符，超长段落继续切分。
  7. 生成向量：调用通义 text-embedding-v4（OpenAI 兼容接口），把每个 chunk 转成 1024 维向量。
  8. 入库（`repo/`）：同路径文档的内容 hash 和 embedding 配置都未变、且 OCR 结果已登记则跳过；内容 hash 变化时 `version` 加 1，embedding 配置或首次 OCR 变化时重建 chunk 但保持 `version`；每篇文档单独提交；之前入库的文件变为不合格时删除它的旧索引。
  9. 运行方式：`make ingest` 通过 Docker 扫描两个只读挂载的语料目录并入库；`make sync-github` 单独生成 GitHub 档案初稿，已有档案不会被覆盖。
  10. 测试：切块器、质量校验、图片 OCR 的单元测试；入库幂等性用本机 `.env` 中的 `DATABASE_URL` 验证，覆盖"同一批文件连跑两次"和"修改一个文件"两种情况。
- **门禁**：切块器、质量校验单元测试通过；同一批文件连续跑两次，两张表的行数不变；修改一个文件后只有该文档的 `version` 加 1；`monorepo.md` 被最小长度规则拦下。
- **不做**：不接对话模型，不做检索（M2）；入库脚本不修改 `yuque_docs/` 和 `project_docs/` 的源文件，但 `project_docs/` 档案允许人工补写；同一内容出现在多篇笔记里不做去重。
- **开始前需确认**：已确定采用 `make ingest` 作为管道统一入口，集成验证连接 `.env` 中 `DATABASE_URL` 指向的本机 PostgreSQL。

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

- **前置条件**：评估集 1.0.0 已定稿（`backend/evals/retrieval_v1.json`，50 题：直述 31、换说法 12、无答案 7，每道有答案的题对应一篇期望文档）；M2 的检索可用。
- **步骤**：
  1. 读取评估集，逐题调用 M2 的检索，取前 5 条结果。
  2. 判定命中：前 5 条结果所属的文档中包含该题的期望文档，记为命中。
  3. 无答案题单独统计：它们没有期望文档，不计入命中率，只记录被检回了哪些文档。
  4. 输出报告：总体命中率（Hit@5）、按题目类型（直述、换说法）的命中率、每道未命中题目的检索结果。
  5. 记录基线：把总体命中率作为 v1 基线写进本文档，供 M4、M5 对比。
- **门禁**：评估脚本可重复运行并输出报告；得到 v1 的基线命中率。
- **实现**：`backend/scripts/evaluate_retrieval.py`，通过 `make eval-retrieval` 执行；报告含总体及题型命中率、未命中题检索结果、无答案题逐题与去重文档清单。
- **v1 基线**：42/43（97.7%）；直述 30/31（96.8%），换说法 12/12（100%）；唯一未命中 q27（期望文档“性能优化”，前五条未检出）；无答案题 7 道，检回 9 篇不同文档。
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
- **门禁**：Agent 端到端测试通过；工具调用记录完整；评估集上 Agent 实际检索的命中率不低于 M3 基线。
- **不做**：不做任何写操作（M8）；不做 token 预算和成本统计（M6）。
- **开始前需确认**：问答接口的形态（取决于 M2 对接口的决定）。

### 5.7 M5 混合检索与重排

- **前置条件**：M3 的基线命中率可用于对比。
- **步骤**：
  1. 中文分词与 BM25 方案验证：候选是 zhparser、pg_jieba、支持 BM25 的扩展（如 ParadeDB pg_search）。在评估集上分别测全文检索的命中率，选定后把理由记入 3.5 的待定项表。
  2. 全文检索分支：在 `repo/` 为 `chunks` 表建立全文索引，提供关键词检索。
  3. 融合：向量检索与全文检索的结果用 RRF 合并成一份排序。
  4. 重排（可选）：对融合后靠前的若干条重新排序。
  5. 评估：与 M3 基线对比。
- **门禁**：评估命中率高于 M3 基线，否则不合并。
- **开始前需确认**：选哪个分词或 BM25 方案；是否做重排。

### 5.8 M6 上下文管理与可观测性

- **步骤**：
  1. token 预算：规定一次问答中交给模型的上下文上限。
  2. 裁剪策略：证据或对话历史超出预算时按规则裁剪，保留最重要的部分。
  3. 成本统计：记录每次运行的 token 用量和费用，并提供查询方式。
  4. 测试：长对话测试。
- **门禁**：长对话测试不超预算；成本可查询。
- **开始前需确认**：预算的数值；裁剪时优先保留哪些内容。

### 5.9 M7 Web 界面

- **步骤**：
  1. 开始 M7 时调用本机已安装的 `$ui-ux-pro-max` skill，按其工作流设计并实现界面。
  2. 创建 `frontend/`（React + Tailwind）。
  3. 后端提供问答接口，返回回答、引用、工具调用记录。
  4. 界面：输入问题并展示回答；引用能看出来自哪篇文档的哪个段落；展示工具调用记录。
  5. 把前端接入 `docker-compose.yml`。
- **门禁**：界面能完成一次问答并展示引用。
- **开始前需确认**：回答是否流式输出；前端是单独启动还是由后端一并提供。

### 5.10 M8 本地操作工具

- **步骤**：
  1. 权限分级：只读操作直接执行；低风险写操作可以执行；危险操作必须人工确认后才执行。
  2. 人工确认点：在 LangGraph 状态机中暂停，等 Mark 确认或拒绝后再继续。
  3. 测试：未确认的危险操作被拦截。
- **参考素材**：宪法第四节记录的浏览器抓取经历（坐标系偏移、剪贴板权限、按键发到错误窗口），是设计这类工具安全边界的真实案例。
- **门禁**：未确认的危险操作在测试中被拦截。
- **开始前需确认**：哪些操作属于低风险写操作，哪些属于危险操作。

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
| RRF | 把多种检索方法的结果合并排序的方法 |
| 命中率（Hit@k） | 前 k 条结果里包含正确文档的问题占总问题的比例 |
| 幂等 | 同一份操作重复执行多次，结果和执行一次相同 |
| uv | Python 的依赖管理工具，负责安装依赖并管理虚拟环境，类似前端的 pnpm |
| Docker Compose | 用一个配置文件同时启动多个容器（数据库、应用），类似一键启动整套服务 |
| .env | 存放本机配置和密钥的文件，不入库；`.env.example` 是它的模板 |
| 健康检查 | 应用提供的一个接口，访问它就能知道应用和数据库是否正常 |
