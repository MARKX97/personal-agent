# 一条命令跑完全部检查：make check

UV := uv --directory backend
# 前端工具链要求 Node >= 22.19（Vite 8 / jsdom 31 / undici 8），终端默认 node 可能更老；
# 统一使用 frontend/.nvmrc 钉住的版本（用 nvm install 安装），不改机器全局默认。
# pnpm 由该 Node 自带的 corepack 按 package.json 的 packageManager 字段提供（D-035）
NODE_BIN := $(HOME)/.nvm/versions/node/v$(shell cat frontend/.nvmrc)/bin
PNPM := PATH="$(NODE_BIN):$$PATH" COREPACK_ENABLE_DOWNLOAD_PROMPT=0 pnpm -C frontend

# 这个文件由 pnpm 安装依赖时生成；删除 frontend/node_modules 或 pnpm-lock.yaml 变化后会重新安装
FRONTEND_DEPS := frontend/node_modules/.modules.yaml

.PHONY: install check fmt-check lint type layers test frontend-check frontend-type frontend-lint frontend-format frontend-test dev run smoke db-up db-down ingest sync-github eval-retrieval eval-agent

# 安装前后端依赖（按 uv.lock 和 pnpm-lock.yaml 锁定的版本）
install:
	$(UV) sync
	$(PNPM) install --frozen-lockfile

# M0 门禁：全部检查通过（M7 起包含前端检查）
check: fmt-check lint type layers test frontend-check

fmt-check:
	$(UV) run ruff format --check .

lint:
	$(UV) run ruff check .

# 类型检查
type:
	$(UV) run mypy

# 分层依赖检查：下层不得 import 上层
layers:
	$(UV) run lint-imports

test:
	$(UV) run pytest

# ---- 前端检查（M7）----

frontend-check: frontend-type frontend-lint frontend-format frontend-test

frontend-type: $(FRONTEND_DEPS)
	$(PNPM) run typecheck

frontend-lint: $(FRONTEND_DEPS)
	$(PNPM) run lint

frontend-format: $(FRONTEND_DEPS)
	$(PNPM) run format:check

frontend-test: $(FRONTEND_DEPS)
	$(PNPM) run test

$(FRONTEND_DEPS): frontend/pnpm-lock.yaml
	$(PNPM) install --frozen-lockfile

# 启动前端开发服务器（本机 5173 端口），接口请求代理到本机 8000 端口的后端
dev:
	$(PNPM) run dev

# 本地启动后端（需先 make db-up，并在 backend/.env 配置 DATABASE_URL）
run:
	$(UV) run uvicorn knowledge_assistant.api.app:app --reload --port 8000

# 数据库连通性检查：可用且 pgvector 已启用时退出码为 0
smoke:
	$(UV) run python scripts/check_db.py

# M1：同步 GitHub 档案初稿并入库（需配置 gh 与 embedding key）
ingest:
	docker compose build app
	docker compose run --rm --no-deps \
		--workdir "$(CURDIR)/backend" \
		-v "$(CURDIR):$(CURDIR):ro" \
		-e PYTHONPATH="$(CURDIR)/backend/src" \
		app /app/.venv/bin/python scripts/ingest.py

sync-github:
	$(UV) run python scripts/sync_github.py

# M3：按定稿评估集计算检索 Hit@5（需 backend/.env、数据库及 embedding API）
eval-retrieval:
	$(UV) run python scripts/evaluate_retrieval.py

# M4：评估 Agent 的检索命中与无答案拒答（需要数据库及模型 API）
eval-agent:
	$(UV) run python scripts/evaluate_agent.py

# 启动 / 停止 docker-compose 中的服务
db-up:
	docker compose up -d --wait

db-down:
	docker compose down
