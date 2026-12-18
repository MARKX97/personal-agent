# HARNESS.md — 开发约定（给所有 AI 编码工具）

> 更新：2026-12-14
> 本项目按 Harness Engineering 方式开发：Mark 设计约束并拍板，AI 写大部分代码，机器验证每一步。
> 本文件写的是"在这个仓库里怎么干活"，与具体编码工具无关。
> Harness 的定义、两层 harness 的组成、反馈速度见 `docs/ARCHITECTURE.md` 第一、二、四节。

## 一、项目操作约定

1. 要改动设计时读 `docs/ARCHITECTURE.md`；对某个决定有疑问时读 `docs/PROJECT_SUMMARY.md`（宪法，冲突时以它为准）和 `docs/DECISIONS.md`（每个决定的理由和讨论过程）。
2. 首次配置环境时：`make install`，`cp backend/.env.example backend/.env`，`make db-up`，`make ingest`，`make smoke`（M5 起 `make smoke` 还会检查关键词索引，它由 `make ingest` 建立）。
3. 开始里程碑工作前，对照 `AGENTS.md` 的"当前进度"和 `docs/ARCHITECTURE.md` 第五节，确认范围及"开始前需确认"的事项。

## 二、文档分工

| 文件 | 作用 | 是否入 git |
|---|---|---|
| `docs/` | 项目级文档：宪法、架构、开发约定和决策日志 | 是 |
| `docs/PROJECT_SUMMARY.md` | 宪法：所有已定决策 | 是 |
| `docs/ARCHITECTURE.md` | 架构、工作顺序（每个里程碑的步骤与门禁）、待定项 | 是 |
| `AGENTS.md` | 项目地图，所有 AI 编码工具的统一入口，控制在 100 行以内 | 是 |
| `docs/HARNESS.md` | 本文件：开发约定 | 是 |
| `CLAUDE.md` | 只为 Claude Code 存在：把 `AGENTS.md` 和本文件导入它的上下文，不重复写内容 | 是 |
| `docs/DECISIONS.md` | 决策记录：每个方向性决策的内容、发生的背景、理由、讨论过程、代价、可逆性 | 是 |
| `backend/.env` | 本机配置与密钥 | 否 |

根目录只保留通用工具入口和开发入口（如 `AGENTS.md`、`CLAUDE.md`、`Makefile`）；项目说明、架构、Harness 约定和决策记录统一放在 `docs/`。仓库是事实源：每条结论都写进对应文档，不能只留在对话或某个工具的本地记忆里。

## 三、协作规则

1. **开始前确认范围**。每个里程碑开始前，AI 说明这一步做什么、不做什么、为什么这样做，并列出 `docs/ARCHITECTURE.md` 第五节中"开始前需确认"的事项。Mark 确认后才动手。
2. **交付时讲解**。汇报改了哪些文件、检查结果，新概念用大白话解释。Mark 是前端工程师，后端和 Python 生态是正在补的部分，后端概念第一次出现时要说明它解决什么问题，并举例。术语表在 `docs/ARCHITECTURE.md` 附录，出现新术语时补进去。
3. **不自动提交**。完成并验证后先汇报改动，等 Mark 明确指示才 `git commit`；`git push` 另行等 Mark 的明确指示。
4. **提交前做一次全量验证**。平时不必每改一处就跑全部检查；收到 commit 或 push 的指示后，先跑一次 `make check`（涉及数据库的改动再跑 `make smoke`），全部通过后连同结果一起汇报，再提交。
5. **提交信息的写法**。feat 和常规提交写一两句大致总结；只有 fix 类提交需要写清原因和影响范围。
6. **删除先询问**。除了本次任务明确要删除的代码文件，任何文件或目录的删除都必须先问 Mark。
7. **决策由 Mark 拍板，并当场记录**。方向性决策（选型、边界、流程、取舍）由 Mark 决定。拍板的那一刻就在 `docs/DECISIONS.md` 追加一条，写明决策、理由、讨论过程、代价和可逆性，格式和记录规则见该文件开头；涉及架构落地的，同时更新 `docs/ARCHITECTURE.md`。被推翻的决策不删除，原条目标注"已修订 → D-xxx"。AI 不自行增加流程门槛：2026-12-10 AI 曾自行加入"能讲清后才 commit"的门槛，被 Mark 删除。
8. **评估集的定稿方式**。评估集由 AI 起草并逐题核对，Mark 不做人工逐题核对，直接采用定稿版本（2026-12-11 决定）。

其余禁止事项见 `AGENTS.md`。

## 四、每个里程碑的循环

1. **确认范围**：AI 说明这一步做什么、不做什么，请 Mark 拍板待确认事项。
2. **实现**：代码带类型注解和测试；行为变化先改测试。
3. **机器验证**：`make check` 全绿；涉及数据库的改动再跑 `make smoke`；涉及检索的里程碑（M2–M5）还要跑评估。
4. **讲解**：改了什么、检查结果、新概念是什么。
5. **审查与提交**：Mark 审查并下达 commit 指令后才提交；push 另行等指示。
6. **更新文档**：新决策已按第三节的规则记入 `docs/DECISIONS.md`，涉及架构的同步到 `docs/ARCHITECTURE.md`；进度变化时更新 `AGENTS.md` 的"当前进度"和 `docs/ARCHITECTURE.md` 第五节的"进度"。

## 五、harness 怎么生长

起步只建最小配置（见 `docs/ARCHITECTURE.md` 第四节）。同一种错误出现第二次，才把它固化成一条规则或一个检查；不预先搭建用不上的流程。

固化时优先选可靠的手段，可靠性从高到低：类型检查 > lint > 测试 > git 钩子 > CI > 文档里写的约定。例如分层依赖不靠自觉遵守文档，而是由 import-linter 在 `make check` 中强制检查；M0 验证过，在 `domain` 层 import `api` 层会直接报错。

## 六、踩坑记录

开发中已经遇到过的问题。再遇到同类情况，按"处理"一栏的做法做。

| 现象 | 原因 | 处理 |
|---|---|---|
| mypy 严格模式对 `Settings` 的必填字段报 call-arg 错误 | mypy 默认不认识 pydantic 的字段声明方式 | `backend/pyproject.toml` 的 mypy 配置已启用 `pydantic.mypy` 插件，不要为了消掉报错去改类型注解 |
| 测试中覆盖 FastAPI 依赖后行为不对 | `dependency_overrides` 要求提供"返回检查函数的函数"，而不是检查结果本身 | 参照 `backend/tests/test_health.py` 的写法 |
| 本机有 `backend/.env` 后，"缺少 `DATABASE_URL` 应报错"的测试失败 | pydantic-settings 会自动读取当前目录的 `.env` | 测试中统一用 `Settings(_env_file=None)`，让测试结果只取决于测试里设置的环境变量 |
| 终端里的 `python3` 不是项目的解释器 | 它是 WorkBuddy 自带的 Python，不属于项目 | 所有 Python 命令都通过 `uv run` 执行（`make` 目标已经这样处理） |
| 前端测试报 `ERR_REQUIRE_ESM`（html-encoding-sniffer）或 undici 的 `Cannot read properties of undefined (reading 'bind')` | 终端默认 Node 太老（本机默认 20.13.1）：Vite 8 要求 ≥20.19，jsdom 31 的依赖是纯 ESM，undici 8 要求 ≥22.19 | 前端命令统一用 `frontend/.nvmrc` 钉住的 Node（22.24.0，`nvm install` 安装）；Makefile 的前端目标已把该版本放进 PATH，不依赖终端默认 node，也不改机器全局默认 |
| Docker 引擎起不来，`docker.sock` 不存在，backend 日志里有 `no space left on device` | 本机磁盘满了，Docker 虚拟机无法写入；界面无响应时 `osascript quit` 和 SIGTERM 都可能卡住 | 先 `df -h` 确认磁盘；清理可再生缓存腾出空间（删除前经 Mark 确认）；卡死的 backend 用 `kill -9` 结束后重新 `open -a Docker`。拉不下 Docker Hub 镜像时走 DaoCloud 镜像源（见 `docs/ARCHITECTURE.md` 3.5） |
| 换数据库镜像后，启用 `pg_search` 报错 "must be loaded via shared_preload_libraries" | 数据卷里保留着旧镜像生成的 `postgresql.conf`，换镜像不会更新它 | 用 `docker compose up -d` 启动数据库，compose 里的启动参数会强制预加载；直接 `docker run` 或改过 compose 的 `command` 时才会复发 |
| 在事务里 `DROP INDEX idx_chunks_bm25` 再回滚，关键词索引没有恢复 | ParadeDB 索引的删除不随事务回滚（实测），不能用"先删再回滚"的方式验证索引缺失时的行为 | 验证回退逻辑用 mock 测试；索引真的丢了就重跑 `make ingest`（内容不变时全部跳过，只补索引） |
| 换数据库镜像后，连接数据库时提示 collation version mismatch | 新镜像的操作系统的文字排序规则版本更新了，已有的文本索引可能与新规则不一致 | 先 `REINDEX DATABASE yuque_rag;`，再 `ALTER DATABASE yuque_rag REFRESH COLLATION VERSION;` |
| 给模型套一层包装（例如 `ai/agent/budget.py` 的预算包装）后，真实模型不再调用工具，但单元测试全部通过 | 包装层直接调用了模型绑定对象的内部方法 `_generate`，这条路不会带上 `bind_tools` 绑定的工具定义；单元测试用的假模型不需要工具，所以发现不了 | 包装层必须通过 `invoke` 这类公开入口调用已绑定工具的模型；测试里的假模型要让 `bind_tools` 返回带 `tools` 的绑定对象（`self.bind(tools=...)`），并断言每次调用都带上了 `tools`。改动模型调用方式后，先用真实模型跑一次确认工具仍被调用 |
| 用量从图运行结束后的消息列表里汇总，达到步数上限的那次问答费用记成了 0 | 达到上限时图抛出异常，拿不到消息列表，汇总得到的是空值；单元测试没有覆盖达到上限的情况 | 用量在每次模型调用返回时立刻累计（调用处传入一个回调）；凡是“整次运行结束后再统计”的写法，都要补一条“运行中途失败”的测试 |
| `make check` 的后端测试里，所有用到临时目录的测试在准备阶段报 `FileExistsError: ... mkdir '.../T/pytest-of-markx'`，堆栈指向 WorkBuddy 的 `sitecustomize.py` | pytest 启动时会对临时根目录执行 `mkdir(exist_ok=True)`，WorkBuddy 的文件操作拦截层在目录已存在时仍抛错；与项目代码无关，同一条命令在本机有时能通过 | 给 pytest 换一个不存在的临时目录再跑：`PYTEST_ADDOPTS="--basetemp=/tmp/pka-pytest-tmp" make check`，测试内容不变 |
| `make eval-agent` 跑了约 10 分钟，但汇总数字没拿到 | 脚本只把报告打印到标准输出，不保存文件，`agent_runs` 表里也没有评估的记录；输出接到 `tail` 之类只保留末尾的命令上时，开头的汇总部分被截掉 | 评估命令的完整输出重定向到文件再查看，不要接到 `tail`、`head` 上 |

环境方面的事实（依赖走清华镜像、数据库用本机 5433 端口、git 远程用 SSH 地址）记录在 `docs/ARCHITECTURE.md` 3.5 的待定项表。
