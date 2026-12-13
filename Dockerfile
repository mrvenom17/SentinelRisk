# SentinelRisk v1.0 backend (FastAPI API + pipeline/scheduler)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
# Apply the (idempotent) schema + sync the watchlist, then serve the API.
CMD ["sh", "-c", "python dashboard/sync_watchlist_to_db.py --apply-schema && uvicorn dashboard.api:app --host 0.0.0.0 --port 8000"]
