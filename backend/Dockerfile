# PSMS backend (API and worker). Native libraries for WeasyPrint (Pango/HarfBuzz) and Noto fonts and Khmer OS fonts (Khmer OS Battambang for Khmer documents).
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 libfontconfig1 \
      fonts-noto-core fonts-noto-ui-core fonts-khmeros fonts-dejavu-core postgresql-client curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && useradd --system --uid 10001 --home /app psms \
    && mkdir -p /var/lib/psms/files && chown -R psms /var/lib/psms
USER psms
ENV FILE_STORAGE_PATH=/var/lib/psms/files
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 CMD curl -fsS http://localhost:8000/api/v1/health/ready || exit 1
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["api"]
