.PHONY: setup dev-backend dev-web test test-backend test-web lint format openapi

PLAYWRIGHT_WORKERS ?= 2

setup:
	uv sync --frozen
	npm --prefix mobile ci

dev-backend:
	PYTHONPATH=backend uv run --frozen uvicorn haqmera.main:app --host 127.0.0.1 --port 8000 --no-access-log --ws-max-size 16384 --ws-max-queue 8

dev-web:
	npm --prefix mobile run build:web
	npm --prefix mobile run serve

test:
	$(MAKE) --keep-going test-backend test-web

test-backend:
	uv run --frozen pytest -q

test-web:
	node --test mobile/scripts/dev-proxy.test.mjs
	EXPO_NO_DOTENV=1 EXPO_PUBLIC_API_BASE=/api/v1 EXPO_PUBLIC_FIREBASE_API_KEY=fixture-firebase-browser-key EXPO_PUBLIC_LOCAL_DEV_LOGIN=false npm --prefix mobile run test:web -- --workers=$(PLAYWRIGHT_WORKERS)

lint:
	uv run --frozen ruff check backend scripts
	npm --prefix mobile run typecheck

format:
	uv run --frozen ruff format backend scripts

openapi:
	uv run --frozen python scripts/export_openapi.py
