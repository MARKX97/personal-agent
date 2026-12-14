# 一条命令跑完全部检查：make check

UV := uv --directory backend

.PHONY: install check fmt-check lint type layers test run smoke db-up db-down ingest sync-github eval-retrieval eval-agent

# 安装依赖（按 uv.lock 锁定的版本）
install:
	$(UV) sync

# M0 门禁：全部检查通过
check: fmt-check lint type layers test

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
