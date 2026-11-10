# API, worker and scheduler image. OCR (Tesseract vie+eng) and a Vietnamese PDF font are local:
# scanned pages and briefings are processed inside the deployment.
FROM python:3.12-slim

# OCR, PDF font, LibreOffice (DOCX/XLSX to PDF) and PostgreSQL 17 client tools for backups
# (pg_dump must match the server major version, so they come from the PGDG repository).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
       -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie fonts-dejavu-core \
       libreoffice-writer-nogui libreoffice-calc-nogui postgresql-client-17 \
    && apt-get purge -y curl gnupg && apt-get autoremove -y \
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
