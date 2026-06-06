# FeedFunnel Server — Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (for layer caching)
COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the entire FeedFunnel project (src/ + config/ + server/)
COPY . .

# Ensure venv python path works (we'll use the system python in container)
ENV FEEDFUNNEL_DIR=/app

# Railway sets PORT env var; use it dynamically
EXPOSE 8000

CMD uvicorn server.app.main:app --host 0.0.0.0 --port ${PORT:-8000}