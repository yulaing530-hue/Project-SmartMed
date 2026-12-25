# SmartMed 2.0 Backend Dockerfile (Single-instance SQLite WAL + In-Memory SSE)
# Deploy Note: On Cloud Run, use --max-instances=1 (and --min-instances=1 for demo).
# Production multi-instance scale-out moves smartmed_app.db to Postgres and SSE to Redis.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt ./server/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r server/requirements.txt

COPY server ./server
COPY data/seed_clinical_kb.json ./data/seed_clinical_kb.json

EXPOSE 8000

CMD ["sh", "-c", "uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
