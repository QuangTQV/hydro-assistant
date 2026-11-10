# API, worker and scheduler image. OCR (Tesseract vie+eng) and a Vietnamese PDF font are local:
# scanned pages and briefings are processed inside the deployment.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 hydro
COPY --from=ghcr.io/astral-sh/uv:0.8.3 /uv /bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend backend
COPY config config
COPY migrations migrations
COPY alembic.ini ./
RUN uv sync --locked --no-dev && mkdir -p /app/storage && chown hydro /app/storage

ENV PATH=/app/.venv/bin:$PATH \
    HYDRO_STORAGE_ROOT=/app/storage \
    HYDRO_PDF_FONT_PATH=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
USER hydro
EXPOSE 8000
CMD ["uvicorn", "hydro.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
