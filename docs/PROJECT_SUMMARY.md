# 项目：个人知识库 RAG Agent

> 本文档是前期讨论的完整压缩总结，作为项目"宪法"，后续所有开发以这里定下的决策为准。
> 更新时间：2026-12-14

## 一、项目定位

把"我自己的语雀知识库（28 篇文档，前端/全栈学习笔记）"变成一个可检索、可对话的个人知识库 Agent。

- **核心目标**：以"真正学懂技术"为主线，同时沉淀成简历上经得起面试追问的项目
- **用户**：自己用（内部工具，免掉认证/权限/多租户）
- **语料**：语雀知识库真实数据（坚持不用假数据，因为要验证检索准确率）
- **自主程度**：多步自主规划（ReAct 循环 + tool calls），本地操作先做只读 + 低风险写，危险操作必须人工确认
- **开发方式**（2026-12-10 确认）：按 Harness Engineering 方式开发。Mark 设计约束并拍板决策，AI 写大部分代码，机器验证每一步；详细分工见 `docs/ARCHITECTURE.md` 第一节

## 二、技术栈（定稿）

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | FastAPI (Python) | 用户选定 Python，AI 生态最成熟 |
| LLM 接入 | LangChain | 能用框架就用框架，原理后面再补 |
| Agent 编排 | LangGraph | 多步规划、状态管理、循环 |
| 向量检索 | pgvector (PostgreSQL 16) | 一库搞定向量+全文+元数据；混合检索(向量+BM25+RRF)先用框架，之后自己写。注：PostgreSQL 16 自带全文检索不含中文分词和 BM25；2026-12-14 已定（D-029）：数据库镜像换为 ParadeDB（PostgreSQL 16 + pgvector + pg_search），中文分词与 BM25 由 pg_search 提供 |
| Embedding | 通义 text-embedding-v4（阿里云百炼，1024 维） | 语料是中文，模型必须支持中文；接口兼容 OpenAI 格式。模型名、接口地址、密钥都放在配置里，便于 M3 用评估集实测后更换 |
| LLM | 阿里云百炼 Qwen3.8 Flash（OpenAI 兼容 API） | M2 默认问答模型；模型名、接口地址、密钥可配置；后续可按真实问答质量评估切换 |
| 前端 | React + Tailwind | 后置，最后接 |
| 部署 | Docker Compose | 本地模拟服务化 |

## 三、架构设计（模块化单体）

原则：**Modular Monolith + 清晰服务边界**，不做微服务，但模块边界按可拆分设计。

1. **数据管道**（离线批量）：同步 → 清洗 → chunk 切块 → embedding → 入库。要点：增量同步、幂等、chunk 策略。
2. **检索服务**：混合检索（向量 + 全文 + RRF 融合）+ 重排 + citation。包一层服务，与 agent 编排解耦。
3. **Agent 编排层**：LangGraph 状态机 + ReAct 循环 + 工具 schema 设计 + 失败重试 + 人工确认点（human-in-the-loop）。
4. **上下文管理**：token 预算、裁剪策略、成本可见。
5. **交付形态**：FastAPI 后端 API + Web 聊天界面（展示推理过程和 tool 调用记录）。

## 四、语料获取（曲折过程 + 最终方案）

### 尝试过的路径（按时间序）
1. 浏览器 DOM 抓取 → 语雀富文本懒加载，正文截断，不可行
2. 语雀 `/markdown` 接口 curl → 401，需要登录态
3. 截图 + 视觉识别逐屏读 → 可行但极慢
4. 点"复制 Markdown"按钮 → 浏览器坐标偏移 + 合成按键无法写剪贴板，失败
5. 语雀 `/markdown` 页 + 系统级键盘注入（osascript/Quartz Cmd+A/Cmd+C）→ 技术上成功，但虚拟滚动编辑器只能拿到可视区，需分段+拼接，繁琐
6. **最终方案：语雀文档「⋮」菜单 → 导出 → Markdown**，直接下载完整干净文件 ✅

### 经验教训（将来写 agent tool 设计时的真实素材）
- 浏览器截图坐标系（设备像素）与点击坐标系（逻辑像素）不一致，Retina 下有系统性偏移
- CDP 合成键盘事件无法触发系统剪贴板写入（需真实用户激活）；Quartz CGEvent HID 层注入可以
- osascript keystroke 单独调用成功、链式多调用会被辅助功能权限拦截；按键发错窗口（前台应用不对）是常见坑
- **这些坑本身就是这个 agent 项目"本地操作类 tool"的安全设计的活教材**

### 语料现状（2026-12-10 20:30）

**可信源（source of truth）为两个目录的集合**（2026-12-11 用户确认，修订 2026-12-10 的"唯一可信源"）：

1. `yuque_docs/`：语雀导出的笔记，手动导出后放入
2. `project_docs/`：GitHub 自建项目档案，由 `scripts/sync_github.py` 拉取 GitHub 数据生成初稿，人工补写后定稿

数据管道只读这两个目录。收录仓库（2026-12-11 用户确认）：

| 项目 | 仓库 | 可见性 | 处理 |
|---|---|---|---|
| AI Software Planning Agent | `MARKX97/ai-software-planning-agent` | 公开 | 一篇档案 |
| moto diary | `MARKX97/moto-diary-uniapp`（前端）+ `MARKX97/moto-diary-backend`（后端） | 私有 / 公开 | 一个项目两仓库，合并生成一篇档案 |
| mom's spaghetti | `MARKX97/mom-spaghetti` | 私有 | 一篇档案 |

已导出（20 篇）：全栈开发学习指南、HTML、CSS、JS、React、Typescript、浏览器&网络、Webpack优化、工程化、性能优化、Git、monorepo、Next.js、算法、小程序&Taro、Some Knowledge、面试、面试总结、项目经历、Gemini总结的按需加载优化

**尚未导出**：装修、AI使用、Node、Mac前端环境配置、Target in 2023、Electron（用户正持续手动导出中，导出后放入 `yuque_docs/` 即可）。`yuque_docs/` 目前只是部分导出，全部导出完成后以该目录的实际篇数为准。

### GitHub 项目语料（2026-12-11 定稿）

1. **方案**：混合——`scripts/sync_github.py` 从 GitHub 拉取 README、描述、topics、语言构成生成档案初稿；人工补写"关键功能实现说明（每个项目 3-5 个）、应用场景、踩坑"。取舍依据见第六节决策记录
2. **粒度**：写到"关键功能的实现"为止，不穷举源码级细节。判断标准："半年后我会向知识库问这个问题吗"；档案缺口由评估集反馈驱动补写
3. **边界**：源码不入库；实时数据（star 数、最新 commit、issue 状态）不属于语料，将来如需实时查询作为 M8 之后的可选扩展（GitHub MCP 或 API），另立决策
4. **同步机制**：gh CLI 调 GitHub API（2026-12-11 已验证 API 连通、token 可读私有仓库；git 走 HTTPS 不通不影响 API 调用）；重跑按 hash 幂等更新，复用既有治理规则
5. **隐私**：`project_docs/` 含私有仓库内容，不入 git（已写入 `.gitignore`），与 `yuque_docs/` 同等对待

### 文档数据治理（2026-12-10 定稿）

核心原则：每个入库 chunk 都能回答"从哪来、哪个版本、干不干净、重跑会不会乱"。

1. **唯一可信源**：`yuque_docs/` 只读，管道不改源文件
2. **登记建档**：同步时算 content hash，写入 `documents` 表（doc_id, title, source_path, content_hash, version, synced_at）
3. **质量校验**：文件级 hash 查重、空文档/过短文档拦截（< 200 字符不入库）、编码必须 UTF-8
4. **chunk 级元数据**：`chunks` 表（chunk_id, doc_id FK, chunk_index, heading_path 标题层级路径, content, content_hash, embedding vector）
5. **幂等入库**：hash 未变则跳过；变了 version+1 并重新切块/嵌入；管道可反复重跑不产生脏数据
6. **血缘回溯**：回答引用 → chunk → 文档档案 → source_path 原文，全链路可查（citation 的数据基础）

已发现的语料问题处理结果（2026-12-10）：`corpus/` 旧目录（含重复文件 `性能优化 (1).md`）经用户确认后已删除（移入系统废纸篓）；`monorepo.md` 仅 197 字节（只有一条链接，无实质内容，入库时会被最小长度规则拦下）。

## 五、工作顺序（2026-12-10 用户确认）

共九个里程碑，按顺序执行。每个里程碑的完成标准见 `docs/ARCHITECTURE.md` 第五节。

1. **M0 脚手架与最小 harness**：`git init`、uv 项目、类型检查、代码规范、分层依赖检查、测试的配置，`Makefile`（`make check` 一条命令跑完全部检查），Docker Compose（PostgreSQL 16 + pgvector），FastAPI 骨架，`AGENTS.md`
2. **M1 数据管道 v1 与治理**：读取 yuque_docs/ 与 project_docs/ → hash 登记（带 source_type）→ 质量校验 → 保留图片链接并 OCR 图片文字 → chunk 切块（按标题层级）→ embedding（通义 text-embedding-v4）→ 幂等入库；`scripts/sync_github.py` 生成 GitHub 档案初稿，人工补写后入库
3. **M2 检索 v1**：pgvector 相似度检索 → 拼提示词 → LLM 带证据回答（citation）
4. **M3 评估集与检索评估**：评估集已定稿（`backend/evals/retrieval_v1.json`，现为 1.1.0 版 51 题，由 AI 起草并逐题核对，Mark 决定不做人工核对；1.1.0 的改动见 D-028），脚本计算检索命中率，得到基线（这是用户的核心验收标准）
5. **M4 Agent v1**：LangGraph 编排 + tool calls（检索工具、笔记列表工具、读指定段落工具），ReAct 循环
6. **M5 混合检索与重排**：向量 + 全文 + RRF 融合，确定中文分词与 BM25 方案
7. **M6 上下文管理与可观测性**：token 预算、裁剪策略、成本统计
8. **M7 Web 界面**：React + Tailwind 聊天界面（展示回答、引用、工具调用记录）
9. **M8 本地操作工具**：只读 + 低风险写，危险操作必须人工确认

补齐剩余语料与 M0 并行进行，由用户手动导出后放入 `yuque_docs/`。

## 六、关键决策记录

所有决策及其理由统一写在仓库根目录的 `docs/DECISIONS.md`，按编号排列，每条包含决策内容、理由、讨论过程、放弃的备选方案、代价和可逆性。本节不再重复这些内容。

1. 想知道"为什么这么定"，查 `docs/DECISIONS.md` 的索引表。
2. 有新决策时，当场在 `docs/DECISIONS.md` 追加条目；涉及架构落地的，同时更新 `docs/ARCHITECTURE.md`。
