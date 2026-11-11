.PHONY: setup migrate migration backend frontend test typecheck build import lint clean

setup:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r backend/requirements-dev.txt
	cd frontend && npm install

migrate:
	cd backend && ../.venv/bin/alembic upgrade head

migration:
	cd backend && ../.venv/bin/alembic revision --autogenerate -m "$(m)"

backend:
	cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

test:
	cd backend && ../.venv/bin/pytest -q

typecheck:
	cd frontend && npm run typecheck

build:
	cd frontend && npm run build

import:
	.venv/bin/python scripts/import_catalog.py

clean:
	rm -rf frontend/dist backend/.pytest_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
