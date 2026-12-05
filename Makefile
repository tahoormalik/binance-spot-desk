.PHONY: install test api web verify-testnet

install:
	uv sync --all-groups
	cd frontend && npm install

test:
	uv run pytest

lint:
	uv run ruff check backend
	cd frontend && npm run lint

api:
	uv run uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

web:
	cd frontend && npm run dev -- --host 127.0.0.1 --port 5173

verify-testnet:
	uv run pytest -m integration
