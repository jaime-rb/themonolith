.PHONY: setup migrate migration backend frontend test typecheck build import lint clean docker-build docker-up docker-down deploy vocab-import

# 0.0.0.0 publishes to the whole local network. Override with:
#   make backend HOST=127.0.0.1
HOST ?= 0.0.0.0
PORT ?= 8000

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
	cd backend && ../.venv/bin/uvicorn app.main:app --reload --host $(HOST) --port $(PORT)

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

# Seed the vocabulary list (idempotent; use --replace to swap the whole list).
vocab-import:
	.venv/bin/python scripts/import_wordlist.py \
		--file data/vocabulary/evp-british.csv \
		--source "EVP Online" --source-ref "https://englishprofile.org"

# Docker deployment. `make deploy` syncs to eniac@192.168.1.151 and rebuilds
# there; see docs/deployment.md. The container uses the host UID/GID so files
# under storage/ stay owned by you.
DOCKER_UID ?= $(shell id -u)
DOCKER_GID ?= $(shell id -g)

docker-build:
	CAMBRIDGE_UID=$(DOCKER_UID) CAMBRIDGE_GID=$(DOCKER_GID) docker compose build

docker-up:
	mkdir -p storage/database storage/audio storage/uploads storage/models
	CAMBRIDGE_UID=$(DOCKER_UID) CAMBRIDGE_GID=$(DOCKER_GID) docker compose up -d --build --wait --wait-timeout 180

docker-down:
	docker compose down

deploy:
	./deploy.sh

clean:
	rm -rf frontend/dist backend/.pytest_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
