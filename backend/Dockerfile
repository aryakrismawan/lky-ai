FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY data/sources ./data/sources

RUN useradd --create-home appuser && mkdir -p /app/data && chown -R appuser /app
USER appuser

EXPOSE 8000
# Knowledge base lives in the /app/data volume; build it once with:
#   docker compose run --rm backend sh -c "python scripts/fetch_sources.py && python scripts/ingest.py"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
