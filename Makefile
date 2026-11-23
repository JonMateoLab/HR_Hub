# SPP Monitor. Python 3.12 via uv (never the system 3.14). Data never leaves this machine.
BACKEND := backend
UV      := uv --project $(BACKEND)

.PHONY: setup verify verify-all test test-data lint lint-frontend recon ingest views dev api api-test

setup:  ## uv venv (Python 3.12) + locked deps; npm ci when the frontend exists
	cd $(BACKEND) && uv python install 3.12 && uv sync --python 3.12 --frozen
	@if [ -f frontend/package.json ]; then cd frontend && npm ci; else echo "frontend/ not present yet: skipping npm ci"; fi

test:  ## unit + property tests on synthetic fixtures (the per-commit gate)
	cd $(BACKEND) && uv run pytest -m "not data and not evals"

test-data:  ## real-data reconciliation against ../sources (skips with an explicit reason if missing)
	cd $(BACKEND) && uv run pytest -m data

lint:  ## backend lint (ruff)
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check app tests

lint-frontend:  ## frontend lint (eslint, zero warnings); a no-op until frontend/ exists
	@if [ -f frontend/package.json ]; then cd frontend && npx eslint . --max-warnings 0; else echo "eslint: frontend/ not present yet, skipped"; fi

verify: test test-data lint  ## backend gate: unit + real-data reconciliation + ruff

verify-all: verify lint-frontend  ## backend gate plus the frontend (T3) lint

ingest:  ## Book1 -> data/loads/<id>/ (fact.parquet, manifest.json, reports/dq.json)
	cd $(BACKEND) && uv run python -m app.ingest.pipeline

views:  ## regenerate config/views/*.yaml from the reference PRD (review the git diff)
	cd $(BACKEND) && uv run python -m app.engine.pivot_extract

recon:  ## reconcile all 12 PRD sheets -> reports/reconciliation.{md,json}; SHEET="Sub CG" for one sheet
	cd $(BACKEND) && uv run python -m app.engine.reconcile $(if $(SHEET),--sheet "$(SHEET)",)

api:  ## FastAPI on 127.0.0.1:8000 (auto-loads ../sources/data/FY27-09-Sep/Book1.xlsx if there is no load)
	cd $(BACKEND) && uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000  # ADR-0041: v4 is the single version

api-test:  ## ISOLATED API for live e2e: 127.0.0.1:8001, user spp-e2e, store data/test/consulta.sqlite (never the real history)
	cd $(BACKEND) && SPP_USER=spp-e2e SPP_CONVERSATIONS_DB=$(CURDIR)/data/test/consulta.sqlite uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8001

dev:  ## API :8000 + portal :3001 (Ctrl-C stops both; 3000 is used by another local app)
	@trap 'kill 0' INT TERM EXIT; \
	  (cd $(BACKEND) && uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000) & \
	  (cd frontend && NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev -- -p 3001) & \
	  wait
