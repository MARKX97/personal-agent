# 一条命令跑完全部检查：make check

UV := uv --directory backend

.PHONY: install check fmt-check lint type layers test run smoke db-up db-down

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
	$(UV) run uvicorn yuque_rag.api.app:app --reload --port 8000

# 数据库连通性检查：可用且 pgvector 已启用时退出码为 0
smoke:
	$(UV) run python scripts/check_db.py

# 启动 / 停止 docker-compose 中的服务
db-up:
	docker compose up -d --wait

db-down:
	docker compose down
