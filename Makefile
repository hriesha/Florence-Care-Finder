.PHONY: up down setup migrate seed reset dev test eval

up:
	docker compose up -d db

down:
	docker compose down

setup:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
	$(MAKE) migrate seed

migrate:
	cd backend && .venv/bin/python -m app.store.migrate

seed:
	cd backend && .venv/bin/python ../scripts/seed.py

reset:
	cd backend && .venv/bin/python ../scripts/reset.py

dev:
	@trap 'kill 0' INT TERM EXIT; \
	python3 -m http.server 5173 --directory web --bind 127.0.0.1 & \
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

test:
	cd backend && .venv/bin/pytest -q

eval:
	cd backend && .venv/bin/python ../evals/run.py $(ARGS)
