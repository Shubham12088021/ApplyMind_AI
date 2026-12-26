FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements-cloud.txt .
RUN pip install --no-cache-dir -r requirements-cloud.txt
COPY backend backend
COPY cli cli
COPY migrations migrations
COPY alembic.ini .
COPY --from=frontend /build/dist frontend/dist
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
