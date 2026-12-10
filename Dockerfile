# The whole app in one image: API, migrations, seed and the static web pages.
FROM python:3.13-slim
WORKDIR /app
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/app backend/app
RUN pip install --no-cache-dir -e ./backend
COPY backend backend
COPY scripts scripts
COPY web web
WORKDIR /app/backend
# Migrate and seed are both safe to run again, so every start leaves a working database.
CMD ["sh", "-c", "python -m app.store.migrate && python ../scripts/seed.py && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
