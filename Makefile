.PHONY: up down setup migrate seed dev test eval

up:
	docker compose up -d db

down:
	docker compose down

setup:
	cd backend && python -m venv .venv && .venv/bin/pip install -e ".[dev]"
	$(MAKE) migrate seed

migrate:
	cd backend && .venv/bin/python -m app.store.migrate

seed:
	cd backend && .venv/bin/python ../scripts/seed.py

dev:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

test:
	cd backend && .venv/bin/pytest -q

eval:
	cd backend && .venv/bin/python ../evals/run.py
