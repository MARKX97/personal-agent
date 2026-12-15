# frontend — 知识库助手的聊天界面

React + TypeScript + Tailwind 的单页应用。它只负责界面：把问题发给后端的 `POST /api/ask`，再展示回答、引用和工具调用记录。检索和模型调用都在 `backend/`。

## 目录

| 位置                                | 内容                                                                |
| ----------------------------------- | ------------------------------------------------------------------- |
| `src/App.tsx`                       | 页面：顶栏、消息列表、输入框                                        |
| `src/hooks/useChat.ts`              | 对话状态：发送、重试、清空，拼装多轮对话的历史                      |
| `src/api/ask.ts`                    | `POST /api/ask` 的类型和请求封装，类型字段与后端 `AskResponse` 一致 |
| `src/components/MarkdownAnswer.tsx` | 渲染回答正文，把 `[n]` 变成可点击的引用标记                         |
| `src/components/CitationList.tsx`   | 引用列表：文档标题、标题路径、来源路径和原文                        |
| `src/components/ToolCallList.tsx`   | 本次问答的工具调用记录                                              |
| `src/lib/`                          | 纯函数：历史拼装、格式化、引用标记的 Markdown 处理                  |
| `nginx.conf`                        | 部署时的转发规则（`/api`、`/health` 转给应用容器）                  |

## 常用命令

前端工具链要求 Node ≥ 22.19，版本钉在 `.nvmrc`（22.24.0）。首次使用先 `nvm install`（在 `frontend/` 目录下执行，读取 `.nvmrc`）；`make` 的前端目标会自动使用该版本，不依赖终端默认 node。包管理用 pnpm（D-035），由 Node 自带的 corepack 按 `package.json` 的 `packageManager` 字段提供，首次执行 `corepack enable` 即可。

在仓库根目录执行：

```bash
make dev      # 启动开发服务器，地址 http://localhost:5173（后端需已在 8000 端口运行）
make check    # 全部检查，包含前端的类型、lint、格式和测试
```

只检查前端（先在 `frontend/` 目录执行 `nvm use` 切到钉住的版本）：

```bash
pnpm --prefix frontend run typecheck    # 类型检查（tsc，严格模式）
pnpm --prefix frontend run lint         # oxlint
pnpm --prefix frontend run format:check # Prettier 格式检查
pnpm --prefix frontend run test         # Vitest 组件测试
```

## 两种运行方式

- **开发**：Vite 开发服务器（5173 端口）。浏览器里的 `/api` 和 `/health` 请求由 `vite.config.ts` 代理到本机 8000 端口，后端用 `make run` 或 `make db-up` 启动都可以。
- **部署**：`make db-up` 会构建 `Dockerfile`，由 nginx 托管编译出的静态文件，并把接口请求转给 compose 里的 `app` 服务，地址是 http://127.0.0.1:8088。

两处的转发规则（`vite.config.ts` 和 `nginx.conf`）需要保持一致。
