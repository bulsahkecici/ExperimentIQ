.PHONY: setup dev api ui test e2e lint benchmark benchmark-full case-studies demo build migrate docker-up docker-down

PYTHON := .venv/bin/python
API_PORT ?= 8010
UI_PORT ?= 5173

setup:
	uv sync --extra dev --extra postgres --extra e2e --extra bayesian --extra datasets
	cd frontend && npm ci

# Run the API and the UI together; Ctrl+C stops both.
dev:
	trap 'kill 0' INT TERM EXIT; \
	$(PYTHON) -m uvicorn app.main:app --app-dir backend --reload --port $(API_PORT) & \
	cd frontend && VITE_API_PROXY=http://127.0.0.1:$(API_PORT) npm run dev -- --port $(UI_PORT)

api:
	$(PYTHON) -m uvicorn app.main:app --app-dir backend --reload --port $(API_PORT)

ui:
	cd frontend && VITE_API_PROXY=http://127.0.0.1:$(API_PORT) npm run dev -- --port $(UI_PORT)

test:
	$(PYTHON) -m pytest --cov=experimentiq --cov=app --cov-report=term-missing
	cd frontend && npm test

lint:
	.venv/bin/ruff check src backend tests scripts
	.venv/bin/ruff format --check src backend tests scripts
	.venv/bin/mypy src/experimentiq
	cd frontend && npm run lint

benchmark:
	$(PYTHON) -m experimentiq.cli validate --mode quick --out reports/validation_quick.json

benchmark-full:
	$(PYTHON) -m experimentiq.cli validate --mode full --workers 5 --out reports/validation_full.json

# End-to-end error rates of the decision rule. WORKERS is the number of processes.
WORKERS ?= 6
validate-decisions:
	$(PYTHON) -m experimentiq.cli validate-decisions --mode full --workers $(WORKERS)

# Recompute reports/upworthy.json and reports/online_retail.json (download the data first).
case-studies:
	$(PYTHON) -m experimentiq.cli case-study upworthy
	$(PYTHON) -m experimentiq.cli case-study online-retail

demo:
	$(PYTHON) -m experimentiq.cli demo-data --out data/synthetic/demo_experiment.csv

# Browser end-to-end tests against the real API (needs: playwright install chromium).
e2e:
	EXPERIMENTIQ_E2E=1 $(PYTHON) -m pytest tests/e2e --no-cov

migrate:
	.venv/bin/alembic upgrade head

build:
	cd frontend && npm run build

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
