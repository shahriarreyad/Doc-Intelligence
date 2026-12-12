# DocuMind AI backend image (API and Celery worker share it).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Tesseract OCR (+ OSD for rotation detection) and the runtime libs OpenCV / PyMuPDF need.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-osd libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

RUN useradd --create-home --uid 10001 documind \
    && mkdir -p /data/storage && chown -R documind /data /app
USER documind

ENV LOCAL_STORAGE_PATH=/data/storage \
    PORT=8000
EXPOSE 8000

# Render injects $PORT. Migrations are idempotent (alembic tracks the applied revision).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
