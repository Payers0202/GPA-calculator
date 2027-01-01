# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GPA_CATALOG_HOST=0.0.0.0 \
    GPA_CATALOG_DB=/data/catalog.sqlite3

WORKDIR /app

COPY catalog_server.py ./
COPY assets/course_catalog.csv assets/course_catalog.csv

RUN mkdir -p /data \
    && useradd --create-home --uid 10001 catalog \
    && chown -R catalog:catalog /data
USER catalog

VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8765'), timeout=3)"

CMD ["python", "catalog_server.py"]
